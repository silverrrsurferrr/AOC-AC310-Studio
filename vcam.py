"""Corrected-camera output through the OBS Virtual Camera driver.

OBS Studio installs a DirectShow camera ("OBS Virtual Camera") that shows whatever is
written into a shared-memory queue named OBSVirtualCamVideo. We write that queue
ourselves, so OBS itself never needs to run: Zoom, Discord, Chrome/Edge (Meet, Teams web),
Slack, OBS, Skype... pick "OBS Virtual Camera" and get the de-fisheyed picture.

Layout (obs-studio plugins/win-dshow/shared-memory-queue.c):
  header { u32 write_idx, read_idx, state; u32 offsets[3]; u32 type, cx, cy; u64 interval; u32 reserved[8] }
  3 frames, each: 32-byte frame header (u64 timestamp first) + NV12 image, 32-byte aligned.
"""
import ctypes
import os
import struct
import time
import winreg
from ctypes import wintypes as W


NAME = "OBSVirtualCamVideo"
STATE_INVALID, STATE_STARTING, STATE_READY, STATE_STOPPING = 0, 1, 2, 3
HEADER = struct.Struct("<3I3I3I4xQ8I")   # 80 bytes: MSVC pads before the u64 interval
FRAME_HEADER = 32
CLSID = "{A3FCE0F5-3493-419F-958A-ABA1250EC20B}"

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.CreateFileMappingW.restype = W.HANDLE
k32.CreateFileMappingW.argtypes = (W.HANDLE, W.LPVOID, W.DWORD, W.DWORD, W.DWORD, W.LPCWSTR)
k32.MapViewOfFile.restype = W.LPVOID
k32.MapViewOfFile.argtypes = (W.HANDLE, W.DWORD, W.DWORD, W.DWORD, ctypes.c_size_t)
k32.UnmapViewOfFile.argtypes = (W.LPVOID,)
k32.CloseHandle.argtypes = (W.HANDLE,)
k32.OpenFileMappingW.restype = W.HANDLE
k32.OpenFileMappingW.argtypes = (W.DWORD, W.BOOL, W.LPCWSTR)
INVALID_HANDLE = W.HANDLE(-1).value
FILE_MAP_ALL_ACCESS, PAGE_READWRITE = 0xF001F, 0x04
ERROR_ALREADY_EXISTS = 183


def _align(n, a=32):
    return (n + a - 1) & ~(a - 1)


def _np():
    import cv2
    import numpy as np
    return cv2, np


def installed():
    """Path of the OBS virtual camera module if the driver is registered."""
    for view in (winreg.KEY_WOW64_64KEY,):
        try:
            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, rf"CLSID\{CLSID}\InprocServer32", 0,
                                winreg.KEY_READ | view) as k:
                path = winreg.QueryValue(k, None)
                return path if os.path.exists(path) else None
        except OSError:
            pass
    return None


def busy():
    """True if something else (OBS itself, another feeder) already owns the queue."""
    h = k32.OpenFileMappingW(FILE_MAP_ALL_ACCESS, False, NAME)
    if h:
        k32.CloseHandle(h)
        return True
    return False


class VirtualCamera:
    def __init__(self, width, height, fps):
        self.w, self.h = int(width) & ~1, int(height) & ~1
        self.frame_size = self.w * self.h * 3 // 2
        off0 = _align(HEADER.size)
        off1 = _align(off0 + FRAME_HEADER + self.frame_size)
        off2 = _align(off1 + FRAME_HEADER + self.frame_size)
        self.size = _align(off2 + FRAME_HEADER + self.frame_size)
        self.offsets = (off0, off1, off2)
        self.handle = k32.CreateFileMappingW(INVALID_HANDLE, None, PAGE_READWRITE, 0, self.size, NAME)
        if not self.handle:
            raise OSError("could not create the virtual camera queue")
        if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
            k32.CloseHandle(self.handle)
            raise RuntimeError("OBS Virtual Camera is already in use (is OBS's own virtual camera running?)")
        self.ptr = k32.MapViewOfFile(self.handle, FILE_MAP_ALL_ACCESS, 0, 0, self.size)
        self.buf = (ctypes.c_ubyte * self.size).from_address(self.ptr)
        cv2, np = _np()
        self.mem = np.frombuffer(self.buf, dtype=np.uint8)
        self.interval = int(10_000_000 / max(1, fps))
        self.inc = 0
        self._header(0, 0, STATE_STARTING)
        self.ready = False

    def _header(self, write_idx, read_idx, state):
        HEADER.pack_into(self.buf, 0, write_idx, read_idx, state, *self.offsets, 0, self.w, self.h,
                         self.interval, *([0] * 8))

    def send(self, bgr):
        """Write one BGR frame (any size; resized to the output size)."""
        cv2, np = _np()
        if bgr.shape[1] != self.w or bgr.shape[0] != self.h:
            bgr = cv2.resize(bgr, (self.w, self.h), interpolation=cv2.INTER_AREA)
        i420 = cv2.cvtColor(bgr, cv2.COLOR_BGR2YUV_I420)
        ys = self.w * self.h
        q = ys // 4
        self.inc += 1
        off = self.offsets[self.inc % 3]
        base = off + FRAME_HEADER
        y = self.mem[base:base + ys].reshape(self.h, self.w)
        uv = self.mem[base + ys:base + self.frame_size].reshape(self.h // 2, self.w // 2, 2)
        flat = i420.reshape(-1)
        y[:] = i420[:self.h]
        cv2.merge([flat[ys:ys + q].reshape(self.h // 2, self.w // 2),
                   flat[ys + q:ys + 2 * q].reshape(self.h // 2, self.w // 2)], uv)
        struct.pack_into("<Q", self.buf, off, int(time.perf_counter() * 1e7))
        struct.pack_into("<II", self.buf, 0, self.inc, self.inc)
        if not self.ready:
            struct.pack_into("<I", self.buf, 8, STATE_READY)
            self.ready = True

    def close(self):
        if getattr(self, "ptr", None):
            struct.pack_into("<I", self.buf, 8, STATE_STOPPING)
            self.mem = self.buf = None
            k32.UnmapViewOfFile(self.ptr)
            k32.CloseHandle(self.handle)
            self.ptr = None

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass
