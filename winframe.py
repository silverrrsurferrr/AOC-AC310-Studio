"""Native window behaviour for the borderless control window.

pywebview's frameless windows can't be resized and are dragged by JavaScript,
which bypasses Windows Snap. This gives the window a real sizing frame
(WS_THICKFRAME + maximize/minimize boxes) and hides it again in WM_NCCALCSIZE,
so Windows itself handles:
  * resizing from the edges and corners (the invisible borders outside the window);
  * drag-to-edge snapping, Snap Layouts, Win+Arrow keys and drag-to-restore;
  * maximize to the work area (taskbar stays visible).
Dragging the title bar starts the real system move loop (WM_NCLBUTTONDOWN, HTCAPTION).
"""
import ctypes
import os
from ctypes import wintypes as W

user32 = ctypes.WinDLL("user32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
GWL_STYLE, GWLP_WNDPROC = -16, -4
WS_THICKFRAME, WS_MAXIMIZEBOX, WS_MINIMIZEBOX, WS_SYSMENU = 0x40000, 0x10000, 0x20000, 0x80000
WM_NCCALCSIZE, WM_NCLBUTTONDOWN, WM_SYSCOMMAND = 0x0083, 0x00A1, 0x0112
HTCAPTION = 2
SC_MAXIMIZE, SC_RESTORE, SC_MINIMIZE = 0xF030, 0xF120, 0xF020
SWP_FRAMECHANGED, SWP_NOMOVE, SWP_NOSIZE, SWP_NOZORDER, SWP_NOACTIVATE = 0x20, 0x2, 0x1, 0x4, 0x10

user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.GetWindowLongPtrW.argtypes = (W.HWND, ctypes.c_int)
user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowLongPtrW.argtypes = (W.HWND, ctypes.c_int, ctypes.c_ssize_t)
user32.CallWindowProcW.restype = LRESULT
user32.CallWindowProcW.argtypes = (ctypes.c_ssize_t, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
user32.PostMessageW.argtypes = (W.HWND, W.UINT, W.WPARAM, W.LPARAM)
user32.SendMessageW.argtypes = (W.HWND, W.UINT, W.WPARAM, W.LPARAM)
user32.SendMessageW.restype = LRESULT
user32.FindWindowW.restype = W.HWND
user32.FindWindowW.argtypes = (W.LPCWSTR, W.LPCWSTR)
user32.GetWindowThreadProcessId.argtypes = (W.HWND, ctypes.POINTER(W.DWORD))
user32.IsZoomed.argtypes = (W.HWND,)
user32.SetWindowPos.argtypes = (W.HWND, W.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.UINT)


class MINMAXINFO(ctypes.Structure):
    _fields_ = [("ptReserved", W.POINT), ("ptMaxSize", W.POINT), ("ptMaxPosition", W.POINT),
                ("ptMinTrackSize", W.POINT), ("ptMaxTrackSize", W.POINT)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", W.DWORD), ("rcMonitor", W.RECT), ("rcWork", W.RECT), ("dwFlags", W.DWORD)]


user32.MonitorFromWindow.restype = W.HANDLE
user32.MonitorFromWindow.argtypes = (W.HWND, W.DWORD)
user32.GetMonitorInfoW.argtypes = (W.HANDLE, ctypes.POINTER(MONITORINFO))
WM_GETMINMAXINFO = 0x0024


def _pad():
    return user32.GetSystemMetrics(33) + user32.GetSystemMetrics(92)   # SM_CYFRAME + SM_CXPADDEDBORDER


class NCCALCSIZE_PARAMS(ctypes.Structure):
    _fields_ = [("rgrc", W.RECT * 3), ("lppos", ctypes.c_void_p)]


def fit(width, height, min_width=640, min_height=480):
    """Window size arguments for create_window that always fit the screen.

    The usable desktop can be smaller than the preferred size (small laptops, display
    scaling), which would put the window's edges and buttons out of reach.
    """
    wk = W.RECT()
    if user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(wk), 0):      # SPI_GETWORKAREA
        try:
            scale = user32.GetDpiForSystem() / 96 or 1
        except AttributeError:                                            # before Windows 10 1607
            scale = 1
        aw, ah = int((wk.right - wk.left) / scale), int((wk.bottom - wk.top) / scale)
        width, height = min(width, aw), min(height, ah)
        min_width, min_height = min(min_width, width), min(min_height, height)
    return {"width": width, "height": height, "min_size": (min_width, min_height)}


class Frame:
    def __init__(self, title):
        self.hwnd = None
        self._old = None
        self._proc = WNDPROC(self._wndproc)       # keep a reference for the life of the window
        self.title = title

    def attach(self):
        hwnd = user32.FindWindowW(None, self.title)
        pid = W.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not hwnd or pid.value != os.getpid():
            return False
        self.hwnd = hwnd
        style = user32.GetWindowLongPtrW(hwnd, GWL_STYLE)
        user32.SetWindowLongPtrW(hwnd, GWL_STYLE,
                                 style | WS_THICKFRAME | WS_MAXIMIZEBOX | WS_MINIMIZEBOX | WS_SYSMENU)
        self._old = user32.SetWindowLongPtrW(hwnd, GWLP_WNDPROC,
                                             ctypes.cast(self._proc, ctypes.c_void_p).value)
        try:   # Windows 11 rounded corners
            v = ctypes.c_int(2)
            dwmapi.DwmSetWindowAttribute(W.HWND(hwnd), 33, ctypes.byref(v), 4)
        except Exception:
            pass
        user32.SetWindowPos(hwnd, None, 0, 0, 0, 0,
                            SWP_FRAMECHANGED | SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE)
        return True

    def _wndproc(self, hwnd, msg, wp, lp):
        if msg == WM_NCCALCSIZE and wp:
            # Let Windows size the side/bottom sizing borders (invisible on Windows 10/11),
            # but give the top back to the page: no caption, no visible frame.
            p = ctypes.cast(lp, ctypes.POINTER(NCCALCSIZE_PARAMS)).contents
            top = p.rgrc[0].top
            r = user32.CallWindowProcW(self._old, hwnd, msg, wp, lp)
            p.rgrc[0].top = top
            if user32.IsZoomed(hwnd):
                # Maximized: content fills exactly the monitor's work area.
                mi = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
                if user32.GetMonitorInfoW(user32.MonitorFromWindow(hwnd, 2), ctypes.byref(mi)):
                    p.rgrc[0] = mi.rcWork
            return r
        if msg == WM_GETMINMAXINFO:
            # Maximize to the monitor's work area (keep the taskbar visible), frame hanging off-screen.
            r = user32.CallWindowProcW(self._old, hwnd, msg, wp, lp)
            mi = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
            if user32.GetMonitorInfoW(user32.MonitorFromWindow(hwnd, 2), ctypes.byref(mi)):
                m = ctypes.cast(lp, ctypes.POINTER(MINMAXINFO)).contents
                pad, wk, mn = _pad(), mi.rcWork, mi.rcMonitor
                m.ptMaxPosition = W.POINT(wk.left - mn.left - pad, wk.top - mn.top - pad)
                m.ptMaxSize = W.POINT(wk.right - wk.left + 2 * pad, wk.bottom - wk.top + 2 * pad)
                m.ptMaxTrackSize = W.POINT(max(m.ptMaxTrackSize.x, m.ptMaxSize.x), max(m.ptMaxTrackSize.y, m.ptMaxSize.y))
            return r
        return user32.CallWindowProcW(self._old, hwnd, msg, wp, lp)

    # ---- called from the page
    def drag_now(self):
        """Must run on the window's UI thread (it owns the mouse capture)."""
        if self.hwnd:
            user32.ReleaseCapture()
            user32.SendMessageW(self.hwnd, WM_NCLBUTTONDOWN, HTCAPTION, 0)

    def toggle_max(self):
        if self.hwnd:
            cmd = SC_RESTORE if user32.IsZoomed(self.hwnd) else SC_MAXIMIZE
            user32.PostMessageW(self.hwnd, WM_SYSCOMMAND, cmd, 0)

    def minimize(self):
        if self.hwnd:
            user32.PostMessageW(self.hwnd, WM_SYSCOMMAND, SC_MINIMIZE, 0)

    def is_max(self):
        return bool(self.hwnd and user32.IsZoomed(self.hwnd))
