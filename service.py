"""Tray helper: a few MB, no camera, no web engine, no OpenCV.

It only
  * shows the tray icon and menu (open, profiles, corrected camera, re-apply, quit);
  * notices the AC310 being plugged in, and the PC waking up, and re-applies the profile
    by running `app --apply` (a short-lived process: nothing heavy is ever loaded here);
  * starts/stops the headless corrected-camera feeder when the window is closed.
Everything else lives in the window process, which exits completely when you close it.
"""
import ctypes
import os
import subprocess
import sys
import threading
import time
from ctypes import wintypes as W

import config

user32 = ctypes.WinDLL("user32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
psapi = ctypes.WinDLL("psapi")

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)


def _sig(fn, res, *args):
    fn.restype, fn.argtypes = res, args


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", W.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", W.HINSTANCE), ("hIcon", W.HICON),
                ("hCursor", W.HANDLE), ("hbrBackground", W.HBRUSH), ("lpszMenuName", W.LPCWSTR),
                ("lpszClassName", W.LPCWSTR)]


class GUID(ctypes.Structure):
    _fields_ = [("Data1", W.DWORD), ("Data2", W.WORD), ("Data3", W.WORD), ("Data4", ctypes.c_ubyte * 8)]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [("cbSize", W.DWORD), ("hWnd", W.HWND), ("uID", W.UINT), ("uFlags", W.UINT),
                ("uCallbackMessage", W.UINT), ("hIcon", W.HICON), ("szTip", W.WCHAR * 128),
                ("dwState", W.DWORD), ("dwStateMask", W.DWORD), ("szInfo", W.WCHAR * 256),
                ("uVersion", W.UINT), ("szInfoTitle", W.WCHAR * 64), ("dwInfoFlags", W.DWORD),
                ("guidItem", GUID), ("hBalloonIcon", W.HICON)]


class DEV_BROADCAST_DEVICEINTERFACE_W(ctypes.Structure):
    _fields_ = [("dbcc_size", W.DWORD), ("dbcc_devicetype", W.DWORD), ("dbcc_reserved", W.DWORD),
                ("dbcc_classguid", GUID), ("dbcc_name", W.WCHAR * 1)]


class COPYDATASTRUCT(ctypes.Structure):
    _fields_ = [("dwData", ctypes.c_size_t), ("cbData", W.DWORD), ("lpData", ctypes.c_void_p)]


class POINT(ctypes.Structure):
    _fields_ = [("x", W.LONG), ("y", W.LONG)]


class MSG(ctypes.Structure):
    _fields_ = [("hwnd", W.HWND), ("message", W.UINT), ("wParam", W.WPARAM), ("lParam", W.LPARAM),
                ("time", W.DWORD), ("pt", POINT)]


_sig(user32.RegisterClassW, W.ATOM, ctypes.POINTER(WNDCLASSW))
_sig(user32.CreateWindowExW, W.HWND, W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, ctypes.c_int, ctypes.c_int,
     ctypes.c_int, ctypes.c_int, W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID)
_sig(user32.DefWindowProcW, LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
_sig(user32.GetMessageW, W.BOOL, ctypes.POINTER(MSG), W.HWND, W.UINT, W.UINT)
_sig(user32.TranslateMessage, W.BOOL, ctypes.POINTER(MSG))
_sig(user32.DispatchMessageW, LRESULT, ctypes.POINTER(MSG))
_sig(user32.PostMessageW, W.BOOL, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
_sig(user32.SendMessageW, LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
_sig(user32.FindWindowW, W.HWND, W.LPCWSTR, W.LPCWSTR)
_sig(user32.CreatePopupMenu, W.HMENU)
_sig(user32.AppendMenuW, W.BOOL, W.HMENU, W.UINT, ctypes.c_size_t, W.LPCWSTR)
_sig(user32.TrackPopupMenu, W.BOOL, W.HMENU, W.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.HWND, W.LPVOID)
_sig(user32.DestroyMenu, W.BOOL, W.HMENU)
_sig(user32.GetCursorPos, W.BOOL, ctypes.POINTER(POINT))
_sig(user32.SetForegroundWindow, W.BOOL, W.HWND)
_sig(user32.ShowWindow, W.BOOL, W.HWND, ctypes.c_int)
_sig(user32.IsIconic, W.BOOL, W.HWND)
_sig(user32.LoadImageW, W.HANDLE, W.HINSTANCE, W.LPCWSTR, W.UINT, ctypes.c_int, ctypes.c_int, W.UINT)
_sig(user32.RegisterWindowMessageW, W.UINT, W.LPCWSTR)
_sig(user32.RegisterDeviceNotificationW, W.HANDLE, W.HANDLE, W.LPVOID, W.DWORD)
_sig(user32.SetTimer, ctypes.c_size_t, W.HWND, ctypes.c_size_t, W.UINT, W.LPVOID)
_sig(user32.KillTimer, W.BOOL, W.HWND, ctypes.c_size_t)
_sig(user32.DestroyWindow, W.BOOL, W.HWND)
_sig(user32.PostQuitMessage, None, ctypes.c_int)
_sig(user32.GetSystemMetrics, ctypes.c_int, ctypes.c_int)
_sig(shell32.Shell_NotifyIconW, W.BOOL, W.DWORD, ctypes.POINTER(NOTIFYICONDATAW))
_sig(kernel32.GetModuleHandleW, W.HMODULE, W.LPCWSTR)
_sig(kernel32.CreateMutexW, W.HANDLE, W.LPVOID, W.BOOL, W.LPCWSTR)
_sig(kernel32.OpenMutexW, W.HANDLE, W.DWORD, W.BOOL, W.LPCWSTR)
_sig(kernel32.CloseHandle, W.BOOL, W.HANDLE)
_sig(kernel32.GetCurrentProcess, W.HANDLE)
_sig(kernel32.SetProcessInformation, W.BOOL, W.HANDLE, ctypes.c_int, W.LPVOID, W.DWORD)
_sig(psapi.EmptyWorkingSet, W.BOOL, W.HANDLE)

WM_DESTROY, WM_COMMAND, WM_TIMER, WM_USER = 0x0002, 0x0111, 0x0113, 0x0400
WM_COPYDATA, WM_DEVICECHANGE, WM_POWERBROADCAST = 0x004A, 0x0219, 0x0218
WM_LBUTTONUP, WM_RBUTTONUP, WM_LBUTTONDBLCLK, WM_CONTEXTMENU = 0x0202, 0x0205, 0x0203, 0x007B
NIN_SELECT = WM_USER
WM_TRAY = WM_USER + 1
NIM_ADD, NIM_MODIFY, NIM_DELETE, NIM_SETVERSION = 0, 1, 2, 4
NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_INFO, NIF_SHOWTIP = 1, 2, 4, 0x10, 0x80
MF_STRING, MF_SEPARATOR, MF_POPUP, MF_CHECKED, MF_GRAYED, MF_DEFAULT = 0, 0x800, 0x10, 0x8, 0x1, 0x1000
TPM_RIGHTBUTTON, TPM_RETURNCMD, TPM_NONOTIFY = 0x2, 0x100, 0x80
DBT_DEVICEARRIVAL, DBT_DEVTYP_DEVICEINTERFACE = 0x8000, 5
PBT_APMRESUMEAUTOMATIC = 0x12
MUTEX_TRAY, MUTEX_UI, MUTEX_VCAM = "Local\\AC310Studio.Tray", "Local\\AC310Studio.UI", "Local\\AC310Studio.VCam"
KSCATEGORY_CAPTURE = GUID(0x65E8773D, 0x8F56, 0x11D0, (ctypes.c_ubyte * 8)(0xA3, 0xB9, 0x00, 0xA0, 0xC9, 0x22, 0x31, 0x96))

ID_OPEN, ID_VCAM, ID_APPLY, ID_FOLDER, ID_PAUSE, ID_QUIT, ID_PROFILE = 1, 2, 3, 4, 5, 9, 100
TIMER_APPLY, TIMER_TRIM, TIMER_WATCH = 1, 2, 3


def mutex_exists(name):
    h = kernel32.OpenMutexW(0x00100000, False, name)   # SYNCHRONIZE
    if h:
        kernel32.CloseHandle(h)
        return True
    return False


def trim_memory():
    try:
        psapi.EmptyWorkingSet(kernel32.GetCurrentProcess())
    except Exception:
        pass


def efficiency_mode():
    """Windows 11 EcoQoS: the tray helper never wakes a performance core."""
    class PPT(ctypes.Structure):
        _fields_ = [("Version", W.ULONG), ("ControlMask", W.ULONG), ("StateMask", W.ULONG)]
    s = PPT(1, 1, 1)   # PROCESS_POWER_THROTTLING_EXECUTION_SPEED
    try:
        kernel32.SetProcessInformation(kernel32.GetCurrentProcess(), 4, ctypes.byref(s), ctypes.sizeof(s))
    except Exception:
        pass


def spawn(*args):
    flags = 0x08000000 | 0x00000200   # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
    try:
        return subprocess.Popen(config.exe_command(*args), creationflags=flags, close_fds=True,
                                cwd=config.BASE)
    except OSError:
        return None


def send_to_tray(cmd):
    """Used by the other processes: returns True if a tray helper took the command."""
    hwnd = user32.FindWindowW(config.SERVICE_CLASS, None)
    if not hwnd:
        return False
    data = ctypes.create_unicode_buffer(cmd)
    cds = COPYDATASTRUCT(0xAC310, ctypes.sizeof(data), ctypes.cast(data, ctypes.c_void_p))
    user32.SendMessageW(hwnd, WM_COPYDATA, 0, ctypes.addressof(cds))
    return True


def focus_ui():
    hwnd = user32.FindWindowW(None, config.UI_TITLE)
    if hwnd:
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)   # SW_RESTORE
        user32.SetForegroundWindow(hwnd)
        return True
    return False


class Tray:
    def __init__(self):
        self.hwnd = None
        self.icon = None
        self._proc = WNDPROC(self._wndproc)
        self.taskbar_created = user32.RegisterWindowMessageW("TaskbarCreated")

    # ---------------------------------------------------------------- lifecycle
    def run(self, open_ui, updated=False):
        self.mutex = kernel32.CreateMutexW(None, False, MUTEX_TRAY)
        if ctypes.get_last_error() == 183:      # already running: just forward the request
            if open_ui:
                send_to_tray("open")
            return
        efficiency_mode()
        hinst = kernel32.GetModuleHandleW(None)
        wc = WNDCLASSW(lpfnWndProc=self._proc, hInstance=hinst, lpszClassName=config.SERVICE_CLASS)
        user32.RegisterClassW(ctypes.byref(wc))
        self.hwnd = user32.CreateWindowExW(0, config.SERVICE_CLASS, config.SERVICE_CLASS, 0, 0, 0, 0, 0,
                                           None, None, hinst, None)
        ico = os.path.join(config.BASE, "ui", "icon.ico")
        self.icon = user32.LoadImageW(None, ico, 1, user32.GetSystemMetrics(49), user32.GetSystemMetrics(50), 0x10)
        self._tray_add()
        f = DEV_BROADCAST_DEVICEINTERFACE_W(ctypes.sizeof(DEV_BROADCAST_DEVICEINTERFACE_W), DBT_DEVTYP_DEVICEINTERFACE,
                                            0, KSCATEGORY_CAPTURE)
        user32.RegisterDeviceNotificationW(self.hwnd, ctypes.byref(f), 0)
        if open_ui:
            self.open_ui(*(["--after-update"] if updated else []))
        else:
            self._ensure_vcam()
        user32.SetTimer(self.hwnd, TIMER_TRIM, 20000, None)
        self._watch_cfg = (None, None)
        user32.SetTimer(self.hwnd, TIMER_WATCH, 1000, None)
        trim_memory()
        msg = MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    def _nid(self):
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd, nid.uID = self.hwnd, 1
        return nid

    def _tray_add(self):
        nid = self._nid()
        nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP | NIF_SHOWTIP
        nid.uCallbackMessage, nid.hIcon = WM_TRAY, self.icon
        nid.szTip = self._tip()
        shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))
        nid.uVersion = 4
        shell32.Shell_NotifyIconW(NIM_SETVERSION, ctypes.byref(nid))

    def _tip(self):
        cfg = config.load()
        tip = f"{config.APP_NAME} · {cfg['active']}"
        if cfg["vcam"]["enabled"]:
            tip += " · Corrected camera on"
        if cfg.get("paused"):
            tip += " · Paused"
        return tip[:127]

    def update_tip(self):
        nid = self._nid()
        nid.uFlags = NIF_TIP | NIF_SHOWTIP
        nid.szTip = self._tip()
        shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))

    def notify(self, text, title=config.APP_NAME):
        nid = self._nid()
        nid.uFlags = NIF_INFO
        nid.szInfo, nid.szInfoTitle, nid.dwInfoFlags = text[:255], title[:63], 0x20 | 0x10  # NIIF_LARGE_ICON|NOSOUND
        shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))

    # ---------------------------------------------------------------- actions
    def open_ui(self, *extra):
        if not focus_ui():
            spawn("--ui", *extra)

    def apply_soon(self, ms=1500):
        user32.SetTimer(self.hwnd, TIMER_APPLY, ms, None)

    def _ensure_vcam(self, cfg=None):
        """Start the headless feeder when something needs the corrected picture: an app opened
        AC310 Studio Camera, or the always-on OBS Virtual Camera output is enabled."""
        cfg = cfg or config.load()
        vc = cfg["vcam"]
        if not vc["enabled"] or mutex_exists(MUTEX_UI) or mutex_exists(MUTEX_VCAM):
            return
        import nativecam
        import vcam
        obs = vc.get("obs", False) and vc["keep_running"] and vcam.installed()
        if obs or (vc.get("native", True) and nativecam.consumer_active()):
            spawn("--vcam")

    def _watch(self):
        """Once a second: has an app just opened AC310 Studio Camera? (A few microseconds.)"""
        try:
            m = os.path.getmtime(config.CONFIG)
        except OSError:
            return
        if self._watch_cfg[0] != m:
            cfg = config.load()
            self._watch_cfg = (m, cfg["vcam"]["enabled"] and cfg["vcam"].get("native", True))
        if not self._watch_cfg[1] or mutex_exists(MUTEX_UI) or mutex_exists(MUTEX_VCAM):
            return
        import nativecam
        if nativecam.consumer_active():
            spawn("--vcam")

    def _menu(self):
        cfg = config.load()
        m = user32.CreatePopupMenu()
        user32.AppendMenuW(m, MF_STRING | MF_DEFAULT, ID_OPEN, "Open " + config.APP_NAME)
        user32.AppendMenuW(m, MF_SEPARATOR, 0, None)
        sub = user32.CreatePopupMenu()
        for i, p in enumerate(cfg["profiles"][:60]):
            user32.AppendMenuW(sub, MF_STRING | (MF_CHECKED if p["name"] == cfg["active"] else 0), ID_PROFILE + i,
                               p["name"])
        user32.AppendMenuW(m, MF_POPUP, sub, "Profile")
        user32.AppendMenuW(m, MF_STRING | (MF_CHECKED if cfg["vcam"]["enabled"] else 0), ID_VCAM,
                           "Corrected camera (no fisheye)")
        user32.AppendMenuW(m, MF_STRING | (MF_CHECKED if cfg.get("paused") else 0), ID_PAUSE,
                           "Pause camera (\u201cBe right back\u201d)")
        user32.AppendMenuW(m, MF_STRING, ID_APPLY, "Re-apply camera settings")
        user32.AppendMenuW(m, MF_STRING, ID_FOLDER, "Open captures folder")
        user32.AppendMenuW(m, MF_SEPARATOR, 0, None)
        user32.AppendMenuW(m, MF_STRING, ID_QUIT, "Quit")
        pt = POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        user32.SetForegroundWindow(self.hwnd)
        cmd = user32.TrackPopupMenu(m, TPM_RIGHTBUTTON | TPM_RETURNCMD | TPM_NONOTIFY, pt.x, pt.y, 0, self.hwnd, None)
        user32.DestroyMenu(m)
        if cmd:
            self._command(cmd, cfg)

    def _command(self, cmd, cfg):
        if cmd == ID_OPEN:
            self.open_ui()
        elif cmd == ID_APPLY:
            spawn("--apply")
        elif cmd == ID_FOLDER:
            os.makedirs(config.CAPTURES, exist_ok=True)
            os.startfile(config.CAPTURES)
        elif cmd == ID_VCAM:
            cfg["vcam"]["enabled"] = not cfg["vcam"]["enabled"]
            config.save(cfg)            # a running window / feeder picks this up from the file
            self._ensure_vcam(cfg)
            self.update_tip()
            self.notify("Corrected camera is on: pick “AC310 Studio Camera” in Zoom, Teams, Discord, Meet…"
                        if cfg["vcam"]["enabled"] else "Corrected camera is off")
        elif cmd == ID_PAUSE:
            cfg["paused"] = not cfg.get("paused")
            config.save(cfg)
            self.update_tip()
        elif cmd == ID_QUIT:
            user32.DestroyWindow(self.hwnd)
        elif cmd >= ID_PROFILE:
            i = cmd - ID_PROFILE
            if i < len(cfg["profiles"]):
                cfg["active"] = cfg["profiles"][i]["name"]
                config.save(cfg)
                if not mutex_exists(MUTEX_UI):
                    spawn("--apply")
                self.update_tip()

    # ---------------------------------------------------------------- window procedure
    def _wndproc(self, hwnd, msg, wp, lp):
        if msg == WM_TRAY:
            ev = lp & 0xFFFF
            if ev in (WM_LBUTTONUP, NIN_SELECT, WM_LBUTTONDBLCLK):
                self.open_ui()
            elif ev in (WM_RBUTTONUP, WM_CONTEXTMENU):
                self._menu()
            return 0
        if msg == WM_DEVICECHANGE and wp == DBT_DEVICEARRIVAL and lp:
            hdr = ctypes.cast(lp, ctypes.POINTER(DEV_BROADCAST_DEVICEINTERFACE_W)).contents
            if hdr.dbcc_devicetype == DBT_DEVTYP_DEVICEINTERFACE:
                name = ctypes.wstring_at(lp + DEV_BROADCAST_DEVICEINTERFACE_W.dbcc_name.offset).lower()
                if "vid_5843&pid_e819" in name or "ac310" in name:
                    self.apply_soon(1500)
            return 1
        if msg == WM_POWERBROADCAST and wp == PBT_APMRESUMEAUTOMATIC:
            self.apply_soon(4000)
            return 1
        if msg == WM_TIMER:
            if wp == TIMER_WATCH:
                self._watch()
                return 0
            if wp == TIMER_APPLY:
                user32.KillTimer(hwnd, TIMER_APPLY)
                if not mutex_exists(MUTEX_UI):      # the window applies its own changes live
                    spawn("--apply")
                self._ensure_vcam()
            trim_memory()
            return 0
        if msg == WM_COPYDATA:
            cds = ctypes.cast(lp, ctypes.POINTER(COPYDATASTRUCT)).contents
            if cds.dwData == 0xAC310:
                cmd = ctypes.wstring_at(cds.lpData)
                if cmd == "open":
                    self.open_ui()
                elif cmd == "tip":
                    self.update_tip()
                elif cmd == "ui-closed":
                    self._ensure_vcam()
                    trim_memory()
                elif cmd == "quit":
                    user32.PostMessageW(hwnd, 0x0010, 0, 0)
                elif cmd.startswith("notify:"):
                    self.notify(cmd[7:])
            return 1
        if msg == self.taskbar_created:
            self._tray_add()
            return 0
        if msg == WM_DESTROY:
            shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self._nid()))
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wp, lp)


def main(open_ui=True, updated=False):
    Tray().run(open_ui, updated)
