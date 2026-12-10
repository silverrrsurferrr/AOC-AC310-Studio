"""AC310 Studio Camera: AC310 Studio's own Windows camera (no OBS needed).

native/ac310cam.dll is a Media Foundation virtual-camera source. Once installed (one
admin prompt), "AC310 Studio Camera" is listed in every app, including the Windows Camera
app and the new Teams. Windows' camera service loads the DLL when an app opens the
camera; the DLL creates a shared-memory block, says which size the app wants and how
recently it asked for a frame, and shows a "waiting" card when we're not feeding it.

Kept free of heavy imports: the tray helper uses consumer_active().
"""
import ctypes
import ctypes.wintypes as wt
import hashlib
import os
import shutil
import struct
import subprocess
import sys
import time

import config

CLSID = "{A919CA54-74B0-4075-A62A-6A047ECB184C}"
NAMES = ("Global\\AC310StudioCamera.v1", "Local\\AC310StudioCamera.v1")
HEADER = struct.Struct("<IIIIiIIIqqiIII")        # mirrors SharedHeader in ac310cam.cpp (64 bytes)
HEADER_BYTES = 128
SLOT_BYTES = 1920 * 1080 * 3 // 2
MAP_BYTES = HEADER_BYTES + 2 * SLOT_BYTES
MAGIC = 0x30313341
INSTALL_DIR = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "AC310 Studio Camera")
INSTALLED_DLL = os.path.join(INSTALL_DIR, "ac310cam.dll")
LOG = os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), "AC310 Studio", "camera.log")

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.OpenFileMappingW.restype = wt.HANDLE
k32.OpenFileMappingW.argtypes = (wt.DWORD, wt.BOOL, wt.LPCWSTR)
k32.MapViewOfFile.restype = ctypes.c_void_p
k32.MapViewOfFile.argtypes = (wt.HANDLE, wt.DWORD, wt.DWORD, wt.DWORD, ctypes.c_size_t)
k32.UnmapViewOfFile.argtypes = (ctypes.c_void_p,)
k32.CloseHandle.argtypes = (wt.HANDLE,)
k32.GetTickCount64.restype = ctypes.c_uint64
FILE_MAP_ALL_ACCESS = 0xF001F


def bundled_dll():
    return os.path.join(config.BASE, "native", "ac310cam.dll")


def _sha(path):
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return None


def installed():
    """The COM class is registered and points at an existing DLL."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"Software\Classes\CLSID\{CLSID}\InprocServer32", 0,
                            winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            path = winreg.QueryValueEx(k, None)[0]
        return os.path.exists(path)
    except OSError:
        return False


def needs_update():
    return installed() and os.path.exists(bundled_dll()) and _sha(bundled_dll()) != _sha(INSTALLED_DLL)


def supported():
    """Windows 11 (build 22000+) has the virtual camera API."""
    return sys.getwindowsversion().build >= 22000


# ---------------------------------------------------------------- install / uninstall (elevated)

def run_elevated(arg):
    """Start this app elevated with `arg`, wait, return its exit code (None if the user said no)."""
    class SEI(ctypes.Structure):
        _fields_ = [("cbSize", wt.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wt.HWND), ("lpVerb", wt.LPCWSTR),
                    ("lpFile", wt.LPCWSTR), ("lpParameters", wt.LPCWSTR), ("lpDirectory", wt.LPCWSTR),
                    ("nShow", ctypes.c_int), ("hInstApp", wt.HINSTANCE), ("lpIDList", ctypes.c_void_p),
                    ("lpClass", wt.LPCWSTR), ("hkeyClass", wt.HKEY), ("dwHotKey", wt.DWORD),
                    ("hIcon", wt.HANDLE), ("hProcess", wt.HANDLE)]
    cmd = config.exe_command(arg)
    exe = cmd[0].replace("pythonw.exe", "python.exe") if not getattr(sys, "frozen", False) else cmd[0]
    params = " ".join(f'"{a}"' for a in cmd[1:])
    sei = SEI(cbSize=ctypes.sizeof(SEI), fMask=0x40, lpVerb="runas", lpFile=exe, lpParameters=params, nShow=0)
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(sei)):
        return None                       # cancelled at the UAC prompt
    k32.WaitForSingleObject.argtypes = (wt.HANDLE, wt.DWORD)
    k32.WaitForSingleObject(sei.hProcess, 120000)
    code = wt.DWORD()
    k32.GetExitCodeProcess(sei.hProcess, ctypes.byref(code))
    k32.CloseHandle(sei.hProcess)
    return code.value


def _service(action):
    subprocess.run(["sc.exe", action, "FrameServer"], capture_output=True, creationflags=0x08000000)


def elevated_install():
    """Runs as admin: copy the DLL to Program Files, register it, create the camera."""
    src = bundled_dll()
    if not os.path.exists(src):
        return 2
    os.makedirs(INSTALL_DIR, exist_ok=True)
    try:
        shutil.copyfile(src, INSTALLED_DLL)
    except PermissionError:
        _service("stop")                  # the camera service has the old DLL loaded
        time.sleep(1.5)
        shutil.copyfile(src, INSTALLED_DLL)
        _service("start")
    dll = ctypes.WinDLL(INSTALLED_DLL)
    dll.AC310_Install.restype = ctypes.c_long
    hr = dll.AC310_Install()
    return 0 if hr >= 0 else 3


def elevated_uninstall():
    if not os.path.exists(INSTALLED_DLL):
        return 0
    dll = ctypes.WinDLL(INSTALLED_DLL)
    dll.AC310_Uninstall.restype = ctypes.c_long
    hr = dll.AC310_Uninstall()
    del dll
    _service("stop")
    time.sleep(1.0)
    try:
        shutil.rmtree(INSTALL_DIR, ignore_errors=True)
    finally:
        _service("start")
    return 0 if hr >= 0 else 3


def last_log(lines=12):
    try:
        with open(LOG, encoding="utf-8", errors="replace") as f:
            return f.read().splitlines()[-lines:]
    except OSError:
        return []


# ---------------------------------------------------------------- shared memory

class _Map:
    def __init__(self):
        self.handle = None
        self.base = None
        self.t_try = 0.0

    def open(self):
        if self.base:
            return True
        now = time.time()
        if now - self.t_try < 1.0:
            return False
        self.t_try = now
        for name in NAMES:
            h = k32.OpenFileMappingW(FILE_MAP_ALL_ACCESS, False, name)
            if h:
                base = k32.MapViewOfFile(h, FILE_MAP_ALL_ACCESS, 0, 0, MAP_BYTES)
                if base:
                    self.handle, self.base = h, base
                    return True
                k32.CloseHandle(h)
        return False

    def header(self):
        if not self.open():
            return None
        raw = ctypes.string_at(self.base, HEADER.size)
        v = HEADER.unpack(raw)
        if v[0] != MAGIC:
            return None
        keys = ("magic", "version", "maxBytes", "r0", "consumers", "reqWidth", "reqHeight", "reqFps",
                "consumerTick", "writerTick", "frameSeq", "frameWidth", "frameHeight", "frameSlot")
        return dict(zip(keys, v))

    def close(self):
        if self.base:
            k32.UnmapViewOfFile(self.base)
        if self.handle:
            k32.CloseHandle(self.handle)
        self.base = self.handle = None


_probe = _Map()


def consumer_active(max_age_ms=2500):
    """True while some app is pulling frames from AC310 Studio Camera. Cheap; used by the tray."""
    h = _probe.header()
    if not h:
        return False
    return h["consumers"] > 0 and (k32.GetTickCount64() - h["consumerTick"]) < max_age_ms


class Writer:
    """Feeds frames to the camera. consumer() says whether, and at what size, an app is watching."""

    def __init__(self):
        self.map = _Map()
        self.seq = 0
        self.frames = 0
        self._cons = None
        self._cons_t = 0.0

    def consumer(self):
        now = time.time()
        if now - self._cons_t < 0.25:
            return self._cons
        self._cons_t = now
        h = self.map.header()
        c = None
        if h and h["consumers"] > 0 and (k32.GetTickCount64() - h["consumerTick"]) < 2500:
            w, hh = h["reqWidth"], h["reqHeight"]
            if 16 <= w <= 1920 and 16 <= hh <= 1080:
                c = (w, hh)
        self._cons = c
        return c

    def send(self, bgr):
        import cv2
        import numpy as np
        if not self.map.base:
            return
        h, w = bgr.shape[:2]
        if w * h * 3 // 2 > SLOT_BYTES or w % 2 or h % 2:
            return
        cur = HEADER.unpack(ctypes.string_at(self.map.base, HEADER.size))
        slot = (cur[13] + 1) & 1 if cur[10] else 0
        i420 = cv2.cvtColor(bgr, cv2.COLOR_BGR2YUV_I420)
        dst = (ctypes.c_uint8 * (w * h * 3 // 2)).from_address(self.map.base + HEADER_BYTES + slot * SLOT_BYTES)
        out = np.frombuffer(dst, np.uint8)
        out[: w * h] = i420[:h].reshape(-1)
        u = i420[h:h + h // 4].reshape(h // 2, w // 2)
        v = i420[h + h // 4:].reshape(h // 2, w // 2)
        out[w * h:].reshape(h // 2, w)[:] = cv2.merge([u, v]).reshape(h // 2, w)
        # publish: size + slot first, then tick and sequence
        struct.pack_into("<III", (ctypes.c_uint8 * 12).from_address(self.map.base + 52), 0, w, h, slot)
        struct.pack_into("<q", (ctypes.c_uint8 * 8).from_address(self.map.base + 40), 0, k32.GetTickCount64())
        self.seq = cur[10] + 1
        struct.pack_into("<i", (ctypes.c_uint8 * 4).from_address(self.map.base + 48), 0, self.seq & 0x7FFFFFFF or 1)
        self.frames += 1

    def idle(self):
        pass

    def close(self):
        self.map.close()
