"""Voice clips: storage plus a small HTTP API on port 8081.

Each voice line in voice_lines.json has a number; its clip is <number>.wav.

Uploaded clips live in a persistent volume and take priority over the clips
built into the image, so a new recording works immediately, without a redeploy.

    GET    /sounds              -> [{"id": 2, "name": "water", "says": ..., "custom": true}, ...]
    POST   /sounds/<name>       body = the audio file (any format ffmpeg reads)
    POST   /sounds/<name>/play  play it on the speaker now
    DELETE /sounds/<name>       go back to the built-in clip
    GET    /presses             -> {"presses": [{"n": 7, "name": "water", "at": "14:02:11", "played": true}, ...]}
                                   newest first; n counts up from 1 since the app started
"""
import json
import logging
import subprocess
import tempfile
import threading
import time
from collections import deque
from http import server
from pathlib import Path
from socketserver import ThreadingMixIn

log = logging.getLogger("sounds")

MAX_UPLOAD_BYTES = 20 * 1024 * 1024

# Same cleanup as scripts/update-sounds.sh: trim silence at both ends, level loudness.
FFMPEG_FILTER = (
    "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05,"
    "areverse,"
    "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.1,"
    "areverse,"
    "loudnorm=I=-14:TP=-1.5:LRA=11"
)


class SoundStore:
    def __init__(self, voice_lines, bundled_dir: Path, custom_dir: Path):
        self.lines = {v.name: v for v in voice_lines}
        self.names = list(self.lines)
        self.bundled_dir = Path(bundled_dir)
        self.custom_dir = Path(custom_dir)

    def _file(self, name: str) -> str:
        return f"{self.lines[name].id}.wav"

    def is_custom(self, name: str) -> bool:
        return (self.custom_dir / self._file(name)).exists()

    def path(self, name: str) -> Path:
        custom = self.custom_dir / self._file(name)
        return custom if custom.exists() else self.bundled_dir / self._file(name)

    def list(self):
        return [{"id": v.id, "name": v.name, "says": v.says, "plays_when": v.plays_when,
                 "custom": self.is_custom(v.name)} for v in self.lines.values()]

    def save(self, name: str, data: bytes) -> None:
        """Convert an uploaded recording and make it the clip for `name`."""
        self.custom_dir.mkdir(parents=True, exist_ok=True)
        # Work inside custom_dir: the final rename must stay on the same filesystem
        # (on the Pi, /tmp and the sounds volume are different disks).
        with tempfile.TemporaryDirectory(dir=self.custom_dir, prefix=".upload-") as tmp:
            src = Path(tmp) / "upload"
            src.write_bytes(data)
            out = Path(tmp) / "out.wav"
            result = subprocess.run(
                ["ffmpeg", "-loglevel", "error", "-y", "-i", str(src), "-vn",
                 "-af", FFMPEG_FILTER, "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le", str(out)],
                capture_output=True, text=True, timeout=60,
            )
            if result.returncode != 0 or not out.exists() or out.stat().st_size < 1000:
                raise ValueError(f"could not read that audio file: {result.stderr.strip()[-200:]}")
            out.replace(self.custom_dir / self._file(name))  # atomic swap
        log.info("new clip for %s", name)

    def reset(self, name: str) -> None:
        (self.custom_dir / self._file(name)).unlink(missing_ok=True)
        log.info("reset %s to built-in clip", name)


class Presses:
    """The last few button presses, for the web page to show."""

    def __init__(self, keep: int = 20):
        self.lock = threading.Lock()
        self.items = deque(maxlen=keep)
        self.count = 0

    def add(self, name: str, played: bool) -> None:
        with self.lock:
            self.count += 1
            self.items.appendleft({"n": self.count, "name": name,
                                   "at": time.strftime("%H:%M:%S"), "played": played})

    def recent(self):
        with self.lock:
            return list(self.items)


def make_handler(store: SoundStore, play, presses: Presses | None = None):
    presses = presses or Presses()

    class Handler(server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, code, body=None):
            data = json.dumps(body if body is not None else {}).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(data)

        def _name(self):
            """('water', 'play') from /sounds/water/play; None if not a known button."""
            parts = self.path.strip("/").split("/")
            if len(parts) < 2 or parts[0] != "sounds" or parts[1] not in store.names:
                return None, None
            return parts[1], (parts[2] if len(parts) > 2 else None)

        def do_OPTIONS(self):  # CORS preflight: the page is served from port 8080
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()

        def do_GET(self):
            if self.path.rstrip("/") == "/sounds":
                return self._send(200, store.list())
            if self.path.rstrip("/") == "/presses":
                return self._send(200, {"presses": presses.recent()})
            self._send(404, {"error": "not found"})

        def do_POST(self):
            name, action = self._name()
            if name is None:
                return self._send(404, {"error": "unknown button"})
            if action == "play":
                play(name)
                return self._send(200, {"ok": True})
            if action is not None:
                return self._send(404, {"error": "not found"})
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0 or length > MAX_UPLOAD_BYTES:
                return self._send(400, {"error": "file must be between 1 byte and 20 MB"})
            try:
                store.save(name, self.rfile.read(length))
            except Exception as e:
                return self._send(400, {"error": str(e)})
            self._send(200, {"ok": True, "custom": True})

        def do_DELETE(self):
            name, action = self._name()
            if name is None or action is not None:
                return self._send(404, {"error": "unknown button"})
            store.reset(name)
            self._send(200, {"ok": True, "custom": False})

    return Handler


class Server(ThreadingMixIn, server.HTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def serve(store: SoundStore, play, port: int = 8081, presses: Presses | None = None) -> None:
    log.info("sound upload API on port %d", port)
    Server(("", port), make_handler(store, play, presses)).serve_forever()
