"""独立终端服务的 Windows 全局退出快捷键。"""

from collections.abc import Iterator
from contextlib import contextmanager
import ctypes
import sys
import threading


class _WindowsHotkey:
    """注册与消息读取均在同一个线程执行。"""

    def __init__(self) -> None:
        from ctypes import wintypes

        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
        self._user32.RegisterHotKey.restype = wintypes.BOOL
        self._user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
        self._user32.UnregisterHotKey.restype = wintypes.BOOL
        self._user32.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND,
                                             wintypes.UINT, wintypes.UINT, wintypes.UINT]
        self._user32.PeekMessageW.restype = wintypes.BOOL
        self._message = wintypes.MSG()

    def register(self) -> bool:
        # Ctrl + Alt + Shift + Q，忽略按住按键产生的重复消息。
        return bool(self._user32.RegisterHotKey(None, 1, 0x0002 | 0x0001 | 0x0004 | 0x4000, 0x51))

    def pressed(self) -> bool:
        # 只读取本线程的 WM_HOTKEY，避免阻塞线程退出。
        while self._user32.PeekMessageW(ctypes.byref(self._message), None, 0x0312, 0x0312, 1):
            if self._message.wParam == 1:
                return True
        return False

    def unregister(self) -> None:
        self._user32.UnregisterHotKey(None, 1)


def _create_hotkey() -> _WindowsHotkey | None:
    return _WindowsHotkey() if sys.platform == "win32" else None


@contextmanager
def exit_hotkey(stop: threading.Event) -> Iterator[bool]:
    """在作用域内注册退出热键，返回是否注册成功。"""
    ready = threading.Event()
    finished = threading.Event()
    registered = False

    def listen() -> None:
        nonlocal registered
        hotkey = None
        try:
            hotkey = _create_hotkey()
            registered = hotkey is not None and hotkey.register()
            ready.set()
            if registered and hotkey is not None:
                while not finished.is_set():
                    if hotkey.pressed():
                        stop.set()
                        break
                    finished.wait(0.05)
        except OSError:
            # 系统无法提供热键时仍允许服务通过 Ctrl+C 退出。
            pass
        finally:
            try:
                if registered and hotkey is not None:
                    hotkey.unregister()
            finally:
                ready.set()

    thread = threading.Thread(target=listen, name="exit-hotkey", daemon=True)
    thread.start()
    ready.wait()
    try:
        yield registered
    finally:
        finished.set()
        thread.join()
