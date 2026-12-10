"""UVC camera controls through DirectShow (IAMVideoProcAmp / IAMCameraControl).

These are the camera's own hardware settings: the driver applies them on the device,
so every app that opens the camera afterwards (Zoom, Teams, OBS, Discord...) sees them.
No capture is started here, so it works while another app is using the camera.
"""
import ctypes
from ctypes import HRESULT, POINTER, byref, c_long, c_ulong, c_void_p
from ctypes import wintypes as W

import comtypes
from comtypes import COMMETHOD, GUID, IUnknown
from comtypes.automation import VARIANT

CLSID_SystemDeviceEnum = GUID("{62BE5D10-60EB-11d0-BD3B-00A0C911CE86}")
CLSID_VideoInputDeviceCategory = GUID("{860BB310-5D01-11d0-BD3B-00A0C911CE86}")


class IErrorLog(IUnknown):
    _iid_ = GUID("{3127CA40-446E-11CE-8135-00AA004BB851}")


class IPropertyBag(IUnknown):
    _iid_ = GUID("{55272A00-42CB-11CE-8135-00AA004BB851}")
    _methods_ = [
        COMMETHOD([], HRESULT, "Read", (["in"], W.LPCOLESTR, "name"), (["in"], POINTER(VARIANT), "var"),
                  (["in"], POINTER(IErrorLog), "log")),
        COMMETHOD([], HRESULT, "Write", (["in"], W.LPCOLESTR, "name"), (["in"], POINTER(VARIANT), "var")),
    ]


class IMoniker(IUnknown):
    _iid_ = GUID("{0000000f-0000-0000-C000-000000000046}")
    _methods_ = [
        COMMETHOD([], HRESULT, "GetClassID", (["out"], POINTER(GUID), "clsid")),
        COMMETHOD([], HRESULT, "IsDirty"),
        COMMETHOD([], HRESULT, "Load", (["in"], c_void_p, "stm")),
        COMMETHOD([], HRESULT, "Save", (["in"], c_void_p, "stm"), (["in"], W.BOOL, "clear")),
        COMMETHOD([], HRESULT, "GetSizeMax", (["out"], POINTER(ctypes.c_ulonglong), "size")),
        COMMETHOD([], HRESULT, "BindToObject", (["in"], c_void_p, "bc"), (["in"], c_void_p, "mkToLeft"),
                  (["in"], POINTER(GUID), "riid"), (["out"], POINTER(c_void_p), "obj")),
        COMMETHOD([], HRESULT, "BindToStorage", (["in"], c_void_p, "bc"), (["in"], c_void_p, "mkToLeft"),
                  (["in"], POINTER(GUID), "riid"), (["out"], POINTER(c_void_p), "obj")),
    ]


class IEnumMoniker(IUnknown):
    _iid_ = GUID("{00000102-0000-0000-C000-000000000046}")
    _methods_ = [
        COMMETHOD([], HRESULT, "Next", (["in"], c_ulong, "celt"), (["out"], POINTER(POINTER(IMoniker)), "rgelt"),
                  (["out"], POINTER(c_ulong), "fetched")),
        COMMETHOD([], HRESULT, "Skip", (["in"], c_ulong, "celt")),
        COMMETHOD([], HRESULT, "Reset"),
    ]


class ICreateDevEnum(IUnknown):
    _iid_ = GUID("{29840822-5B84-11D0-BD3B-00A0C911CE86}")
    _methods_ = [
        COMMETHOD([], HRESULT, "CreateClassEnumerator", (["in"], POINTER(GUID), "clsid"),
                  (["out"], POINTER(POINTER(IEnumMoniker)), "enum"), (["in"], W.DWORD, "flags")),
    ]


def _range_methods():
    return [
        COMMETHOD([], HRESULT, "GetRange", (["in"], c_long, "prop"), (["out"], POINTER(c_long), "min"),
                  (["out"], POINTER(c_long), "max"), (["out"], POINTER(c_long), "step"),
                  (["out"], POINTER(c_long), "default"), (["out"], POINTER(c_long), "caps")),
        COMMETHOD([], HRESULT, "Set", (["in"], c_long, "prop"), (["in"], c_long, "value"), (["in"], c_long, "flags")),
        COMMETHOD([], HRESULT, "Get", (["in"], c_long, "prop"), (["out"], POINTER(c_long), "value"),
                  (["out"], POINTER(c_long), "flags")),
    ]


class IAMVideoProcAmp(IUnknown):
    _iid_ = GUID("{C6E13360-30AC-11d0-A18C-00A0C9118956}")
    _methods_ = _range_methods()


class IAMCameraControl(IUnknown):
    _iid_ = GUID("{C6E13370-30AC-11d0-A18C-00A0C9118956}")
    _methods_ = _range_methods()


class IBaseFilter(IUnknown):
    _iid_ = GUID("{56a86895-0ad4-11ce-b03a-0020af0ba770}")


class ISpecifyPropertyPages(IUnknown):
    _iid_ = GUID("{B196B28B-BAB4-101A-B69C-00AA00341D07}")
    _methods_ = [COMMETHOD([], HRESULT, "GetPages", (["out"], ctypes.c_byte * 16, "pages"))]


AUTO, MANUAL = 1, 2

# key: (interface, property id, label, group, unit hint)
CONTROLS = {
    "brightness":    ("amp", 0, "Brightness", "image"),
    "contrast":      ("amp", 1, "Contrast", "image"),
    "saturation":    ("amp", 3, "Saturation", "color"),
    "hue":           ("amp", 2, "Hue", "color"),
    "sharpness":     ("amp", 4, "Sharpness", "image"),
    "gamma":         ("amp", 5, "Gamma", "image"),
    "white_balance": ("amp", 7, "White balance", "color"),
    "backlight":     ("amp", 8, "Backlight compensation", "light"),
    "gain":          ("amp", 9, "Gain", "light"),
    "powerline":     ("amp", 13, "Anti-flicker", "light"),
    "exposure":      ("cam", 4, "Exposure", "light"),
    "low_light":     ("cam", 19, "Low-light priority", "light"),
    "zoom":          ("cam", 3, "Zoom", "frame"),
    "pan":           ("cam", 0, "Pan", "frame"),
    "tilt":          ("cam", 1, "Tilt", "frame"),
    "roll":          ("cam", 2, "Roll", "frame"),
    "focus":         ("cam", 6, "Focus", "frame"),
    "iris":          ("cam", 5, "Iris", "light"),
}


def _bag_str(bag, name):
    v = VARIANT()
    try:
        bag.Read(name, byref(v), None)
        return v.value or ''
    except comtypes.COMError:
        return ""


def list_devices():
    """[(friendly name, device path, moniker)] for every video input device."""
    out = []
    dev_enum = comtypes.CoCreateInstance(CLSID_SystemDeviceEnum, interface=ICreateDevEnum)
    try:
        en = dev_enum.CreateClassEnumerator(byref(CLSID_VideoInputDeviceCategory), 0)
    except comtypes.COMError:
        return out
    if not en:
        return out
    while True:
        try:
            mon, fetched = en.Next(1)
        except comtypes.COMError:
            break
        if not fetched:
            break
        p = mon.BindToStorage(None, None, byref(IPropertyBag._iid_))
        bag = ctypes.cast(p, POINTER(IPropertyBag))
        name, path = _bag_str(bag, "FriendlyName"), _bag_str(bag, "DevicePath")
        out.append((name, path, mon))
    return out


def is_virtual(name, path=""):
    """Software cameras (ours, OBS's, …): never treat them as the physical AC310."""
    n, p = (name or "").lower(), (path or "").lower()
    return ("studio camera" in n or "virtual" in n or "obs" in n.split() or "vcamdevapi" in p
            or p.startswith("\\\\?\\swd#") or "{a3fce0f5-3493-419f-958a-aba1250ec20b}" in p)


def is_ac310(name, path=""):
    if is_virtual(name, path):
        return False
    n = (name or "").lower()
    return "ac310" in n.replace(" ", "") or "vid_5843&pid_e819" in (path or "").lower()


class Camera:
    """One opened camera filter. Cheap to open: no streaming, no exclusive lock."""

    def __init__(self, name, path, moniker):
        self.name, self.path = name, path
        p = moniker.BindToObject(None, None, byref(IBaseFilter._iid_))
        self.filter = ctypes.cast(p, POINTER(IBaseFilter))
        self.amp = self._qi(IAMVideoProcAmp)
        self.cam = self._qi(IAMCameraControl)
        self._caps = None

    def _qi(self, itf):
        try:
            return self.filter.QueryInterface(itf)
        except comtypes.COMError:
            return None

    def _itf(self, which):
        return self.amp if which == "amp" else self.cam

    def capabilities(self):
        """{key: {label, group, min, max, step, default, value, auto, can_auto, can_manual}}"""
        if self._caps is not None:
            return self._caps
        caps = {}
        for key, (which, pid, label, group) in CONTROLS.items():
            itf = self._itf(which)
            if itf is None:
                continue
            try:
                lo, hi, step, default, flags = itf.GetRange(pid)
                value, cur = itf.Get(pid)
            except comtypes.COMError:
                continue
            if hi <= lo:
                continue
            caps[key] = dict(label=label, group=group, min=lo, max=hi, step=max(1, step), default=default,
                             value=value, auto=bool(cur & AUTO), can_auto=bool(flags & AUTO),
                             can_manual=bool(flags & MANUAL) or not flags)
        self._caps = caps
        return caps

    def get(self, key):
        which, pid = CONTROLS[key][:2]
        value, flags = self._itf(which).Get(pid)
        return value, bool(flags & AUTO)

    def set(self, key, value=None, auto=False):
        which, pid = CONTROLS[key][:2]
        itf = self._itf(which)
        if itf is None:
            return False
        if value is None:
            value = itf.Get(pid)[0]
        try:
            itf.Set(pid, int(value), AUTO if auto else MANUAL)
            if self._caps and key in self._caps:
                self._caps[key].update(value=int(value), auto=bool(auto))
            return True
        except comtypes.COMError:
            return False

    def apply(self, settings):
        """settings: {key: {"value": int, "auto": bool}}. Returns the keys that took."""
        caps = self.capabilities()
        done = []
        # exposure mode before exposure value, white balance mode before temperature
        for key in sorted(settings, key=lambda k: 0 if k in ("low_light", "powerline") else 1):
            if key not in caps:
                continue
            s = settings[key]
            v = max(caps[key]["min"], min(caps[key]["max"], int(s.get("value", caps[key]["default"]))))
            if self.set(key, v, bool(s.get("auto")) and caps[key]["can_auto"]):
                done.append(key)
        return done

    def defaults(self):
        return {k: {"value": c["default"], "auto": c["can_auto"] and k in ("exposure", "white_balance", "focus")}
                for k, c in self.capabilities().items()}

    def snapshot(self):
        out = {}
        for k in self.capabilities():
            try:
                v, a = self.get(k)
                out[k] = {"value": v, "auto": a}
            except comtypes.COMError:
                pass
        return out

    def driver_dialog(self, hwnd=0):
        """The driver's own property sheet (for anything vendor-specific)."""
        try:
            spp = self.filter.QueryInterface(ISpecifyPropertyPages)
        except comtypes.COMError:
            return False
        raw = (ctypes.c_byte * 16)()
        ctypes.oledll.ole32  # ensure loaded
        # CAUUID {ULONG cElems; GUID* pElems}
        class CAUUID(ctypes.Structure):
            _fields_ = [("cElems", c_ulong), ("pElems", POINTER(GUID))]
        ca = CAUUID()
        vt = ctypes.cast(ctypes.cast(spp, POINTER(c_void_p))[0], POINTER(c_void_p))
        get_pages = ctypes.WINFUNCTYPE(HRESULT, c_void_p, POINTER(CAUUID))(vt[3])
        get_pages(spp, byref(ca))
        unk = ctypes.cast(self.filter, c_void_p)
        arr = (c_void_p * 1)(unk.value)
        ctypes.oledll.oleaut32.OleCreatePropertyFrame(
            W.HWND(hwnd), 30, 30, W.LPCOLESTR(self.name), 1, arr, ca.cElems, ca.pElems, 0, 0, None)
        ctypes.windll.ole32.CoTaskMemFree(ca.pElems)
        return True


def open_camera(prefer_path=None):
    """Open the AC310 (or the remembered device path, or the first camera)."""
    devs = list_devices()
    pick = None
    for d in devs:
        if prefer_path and d[1] == prefer_path:
            pick = d
            break
    if not pick:
        real = [d for d in devs if not is_virtual(d[0], d[1])]
        pick = next((d for d in real if is_ac310(d[0], d[1])), None) or (real[0] if real else None)
    return Camera(*pick) if pick else None


def device_index(path):
    """DirectShow index of a device path (what OpenCV's CAP_DSHOW uses)."""
    for i, d in enumerate(list_devices()):
        if d[1] == path:
            return i
    return 0


if __name__ == "__main__":
    comtypes.CoInitialize()
    for n, p, _ in list_devices():
        print(n, "|", p)
    c = open_camera()
    print("opened:", c and c.name)
    if c:
        for k, v in c.capabilities().items():
            print(f"  {k:14} {v}")
