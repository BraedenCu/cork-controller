import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "camera"))

from sources import Cameras, PiCamSource  # noqa: E402


class FakeSource:
    def __init__(self, id, available=True):
        self.id, self.label, self._available = id, id.upper(), available
        self.running = threading.Event()
        self.runs = 0

    def available(self):
        return self._available

    def run(self, stop, on_frame):
        self.runs += 1
        self.running.set()
        while not stop.is_set():
            on_frame(self.id)
            stop.wait(0.01)
        self.running.clear()


def wait_for(cond, timeout=2.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


def test_default_prefers_flir_when_available():
    assert Cameras([FakeSource("flir"), FakeSource("picam")], print).default() == "flir"
    assert Cameras([FakeSource("flir", False), FakeSource("picam")], print).default() == "picam"


def test_select_switches_and_stops_previous():
    flir, picam = FakeSource("flir"), FakeSource("picam")
    frames, switches = [], []
    cams = Cameras([flir, picam], frames.append, on_switch=lambda: switches.append(1))
    cams.select("flir")
    assert wait_for(lambda: "flir" in frames)
    cams.select("picam")
    assert not flir.running.is_set()  # old camera released before the new one starts
    assert wait_for(lambda: frames[-1] == "picam")
    assert cams.list()["active"] == "picam"
    cams.select("picam")  # selecting the active camera again is a no-op
    assert picam.runs == 1 and len(switches) == 2
    with pytest.raises(KeyError):
        cams.select("nope")
    cams.select("flir")


def test_picam_reads_yuv_frames_as_bgr(tmp_path):
    np = pytest.importorskip("numpy")
    pytest.importorskip("cv2")
    w, h = 64, 48
    raw = tmp_path / "frames.yuv"
    raw.write_bytes(np.full(w * h * 3 // 2 * 3, 128, np.uint8).tobytes())  # 3 grey frames
    src = PiCamSource(width=w, height=h, cmd=["cat", str(raw)])
    got = []
    with pytest.raises(RuntimeError, match="stopped"):  # cat ends after 3 frames
        src.run(threading.Event(), got.append)
    assert len(got) == 3 and got[0].shape == (h, w, 3)
