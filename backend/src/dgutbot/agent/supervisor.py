"""独立 CLI 的前台守护进程。仅管理自己创建的服务进程。"""

import multiprocessing as mp
import signal
import sys
import threading
import time

from dgutbot.agent.hotkey import exit_hotkey
from dgutbot.app.paths import checkpoint_path


class StopFlag:
    """子进程可能在等待时被强杀，不能复用带锁的跨进程 Condition。"""

    def __init__(self, ctx):
        self.flag = ctx.RawValue("b", False)

    def set(self) -> None:
        self.flag.value = True

    def is_set(self) -> bool:
        return bool(self.flag.value)

    def wait(self, seconds: float) -> None:
        until = time.monotonic() + seconds
        while not self.is_set() and time.monotonic() < until:
            time.sleep(0.1)


def _worker(stop, pulse, ready, mutex) -> None:
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    from dgutbot.app import browser_launcher
    browser_launcher.APP_MUTEX = mutex
    raise SystemExit(browser_launcher.serve_terminal((stop, pulse, ready)))


def supervise() -> int:
    from dgutbot.app.yxy_mutex import APP_MUTEX, NamedMutex
    # 父进程跨重启持有应用锁，只有其拥有者可以在主动退出时删除断点。
    with NamedMutex(APP_MUTEX) as owner:
        if not owner.try_acquire():
            print("已有服务正在运行，可直接使用 CLI。", file=sys.stderr)
            return 1
        return _supervise(APP_MUTEX + ".worker")


def _supervise(worker_mutex: str) -> int:
    ctx = mp.get_context("spawn")
    quit_requested = threading.Event()
    stop = StopFlag(ctx)
    ready = ctx.RawValue("b", False)
    pulse = ctx.RawValue("d", 0)
    delay = 5
    previous = signal.signal(signal.SIGINT, lambda *_: quit_requested.set())
    with exit_hotkey(quit_requested) as registered:
        shortcut = "Ctrl+Alt+Shift+Q 全局退出" if registered else "全局快捷键不可用"
        print(f"{shortcut}，也可按 Ctrl+C 或使用 dgutctl quit。", file=sys.stderr, flush=True)
        try:
            while not stop.is_set() and not quit_requested.is_set():
                ready.value = False
                started = pulse.value = time.monotonic()
                child = ctx.Process(target=_worker, args=(stop, pulse, ready, worker_mutex))
                child.start()
                try:
                    while child.is_alive() and not stop.is_set() and not quit_requested.wait(0.5):
                        if time.monotonic() - pulse.value > 150:
                            print("服务心跳超时，正在重启。", file=sys.stderr)
                            break
                finally:
                    if quit_requested.is_set():
                        stop.set()
                    if stop.is_set():
                        child.join(12)
                    if child.is_alive():
                        child.kill()
                    child.join()
                if stop.is_set() or child.exitcode == 0:
                    return 0
                if not ready.value:
                    return 1
                if time.monotonic() - started >= 60:
                    delay = 5
                print(f"服务中断，{delay} 秒后重启。", file=sys.stderr, flush=True)
                quit_requested.wait(delay)
                delay = min(120, delay * 2)
        finally:
            signal.signal(signal.SIGINT, previous)
            if quit_requested.is_set() or stop.is_set():
                checkpoint_path().unlink(missing_ok=True)
    return 0
