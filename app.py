"""AC310 Studio: camera configurator for the AOC AC310 webcam.

  (no args)   open the window (starting the tray helper too, if it's enabled)
  --ui        the window process (exits completely when closed: nothing heavy stays in memory)
  --tray      tray helper only (a few MB; re-applies settings on plug-in and wake)
  --startup   what runs at Windows sign-in: apply settings, then tray or nothing, per Settings
  --apply     apply the active profile's camera settings and exit
  --vcam      headless corrected-camera feeder (used while the window is closed)
"""
import ctypes
import os
import sys

import config

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.CreateMutexW.restype = ctypes.c_void_p
kernel32.CreateEventW.restype = ctypes.c_void_p
kernel32.OpenEventW.restype = ctypes.c_void_p
kernel32.SetEvent.argtypes = (ctypes.c_void_p,)
kernel32.WaitForSingleObject.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
VCAM_STOP = "Local\\AC310Studio.VCamStop"


# ---------------------------------------------------------------- small helpers shared by modes

VIDEO_EXT = (".mp4", ".mov", ".webm", ".avi", ".mkv", ".m4v")


def _deep_update(dst, src):
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            _deep_update(dst[k], v)
        else:
            dst[k] = v
    return dst


def _profile_from(p):
    """A complete profile from an imported file. ValueError if the file holds anything that doesn't fit."""
    def fill(dst, src):
        for k, v in src.items():
            if k not in dst:
                continue
            d = dst[k]
            if isinstance(d, dict):
                if not isinstance(v, dict):
                    raise ValueError(k)
                fill(d, v)
            elif isinstance(d, bool) or isinstance(d, str):
                if not isinstance(v, type(d)):
                    raise ValueError(k)
                dst[k] = v
            elif isinstance(d, (int, float)):
                if isinstance(v, bool) or not isinstance(v, (int, float)):
                    raise ValueError(k)
                dst[k] = v
            else:                       # optional: a path, a mask id or a lens calibration
                dst[k] = v

    if not isinstance(p, dict) or not isinstance(p.get("name"), str):
        raise ValueError("not a profile")
    base = config.default_profile(p["name"][:40].strip() or "Imported")
    fill(base, {k: p[k] for k in ("lens", "framing", "tone", "effect", "background", "face", "overlay") if k in p})
    cal = base["lens"]["calibrated"]
    if cal is not None:
        ok = isinstance(cal, dict) and all(isinstance(cal.get(k), (int, float)) and cal[k] > 0 for k in ("w", "h")) \
            and isinstance(cal.get("rms"), (int, float)) and all(
                isinstance(cal.get(k), list) and len(cal[k]) >= n and all(isinstance(x, (int, float)) for x in cal[k])
                for k, n in (("K", 9), ("D", 5)))
        if not ok:
            raise ValueError("calibration")
    hardware = p.get("hardware") or {}
    if not isinstance(hardware, dict):
        raise ValueError("hardware")
    for k, v in hardware.items():
        if not isinstance(v, dict) or not isinstance(v.get("value"), (int, float)):
            raise ValueError(k)
        base["hardware"][k] = {"value": int(v["value"]), "auto": bool(v.get("auto"))}
    return base


def apply_profile(cfg=None):
    import comtypes
    import uvc
    comtypes.CoInitialize()
    cfg = cfg or config.load()
    cam = uvc.open_camera(cfg.get("device_path"))
    if not cam:
        return []
    merged = cam.defaults()
    merged.update(config.active_profile(cfg)["hardware"])
    return cam.apply(merged)


def stop_vcam_feeder(wait=True):
    """Ask a headless feeder to exit and wait until it released the camera + queue."""
    import service
    if not service.mutex_exists(service.MUTEX_VCAM):
        return
    h = kernel32.OpenEventW(0x1F0003, False, VCAM_STOP)
    if h:
        kernel32.SetEvent(h)
        kernel32.CloseHandle(h)
    if wait:
        import time
        t = time.time()
        while service.mutex_exists(service.MUTEX_VCAM) and time.time() - t < 5:
            time.sleep(0.05)


def set_startup(cfg):
    import winreg
    key = r"Software\Microsoft\Windows\CurrentVersion\Run"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as k:
        if cfg["start_with_windows"]:
            cmd = " ".join(f'"{a}"' for a in config.exe_command("--startup"))
            winreg.SetValueEx(k, config.APP_ID, 0, winreg.REG_SZ, cmd)
        else:
            try:
                winreg.DeleteValue(k, config.APP_ID)
            except OSError:
                pass


# ---------------------------------------------------------------- headless corrected camera

def run_vcam():
    """Headless corrected camera while the window is closed. Runs only while something needs
    it: an app has AC310 Studio Camera open, or the always-on OBS Virtual Camera output is on."""
    import time
    import service
    kernel32.CreateMutexW(None, False, service.MUTEX_VCAM)
    if ctypes.get_last_error() == 183:
        return
    stop = kernel32.CreateEventW(None, True, False, VCAM_STOP)
    import engine
    cfg = config.load()
    if not cfg["vcam"]["enabled"]:
        return
    if cfg["capture"]["width"] > 1920:          # headless: 1080p is plenty (MJPEG decode is the main cost)
        cfg["capture"] = {"width": 1920, "height": 1080, "fps": 30}
    eng = engine.Engine(cfg, preview=False)
    if not eng.set_vcam(True):
        service.send_to_tray("notify:" + (eng.vcam_error or "Corrected camera could not start"))
        eng.close()
        return
    mtime = os.path.getmtime(config.CONFIG) if os.path.exists(config.CONFIG) else 0
    idle_since = None
    started = time.time()
    while kernel32.WaitForSingleObject(stop, 500) != 0:
        try:
            m = os.path.getmtime(config.CONFIG)
        except OSError:
            m = mtime
        if m != mtime:
            mtime = m
            new = config.load()
            if not new["vcam"]["enabled"]:
                break
            new["capture"] = cfg["capture"]
            cfg.clear()
            cfg.update(new)
            eng.set_profile(config.active_profile(cfg))
            want_obs = cfg["vcam"].get("obs", False)
            if want_obs != (eng.vcam is not None) or cfg["vcam"].get("native", True) != eng.native_on:
                eng.set_vcam(True)
        obs_on = eng.vcam is not None and cfg["vcam"]["keep_running"]
        if obs_on or eng.consumer() is not None or time.time() - started < 15:
            idle_since = None
        else:
            idle_since = idle_since or time.time()
            if time.time() - idle_since > 10:     # nobody watching: exit, the tray restarts us on demand
                break
    eng.close()
    time.sleep(0.2)


# ---------------------------------------------------------------- the window

def _fresh_pages():
    """Make the window load this version's own pages. WebView2 keeps cached copies per address, and
    pywebview serves every app from one fixed port without cache headers, so after an update the old
    version's pages would keep running. Returns a free port of our own; nothing is cached any more."""
    import socket
    from webview import http
    plain = http.bottle.static_file

    def static_file(*a, **k):
        r = plain(*a, **k)
        r.set_header("Cache-Control", "no-store")
        return r
    http.bottle.static_file = static_file
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def run_ui():
    import json
    import threading
    import time

    import webview
    import service
    import winframe

    kernel32.CreateMutexW(None, False, service.MUTEX_UI)
    if ctypes.get_last_error() == 183:
        service.focus_ui()
        return
    stop_vcam_feeder()                 # the window takes the camera over while it's open

    import engine
    import updater
    cfg = config.load()
    hw = engine.Hardware()
    eng = engine.Engine(cfg)
    upd = updater.Updater()
    if cfg["vcam"]["enabled"]:
        eng.set_vcam(True)

    class Api:
        def __init__(self):
            self._window = None
            self._frame = winframe.Frame(config.UI_TITLE)
            self._cfg_mtime = 0
            self._lock = threading.RLock()
            self._caps_cache = None
            self._save_timer = None
            self._quitting = False
            self._cam_was = "starting"      # last camera status, to notice it coming back
            self._device_rev = 0            # goes up when the window should re-read the camera's settings
            self._reviving = False

        # -------------------------------------------------- state
        def _save(self, now=False):
            def go():
                with self._lock:
                    config.save(cfg)
                    self._cfg_mtime = os.path.getmtime(config.CONFIG)
                service.send_to_tray("tip")
            if self._save_timer:
                self._save_timer.cancel()
            if now:
                go()
            else:
                self._save_timer = threading.Timer(0.4, go)
                self._save_timer.start()

        def _profile(self):
            return config.active_profile(cfg)

        def _caps(self, refresh=False):
            if self._caps_cache is None or refresh:
                try:
                    self._caps_cache = hw.info(cfg.get("device_path"))
                except Exception:
                    self._caps_cache = None
            return self._caps_cache

        def _watch_config(self):
            """Tray menu changes (profile / corrected camera) arrive through the config file."""
            with self._lock:
                self._read_changes()

        def _read_changes(self):
            try:
                m = os.path.getmtime(config.CONFIG)
            except OSError:
                return
            if self._cfg_mtime and m != self._cfg_mtime:
                new = config.load()
                old_active, old_vcam = cfg["active"], cfg["vcam"]["enabled"]
                cfg.clear()
                cfg.update(new)
                if cfg["active"] != old_active:
                    self.select_profile(cfg["active"], save=False)
                if cfg["vcam"]["enabled"] != old_vcam:
                    eng.set_vcam(cfg["vcam"]["enabled"])
            self._cfg_mtime = m

        def init(self):
            info = self._caps(True)
            if info and cfg.get("device_path") != info["path"]:
                cfg["device_path"] = info["path"]
            if info:   # bring the camera in line with the active profile right away
                try:
                    hw.apply(cfg["device_path"], self._profile()["hardware"])
                    self._caps(True)
                except Exception:
                    pass
            self._save(now=True)
            import vcam
            if cfg["update"].get("auto_check", True):
                threading.Thread(target=self._auto_update, daemon=True).start()
            return {
                "app": config.APP_NAME, "version": config.VERSION, "port": eng.port, "key": eng.key,
                "cfg": cfg, "device": info, "library": self.library(),
                "vcam_installed": bool(vcam.installed()), "camera": self.cam_state(),
                "updated": "--after-update" in sys.argv,
                "captures": config.CAPTURES,
                "start_page": os.environ.get("AC310_START_PAGE") or "live",
                "start_view": os.environ.get("AC310_START_VIEW") or "",
            }

        def _watch_camera(self, now):
            """The camera came back (plugged in again, or the PC woke up): it has lost its settings."""
            was, self._cam_was = self._cam_was, now
            if now != "live" or self._reviving or (was in ("live", "starting") and self._caps_cache):
                return
            self._reviving = True

            def go():
                try:
                    hw.refresh()
                    info = self._caps(True)
                    if info:
                        cfg["device_path"] = info["path"]
                        hw.apply(info["path"], self._profile()["hardware"])
                        self._caps(True)
                    self._device_rev += 1
                except Exception:
                    pass
                finally:
                    self._reviving = False
            threading.Thread(target=go, daemon=True).start()

        def status(self):
            self._watch_config()
            cap = eng.capture
            self._watch_camera(cap.status)
            rec = eng.record_started
            return {
                "camera": cap.status, "fps": round(cap.fps, 1), "size": cap.size, "dark": cap.dark,
                "device_rev": self._device_rev, "vcam_enabled": cfg["vcam"]["enabled"],
                "vcam": eng.vcam is not None or eng.consumer() is not None, "vcam_error": eng.vcam_error, "vcam_fps": round(eng.vcam_fps, 1),
                "recording": rec is not None, "rec_seconds": int(time.time() - rec) if rec else 0,
                "active": cfg["active"], "calib": eng.calib.state() if eng.calib else None,
                "stats": eng.stats(), "paused": bool(cfg.get("paused")),
                "update": upd.status, "update_progress": upd.progress,
            }

        def device(self, refresh=False):
            return self._caps(refresh)

        # -------------------------------------------------- hardware
        def set_hw(self, key, value, auto=False):
            ok = hw.set(cfg.get("device_path"), key, value, auto)
            if ok:
                self._profile()["hardware"][key] = {"value": int(value), "auto": bool(auto)}
                self._save()
            return ok

        def reset_hw(self, key=None):
            p = self._profile()
            if key:
                p["hardware"].pop(key, None)
            else:
                p["hardware"] = {}
            hw.apply(cfg.get("device_path"), p["hardware"])
            self._save()
            return self._caps(True)

        def driver_dialog(self):
            threading.Thread(target=lambda: hw.dialog(cfg.get("device_path")), daemon=True).start()
            return True

        # -------------------------------------------------- lens / framing / tone
        def set_section(self, section, values):
            p = self._profile()
            _deep_update(p[section], values)
            eng.set_profile(p)
            self._save()
            return p[section]

        def reset_section(self, section):
            defaults = {"lens": config.LENS_DEFAULT, "framing": config.FRAMING_DEFAULT, "tone": config.TONE_DEFAULT,
                        "effect": config.EFFECT_DEFAULT, "background": config.BACKGROUND_DEFAULT,
                        "face": config.FACE_DEFAULT, "overlay": config.OVERLAY_DEFAULT}
            p = self._profile()
            keep_cal = p["lens"].get("calibrated") if section == "lens" else None
            p[section] = json.loads(json.dumps(defaults[section]))
            if keep_cal:
                p["lens"]["calibrated"] = keep_cal
            eng.set_profile(p)
            self._save()
            return p[section]

        # -------------------------------------------------- profiles
        def select_profile(self, name, save=True):
            if not any(p["name"] == name for p in cfg["profiles"]):
                return None
            cfg["active"] = name
            p = self._profile()
            eng.set_profile(p)
            try:
                hw.apply(cfg.get("device_path"), p["hardware"])
            except Exception:
                pass
            if save:
                self._save(now=True)
            return {"cfg": cfg, "device": self._caps(True)}

        def _unique(self, name):
            names = {p["name"] for p in cfg["profiles"]}
            base, n = name.strip() or "Profile", 2
            name = base
            while name in names:
                name = f"{base} {n}"
                n += 1
            return name

        def new_profile(self, name, copy_current=True):
            src = self._profile() if copy_current else config.default_profile()
            p = json.loads(json.dumps(src))
            p["name"] = self._unique(name)
            if copy_current:   # capture exactly what the camera is doing now
                try:
                    p["hardware"] = hw.snapshot(cfg.get("device_path"))
                except Exception:
                    pass
            cfg["profiles"].append(p)
            return self.select_profile(p["name"])

        def rename_profile(self, old, new):
            p = next((x for x in cfg["profiles"] if x["name"] == old), None)
            if not p or not new.strip():
                return None
            new = new.strip() if new.strip() == old else self._unique(new)
            p["name"] = new
            if cfg["active"] == old:
                cfg["active"] = new
            self._save(now=True)
            return cfg

        def delete_profile(self, name):
            if len(cfg["profiles"]) <= 1:
                return None
            cfg["profiles"] = [p for p in cfg["profiles"] if p["name"] != name]
            if cfg["active"] == name:
                return self.select_profile(cfg["profiles"][0]["name"])
            self._save(now=True)
            return {"cfg": cfg, "device": self._caps()}

        def export_profile(self, name):
            p = next((x for x in cfg["profiles"] if x["name"] == name), None)
            r = self._window.create_file_dialog(webview.FileDialog.SAVE, save_filename=f"{name}.ac310.json",
                                                file_types=("AC310 profile (*.json)",))
            if not r or not p:
                return False
            path = r if isinstance(r, str) else r[0]
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"ac310_studio_profile": 1, **p}, f, indent=1)
            return True

        def import_profile(self):
            r = self._window.create_file_dialog(webview.FileDialog.OPEN, file_types=("AC310 profile (*.json)",))
            if not r:
                return None
            try:
                with open(r if isinstance(r, str) else r[0], "r", encoding="utf-8-sig") as f:
                    p = json.load(f)
                base = _profile_from(p)
            except (OSError, ValueError):
                return {"error": "That file isn't an AC310 Studio profile."}
            base["name"] = self._unique(base["name"])
            cfg["profiles"].append(base)
            return self.select_profile(base["name"])

        # -------------------------------------------------- outputs & settings
        def set_vcam(self, on):
            cfg["vcam"]["enabled"] = bool(on)
            ok = eng.set_vcam(bool(on))
            if not ok:
                cfg["vcam"]["enabled"] = False
            self._save(now=True)
            return {"ok": ok, "error": eng.vcam_error}

        def set_vcam_format(self, w, h, fps):
            cfg["vcam"].update(width=int(w), height=int(h), fps=int(fps))
            if eng.vcam is not None:
                eng.set_vcam(False)
                eng.set_vcam(True)
            self._save()
            return cfg["vcam"]

        def set_capture(self, w, h, fps):
            cfg["capture"].update(width=int(w), height=int(h), fps=int(fps))
            eng.restart_capture()
            self._save()
            return cfg["capture"]

        def set_setting(self, key, value):
            if key in ("vcam_keep_running",):
                cfg["vcam"]["keep_running"] = bool(value)
            else:
                cfg[key] = value
            if key in ("start_with_windows", "background"):
                set_startup(cfg)
                if key == "background":
                    if value == "tray" and not service.mutex_exists(service.MUTEX_TRAY):
                        service.spawn("--tray")
                    elif value == "none":
                        service.send_to_tray("quit")
            self._save()
            return cfg

        def snapshot(self):
            return eng.snapshot()

        def toggle_record(self):
            return eng.toggle_record()

        def open_captures(self, path=None):
            os.makedirs(config.CAPTURES, exist_ok=True)
            if path and os.path.exists(path):
                import subprocess
                subprocess.Popen(["explorer", "/select,", path])
            else:
                os.startfile(config.CAPTURES)

        def factory_reset(self):
            p = self._profile()
            fresh = config.default_profile(p["name"])
            p.update(fresh)
            eng.set_profile(p)
            hw.apply(cfg.get("device_path"), {})
            self._save(now=True)
            return {"cfg": cfg, "device": self._caps(True)}


        # -------------------------------------------------- looks, effects, masks, backgrounds
        def library(self):
            import fx
            masks = [{"id": m["id"], "name": m["name"], "custom": False,
                      "thumb": "/asset/masks/" + m["parts"][0]["file"], "parts": len(m["parts"])} for m in fx.load_mask_library()]
            for m in cfg.get("custom_masks", []):
                masks.append({"id": m["id"], "name": m["name"], "custom": True, "parts": len(m["parts"]),
                              "thumb": "/user/masks/" + os.path.basename(m["parts"][0]["path"]), "def": m})
            bgs = []
            try:
                with open(os.path.join(config.BASE, "assets", "backgrounds", "backgrounds.json"), encoding="utf-8") as f:
                    bgs = [{"id": b["id"], "name": b["name"], "thumb": "/asset/backgrounds/" + b["file"], "kind": "image"} for b in json.load(f)]
            except (OSError, ValueError):
                pass
            for path in cfg.get("custom_backgrounds", []):
                if not os.path.exists(path):
                    continue
                video = os.path.splitext(path)[1].lower() in VIDEO_EXT
                bgs.append({"id": path, "name": os.path.splitext(os.path.basename(path))[0], "custom": True,
                            "kind": "video" if video else "image",
                            "thumb": ("/vthumb/" if video else "/user/backgrounds/") + os.path.basename(path)})
            return {"looks": [{"name": n, "tone": fx.look_tone(n)} for n in fx.LOOK_NAMES],
                    "effects": [{"id": k, "name": n} for k, n in fx.Stylize.EFFECTS],
                    "masks": masks, "backgrounds": bgs}

        def apply_look(self, name):
            import fx
            p = self._profile()
            keep = {k: p["tone"].get(k, 0) for k in ("vignette",)} if name == "Natural" else {}
            p["tone"] = fx.look_tone(name)
            p["tone"].update({k: v for k, v in keep.items() if v > 0})
            eng.set_profile(p)
            self._save()
            return p["tone"]

        def thumbs(self, kind):
            """Small previews of every look / effect, made from the live picture."""
            import base64
            import cv2
            import fx
            img = eng.capture.frame
            if img is None:
                return {}
            out = {}
            if kind == "looks":
                base = eng.pipeline.process(img, 320, 180)
                for n in fx.LOOK_NAMES:
                    t = fx.Grade(fx.look_tone(n), 320, 180).apply(base)
                    ok, jpg = cv2.imencode(".jpg", t, [cv2.IMWRITE_JPEG_QUALITY, 78])
                    out[n] = "data:image/jpeg;base64," + base64.b64encode(jpg.tobytes()).decode()
            elif kind == "effects":
                base = eng.pipeline.process(img, 640, 360)
                st = fx.Stylize()
                for k, n in fx.Stylize.EFFECTS:
                    try:
                        t = cv2.resize(st.apply(base, k), (320, 180), interpolation=cv2.INTER_AREA)
                    except Exception:
                        continue
                    ok, jpg = cv2.imencode(".jpg", t, [cv2.IMWRITE_JPEG_QUALITY, 78])
                    out[k] = "data:image/jpeg;base64," + base64.b64encode(jpg.tobytes()).decode()
            return out

        def _pick(self, types):
            r = self._window.create_file_dialog(webview.FileDialog.OPEN, file_types=types)
            if not r:
                return None
            return r if isinstance(r, str) else r[0]

        def import_mask(self, remove_white=False):
            src = self._pick(("Images (*.png;*.webp;*.jpg;*.jpeg)",))
            if not src:
                return None
            import cv2
            import numpy as np
            img = cv2.imdecode(np.fromfile(src, np.uint8), cv2.IMREAD_UNCHANGED)
            if img is None:
                return {"error": "That file isn't an image AC310 Studio can read."}
            if img.dtype != np.uint8:           # 16-bit PNG
                img = (img / 257).astype(np.uint8) if img.dtype == np.uint16 else img.clip(0, 255).astype(np.uint8)
            if img.ndim == 2:
                img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGRA)
            elif img.shape[2] == 3:
                img = cv2.cvtColor(img, cv2.COLOR_BGR2BGRA)
            if remove_white or not img[..., 3].min() < 255:
                # no transparency: treat a near-white (or near-uniform corner colour) background as transparent
                corner = np.median(np.concatenate([img[:4, :4, :3].reshape(-1, 3), img[-4:, -4:, :3].reshape(-1, 3)]), axis=0)
                d = np.linalg.norm(img[..., :3].astype(np.float32) - corner, axis=2)
                img[..., 3] = np.clip((d - 18) * 8, 0, 255).astype(np.uint8)
            ys, xs = np.nonzero(img[..., 3] > 8)
            if len(xs):
                img = img[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
            scale = min(1.0, 900.0 / max(img.shape[:2]))
            if scale < 1:
                img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
            os.makedirs(os.path.join(config.DATA, "masks"), exist_ok=True)
            mid = "custom-" + str(int(time.time() * 1000))
            path = os.path.join(config.DATA, "masks", mid + ".png")
            cv2.imencode(".png", img)[1].tofile(path)
            name = os.path.splitext(os.path.basename(src))[0][:28] or "My mask"
            m = {"id": mid, "name": name, "custom": True,
                 "parts": [{"path": path, "anchor": "eyes", "width": 2.4, "dx": 0.0, "dy": 0.0, "rotate": 0.0}]}
            cfg.setdefault("custom_masks", []).append(m)
            eng.creative.set_masks(cfg["custom_masks"])
            self.set_section("face", {"mask": mid})
            self._save()
            return {"library": self.library(), "id": mid}

        def update_mask(self, mid, part):
            for m in cfg.get("custom_masks", []):
                if m["id"] == mid:
                    for k in ("anchor", "width", "dx", "dy", "rotate"):
                        if k in part:
                            m["parts"][0][k] = part[k]
                    if "name" in part:
                        m["name"] = str(part["name"])[:28]
                    eng.creative.set_masks(cfg["custom_masks"])
                    self._save()
                    return m
            return None

        def delete_mask(self, mid):
            keep = []
            for m in cfg.get("custom_masks", []):
                if m["id"] == mid:
                    for part in m["parts"]:
                        try:
                            os.remove(part["path"])
                        except OSError:
                            pass
                else:
                    keep.append(m)
            cfg["custom_masks"] = keep
            eng.creative.set_masks(keep)
            for p in cfg["profiles"]:
                if p.get("face", {}).get("mask") == mid:
                    p["face"]["mask"] = None
            eng.set_profile(self._profile())
            self._save()
            return self.library()

        def import_background(self):
            src = self._pick(("Images and videos (*.jpg;*.jpeg;*.png;*.webp;*.bmp;*.mp4;*.mov;*.webm;*.avi;*.mkv)",))
            if not src:
                return None
            import shutil
            import cv2
            import numpy as np
            base, ext = os.path.splitext(os.path.basename(src))
            video = ext.lower() in VIDEO_EXT
            if video:
                cap = cv2.VideoCapture(src)
                readable = cap.read()[0]
                cap.release()
            else:
                data = np.fromfile(src, np.uint8)
                readable = bool(len(data)) and cv2.imdecode(data, cv2.IMREAD_COLOR) is not None
            if not readable:
                return {"error": f"AC310 Studio can't read that {'video' if video else 'picture'}."}
            d = os.path.join(config.DATA, "backgrounds")
            os.makedirs(d, exist_ok=True)
            dst = os.path.join(d, base + ext.lower())
            i = 2
            while os.path.exists(dst):
                dst = os.path.join(d, f"{base} {i}{ext.lower()}")
                i += 1
            shutil.copyfile(src, dst)
            cfg.setdefault("custom_backgrounds", []).append(dst)
            self.set_section("background", {"mode": "video", "video": dst} if video else {"mode": "image", "image": dst})
            self._save()
            return {"library": self.library(), "background": self._profile()["background"]}

        def delete_background(self, path):
            cfg["custom_backgrounds"] = [x for x in cfg.get("custom_backgrounds", []) if x != path]
            try:
                if os.path.dirname(os.path.abspath(path)) == os.path.abspath(os.path.join(config.DATA, "backgrounds")):
                    os.remove(path)
            except OSError:
                pass
            for p in cfg["profiles"]:
                b = p.get("background", {})
                if b.get("image") == path or b.get("video") == path:
                    b.update(mode="off" if b.get("mode") == "video" else b.get("mode"), image="studio", video=None)
            eng.set_profile(self._profile())
            self._save()
            return {"library": self.library(), "background": self._profile()["background"]}

        def pick_logo(self):
            src = self._pick(("Images (*.png;*.jpg;*.jpeg;*.webp)",))
            if not src:
                return None
            import shutil
            os.makedirs(config.DATA, exist_ok=True)
            dst = os.path.join(config.DATA, "logo" + os.path.splitext(src)[1].lower())
            shutil.copyfile(src, dst)
            return self.set_section("overlay", {"logo": {"enabled": True, "path": dst}})

        def set_pause(self, on, text=None):
            cfg["paused"] = bool(on)
            if text is not None:
                cfg["pause_text"] = str(text)[:60]
            self._save(now=True)
            return {"paused": cfg["paused"], "pause_text": cfg["pause_text"]}

        # -------------------------------------------------- AC310 Studio Camera (native)
        def cam_state(self):
            import nativecam
            return {"supported": nativecam.supported(), "installed": nativecam.installed(),
                    "needs_update": nativecam.needs_update(), "bundled": os.path.exists(nativecam.bundled_dll()),
                    "consumer": list(eng.consumer()) if eng.consumer() else None}

        def cam_install(self):
            import nativecam
            code = nativecam.run_elevated("--install-camera")
            if code is None:
                return {"ok": False, "error": "Windows didn't get permission to install the camera."}
            ok = code == 0 and nativecam.installed()
            if ok and cfg["vcam"]["enabled"]:
                eng.set_vcam(True)
            return {"ok": ok, "state": self.cam_state(),
                    "error": None if ok else "The camera couldn't be installed. " + " ".join(nativecam.last_log(3))}

        def cam_uninstall(self):
            import nativecam
            n, eng.native = eng.native, None
            if n is not None:
                n.close()
            code = nativecam.run_elevated("--uninstall-camera")
            return {"ok": code == 0, "state": self.cam_state()}

        def set_vcam_targets(self, native=None, obs=None):
            if native is not None:
                cfg["vcam"]["native"] = bool(native)
            if obs is not None:
                cfg["vcam"]["obs"] = bool(obs)
            if cfg["vcam"]["enabled"]:
                eng.set_vcam(True)
            self._save(now=True)
            return cfg["vcam"]

        # -------------------------------------------------- updates
        def _auto_update(self):
            time.sleep(8)
            upd.check()
            if upd.available() and cfg["update"].get("auto_install") and updater.frozen():
                self._window.evaluate_js("window.autoUpdate && window.autoUpdate()")

        def update_state(self):
            s = upd.state()
            s.update(auto_check=cfg["update"].get("auto_check", True), auto_install=cfg["update"].get("auto_install", False))
            return s

        def update_check(self):
            upd.check()
            return self.update_state()

        def update_install(self):
            def go():
                if upd.install():
                    self._quitting = True
                    config.save(cfg)
                    service.send_to_tray("quit")
                    stop_vcam_feeder(wait=False)
                    time.sleep(0.4)
                    self._window.destroy()
            threading.Thread(target=go, daemon=True).start()
            return self.update_state()

        def set_update_opt(self, key, value):
            if key in ("auto_check", "auto_install"):
                cfg["update"][key] = bool(value)
                self._save()
            return self.update_state()

        def open_url(self, url):
            if isinstance(url, str) and url.startswith("https://github.com/"):
                os.startfile(url)

        # -------------------------------------------------- calibration
        def calib_start(self):
            eng.calib = engine.Calibration()
            return eng.calib.state()

        def calib_cancel(self):
            eng.calib = None

        def calib_apply(self):
            c = eng.calib
            if not c or not c.result:
                return None
            lensd = self._profile()["lens"]
            lensd.update(calibrated=c.result, strength=100, enabled=True)
            eng.set_profile(self._profile())
            eng.calib = None
            self._save(now=True)
            return lensd

        def calib_clear(self):
            return self.set_section("lens", {"calibrated": None})

        def checkerboard(self):
            import lens
            os.makedirs(config.DATA, exist_ok=True)
            path = lens.checkerboard_png(os.path.join(config.DATA, "AC310 calibration checkerboard.png"))
            os.startfile(path)
            return path

        # -------------------------------------------------- window
        def win_min(self):
            self._frame.minimize()

        def win_drag(self):
            from System import Action
            self._window.native.BeginInvoke(Action(self._frame.drag_now))

        def win_max(self):
            self._frame.toggle_max()

        def win_is_max(self):
            return self._frame.is_max()

        def win_close(self):
            self._window.destroy()

        def quit_all(self):
            self._quitting = True
            self._save(now=True)
            service.send_to_tray("quit")
            self._window.destroy()

    api = Api()
    win = webview.create_window(config.UI_TITLE, os.path.join(config.BASE, "ui", "index.html"), js_api=api,
                                **winframe.fit(1440, 920), frameless=True,
                                easy_drag=False, background_color="#07080a")
    api._window = win
    win.events.shown += lambda: api._frame.attach()
    webview.start(debug="--debug" in sys.argv, private_mode=False, http_port=_fresh_pages(),
                  storage_path=os.path.join(config.DATA, "webview"))

    # window closed: free the camera, hand the corrected camera to the headless feeder
    obs_on = eng.vcam is not None
    import nativecam
    native_wanted = cfg["vcam"]["enabled"] and cfg["vcam"].get("native", True) and nativecam.consumer_active()
    eng.close()
    if api._save_timer:
        api._save_timer.cancel()
    config.save(cfg)
    if ((obs_on and cfg["vcam"]["keep_running"]) or native_wanted) and not api._quitting:
        service.spawn("--vcam")
    service.send_to_tray("ui-closed")
    os._exit(0)


# ---------------------------------------------------------------- entry

def main():
    args = sys.argv[1:]
    if "--install-camera" in args or "--uninstall-camera" in args:
        import nativecam
        try:
            code = nativecam.elevated_install() if "--install-camera" in args else nativecam.elevated_uninstall()
        except Exception:
            code = 4
        sys.exit(code)
    updated = "--after-update" in args      # the window says so once it's open
    if "--apply" in args:
        apply_profile()
        return
    if "--vcam" in args:
        run_vcam()
        return
    if "--ui" in args:
        run_ui()
        return
    import service
    cfg = config.load()
    if "--startup" in args:
        try:
            apply_profile(cfg)
        except Exception:
            pass
        if cfg["background"] == "tray":
            service.main(open_ui=False)
        elif cfg["vcam"]["enabled"] and cfg["vcam"]["keep_running"]:
            run_vcam()
        return
    if "--tray" in args:
        service.main(open_ui=False)
        return
    # plain launch: open the window; keep the tray helper alongside if that's the chosen mode
    if cfg.get("first_run"):
        cfg["first_run"] = False
        config.save(cfg)
        set_startup(cfg)
    if cfg["background"] == "tray":
        if not service.send_to_tray("open"):
            service.main(open_ui=True, updated=updated)
    else:
        run_ui()


if __name__ == "__main__":
    main()
