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
    # headless: capture no larger than the output (MJPEG decode is the main cost)
    vc = cfg["vcam"]
    if cfg["capture"]["width"] > vc["width"]:
        cfg["capture"] = {"width": vc["width"], "height": vc["height"], "fps": vc["fps"]}
    eng = engine.Engine(cfg, preview=False)
    if not eng.set_vcam(True):
        service.send_to_tray("notify:" + (eng.vcam_error or "Corrected camera could not start"))
        eng.close()
        return
    mtime = os.path.getmtime(config.CONFIG) if os.path.exists(config.CONFIG) else 0
    while kernel32.WaitForSingleObject(stop, 500) != 0:
        try:
            m = os.path.getmtime(config.CONFIG)
        except OSError:
            continue
        if m != mtime:
            mtime = m
            cfg = config.load()
            if not cfg["vcam"]["enabled"]:
                break
            eng.cfg["vcam"] = cfg["vcam"]
            eng.set_profile(config.active_profile(cfg))
    eng.close()
    time.sleep(0.2)


# ---------------------------------------------------------------- the window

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
    cfg = config.load()
    hw = engine.Hardware()
    eng = engine.Engine(cfg)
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
            return {
                "app": config.APP_NAME, "version": config.VERSION, "port": eng.port,
                "cfg": cfg, "device": info,
                "vcam_installed": bool(vcam.installed()),
                "captures": config.CAPTURES,
                "start_page": os.environ.get("AC310_START_PAGE") or "live",
                "start_view": os.environ.get("AC310_START_VIEW") or "",
            }

        def status(self):
            self._watch_config()
            cap = eng.capture
            rec = eng.record_started
            return {
                "camera": cap.status, "fps": round(cap.fps, 1), "size": cap.size,
                "vcam": eng.vcam is not None, "vcam_error": eng.vcam_error, "vcam_fps": round(eng.vcam_fps, 1),
                "recording": rec is not None, "rec_seconds": int(time.time() - rec) if rec else 0,
                "active": cfg["active"], "calib": eng.calib.state() if eng.calib else None,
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
            p[section].update(values)
            eng.set_profile(p)
            self._save()
            return p[section]

        def reset_section(self, section):
            defaults = {"lens": config.LENS_DEFAULT, "framing": config.FRAMING_DEFAULT, "tone": config.TONE_DEFAULT}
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
                with open(r[0], "r", encoding="utf-8") as f:
                    p = json.load(f)
                p.pop("ac310_studio_profile", None)
                base = config.default_profile(p.get("name", "Imported"))
                for k in ("hardware", "lens", "framing", "tone"):
                    if isinstance(p.get(k), dict):
                        base[k].update(p[k])
                base["name"] = self._unique(base["name"])
                cfg["profiles"].append(base)
                return self.select_profile(base["name"])
            except (OSError, ValueError):
                return None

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
                                width=1440, height=920, min_size=(1100, 720), frameless=True,
                                easy_drag=False, background_color="#07080a")
    api._window = win
    win.events.shown += lambda: api._frame.attach()
    webview.start(debug="--debug" in sys.argv, private_mode=False,
                  storage_path=os.path.join(config.DATA, "webview"))

    # window closed: free the camera, hand the corrected camera to the headless feeder
    vcam_on = eng.vcam is not None
    eng.close()
    if api._save_timer:
        api._save_timer.cancel()
    config.save(cfg)
    if vcam_on and cfg["vcam"]["keep_running"] and not api._quitting:
        service.spawn("--vcam")
    service.send_to_tray("ui-closed")
    os._exit(0)


# ---------------------------------------------------------------- entry

def main():
    args = sys.argv[1:]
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
            service.main(open_ui=True)
    else:
        run_ui()


if __name__ == "__main__":
    main()
