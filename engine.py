"""Capture, processing and outputs (live preview stream, corrected virtual camera, stills, video).

One capture thread owns the physical camera. Every output pulls the newest frame and runs
it through the same remap + tone pipeline, so what you see in the preview is exactly what
Zoom/Discord/OBS receive.
"""
import concurrent.futures
import datetime
import os
import secrets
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
        self.dark = False               # frames arrive but they're black: lens covered, or no light at all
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
            # each set rebuilds the DirectShow graph (~1 s): size then MJPG is the fastest order,
            # and the camera already defaults to 30 fps
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, cap_cfg["width"])
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, cap_cfg["height"])
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
            if cap_cfg["fps"] != 30:
                cap.set(cv2.CAP_PROP_FPS, cap_cfg["fps"])
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            self.size = (int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
            self.restart.clear()
            t_last, n, slow, fails = time.perf_counter(), 0, 0, 0
            dark_since, t_dark = None, 0.0
            busy = False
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
                        self.dark = False
                    if slow >= 4:       # this connection never wakes up again by itself, even when the
                        busy = True     # other app lets go: open a new one
                        break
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
                if now - t_dark >= 0.5:
                    t_dark = now
                    if self.is_black(img):
                        dark_since = dark_since or now
                        self.dark = now - dark_since > 2.5
                    else:
                        dark_since, self.dark = None, False
            cap.release()
            self.fps = 0.0
            self.dark = False
            if busy:
                self.engine._dev_cache = (0, None)      # it may have been unplugged instead: look again
                self.restart.wait(1.0)
            elif not self.restart.is_set() and not self.stop_flag:
                self.status = "missing"
                time.sleep(1.0)

    @staticmethod
    def is_black(img):
        """A covered lens gives a few counts of sensor noise and nothing else; a dark room gives more."""
        s = img[::24, ::24]
        return float(s.mean()) < 3.0 and float(np.percentile(s, 99.5)) <= 10

    def wait(self, last_seq, timeout=1.0):
        with self.cond:
            if self.seq == last_seq:
                self.cond.wait(timeout)
            return self.seq, self.frame


# ---------------------------------------------------------------- processing

class Pipeline:
    """Geometry only (lens + framing in one remap), with tables cached per size."""

    def __init__(self):
        self.lock = threading.Lock()
        self.cache = {}
        self.version = 0
        self.profile = None

    def set_profile(self, profile):
        with self.lock:
            new = {k: dict(profile[k]) for k in ("lens", "framing")}
            if new != self.profile:
                self.profile = new
                self.cache.clear()
                self.version += 1

    def process(self, img, out_w, out_h, raw=False):
        h, w = img.shape[:2]
        if raw:
            return cv2.resize(img, (out_w, out_h), interpolation=cv2.INTER_AREA) if (w, h) != (out_w, out_h) else img
        key = (w, h, out_w, out_h)
        with self.lock:
            entry = self.cache.get(key)
            prof = self.profile
        if entry is None:
            entry = lens.build_maps(prof["lens"], prof["framing"], w, h, out_w, out_h)
            with self.lock:
                if len(self.cache) > 6:
                    self.cache.clear()
                self.cache[key] = entry
        m1, m2 = entry
        return cv2.remap(img, m1, m2, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)


# ---------------------------------------------------------------- local web server: preview streams + assets

ASSET_DIRS = {
    "asset/masks": lambda: os.path.join(config.BASE, "assets", "masks"),
    "asset/backgrounds": lambda: os.path.join(config.BASE, "assets", "backgrounds"),
    "user/masks": lambda: os.path.join(config.DATA, "masks"),
    "user/backgrounds": lambda: os.path.join(config.DATA, "backgrounds"),
}
MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif", ".bmp": "image/bmp"}


class _Handler(BaseHTTPRequestHandler):
    engine = None

    def log_message(self, *a):
        pass

    def _file(self, path):
        import urllib.parse
        d, _, name = path.strip("/").rpartition("/")
        root = ASSET_DIRS.get(d)
        name = os.path.basename(urllib.parse.unquote(name))
        ext = os.path.splitext(name)[1].lower()
        fp = os.path.join(root(), name) if root else None
        if not fp or ext not in MIME or not os.path.isfile(fp):
            self.send_error(404)
            return
        with open(fp, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", MIME[ext])
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "max-age=3600")
        self.end_headers()
        self.wfile.write(data)

    def _thumb(self, path):
        """Videos used as backgrounds: first frame as a JPEG."""
        import urllib.parse
        name = os.path.basename(urllib.parse.unquote(path.split("/", 2)[2]))
        fp = os.path.join(config.DATA, "backgrounds", name)
        img = None
        if os.path.isfile(fp):
            cap = cv2.VideoCapture(fp)
            ok, img = cap.read()
            cap.release()
        if img is None:
            self.send_error(404)
            return
        img = cv2.resize(img, (320, int(320 * img.shape[0] / img.shape[1])))
        ok, jpg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 80])
        data = jpg.tobytes()
        self.send_response(200)
        self.send_header("Content-Type", "image/jpeg")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        eng = self.engine
        # Only this app's window knows the key. Without it, any website open in a browser could
        # find the port and watch the camera.
        key, _, rest = self.path.split("?")[0].lstrip("/").partition("/")
        if not secrets.compare_digest(key.encode(), eng.key.encode()):
            self.send_error(403)
            return
        path = "/" + rest
        if path.startswith(("/asset/", "/user/")):
            return self._file(path)
        if path.startswith("/vthumb/"):
            return self._thumb(path)
        if path not in ("/live", "/raw"):
            self.send_error(404)
            return
        raw = path == "/raw"
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if not raw:
            eng.viewers += 1
            eng.wake.set()
        last = -1
        try:
            while not eng.closed:
                if raw:
                    seq, img = eng.capture.wait(last, 0.5)
                    if img is None or seq == last:
                        continue
                    pw, ph = eng.preview_size(img)
                    out = eng.pipeline.process(img, pw, ph, raw=True)
                else:
                    seq, out = eng.wait_out(last, 0.5)
                    if out is None or seq == last:
                        continue
                    pw, ph = eng.preview_size(out)
                    if out.shape[1] != pw:
                        out = cv2.resize(out, (pw, ph), interpolation=cv2.INTER_AREA)
                last = seq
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
            if not raw:
                eng.viewers -= 1


# ---------------------------------------------------------------- recording

class Recorder:
    """MP4 at a steady 30 fps. The camera halves its frame rate in dim light and heavy effects can
    slow the picture down, so frames are repeated or skipped by the clock: a minute is always a minute."""

    FPS = 30

    def __init__(self, path, size):
        self.path, self.size = path, size
        self.lock = threading.Lock()
        self.out = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), self.FPS, size)
        if not self.out.isOpened():
            raise OSError("The video file couldn't be created.")
        self.started = time.time()
        self.t0 = None
        self.n = 0
        self.last = None

    def _fill(self, img, now):
        for _ in range(int((now - self.t0) * self.FPS) + 1 - self.n):
            self.out.write(img)
            self.n += 1

    def write(self, img):
        with self.lock:
            if self.out is None:
                return
            now = time.perf_counter()
            if self.t0 is None:
                self.t0 = now
            self._fill(img, now)
            self.last = img

    def close(self):
        with self.lock:
            if self.last is not None:
                self._fill(self.last, time.perf_counter())
            self.out.release()
            self.out = None
        return self.n


def _free_path(ext):
    """A new file name in the captures folder: never overwrites an earlier one."""
    base = os.path.join(config.CAPTURES, datetime.datetime.now().strftime("AC310 %Y-%m-%d %H.%M.%S"))
    path, i = base + ext, 2
    while os.path.exists(path):
        path, i = f"{base} ({i}){ext}", i + 1
    return path


# ---------------------------------------------------------------- engine

class Engine:
    """One capture thread → one render loop → preview, corrected cameras, recording, snapshots."""

    def __init__(self, cfg, preview=True):
        import fx
        self.cfg = cfg
        self.closed = False
        self.viewers = 0
        self.pipeline = Pipeline()
        self.creative = fx.Creative()
        self.profile = None
        self.set_profile(config.active_profile(cfg))
        self.capture = Capture(self)
        self._dev_cache = (0, None)
        self.vcam = None            # OBS Virtual Camera writer
        self.native = None          # AC310 Studio Camera writer (native Windows camera)
        self.vcam_error = None
        self.vcam_fps = 0.0
        self.render_ms = 0.0
        self.recorder = None
        self.record_started = None
        self.calib = None
        self.port = None
        self.key = secrets.token_urlsafe(16)
        self.out = None
        self.out_seq = 0
        self.out_cond = threading.Condition()
        self.wake = threading.Event()
        self.snap_req = None
        self.native_on = False
        try:        # load the COM bindings here: importing them inside the capture thread, while the
            import comtypes  # noqa: F401   AI threads import too, takes seconds instead of ~0.2 s
            import uvc  # noqa: F401
        except Exception:
            pass
        if preview:
            self._start_server()
        self.capture.start()
        threading.Thread(target=self._render, daemon=True, name="render").start()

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
                idx = next((i for i, d in enumerate(devs) if d[1] and not uvc.is_virtual(d[0], d[1])), None)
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
        import copy
        self.pipeline.set_profile(profile)
        self.profile = copy.deepcopy(profile)
        self.creative.ensure(self.profile)
        self.creative.set_masks(self.cfg.get("custom_masks"))

    # -- outputs
    def set_vcam(self, on):
        """Corrected camera on/off: the native AC310 Studio Camera and/or OBS Virtual Camera."""
        vc = self.cfg["vcam"]
        self.native_on = bool(on and vc.get("native", True))
        if self.native_on and self.native is None:
            try:
                import nativecam
                if nativecam.installed():
                    self.native = nativecam.Writer()
            except Exception as e:
                self.vcam_error = f"AC310 Studio Camera: {e}"
        elif not self.native_on and self.native is not None:
            n, self.native = self.native, None
            n.close()
        # OBS Virtual Camera only when asked for, or as the fallback while AC310 Studio Camera isn't installed
        want_obs = bool(on and vcam_mod.installed() and (vc.get("obs", False) or self.native is None))
        if want_obs and self.vcam is None:
            try:
                self.vcam = vcam_mod.VirtualCamera(vc["width"], vc["height"], vc["fps"])
                self.vcam_error = None
            except Exception as e:
                self.vcam_error = str(e)
                self.vcam = None
        elif not want_obs and self.vcam is not None:
            v, self.vcam = self.vcam, None
            time.sleep(0.05)
            v.close()
        self.wake.set()
        if on and self.vcam is None and self.native is None:
            if not self.vcam_error:
                self.vcam_error = "No virtual camera is available. Install the AC310 Studio Camera on the Corrected camera page."
            return False
        return True

    def consumer(self):
        """(w, h) an app is pulling from the native camera, or None."""
        n = self.native
        return n.consumer() if n is not None else None

    def _render_size(self, img):
        sizes = []
        if self.viewers > 0 or self.snap_req is not None:
            sizes.append(self.preview_size(img))
        if self.vcam is not None:
            sizes.append((self.vcam.w, self.vcam.h))
        c = self.consumer()
        if c:
            sizes.append(c)
        if self.recorder is not None:
            sizes.append(self.rec_size)
        if self.calib is not None:
            sizes.append(self.preview_size(img))
        if not sizes:
            return None
        return max(sizes, key=lambda s: s[0] * s[1])

    def wait_out(self, last_seq, timeout=1.0):
        with self.out_cond:
            if self.out_seq == last_seq:
                self.out_cond.wait(timeout)
            return self.out_seq, self.out

    def _frame(self, img, ow, oh, fresh=True):
        p = self.profile
        if p.get("face", {}).get("track"):
            sh, sw = img.shape[:2]
            cw = min(sw, ow * 2) & ~1
            ch = int(round(cw * oh / ow)) & ~1
            canvas = self.pipeline.process(img, cw, ch)
            frame, rect = self.creative.crop(canvas, p, ow, oh)
        else:
            frame, rect = self.pipeline.process(img, ow, oh), None
        return self.creative.run(frame, p, rect, self.cfg.get("paused", False), self.cfg.get("pause_text", ""), fresh=fresh)

    def _render(self):
        last, n, t = -1, 0, time.perf_counter()
        while not self.closed:
            seq, img = self.capture.wait(last, 0.5)
            if img is None or seq == last:
                if self.native is not None and self.native_on:
                    self.native.idle()
                continue
            last = seq
            if self.calib is not None:
                try:
                    self.calib.feed(img)
                except Exception:
                    pass
            size = self._render_size(img)
            if size is None:
                self.wake.wait(0.25)
                self.wake.clear()
                continue
            try:
                t0 = time.perf_counter()
                if self.snap_req is not None:
                    req, self.snap_req = self.snap_req, None
                    try:
                        req["img"] = self._frame(img, img.shape[1] & ~1, img.shape[0] & ~1, fresh=False)
                    finally:
                        req["done"].set()
                out = self._frame(img, *size)
                self.render_ms = self.render_ms * 0.9 + (time.perf_counter() - t0) * 100
                with self.out_cond:
                    self.out = out
                    self.out_seq += 1
                    self.out_cond.notify_all()
                v = self.vcam
                if v is not None:
                    v.send(out if (out.shape[1], out.shape[0]) == (v.w, v.h) else cv2.resize(out, (v.w, v.h), interpolation=cv2.INTER_AREA))
                nc = self.native
                if nc is not None and self.native_on:
                    c = nc.consumer()
                    if c:
                        nc.send(out if (out.shape[1], out.shape[0]) == c else cv2.resize(out, c, interpolation=cv2.INTER_AREA))
                rec = self.recorder
                if rec is not None:
                    rec.write(out if (out.shape[1], out.shape[0]) == self.rec_size else cv2.resize(out, self.rec_size))
                if v is not None or (nc is not None and nc.consumer()):
                    n += 1
                now = time.perf_counter()
                if now - t >= 1:
                    self.vcam_fps, n, t = n / (now - t), 0, now
            except Exception as e:     # never let one bad frame kill the outputs
                self.vcam_error = str(e)
                import traceback
                traceback.print_exc()

    def stats(self):
        s = self.creative.stats()
        s["render_ms"] = round(self.render_ms, 1)
        c = self.consumer()
        s["consumer"] = list(c) if c else None
        return s

    # -- stills & video
    def snapshot(self):
        img = self.capture.frame
        if img is None:
            return None
        req = {"done": threading.Event(), "img": None}
        self.snap_req = req
        self.wake.set()
        if not req["done"].wait(3.0) or req["img"] is None:
            self.snap_req = None
            return None
        out = req["img"]
        os.makedirs(config.CAPTURES, exist_ok=True)
        path = _free_path(".jpg")
        ok, buf = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, 95])
        if ok:
            buf.tofile(path)
            return path
        return None

    def toggle_record(self):
        if self.recorder is not None:
            rec, self.recorder = self.recorder, None
            self.record_started = None
            if not rec.close():
                return {"recording": False, "error": "No video arrived, so nothing was recorded."}
            return {"recording": False, "path": rec.path}
        img = self.capture.frame
        if img is None:
            return {"recording": False, "error": "No video yet"}
        q = self.cfg.get("record_quality", "1080p")
        rw = {"720p": 1280, "1080p": 1920, "1440p": 2560}.get(q, 1920)
        rw = min(rw, img.shape[1]) & ~1
        self.rec_size = (rw, int(round(rw * img.shape[0] / img.shape[1])) & ~1)
        try:
            os.makedirs(config.CAPTURES, exist_ok=True)
            rec = Recorder(_free_path(".mp4"), self.rec_size)
        except OSError:
            return {"recording": False, "error": "The video couldn't be saved in your captures folder."}
        self.record_started = rec.started
        self.recorder = rec
        self.wake.set()
        return {"recording": True, "path": rec.path}

    def close(self):
        self.closed = True
        self.capture.stop_flag = True
        self.capture.restart.set()
        if self.recorder is not None:
            self.toggle_record()
        self.set_vcam(False)
        self.creative.close()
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
