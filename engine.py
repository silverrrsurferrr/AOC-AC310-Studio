"""Capture, processing and outputs (live preview stream, corrected virtual camera, stills, video).

One capture thread owns the physical camera. Every output pulls the newest frame and runs
it through the same remap + tone pipeline, so what you see in the preview is exactly what
Zoom/Discord/OBS receive.
"""
import concurrent.futures
import datetime
import os
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2
import numpy as np

import config
import lens
import vcam as vcam_mod

cv2.setNumThreads(2)   # more threads only add spin-wait CPU for remap-sized work


# ---------------------------------------------------------------- hardware controls (COM, own thread)

class Hardware:
    """All DirectShow calls run on one STA thread."""

    def __init__(self):
        def init():
            import comtypes
            comtypes.CoInitialize()
        self.pool = concurrent.futures.ThreadPoolExecutor(1, initializer=init, thread_name_prefix="uvc")
        self.cam = None

    def call(self, fn, *a):
        return self.pool.submit(fn, *a).result(timeout=10)

    def _open(self, path):
        import uvc
        if self.cam is None or (path and self.cam.path != path):
            self.cam = uvc.open_camera(path)
        return self.cam

    def info(self, path):
        def f():
            c = self._open(path)
            if not c:
                return None
            return {"name": c.name, "path": c.path, "caps": c.capabilities()}
        return self.call(f)

    def set(self, path, key, value, auto):
        return self.call(lambda: bool(self._open(path)) and self.cam.set(key, value, auto))

    def apply(self, path, settings):
        def f():
            c = self._open(path)
            if not c:
                return []
            merged = c.defaults()
            merged.update(settings or {})
            return c.apply(merged)
        return self.call(f)

    def snapshot(self, path):
        return self.call(lambda: self._open(path).snapshot() if self._open(path) else {})

    def refresh(self):
        def f():
            self.cam = None
        self.call(f)

    def dialog(self, path, hwnd=0):
        return self.call(lambda: bool(self._open(path)) and self.cam.driver_dialog(hwnd))


# ---------------------------------------------------------------- capture

class Capture(threading.Thread):
    def __init__(self, engine):
        super().__init__(daemon=True, name="capture")
        self.engine = engine
        self.frame = None
        self.seq = 0
        self.cond = threading.Condition()
        self.fps = 0.0
        self.size = (0, 0)
        self.status = "starting"        # starting | live | busy | missing
        self.want = None
        self.stop_flag = False
        self.restart = threading.Event()

    def _run_demo(self, path):
        """Developer/screenshot mode: loop a still image instead of the camera."""
        img = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)
        self.size = (img.shape[1], img.shape[0])
        self.status = "live"
        t_last, n = time.perf_counter(), 0
        while not self.stop_flag:
            time.sleep(1 / 30)
            with self.cond:
                self.frame = img
                self.seq += 1
                self.cond.notify_all()
            n += 1
            now = time.perf_counter()
            if now - t_last >= 1.0:
                self.fps, n, t_last = n / (now - t_last), 0, now

    def run(self):
        demo = os.environ.get("AC310_DEMO_IMAGE")
        if demo and os.path.exists(demo):
            return self._run_demo(demo)
        while not self.stop_flag:
            cap_cfg = dict(self.engine.cfg["capture"])
            idx = self.engine.dshow_index()
            if idx is None:
                self.status = "missing"
                self.restart.wait(2.0)
                self.restart.clear()
                continue
            cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW)
            if not cap.isOpened():
                self.status = "missing"
                cap.release()
                self.restart.wait(2.0)
                self.restart.clear()
                continue
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, cap_cfg["width"])
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, cap_cfg["height"])
            cap.set(cv2.CAP_PROP_FPS, cap_cfg["fps"])
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            self.size = (int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
            self.restart.clear()
            t_last, n, slow, fails = time.perf_counter(), 0, 0, 0
            while not self.stop_flag and not self.restart.is_set():
                t0 = time.perf_counter()
                ok, img = cap.read()
                dt = time.perf_counter() - t0
                if not ok or img is None:
                    fails += 1
                    if fails > 20:
                        break
                    time.sleep(0.05)
                    continue
                fails = 0
                # another app holding the camera: DirectShow hands out empty frames ~1/s
                if dt > 0.6 and not img[::64, ::64].any():
                    slow += 1
                    if slow >= 2:
                        self.status = "busy"
                    continue
                slow = 0
                self.status = "live"
                with self.cond:
                    self.frame = img
                    self.seq += 1
                    self.cond.notify_all()
                n += 1
                now = time.perf_counter()
                if now - t_last >= 1.0:
                    self.fps = n / (now - t_last)
                    n, t_last = 0, now
            cap.release()
            self.fps = 0.0
            if not self.restart.is_set() and not self.stop_flag:
                self.status = "missing"
                time.sleep(1.0)

    def wait(self, last_seq, timeout=1.0):
        with self.cond:
            if self.seq == last_seq:
                self.cond.wait(timeout)
            return self.seq, self.frame


# ---------------------------------------------------------------- processing

class Pipeline:
    """Cached remap tables + tone per output size."""

    def __init__(self):
        self.lock = threading.Lock()
        self.cache = {}
        self.version = 0
        self.profile = None

    def set_profile(self, profile):
        with self.lock:
            self.profile = {k: dict(profile[k]) for k in ("lens", "framing", "tone")}
            self.cache.clear()
            self.version += 1

    def process(self, img, out_w, out_h, raw=False):
        h, w = img.shape[:2]
        key = (w, h, out_w, out_h, raw)
        with self.lock:
            entry = self.cache.get(key)
            prof = self.profile
        if entry is None:
            if raw:
                entry = (None, None, None)
            else:
                m1, m2 = lens.build_maps(prof["lens"], prof["framing"], w, h, out_w, out_h)
                entry = (m1, m2, lens.Tone(prof["tone"], out_w, out_h))
            with self.lock:
                self.cache[key] = entry
        m1, m2, tone = entry
        if raw:
            return cv2.resize(img, (out_w, out_h), interpolation=cv2.INTER_AREA) if (w, h) != (out_w, out_h) else img
        out = cv2.remap(img, m1, m2, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
        return tone.apply(out)


# ---------------------------------------------------------------- preview stream (MJPEG over localhost)

class _Handler(BaseHTTPRequestHandler):
    engine = None

    def log_message(self, *a):
        pass

    def do_GET(self):
        eng = self.engine
        path = self.path.split("?")[0]
        if path not in ("/live", "/raw"):
            self.send_error(404)
            return
        raw = path == "/raw"
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        eng.viewers += 1
        last = -1
        try:
            while not eng.closed:
                seq, img = eng.capture.wait(last, 0.5)
                if img is None or seq == last:
                    continue
                last = seq
                pw, ph = eng.preview_size(img)
                out = eng.pipeline.process(img, pw, ph, raw=raw)
                ok, jpg = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, 84])
                if not ok:
                    continue
                b = jpg.tobytes()
                self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n" % len(b))
                self.wfile.write(b)
                self.wfile.write(b"\r\n")
        except (ConnectionError, OSError):
            pass
        finally:
            eng.viewers -= 1


# ---------------------------------------------------------------- engine

class Engine:
    def __init__(self, cfg, preview=True):
        self.cfg = cfg
        self.closed = False
        self.viewers = 0
        self.pipeline = Pipeline()
        self.pipeline.set_profile(config.active_profile(cfg))
        self.capture = Capture(self)
        self._dev_cache = (0, None)
        self.vcam = None
        self.vcam_error = None
        self.vcam_fps = 0.0
        self.recorder = None
        self.record_started = None
        self.calib = None
        self.port = None
        if preview:
            self._start_server()
        self.capture.start()
        threading.Thread(target=self._outputs, daemon=True, name="outputs").start()

    # -- device
    def dshow_index(self):
        """DirectShow index of the configured camera (cached for 5 s)."""
        t, idx = self._dev_cache
        if time.time() - t < 5 and idx is not None:
            return idx
        idx = None
        try:
            import comtypes
            import uvc
            comtypes.CoInitialize()
            devs = uvc.list_devices()
            want = self.cfg.get("device_path")
            for i, (name, path, _) in enumerate(devs):
                if want and path == want:
                    idx = i
            if idx is None:
                for i, (name, path, _) in enumerate(devs):
                    if uvc.is_ac310(name, path):
                        idx = i
                        break
            if idx is None:
                idx = next((i for i, d in enumerate(devs) if d[1]), None)
        except Exception:
            idx = None
        self._dev_cache = (time.time(), idx)
        return idx

    def restart_capture(self):
        self._dev_cache = (0, None)
        self.capture.restart.set()

    def _start_server(self):
        handler = type("H", (_Handler,), {"engine": self})
        srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        srv.daemon_threads = True
        self.port = srv.server_address[1]
        self.server = srv
        threading.Thread(target=srv.serve_forever, daemon=True, name="preview").start()

    def preview_size(self, img):
        h, w = img.shape[:2]
        pw = min(1280, w)
        return pw & ~1, int(round(pw * h / w)) & ~1

    def set_profile(self, profile):
        self.pipeline.set_profile(profile)

    # -- virtual camera / recording / calibration loop
    def set_vcam(self, on):
        vc = self.cfg["vcam"]
        if on and self.vcam is None:
            if not vcam_mod.installed():
                self.vcam_error = "OBS Virtual Camera driver is not installed"
                return False
            try:
                self.vcam = vcam_mod.VirtualCamera(vc["width"], vc["height"], vc["fps"])
                self.vcam_error = None
            except Exception as e:
                self.vcam_error = str(e)
                self.vcam = None
                return False
        elif not on and self.vcam is not None:
            v, self.vcam = self.vcam, None
            time.sleep(0.05)
            v.close()
        return True

    def _outputs(self):
        last, n, t = -1, 0, time.perf_counter()
        while not self.closed:
            if self.vcam is None and self.recorder is None and self.calib is None:
                time.sleep(0.1)
                last = self.capture.seq
                continue
            seq, img = self.capture.wait(last, 0.5)
            if img is None or seq == last:
                continue
            last = seq
            try:
                if self.calib is not None:
                    self.calib.feed(img)
                v = self.vcam
                if v is not None or self.recorder is not None:
                    w, h = (v.w, v.h) if v is not None else (img.shape[1], img.shape[0])
                    out = self.pipeline.process(img, w, h)
                    if v is not None:
                        v.send(out)
                    rec = self.recorder
                    if rec is not None:
                        rec.write(out if out.shape[:2] == self.rec_size[::-1]
                                  else cv2.resize(out, self.rec_size))
                n += 1
                now = time.perf_counter()
                if now - t >= 1:
                    self.vcam_fps, n, t = n / (now - t), 0, now
            except Exception as e:     # never let one bad frame kill the outputs
                self.vcam_error = str(e)

    # -- stills & video
    def snapshot(self):
        img = self.capture.frame
        if img is None:
            return None
        out = self.pipeline.process(img, img.shape[1], img.shape[0])
        os.makedirs(config.CAPTURES, exist_ok=True)
        path = os.path.join(config.CAPTURES, datetime.datetime.now().strftime("AC310 %Y-%m-%d %H.%M.%S.jpg"))
        ok, buf = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, 95])
        if ok:
            buf.tofile(path)
            return path
        return None

    def toggle_record(self):
        if self.recorder is not None:
            rec, self.recorder = self.recorder, None
            time.sleep(0.1)
            rec.release()
            path, self.record_path = self.record_path, None
            self.record_started = None
            return {"recording": False, "path": path}
        img = self.capture.frame
        if img is None:
            return {"recording": False, "error": "No video yet"}
        os.makedirs(config.CAPTURES, exist_ok=True)
        self.record_path = os.path.join(config.CAPTURES, datetime.datetime.now().strftime("AC310 %Y-%m-%d %H.%M.%S.mp4"))
        self.rec_size = (img.shape[1], img.shape[0])
        fps = max(10.0, self.capture.fps or 30.0)
        self.recorder = cv2.VideoWriter(self.record_path, cv2.VideoWriter_fourcc(*"mp4v"), fps, self.rec_size)
        self.record_started = time.time()
        return {"recording": True, "path": self.record_path}

    def close(self):
        self.closed = True
        self.capture.stop_flag = True
        self.capture.restart.set()
        if self.recorder is not None:
            self.toggle_record()
        self.set_vcam(False)
        if self.port:
            self.server.shutdown()


# ---------------------------------------------------------------- calibration wizard

class Calibration:
    NEEDED = 14

    def __init__(self):
        self.views = []
        self.centers = []
        self.size = None
        self.last_found = False
        self.last_corners = None
        self.message = "Hold the checkerboard up to the camera"
        self.result = None
        self.busy = False
        self._t = 0

    def feed(self, img):
        now = time.time()
        if self.busy or self.result or now - self._t < 0.25:
            return
        self._t = now
        self.size = (img.shape[1], img.shape[0])
        ok, corners = lens.find_board(img)
        self.last_found = bool(ok)
        if not ok:
            self.last_corners = None
            self.message = "Looking for the checkerboard…"
            return
        w, h = self.size
        pts = corners.reshape(-1, 2)
        self.last_corners = (pts / [w, h]).round(4).tolist()
        c = pts.mean(axis=0)
        span = np.ptp(pts, axis=0).max() / max(w, h)
        # only keep views that add something: a new position or a new distance
        for (pc, ps) in self.centers:
            if np.hypot(*(c - pc)) < 0.07 * w and abs(span - ps) < 0.08:
                self.message = "Got this spot. Move the board somewhere new, especially the edges and corners"
                return
        self.views.append(corners.astype(np.float32))
        self.centers.append((c, span))
        left = self.NEEDED - len(self.views)
        self.message = f"Captured {len(self.views)} of {self.NEEDED}" + (" — tilt it, try the corners" if left else "")
        if left <= 0:
            self.busy = True
            threading.Thread(target=self._solve, daemon=True).start()

    def _solve(self):
        try:
            self.message = "Solving the lens model…"
            self.result = lens.calibrate(self.views, *self.size)
            self.message = f"Done: reprojection error {self.result['rms']:.2f} px"
        except Exception as e:
            self.message = f"Calibration failed: {e}"
            self.views.clear()
            self.centers.clear()
        self.busy = False

    def state(self):
        return {"count": len(self.views), "needed": self.NEEDED, "found": self.last_found,
                "corners": self.last_corners, "message": self.message,
                "done": bool(self.result), "rms": self.result and self.result["rms"],
                "coverage": [[float(c[0] / self.size[0]), float(c[1] / self.size[1])] for c, _ in self.centers] if self.size else []}
