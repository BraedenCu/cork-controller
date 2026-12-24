"""Live MJPEG stream of the FLIR USB3 Vision camera at http://<pi>:8080/"""
import io
import logging
import os
import socketserver
import threading
import time
from http import server

import gi

gi.require_version("Aravis", "0.8")
from gi.repository import Aravis  # noqa: E402
from PIL import Image  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s camera: %(message)s")
PORT = int(os.environ.get("CAMERA_PORT", "8080"))
FPS = float(os.environ.get("CAMERA_FPS", "15"))
QUALITY = int(os.environ.get("CAMERA_JPEG_QUALITY", "80"))

PAGE = b"""<!doctype html><html><head><title>Cork cam</title>
<meta name=viewport content="width=device-width,initial-scale=1">
<style>body{margin:0;background:#111;display:grid;place-items:center;height:100vh}
img{max-width:100%;max-height:100vh}</style></head>
<body><img src="/stream.mjpg" alt="camera"></body></html>"""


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


def try_set(what, fn, *args):
    try:
        fn(*args)
    except Exception as e:  # camera may not expose every feature
        logging.warning("could not set %s: %s", what, e)


def capture_forever():
    while True:
        try:
            capture()
        except Exception:
            logging.exception("camera error, retrying in 3 s")
        time.sleep(3)


def capture():
    cam = Aravis.Camera.new(None)  # first camera found
    logging.info("opened %s %s", cam.get_vendor_name(), cam.get_model_name())
    try_set("pixel format", cam.set_string, "PixelFormat", "Mono8")
    try_set("auto exposure", cam.set_string, "ExposureAuto", "Continuous")
    try_set("auto gain", cam.set_string, "GainAuto", "Continuous")
    try_set("frame rate enable", cam.set_boolean, "AcquisitionFrameRateEnable", True)
    try_set("frame rate", cam.set_frame_rate, FPS)

    stream = cam.create_stream(None, None)
    payload = cam.get_payload()
    for _ in range(6):
        stream.push_buffer(Aravis.Buffer.new_allocate(payload))
    cam.start_acquisition()
    logging.info("streaming on port %d at %.0f fps", PORT, FPS)
    failures = 0
    try:
        while True:
            buf = stream.timeout_pop_buffer(2_000_000)  # microseconds
            if buf is None:
                failures += 1
                if failures >= 5:
                    raise RuntimeError("no frames for 10 s")
                continue
            if buf.get_status() == Aravis.BufferStatus.SUCCESS:
                failures = 0
                w, h = buf.get_image_width(), buf.get_image_height()
                img = Image.frombuffer("L", (w, h), buf.get_data(), "raw", "L", 0, 1)
                out = io.BytesIO()
                img.save(out, "JPEG", quality=QUALITY)
                frames.put(out.getvalue())
            stream.push_buffer(buf)
    finally:
        try_set("stop", cam.stop_acquisition)


class Handler(server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(PAGE)))
            self.end_headers()
            self.wfile.write(PAGE)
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


threading.Thread(target=capture_forever, daemon=True).start()
threading.Thread(target=report, daemon=True).start()
Server(("", PORT), Handler).serve_forever()
