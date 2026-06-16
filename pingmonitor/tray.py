from __future__ import annotations

import ctypes
import threading
import winreg
from ctypes import wintypes
from typing import Callable, Optional

user32 = ctypes.windll.user32
shell32 = ctypes.windll.shell32
kernel32 = ctypes.windll.kernel32

NIM_ADD = 0x00000000
NIM_MODIFY = 0x00000001
NIM_DELETE = 0x00000002
NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004
NIF_SHOWTIP = 0x00000080
WM_USER = 0x0400
WM_TRAY = WM_USER + 20
WM_DESTROY = 0x0002
WM_COMMAND = 0x0111
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205
ID_SHOW = 1001
ID_PAUSE = 1002
ID_EXIT = 1003

WS_OVERLAPPED = 0x00000000
CW_USEDEFAULT = 0x80000000


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uID", wintypes.UINT),
        ("uFlags", wintypes.UINT),
        ("uCallbackMessage", wintypes.UINT),
        ("hIcon", wintypes.HICON),
        ("szTip", wintypes.WCHAR * 128),
        ("dwState", wintypes.DWORD),
        ("dwStateMask", wintypes.DWORD),
        ("szInfo", wintypes.WCHAR * 256),
        ("uVersion", wintypes.UINT),
        ("szInfoTitle", wintypes.WCHAR * 64),
        ("dwInfoFlags", wintypes.DWORD),
        ("guidItem", ctypes.c_byte * 16),
        ("hBalloonIcon", wintypes.HICON),
    ]


WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_long, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


class TrayIcon:
    """Windows system tray via Shell_NotifyIcon (no extra dependencies)."""

    def __init__(
        self,
        on_show: Callable[[], None],
        on_pause_all: Callable[[], None],
        on_exit: Callable[[], None],
    ) -> None:
        self.on_show = on_show
        self.on_pause_all = on_pause_all
        self.on_exit = on_exit
        self._hwnd: Optional[int] = None
        self._nid = NOTIFYICONDATAW()
        self._thread: Optional[threading.Thread] = None
        self._running = threading.Event()
        self._proc = WNDPROC(self._wnd_proc)

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._running.set()
        self._thread = threading.Thread(target=self._message_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running.clear()
        if self._hwnd:
            ctypes.windll.user32.PostMessageW(self._hwnd, WM_DESTROY, 0, 0)

    def _message_loop(self) -> None:
        class_name = "PingMonitorTray_%d" % threading.get_ident()
        hinst = kernel32.GetModuleHandleW(None)

        wndclass = wintypes.WNDCLASSW()
        wndclass.lpfnWndProc = self._proc
        wndclass.hInstance = hinst
        wndclass.lpszClassName = class_name
        atom = user32.RegisterClassW(ctypes.byref(wndclass))

        self._hwnd = user32.CreateWindowExW(
            0,
            atom,
            "PingMonitorTray",
            WS_OVERLAPPED,
            0,
            0,
            0,
            0,
            None,
            None,
            hinst,
            None,
        )

        self._nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        self._nid.hWnd = self._hwnd
        self._nid.uID = 1
        self._nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP | NIF_SHOWTIP
        self._nid.uCallbackMessage = WM_TRAY
        self._nid.hIcon = user32.LoadIconW(None, ctypes.c_wchar_p(32516))  # IDI_APPLICATION
        self._nid.szTip = "Ping Monitor"
        shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(self._nid))

        msg = wintypes.MSG()
        while self._running.is_set() and user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

        shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self._nid))
        if self._hwnd:
            user32.DestroyWindow(self._hwnd)

    def _show_menu(self) -> None:
        menu = user32.CreatePopupMenu()
        user32.AppendMenuW(menu, 0, ID_SHOW, "Показати")
        user32.AppendMenuW(menu, 0, ID_PAUSE, "Пауза / відновити всі")
        user32.AppendMenuW(menu, 0, ID_EXIT, "Вихід")
        pt = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        user32.SetForegroundWindow(self._hwnd)
        cmd = user32.TrackPopupMenu(menu, 0x0100 | 0x0002, pt.x, pt.y, 0, self._hwnd, None)
        user32.PostMessageW(self._hwnd, 0, 0, 0)
        user32.DestroyMenu(menu)
        if cmd == ID_SHOW:
            self.on_show()
        elif cmd == ID_PAUSE:
            self.on_pause_all()
        elif cmd == ID_EXIT:
            self.on_exit()

    def _wnd_proc(self, hwnd, msg, wparam, lparam):
        if msg == WM_TRAY:
            if lparam == WM_LBUTTONDBLCLK:
                self.on_show()
            elif lparam == WM_RBUTTONUP:
                self._show_menu()
            return 0
        if msg == WM_COMMAND:
            if wparam == ID_SHOW:
                self.on_show()
            elif wparam == ID_PAUSE:
                self.on_pause_all()
            elif wparam == ID_EXIT:
                self.on_exit()
            return 0
        if msg == WM_DESTROY:
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)


def set_autostart(enabled: bool, app_name: str = "PingMonitor") -> None:
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            import sys

            exe = sys.executable if getattr(sys, "frozen", False) else f'"{sys.executable}" "{__file__}"'
            winreg.SetValueEx(key, app_name, 0, winreg.REG_SZ, exe)
        else:
            try:
                winreg.DeleteValue(key, app_name)
            except FileNotFoundError:
                pass
