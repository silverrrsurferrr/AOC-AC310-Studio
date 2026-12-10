"""Settings and profiles, stored as JSON in %APPDATA%\\AC310 Studio.

Kept free of heavy imports: the tray helper reads this too.
"""
import copy
import json
import os
import sys

APP_NAME = "AC310 Studio"
APP_ID = "AC310Studio"
VERSION = "1.0.0"

BASE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), APP_NAME)
CONFIG = os.path.join(DATA, "config.json")
CAPTURES = os.path.join(os.path.expanduser("~"), "Pictures", APP_NAME)
SERVICE_CLASS = APP_ID + ".Tray"
UI_TITLE = APP_NAME

LENS_DEFAULT = {
    "enabled": True,
    "strength": 85,      # 0..100   0 = raw fisheye, 100 = straight lines
    "fill": 100,         # 0..100   100 = crop to remove all empty corners, 0 = keep the whole field of view
    "center_x": 0,       # -100..100 optical centre offset (‰ of width)
    "center_y": 0,
    "fov": 125,          # lens angle: diagonal field of view in degrees (lens model)
    "calibrated": None,  # {"w","h","K":[9],"D":[5],"rms"} from the calibration wizard
}

FRAMING_DEFAULT = {
    "zoom": 100,         # 100..300 (%)
    "pan": 0,            # -100..100
    "tilt": 0,           # -100..100
    "rotate": 0.0,       # -15..15 degrees (straighten)
    "mirror": False,
    "flip": False,
}

TONE_DEFAULT = {          # software look, applied to the preview + corrected camera only
    "exposure": 0,       # -100..100
    "gamma": 0,          # -100..100 (lift shadows)
    "warmth": 0,         # -100..100
    "tint": 0,           # -100..100
    "vibrance": 0,       # -100..100
    "vignette": 0,       # 0..100 (lens shading compensation)
}


def default_profile(name="Default"):
    return {
        "name": name,
        "hardware": {},                     # {key: {"value", "auto"}}; empty = camera defaults
        "lens": copy.deepcopy(LENS_DEFAULT),
        "framing": copy.deepcopy(FRAMING_DEFAULT),
        "tone": copy.deepcopy(TONE_DEFAULT),
    }


def builtin_profiles():
    p = [default_profile("Default")]
    bright = default_profile("Bright room")
    bright["hardware"] = {"brightness": {"value": 4, "auto": False}, "contrast": {"value": 11, "auto": False},
                          "saturation": {"value": 11, "auto": False}, "sharpness": {"value": 6, "auto": False}}
    low = default_profile("Low light")
    low["hardware"] = {"brightness": {"value": 7, "auto": False}, "contrast": {"value": 9, "auto": False},
                       "gain": {"value": 64, "auto": False}, "sharpness": {"value": 2, "auto": False}}
    low["tone"].update(gamma=35, vibrance=10)
    stream = default_profile("Streaming")
    stream["hardware"] = {"contrast": {"value": 12, "auto": False}, "saturation": {"value": 13, "auto": False},
                          "sharpness": {"value": 8, "auto": False}}
    stream["tone"].update(vibrance=20, warmth=8, vignette=20)
    stream["framing"].update(zoom=115)
    p += [bright, low, stream]
    return p


DEFAULTS = {
    "version": 1,
    "device_path": None,
    "active": "Default",
    "profiles": builtin_profiles(),
    "capture": {"width": 2560, "height": 1440, "fps": 30},
    "vcam": {"enabled": False, "width": 1280, "height": 720, "fps": 30, "keep_running": True},
    "background": "tray",            # "tray" (re-applies on plug-in & wake) | "none" (apply at sign-in, exit)
    "start_with_windows": True,
    "close_to_tray": True,
    "show_grid": "thirds",           # off | thirds | lines
    "first_run": True,
}


def _merge(dst, src):
    for k, v in src.items():
        if k not in dst:
            dst[k] = copy.deepcopy(v)
        elif isinstance(v, dict) and isinstance(dst[k], dict) and k not in ("hardware",):
            _merge(dst[k], v)
    return dst


def load():
    try:
        with open(CONFIG, "r", encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        cfg = {}
    cfg = _merge(cfg, DEFAULTS)
    for p in cfg["profiles"]:
        _merge(p, default_profile(p.get("name", "Profile")))
    if not any(p["name"] == cfg["active"] for p in cfg["profiles"]):
        cfg["active"] = cfg["profiles"][0]["name"]
    return cfg


def save(cfg):
    os.makedirs(DATA, exist_ok=True)
    tmp = CONFIG + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=1)
    os.replace(tmp, CONFIG)


def active_profile(cfg):
    return next(p for p in cfg["profiles"] if p["name"] == cfg["active"])


def exe_command(*args):
    """Command line that starts this app (frozen exe or script)."""
    if getattr(sys, "frozen", False):
        return [sys.executable, *args]
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return [pyw if os.path.exists(pyw) else sys.executable, os.path.join(BASE, "app.py"), *args]
