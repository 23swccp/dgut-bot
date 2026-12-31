import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from dgutbot.agent import cli
from dgutbot.agent.protocol import AgentError
from dgutbot.agent.runtime import load_runtime, runtime_path
from dgutbot.agent.service import AgentService
from dgutbot.app import commands, terminal

ROOT = Path(__file__).resolve().parents[2]


def test_isolated_terminal_service(tmp_path):
    env = dict(os.environ, YXY_DATA_DIR=str(tmp_path), PYTHONPATH=str(ROOT / "backend/src"), PYTHONUTF8="1")
    # 使用独立互斥锁，避免触碰用户正在运行的实例。
    script = """
from dgutbot.app import browser_launcher as app
from dgutbot.agent.cli import run
from uuid import uuid4
import sys, threading
app.APP_MUTEX += str(uuid4())
def stop():
    sys.stdin.readline()
    app.SHUTDOWN_EVENT.set()
threading.Thread(target=stop, daemon=True).start()
sys.exit(app.serve_terminal())
"""
    def invoke(*args):
        return subprocess.run([sys.executable, str(ROOT / "dgutctl.py"), *args], cwd=tmp_path,
                              env=env, capture_output=True, timeout=10, check=True).stdout

    assert "course.open" in json.loads(invoke("--help", "--json"))["commands"]
    proc = subprocess.Popen([sys.executable, "-c", script], env=env, cwd=ROOT, stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for _ in range(200):
            if runtime_path(tmp_path).exists() or proc.poll() is not None:
                break
            time.sleep(.05)
        info = load_runtime(tmp_path)
        assert json.loads(invoke("status"))["ok"]
        assert json.loads(invoke("capabilities"))["ok"]
        assert json.loads(invoke("course.status"))["ok"]
        invoke("logs").decode("utf-8")
        for endpoint, code in [("cli", 401), ("command", 404)]:
            with pytest.raises(HTTPError) as error:
                urlopen(Request(f"http://127.0.0.1:{info.port}/api/{endpoint}", data=b"{}"), timeout=2)
            assert error.value.code == code
    finally:
        try:
            proc.communicate(input=b"stop\n", timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            raise
    assert proc.returncode == 0
    assert not runtime_path(tmp_path).exists()


@pytest.mark.parametrize("args", [
    ["course.open"], ["course.open", "--quiz"], ["course.start", "--quiz", "fixed"],
    ["course.speed", "nan"], ["review.submit", "id"], ["course.stop", "extra"],
])
def test_invalid_shortcut_never_connects(args):
    assert cli.execute(args)[1] == 2


def test_course_modes_and_agent_task(monkeypatch):
    observed = []
    backend = commands.backend
    service = AgentService(backend, commands.EventBuffer())
    monkeypatch.setattr(commands, "AGENT_SERVICE", service)
    monkeypatch.setattr(backend.config, "course_quiz_auto_answer", False)
    monkeypatch.setattr(backend, "start_course_helper", lambda **kw: observed.append(kw) or True)
    for mode in ("disabled", "ai", "agent"):
        result = terminal.dispatch("course.start", {"quizMode": mode})
        assert observed[-1]["quiz_mode"] == mode
    assert observed[1]["ai_provider"]
    assert observed[2]["agent_provider"]
    assert result["task"]["state"] == "running"
    assert backend.reserve_course_start("test")
    backend.release_course_start("test")
    assert not backend.config.course_quiz_auto_answer


def test_open_passes_mode_to_callback(monkeypatch):
    backend = commands.backend
    ready = threading.Event()
    seen = []
    monkeypatch.setattr(backend, "course_scan_status", lambda: {})
    monkeypatch.setattr(backend, "course_helper_status", lambda: {})
    monkeypatch.setattr(backend.course_scan, "set_open_state", lambda *a, **kw: None)
    monkeypatch.setattr(backend, "start_course_helper", lambda **kw: seen.append(kw) or True)

    def auto_open(item, start, **kw):
        seen.append(item)
        if start():
            ready.set()
    monkeypatch.setattr(backend, "auto_open_course", auto_open)
    terminal.dispatch("course.open", {"itemId": "demo", "quizMode": "disabled"})
    assert ready.wait(2)
    assert seen == ["demo", {"quiz_mode": "disabled"}]
    with pytest.raises(AgentError):
        terminal.dispatch("update_settings", {})


def test_log_tail_then_incremental_and_restart(monkeypatch, capsysbinary):
    events = commands.EventBuffer()
    for i in range(110):
        events.emit_event("TEST", "info", "app", str(i))
    assert events.terminal_lines(None)["lines"] == list(map(str, range(10, 110)))
    first = events.terminal_lines(0)
    assert first["hasMore"] and first["cursor"] == 100
    assert first["lines"] + events.terminal_lines(first["cursor"])["lines"] == list(map(str, range(110)))
    assert not events.terminal_lines(110)["lines"]
    instances = iter(["one", "one", "two"])
    monkeypatch.setattr(cli, "load_runtime", lambda: SimpleNamespace(instance_id=next(instances)))
    monkeypatch.setattr(cli.time, "sleep", lambda _: None)
    payloads = []

    def request(info, action, tool, payload, req):
        payloads.append(payload)
        if len(payloads) == 2:
            raise cli.CliFailure("SERVICE_UNREACHABLE", "offline", 3)
        return {"ok": True, "result": {"lines": [info.instance_id], "cursor": 7}}
    monkeypatch.setattr(cli, "_request", request)
    with pytest.raises(StopIteration):
        cli.run(["logs", "-f"])
    assert payloads == [{}, {"afterSeq": 7}, {}]
    assert capsysbinary.readouterr().out == b"one\ntwo\n"


def test_shortcut_arguments_and_stop(tmp_path, monkeypatch):
    for name in ("course.scan", "homework.scan"):
        assert cli._terminal_input(name, ["--force"]) == {"force": True}
    assert cli._terminal_input("course.speed", ["2.5"]) == {"rate": 2.5}
    path = tmp_path / "draft.json"
    path.write_text('{"drafts":[{"key":"demo"}]}', encoding="utf-8")
    assert cli._terminal_input("review.submit", ["item", "--input", str(path)]) == {
        "itemId": "item", "drafts": [{"key": "demo"}],
    }
    path.write_text("[]", encoding="utf-8")
    assert cli.execute(["review.submit", "item", "--input", str(path)])[1] == 2
    monkeypatch.setattr(terminal.AGENT_SERVICE, "stop_course", lambda: {"stopped": True})
    assert terminal.dispatch("course.stop", {})["stopped"]


def test_inline_with_course_lock_and_real_reservation(monkeypatch):
    backend = commands.backend
    service = AgentService(backend, commands.EventBuffer())
    monkeypatch.setattr(commands, "AGENT_SERVICE", service)
    controller = SimpleNamespace(_running=False, start=lambda config: config.quiz_mode == "agent")
    monkeypatch.setattr(backend, "_course_controller", controller)
    with backend._course_operation_lock:
        result = terminal.dispatch("course.start", {"quizMode": "agent"})
        assert controller._agent_answer_provider
        assert result["task"]["state"] == "running"
        assert not backend._course_reservation
