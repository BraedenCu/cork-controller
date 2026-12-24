"""Camera feeds the page can choose between, and the switch that runs one at a time.

Each source calls on_frame(img) for every frame: img is a numpy array, either
grayscale (H, W) or BGR (H, W, 3). Only the active source runs, so the stream and
the dog detector always see the same camera.
"""
import logging
import os
import subprocess
import threading

import numpy as np

log = logging.getLogger("camera")

FPS = float(os.environ.get("CAMERA_FPS", "15"))


def _try_set(what, fn, *args):
    try:
        fn(*args)
    except Exception as e:  # camera may not expose every feature
        log.warning("could not set %s: %s", what, e)


class FlirSource:
    """FLIR Firefly S (or any USB3 Vision camera) through Aravis. Mono."""

    id = "flir"
    label = "FLIR (USB)"

    def __init__(self):
        self.streaming = False

    def available(self) -> bool:
        if self.streaming:
            return True
        try:
            from gi.repository import Aravis
            Aravis.update_device_list()
            return Aravis.get_n_devices() > 0
        except Exception:
            return False

    def run(self, stop: threading.Event, on_frame) -> None:
        from gi.repository import Aravis

        cam = Aravis.Camera.new(None)  # first camera found
        log.info("opened %s %s", cam.get_vendor_name(), cam.get_model_name())
        if cam.get_string("PixelFormat") != "Mono8":
            _try_set("pixel format", cam.set_string, "PixelFormat", "Mono8")
        _try_set("auto exposure", cam.set_string, "ExposureAuto", "Continuous")
        _try_set("auto gain", cam.set_string, "GainAuto", "Continuous")
        _try_set("frame rate enable", cam.set_boolean, "AcquisitionFrameRateEnable", True)
        _try_set("frame rate", cam.set_frame_rate, FPS)

        stream = cam.create_stream(None, None)
        payload = cam.get_payload()
        for _ in range(6):
            stream.push_buffer(Aravis.Buffer.new_allocate(payload))
        cam.start_acquisition()
        self.streaming = True
        log.info("FLIR streaming at %.0f fps", FPS)
        failures = 0
        try:
            while not stop.is_set():
                buf = stream.timeout_pop_buffer(2_000_000)  # microseconds
                if buf is None:
                    failures += 1
                    if failures >= 5:
                        raise RuntimeError("no frames for 10 s")
                    continue
                if buf.get_status() == Aravis.BufferStatus.SUCCESS:
                    failures = 0
                    w, h = buf.get_image_width(), buf.get_image_height()
                    on_frame(np.frombuffer(buf.get_data(), np.uint8).reshape(h, w).copy())
                stream.push_buffer(buf)
        finally:
            self.streaming = False
            _try_set("stop", cam.stop_acquisition)


class PiCamSource:
    """Camera in the Pi's ribbon slot, through rpicam-vid (libcamera). Colour.

    rpicam-vid writes raw YUV420 frames to stdout; we convert each to BGR.
    The default settings suit the mounted OV5647 NoIR: upside down, no IR filter.
    """

    id = "picam"
    label = "Pi camera (ribbon slot)"

    def __init__(self, width=None, height=None, cmd=None):
        self.width = width or int(os.environ.get("PICAM_WIDTH", "960"))
        self.height = height or int(os.environ.get("PICAM_HEIGHT", "720"))
        self.cmd = cmd  # override for tests
        self._available = None

    def command(self):
        if self.cmd:
            return self.cmd
        cmd = ["rpicam-vid", "-n", "-t", "0", "--codec", "yuv420",
               "--width", str(self.width), "--height", str(self.height),
               "--framerate", str(FPS), "--rotation", os.environ.get("PICAM_ROTATION", "180"),
               "-o", "-"]
        tuning = os.environ.get("PICAM_TUNING", "/usr/share/libcamera/ipa/rpi/vc4/ov5647_noir.json")
        if tuning and os.path.exists(tuning):
            cmd += ["--tuning-file", tuning]
        return cmd

    def available(self) -> bool:
        # The ribbon camera is only detected at boot, so checking once is enough.
        if self._available is None:
            try:
                out = subprocess.run(["rpicam-hello", "--list-cameras"],
                                     capture_output=True, text=True, timeout=15).stdout
                self._available = any(line.strip()[:1].isdigit() and " : " in line
                                      for line in out.splitlines())
            except Exception:
                self._available = False
        return self._available

    def run(self, stop: threading.Event, on_frame) -> None:
        import cv2

        w, h = self.width, self.height
        size = w * h * 3 // 2
        proc = subprocess.Popen(self.command(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        log.info("Pi camera streaming %dx%d at %.0f fps", w, h, FPS)
        try:
            while not stop.is_set():
                data = proc.stdout.read(size)
                if len(data) < size:
                    raise RuntimeError(f"rpicam-vid stopped (exit {proc.poll()})")
                yuv = np.frombuffer(data, np.uint8).reshape(h * 3 // 2, w)
                on_frame(cv2.cvtColor(yuv, cv2.COLOR_YUV2BGR_I420))
        finally:
            proc.terminate()
            try:
                proc.wait(5)
            except subprocess.TimeoutExpired:
                proc.kill()


class Cameras:
    """Runs exactly one source at a time; select() switches between them."""

    RETRY_S = 3.0

    def __init__(self, sources, on_frame, on_switch=lambda: None):
        self.sources = {s.id: s for s in sources}
        self.on_frame = on_frame
        self.on_switch = on_switch
        self.lock = threading.Lock()
        self.active = None
        self._stop = None
        self._thread = None

    def list(self):
        return {"active": self.active,
                "cameras": [{"id": s.id, "label": s.label, "available": s.available()}
                            for s in self.sources.values()]}

    def default(self):
        """First available source, in the order given (FLIR first)."""
        for s in self.sources.values():
            if s.available():
                return s.id
        return next(iter(self.sources))  # nothing found yet: keep retrying the first

    def select(self, source_id: str) -> None:
        if source_id not in self.sources:
            raise KeyError(source_id)
        with self.lock:
            if source_id == self.active and self._thread and self._thread.is_alive():
                return
            if self._thread:
                self._stop.set()
                self._thread.join(timeout=10)  # release the old camera first
            self.active = source_id
            self.on_switch()
            self._stop = threading.Event()
            self._thread = threading.Thread(target=self._loop, args=(self.sources[source_id], self._stop),
                                            daemon=True)
            self._thread.start()
            log.info("active camera: %s", source_id)

    def _loop(self, source, stop):
        while not stop.is_set():
            try:
                source.run(stop, self.on_frame)
            except Exception:
                log.exception("%s camera error, retrying in %.0f s", source.id, self.RETRY_S)
            stop.wait(self.RETRY_S)
