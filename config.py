"""Settings and profiles, stored as JSON in %APPDATA%\\AC310 Studio.

Kept free of heavy imports: the tray helper reads this too.
"""
import copy
import json
import os
import sys
import time

APP_NAME = "AC310 Studio"
APP_ID = "AC310Studio"
VERSION = "1.1.4"
REPO = "silverrrsurferrr/AOC-AC310-Studio"
RELEASE_ASSET = "AC310-Studio-Windows.zip"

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
    "vignette": 0,       # -100..100 (+ brightens corners: lens shading; - darkens: style)
    "contrast": 0,       # -100..100
    "highlights": 0,     # -100..100
    "saturation": 0,     # -100..100
    "fade": 0,           # 0..100 lifted blacks
    "split_shadow": 200, # hue of shadows (degrees)
    "split_high": 40,    # hue of highlights
    "split_amount": 0,   # 0..100
    "grain": 0,          # 0..100
    "sharpen": 0,        # 0..100
    "sepia": 0,
    "infrared": 0,
    "look": "Natural",   # the preset this started from (for the UI)
}

EFFECT_DEFAULT = {"name": "none", "amount": 100}

BACKGROUND_DEFAULT = {
    "mode": "off",          # off blur image video color green blue colorpop dim pixel
    "source": "ai",         # ai (no green screen needed) | chroma (physical green/blue screen)
    "blur": 60,
    "image": "studio",      # built-in id or absolute path of a custom image
    "video": None,
    "color": "#1f2a30",
    "feather": 35,
    "edge": 0,              # -6..6 shrink / grow the cut-out
    "key_color": "#00b140",
    "similarity": 40,
    "smoothness": 25,
    "spill": 60,
}

FACE_DEFAULT = {
    "track": False,         # auto-framing
    "track_zoom": "head",   # close | head | upper | wide
    "track_speed": 50,
    "track_group": True,
    "mask": None,           # mask id
    "mask_all": True,       # on every face
    "beauty": 0,            # 0..100 skin smoothing
    "light": 0,             # 0..100 face light
    "spotlight": 0,         # 0..100
    "anonymize": "off",     # off | blur | pixelate
}

OVERLAY_DEFAULT = {
    "accent": "#2ee59d",
    "lower_third": {"enabled": False, "name": "", "title": "", "style": "modern", "position": "left"},
    "clock": {"enabled": False, "h24": True, "date": False, "position": "top-right"},
    "logo": {"enabled": False, "path": None, "position": "top-left", "size": 14, "opacity": 85},
    "border": {"style": "none", "caption": ""},
}


def default_profile(name="Default"):
    return {
        "name": name,
        "hardware": {},                     # {key: {"value", "auto"}}; empty = camera defaults
        "lens": copy.deepcopy(LENS_DEFAULT),
        "framing": copy.deepcopy(FRAMING_DEFAULT),
        "tone": copy.deepcopy(TONE_DEFAULT),
        "effect": copy.deepcopy(EFFECT_DEFAULT),
        "background": copy.deepcopy(BACKGROUND_DEFAULT),
        "face": copy.deepcopy(FACE_DEFAULT),
        "overlay": copy.deepcopy(OVERLAY_DEFAULT),
    }


def builtin_profiles():
    p = [default_profile("Default")]
    bright = default_profile("Bright room")
    bright["hardware"] = {"brightness": {"value": 4, "auto": False}, "contrast": {"value": 11, "auto": False},
                          "saturation": {"value": 11, "auto": False}, "sharpness": {"value": 6, "auto": False}}
    low = default_profile("Low light")
    low["hardware"] = {"brightness": {"value": 7, "auto": False}, "contrast": {"value": 9, "auto": False},
                       "gain": {"value": 64, "auto": False}, "sharpness": {"value": 2, "auto": False}}
    low["tone"].update(gamma=35, vibrance=10, look="Low light")
    stream = default_profile("Streaming")
    stream["hardware"] = {"contrast": {"value": 12, "auto": False}, "saturation": {"value": 13, "auto": False},
                          "sharpness": {"value": 8, "auto": False}}
    stream["tone"].update(vibrance=20, warmth=8, vignette=20, look="Punchy")
    stream["framing"].update(zoom=115)
    meeting = default_profile("Meeting")
    meeting["background"].update(mode="blur", blur=55)
    meeting["face"].update(track=True, track_zoom="upper", beauty=25, light=20)
    meeting["tone"].update(exposure=10, gamma=12, contrast=6, vibrance=12, highlights=-10, look="Bright & clean")
    p += [bright, low, stream, meeting]
    return p


DEFAULTS = {
    "version": 1,
    "device_path": None,
    "active": "Default",
    "profiles": builtin_profiles(),
    "capture": {"width": 2560, "height": 1440, "fps": 30},
    "vcam": {"enabled": False, "width": 1280, "height": 720, "fps": 30, "keep_running": True,
             "native": True, "obs": False},
    "paused": False,                 # "Be right back" card instead of the camera
    "pause_text": "Be right back",
    "custom_masks": [],              # [{"id","name","custom":True,"parts":[{"path","anchor","width","dx","dy","rotate"}]}]
    "custom_backgrounds": [],        # absolute paths (images / videos) copied into %APPDATA%
    "update": {"auto_check": True, "auto_install": False, "skipped": None},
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
        elif isinstance(v, dict) and isinstance(dst[k], dict) and k not in ("hardware",) and dst[k] is not None:
            _merge(dst[k], v)
    return dst


def _read():
    """The settings file, or {}. A damaged file is kept as config.damaged.json, not thrown away."""
    for _ in range(10):
        try:
            with open(CONFIG, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            if isinstance(cfg, dict):
                return cfg
            break
        except FileNotFoundError:
            return {}
        except OSError:                  # another AC310 Studio process is replacing it right now
            time.sleep(0.02)
        except ValueError:
            break
    else:
        raise OSError("The settings file can't be read.")
    try:
        os.replace(CONFIG, os.path.join(DATA, "config.damaged.json"))
    except OSError:
        pass
    return {}


def load():
    cfg = _read()
    if not isinstance(cfg.get("profiles"), list) or not any(isinstance(p, dict) for p in cfg["profiles"]):
        cfg.pop("profiles", None)
    else:
        cfg["profiles"] = [p for p in cfg["profiles"] if isinstance(p, dict)]
        for i, p in enumerate(cfg["profiles"]):
            p["name"] = str(p.get("name") or f"Profile {i + 1}")
    cfg = _merge(cfg, DEFAULTS)
    for p in cfg["profiles"]:
        _merge(p, default_profile(p.get("name", "Profile")))
    if not any(p["name"] == cfg["active"] for p in cfg["profiles"]):
        cfg["active"] = cfg["profiles"][0]["name"]
    return cfg


def save(cfg):
    os.makedirs(DATA, exist_ok=True)
    tmp = f"{CONFIG}.{os.getpid()}.tmp"      # the window and the tray helper may save at the same moment
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=1)
    for i in range(50):
        try:
            os.replace(tmp, CONFIG)
            return
        except PermissionError:              # being read by the other process: wait for it
            if i == 49:
                raise
            time.sleep(0.02)


def active_profile(cfg):
    return next(p for p in cfg["profiles"] if p["name"] == cfg["active"])


def exe_command(*args):
    """Command line that starts this app (frozen exe or script)."""
    if getattr(sys, "frozen", False):
        return [sys.executable, *args]
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return [pyw if os.path.exists(pyw) else sys.executable, os.path.join(BASE, "app.py"), *args]
