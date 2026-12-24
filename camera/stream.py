"""Live MJPEG stream at http://<pi>:8080/ from whichever camera is selected (FLIR over
USB, or the Pi's ribbon camera), with off-the-shelf dog detection drawn on the picture
and served at /status.

    GET  /cameras        -> {"active": "flir", "cameras": [{"id", "label", "available"}, ...]}
    POST /cameras/<id>   switch the stream and the dog detector to that camera
"""
import json
import logging
import os
import socketserver
import threading
import time
import urllib.request
from http import server

import gi

gi.require_version("Aravis", "0.8")
from gi.repository import Aravis  # noqa: E402
import cv2  # noqa: E402
import numpy as np  # noqa: E402

from detect import DogDetector  # noqa: E402
from sources import Cameras, FlirSource, PiCamSource  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s camera: %(message)s")
PORT = int(os.environ.get("CAMERA_PORT", "8080"))
QUALITY = int(os.environ.get("CAMERA_JPEG_QUALITY", "80"))

PAGE = b"""<!doctype html><html><head><title>Cork cam</title>
<meta name=viewport content="width=device-width,initial-scale=1">
<style>
body{margin:0;background:#111;color:#eee;font:15px system-ui,sans-serif}
main{max-width:760px;margin:0 auto;padding:12px}
img{width:100%;display:block;border-radius:6px;background:#000}
h2{font-size:16px;margin:20px 0 8px}
.row{display:grid;grid-template-columns:150px 1fr auto auto auto;gap:8px;align-items:center;
     padding:8px 0;border-top:1px solid #333}
.name{font-weight:600;text-transform:capitalize}
.tag{font-size:12px;color:#999}
button{background:#2a2a2a;color:#eee;border:1px solid #555;border-radius:5px;padding:6px 10px;cursor:pointer}
button:hover{background:#3a3a3a}
input[type=file]{color:#bbb;max-width:100%}
#msg{min-height:20px;color:#fc6;margin-top:8px}
#press{margin-top:12px;padding:14px;border-radius:6px;background:#1c1c1c;border:1px solid #333;
       font-size:22px;font-weight:700;text-transform:capitalize;transition:background .3s}
#press.flash{background:#7a4a00;border-color:#fc6}
#press .tag{font-weight:400;text-transform:none;font-size:13px}
.row.hit{background:#3a2a00}
#log{font-size:13px;color:#aaa;margin-top:6px}
.bar{display:flex;gap:8px;align-items:center;margin-bottom:8px}
select{background:#2a2a2a;color:#eee;border:1px solid #555;border-radius:5px;padding:6px}
</style></head>
<body><main>
<div class=bar><label for=cam>Camera</label><select id=cam></select>
<span class=tag>dog detection runs on the selected camera</span></div>
<img src="/stream.mjpg" alt="camera">
<div id=press>No button pressed yet <span class=tag>(waiting)</span></div>
<div id=log></div>
<h2>Voice lines</h2>
<div id=rows>Loading...</div>
<div id=msg></div>
</main>
<script>
const api = location.protocol + "//" + location.hostname + ":8081/sounds";
const msg = t => document.getElementById("msg").textContent = t;
async function call(method, url, body) {
  const r = await fetch(url, {method, body});
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}
async function load() {
  let sounds;
  try { sounds = await call("GET", api); }
  catch (e) { document.getElementById("rows").textContent = "Sound service unreachable: " + e.message; return; }
  const rows = document.getElementById("rows");
  rows.innerHTML = "";
  for (const s of sounds) {
    const row = document.createElement("div");
    row.className = "row";
    row.dataset.name = s.name;
    row.innerHTML = `<div><div class=name>${s.id}. ${s.name}</div>
      <div class=tag>${s.plays_when}</div>
      <div class=tag>${s.custom ? "your recording" : "built-in placeholder"}</div></div>
      <input type=file accept="audio/*,video/mp4,.m4a,.mp4">
      <button data-a=upload>Upload</button><button data-a=play>&#9654; Play</button>
      <button data-a=reset ${s.custom ? "" : "disabled"}>Reset</button>`;
    row.onclick = async ev => {
      const a = ev.target.dataset.a; if (!a) return;
      const url = api + "/" + s.name;
      try {
        if (a === "upload") {
          const f = row.querySelector("input").files[0];
          if (!f) return msg("Choose a file for " + s.name + " first.");
          msg("Uploading " + f.name + "...");
          await call("POST", url, f);
          msg(s.name + " updated.");
        } else if (a === "play") {
          await call("POST", url + "/play"); msg("Playing " + s.name + ".");
        } else if (a === "reset") {
          await call("DELETE", url); msg(s.name + " is back to the built-in clip.");
        }
        if (a !== "play") load();
      } catch (e) { msg("Error: " + e.message); }
    };
    rows.appendChild(row);
  }
}
load();
async function loadCameras() {
  const sel = document.getElementById("cam");
  try {
    const {active, cameras} = await call("GET", "/cameras");
    sel.innerHTML = "";
    for (const c of cameras) {
      const o = document.createElement("option");
      o.value = c.id; o.textContent = c.label + (c.available ? "" : " (not found)");
      o.disabled = !c.available && c.id !== active; o.selected = c.id === active;
      sel.appendChild(o);
    }
  } catch (e) { msg("Camera list unavailable: " + e.message); }
}
document.getElementById("cam").onchange = async ev => {
  try { await call("POST", "/cameras/" + ev.target.value); msg("Switched camera."); }
  catch (e) { msg("Error: " + e.message); }
  loadCameras();
};
loadCameras();
const pressesUrl = location.protocol + "//" + location.hostname + ":8081/presses";
let lastN = null;
async function pollPresses() {
  try {
    const {presses} = await call("GET", pressesUrl);
    const newest = presses[0];
    if (newest && lastN !== null && newest.n !== lastN) {
      const box = document.getElementById("press");
      box.innerHTML = `${newest.name} pressed <span class=tag>at ${newest.at}${newest.played ? "" : " (cooldown, no sound)"}</span>`;
      box.classList.remove("flash"); void box.offsetWidth; box.classList.add("flash");
      setTimeout(() => box.classList.remove("flash"), 1500);
      const row = document.querySelector(`.row[data-name="${newest.name}"]`);
      if (row) { row.classList.add("hit"); setTimeout(() => row.classList.remove("hit"), 1500); }
    } else if (newest && lastN === null) {
      document.getElementById("press").innerHTML =
        `Last: ${newest.name} <span class=tag>at ${newest.at}</span>`;
    }
    if (newest) lastN = newest.n; else lastN = 0;
    document.getElementById("log").textContent = presses.length
      ? "Recent: " + presses.slice(0, 8).map(p => `${p.name} ${p.at}`).join("  |  ") : "";
  } catch (e) {
    document.getElementById("press").innerHTML = `Button service unreachable <span class=tag>${e.message}</span>`;
  }
  setTimeout(pollPresses, 500);
}
pollPresses();
</script></body></html>"""


class Frames:
    def __init__(self):
        self.frame = None
        self.count = 0
        self.cond = threading.Condition()

    def put(self, jpeg: bytes):
        with self.cond:
            self.frame = jpeg
            self.count += 1
            self.cond.notify_all()

    def next_frame(self, timeout=5.0):
        with self.cond:
            if not self.cond.wait(timeout):
                return None
            return self.frame


frames = Frames()

GONE_AFTER_S = 5.0  # no detection for this long -> "dog left"
SOUNDS_API = os.environ.get("SOUNDS_API", "http://127.0.0.1:8081/sounds")
GREET_LINE = os.environ.get("GREET_LINE", "hello")  # voice line played when a dog shows up
GREET_COOLDOWN_S = float(os.environ.get("GREET_COOLDOWN_SECONDS", "300"))
BOX_HOLD_S = 3.0    # keep drawing the last box this long (detection runs ~1x/s on a Pi 4)


class Greeter:
    """Says hello (via the buttons app, which owns the speaker) at most once per cooldown."""

    def __init__(self):
        self.last = None

    def maybe_greet(self):
        now = time.monotonic()
        if self.last is not None and now - self.last < GREET_COOLDOWN_S:
            return
        self.last = now
        threading.Thread(target=self._play, daemon=True).start()

    def _play(self):
        try:
            req = urllib.request.Request(f"{SOUNDS_API}/{GREET_LINE}/play", method="POST")
            urllib.request.urlopen(req, timeout=5).read()
            logging.info("greeted the dog (%s)", GREET_LINE)
        except Exception as e:
            logging.warning("could not play greeting: %s", e)


greeter = Greeter()


class Dogs:
    """Runs the detector on the newest frame in its own thread (it is slower than the camera)."""

    def __init__(self):
        self.lock = threading.Lock()
        self.new_frame = threading.Event()
        self.latest = None
        self.boxes = []          # [(confidence, (x1, y1, x2, y2))] from the last detection
        self.boxes_at = 0.0
        self.last_seen = None    # wall-clock time of last detection
        self.seen_at = 0.0       # monotonic time of last detection
        self.present = False

    def offer(self, img):
        with self.lock:
            self.latest = img
        self.new_frame.set()

    def clear_boxes(self):  # old boxes do not fit the new camera's picture
        with self.lock:
            self.boxes = []

    def current_boxes(self):
        with self.lock:
            return self.boxes if time.monotonic() - self.boxes_at < BOX_HOLD_S else []

    def status(self):
        with self.lock:
            best = max((c for c, _ in self.boxes), default=None)
            return {
                "dog": self.present,
                "confidence": round(best, 2) if best is not None and self.boxes else None,
                "last_seen": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(self.last_seen))
                if self.last_seen else None,
            }

    def run(self):
        detector = DogDetector()
        logging.info("dog detector ready")
        while True:
            self.new_frame.wait()
            self.new_frame.clear()
            with self.lock:
                img = self.latest
            found = detector.detect(img)
            now = time.monotonic()
            with self.lock:
                self.boxes, self.boxes_at = found, now
                if found:
                    self.last_seen = time.time()
                    self.seen_at = now
                    if not self.present:
                        self.present = True
                        logging.info("dog seen (%.0f%%)", 100 * max(c for c, _ in found))
                        greeter.maybe_greet()
                elif self.present and now - self.seen_at > GONE_AFTER_S:
                    self.present = False
                    logging.info("dog gone")


dogs = Dogs()


def encode(img):
    boxes = dogs.current_boxes()
    if boxes:
        if img.ndim == 2:
            img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
        else:
            img = img.copy()  # the detector may still be reading the original
        for conf, (x1, y1, x2, y2) in boxes:
            cv2.rectangle(img, (x1, y1), (x2, y2), (0, 200, 255), 2)
            cv2.putText(img, f"dog {conf:.0%}", (x1 + 4, max(y1 - 6, 14)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 200, 255), 2)
    ok, jpeg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, QUALITY])
    return jpeg.tobytes()


def on_frame(img):
    dogs.offer(img)
    frames.put(encode(img))


cameras = Cameras([FlirSource(), PiCamSource()], on_frame, on_switch=dogs.clear_boxes)


class Handler(server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _json(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        parts = self.path.strip("/").split("/")
        if len(parts) == 2 and parts[0] == "cameras":
            if parts[1] not in cameras.sources:
                return self._json(404, {"error": "unknown camera"})
            # switching waits for the old camera to stop, so do it off the request thread
            threading.Thread(target=cameras.select, args=(parts[1],), daemon=True).start()
            return self._json(200, {"ok": True, "active": parts[1]})
        self._json(404, {"error": "not found"})

    def do_GET(self):
        if self.path == "/cameras":
            return self._json(200, cameras.list())
        if self.path in ("/", "/index.html"):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(PAGE)))
            self.end_headers()
            self.wfile.write(PAGE)
        elif self.path == "/status":
            self._json(200, dogs.status())
        elif self.path == "/snapshot.jpg":
            frame = frames.next_frame()
            if frame is None:
                self.send_error(503, "no frames from camera")
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(frame)))
            self.end_headers()
            self.wfile.write(frame)
        elif self.path == "/stream.mjpg":
            self.send_response(200)
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=FRAME")
            self.end_headers()
            try:
                while True:
                    frame = frames.next_frame()
                    if frame is None:
                        continue
                    self.wfile.write(b"--FRAME\r\nContent-Type: image/jpeg\r\n")
                    self.wfile.write(f"Content-Length: {len(frame)}\r\n\r\n".encode())
                    self.wfile.write(frame + b"\r\n")
            except (BrokenPipeError, ConnectionResetError):
                pass
        else:
            self.send_error(404)


class Server(socketserver.ThreadingMixIn, server.HTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def report():
    while True:
        time.sleep(60)
        logging.info("jpeg frames=%d", frames.count)


threading.Thread(target=dogs.run, daemon=True).start()
cameras.select(cameras.default())  # FLIR if plugged in, else the Pi camera
threading.Thread(target=report, daemon=True).start()
Server(("", PORT), Handler).serve_forever()
