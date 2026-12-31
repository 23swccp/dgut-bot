"""Windows 独立服务窗口和控制台退出事件。"""

from contextlib import contextmanager
import ctypes
from pathlib import Path
import subprocess
import sys
import threading
import time

from dgutbot.agent.protocol import AgentError
from dgutbot.agent.runtime import load_runtime, verify_runtime_health
from dgutbot.app.paths import checkpoint_path, is_frozen


def open_window() -> int:
    from dgutbot.app.yxy_mutex import app_mutex_exists

    if app_mutex_exists():
        print("已有服务正在运行，可直接调用 CLI。", file=sys.stderr)
        return 1
    command = [sys.executable]
    if not is_frozen():
        root = Path(__file__).resolve().parents[4]
        command.append(str(root / "dgutctl.py"))
    process = subprocess.Popen([*command, "serve", "--foreground"],
                               creationflags=subprocess.CREATE_NEW_CONSOLE)
    deadline = time.monotonic() + 20
    while process.poll() is None and time.monotonic() < deadline:
        try:
            info = load_runtime()
            verify_runtime_health(info)
        except AgentError:
            time.sleep(0.15)
            continue
        print(f"CLI 独立窗口已启动，端口 {info.port}。关闭窗口或按 Ctrl+C 退出。", file=sys.stderr)
        return 0
    print("CLI 未就绪，请检查独立窗口中的启动信息。", file=sys.stderr)
    return 1


@contextmanager
def console_exit(request: threading.Event, stop):
    """Windows 关闭窗口后只给处理函数几秒时间，必须在返回前处理断点。"""
    if sys.platform != "win32":
        yield
        return
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)
    register = kernel.SetConsoleCtrlHandler
    register.argtypes = [callback, wintypes.BOOL]
    register.restype = wintypes.BOOL
    done = threading.Event()

    @callback
    def handler(event):
        if event != 2:  # CTRL_CLOSE_EVENT。Ctrl+C 交给主线程的 SIGINT 处理。
            return False
        stop.set()
        request.set()
        if not done.wait(3):
            checkpoint_path().unlink(missing_ok=True)
        return True

    if not register(handler, True):
        print("无法监听关窗事件，请按 Ctrl+C 退出。", file=sys.stderr)
        yield
        return
    title = ctypes.create_unicode_buffer(32768)
    kernel.GetConsoleTitleW(title, len(title))
    try:
        kernel.SetConsoleTitleW("莞工小皮卡 · CLI 运行终端")
        yield
    finally:
        kernel.SetConsoleTitleW(title.value)
        done.set()
        register(handler, False)
