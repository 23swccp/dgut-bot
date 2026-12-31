from types import SimpleNamespace
from unittest.mock import Mock
import subprocess

from dgutbot.agent import console
from dgutbot.app import yxy_mutex
from dgutbot.app.console_feed import ConsoleFeed, summary


def test_new_console_launch_waits_for_service(monkeypatch):
    create = Mock(return_value=SimpleNamespace(poll=lambda: None))
    monkeypatch.setattr(yxy_mutex, "app_mutex_exists", lambda: False)
    monkeypatch.setattr(subprocess, "Popen", create)
    monkeypatch.setattr(subprocess, "CREATE_NEW_CONSOLE", 16, raising=False)
    monkeypatch.setattr(console, "load_runtime", lambda: SimpleNamespace(port=8765))
    monkeypatch.setattr(console, "verify_runtime_health", lambda info: None)
    assert console.open_window() == 0
    assert create.call_args.args[0][-2:] == ["serve", "--foreground"]
    assert create.call_args.kwargs["creationflags"] == 16
    create.return_value.poll = lambda: 1
    assert console.open_window() == 1
    monkeypatch.setattr(yxy_mutex, "app_mutex_exists", lambda: True)
    assert console.open_window() == 1
    assert create.call_count == 2


def test_terminal_displays_calls_answers_and_results_without_identity():
    feed = ConsoleFeed.__new__(ConsoleFeed)
    lines = []
    feed.show = lines.append
    feed.request("course.open", {"itemId": "demo", "quizMode": "ai"}, False)
    feed.response({"tool": "course.open", "ok": True, "result": {"scan": {"openPhase": "opening"}}})
    feed.answers([["A", "C"], True, False, ["示例"]])
    feed.request("quiz.submit_answers", {"answers": [{"value": "B"}]}, True)
    feed.response({"tool": "quiz.submit_answers", "ok": False, "error": {"message": "测试错误"}})
    feed.request("logs", {}, False)
    feed.response({"tool": "logs", "ok": True, "result": {"lines": ["不重复显示"]}})
    feed.response({"tool": "course.status"})
    assert len(lines) == 5
    feed.response({"tool": "course.status", "ok": True, "result": {"status": None}})
    assert "null" in lines[-1]
    assert "demo" in lines[0] and "opening" in lines[1]
    assert "A、C" in lines[2] and "正确" in lines[2] and "示例" in lines[2]
    assert "call quiz.submit_answers" in lines[3] and "测试错误" in lines[4]
    assert "private" not in summary({"login": {"accountName": "private", "userId": "private",
                                      "displayName": "private"}, "authToken": "private",
                                     "nested": [{"url": "private", "headers": "private"}]})


def test_console_close_signals_stop_and_restores_title(monkeypatch):
    import ctypes
    import sys
    import threading
    import pytest

    if sys.platform != "win32":
        pytest.skip("Windows 控制台事件")
    register = Mock(return_value=True)
    def read_title(buffer, size):
        buffer.value = "original"
        return len(buffer.value)
    kernel = SimpleNamespace(SetConsoleCtrlHandler=register, GetConsoleTitleW=read_title, SetConsoleTitleW=Mock())
    monkeypatch.setattr(ctypes, "WinDLL", lambda *_args, **_kwargs: kernel)
    request, stop = threading.Event(), threading.Event()
    with console.console_exit(request, stop):
        handler = register.call_args.args[0]
        assert not handler(0)
        assert not stop.is_set()
        close = threading.Thread(target=handler, args=(2,))
        close.start()
        assert request.wait(1) and stop.is_set()
    close.join(1)
    assert not close.is_alive()
    assert kernel.SetConsoleTitleW.call_args.args == ("original",)
    assert register.call_args.args == (handler, False)
    register.return_value = False
    with console.console_exit(request, stop):
        pass
