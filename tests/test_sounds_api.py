import json
import shutil
import sys
import threading
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))

from config import VoiceLine  # noqa: E402
from sounds_api import Server, SoundStore, make_handler  # noqa: E402

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


@pytest.fixture
def store(tmp_path):
    bundled = tmp_path / "bundled"
    bundled.mkdir()
    (bundled / "1.wav").write_bytes(b"built-in")
    lines = [VoiceLine(1, "water", "water", "button"), VoiceLine(2, "food", "food", "button")]
    return SoundStore(lines, bundled, tmp_path / "custom")


@pytest.fixture
def api(store):
    played = []
    srv = Server(("127.0.0.1", 0), make_handler(store, played.append))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/sounds", played
    srv.shutdown()


def call(method, url, data=None):
    req = urllib.request.Request(url, data=data, method=method)
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_path_prefers_custom(store):
    assert store.path("water") == store.bundled_dir / "1.wav"
    store.custom_dir.mkdir()
    (store.custom_dir / "1.wav").write_bytes(b"mine")
    assert store.path("water") == store.custom_dir / "1.wav"
    store.reset("water")
    assert store.path("water") == store.bundled_dir / "1.wav"


def test_list_and_unknown_button(api):
    url, _ = api
    status, body = call("GET", url)
    assert status == 200
    assert [(v["id"], v["name"], v["custom"]) for v in body] == [(1, "water", False), (2, "food", False)]
    assert call("POST", url + "/../../etc", b"x")[0] == 404
    assert call("POST", url + "/sit", b"x")[0] == 404


def test_play_queues_sound(api):
    url, played = api
    assert call("POST", url + "/water/play")[0] == 200
    assert played == ["water"]


def test_rejects_non_audio(api):
    url, _ = api
    status, body = call("POST", url + "/water", b"this is not audio")
    assert status == 400 and "audio" in body["error"]


@needs_ffmpeg
def test_upload_converts_then_reset(api, store):
    url, _ = api
    recording = (ROOT / "recordings" / "2.mp4").read_bytes()
    assert call("POST", url + "/water", recording) == (200, {"ok": True, "custom": True})
    wav = store.custom_dir / "1.wav"
    assert wav.read_bytes()[:4] == b"RIFF"
    assert call("GET", url)[1][0]["custom"] is True
    assert call("DELETE", url + "/water")[0] == 200
    assert not wav.exists()


def test_presses_newest_first(store):
    from sounds_api import Presses
    presses = Presses(keep=2)
    srv = Server(("127.0.0.1", 0), make_handler(store, lambda n: None, presses))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/presses"
    try:
        assert call("GET", url) == (200, {"presses": []})
        presses.add("water", True)
        presses.add("food", False)
        presses.add("water", True)
        status, body = call("GET", url)
        assert status == 200
        assert [(p["n"], p["name"], p["played"]) for p in body["presses"]] == [(3, "water", True), (2, "food", False)]
    finally:
        srv.shutdown()
