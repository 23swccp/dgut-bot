import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from dgutbot.agent.runtime import load_runtime, runtime_path
from dgutbot.app import course_guard
from dgutbot.course.yxy_course import CourseController

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def guard(tmp_path, monkeypatch):
    ctl = CourseController(lambda *_: None)
    ctl._running = True
    ctl._active_config = SimpleNamespace(document_scroll_enabled=False)
    ctl._session_id = "s"
    ctl.status_snapshot = Mock(return_value={"running": True, "connected": True, "completed": False,
        "readOk": True, "state": {"page": "12"}, "page": {"id": "12"}})
    backend = SimpleNamespace(course_controller=ctl, user_id=5, course_scan=Mock(), config=Mock())
    backend.config.course_playback_rate = 12
    backend.course_scan.item.return_value = {"ocId": "course"}
    monkeypatch.setattr(course_guard, "backend", backend)
    g = course_guard.CourseGuard(tmp_path / "cli-course.json", threading.Event())
    g.track("lesson", "ai")
    return g


def test_progress_disconnect_and_dead_thread(guard):
    ctl = course_guard.backend.course_controller
    assert not guard.check()
    assert json.loads(guard.path.read_text())["page"] == "12"
    ctl.status_snapshot.return_value["connected"] = False
    assert not guard.check()
    guard.offline_since -= 46
    assert guard.check()
    ctl.status_snapshot.return_value["connected"] = True
    ctl._event_thread = threading.Thread()
    assert guard.check()
    ctl._event_thread = None
    guard.last_change -= 905
    assert guard.check()
    ctl._manual_quiz_session = "s"
    assert not guard.check()


def test_submission_interruption_waits_for_confirmation(guard):
    guard.before_submit("12")
    restored = course_guard.CourseGuard(guard.path, threading.Event())
    restored.load()
    restored.restore = Mock()
    assert not restored.check()
    assert restored.blocked
    restored.restore.assert_not_called()
    guard.on_event({"code": "QUIZ_SUBMITTED", "sessionId": "s"})
    assert not json.loads(guard.path.read_text())["pending"]
    guard.on_event({"code": "COURSE_COMPLETED", "sessionId": "s"})
    assert not guard.path.exists()


def test_internal_restart_keeps_pending_until_explicit_stop(guard):
    guard.before_submit("12")
    guard.restarting = True
    guard.on_stop()
    assert json.loads(guard.path.read_text())["pending"]
    guard.restarting = False
    guard.on_stop()
    assert not guard.path.exists()


def test_window_close_during_startup_discards_checkpoint(guard, monkeypatch):
    from contextlib import contextmanager
    from dgutbot.agent import supervisor

    @contextmanager
    def quit_early(request, stop):
        request.set()
        yield True

    monkeypatch.setattr(supervisor, "console_exit", quit_early)
    monkeypatch.setattr(supervisor, "checkpoint_path", lambda: guard.path)
    assert supervisor._supervise("unused") == 0
    assert not guard.path.exists()


def test_restoration_matches_account_and_item(guard, monkeypatch):
    guard.check()
    restored = course_guard.CourseGuard(guard.path, threading.Event())
    restored.load()
    b = course_guard.backend
    b._get_ws_url = Mock(return_value=None)
    b.start_browser = Mock()
    b.load_session_and_courses = Mock(return_value=True)
    b.start_course_scan = Mock()
    b.user_id = 6
    launch = Mock(return_value={"ok": True})
    monkeypatch.setattr(course_guard, "handle", launch)
    restored.check()
    launch.assert_not_called()
    b.user_id = 5
    restored.next_attempt = 0
    restored.check()
    assert launch.call_args.args == ("open_scanned_course", {"itemId": "lesson"})
    assert launch.call_args.kwargs["resume"]["page"] == "12"
    restored.clear()
    assert not restored.check() and not restored.path.exists()


def test_stop_during_relogin_prevents_open(guard, monkeypatch):
    guard.load()
    b = course_guard.backend
    b._get_ws_url = Mock(return_value="connected")
    b.load_session_and_courses = Mock(side_effect=lambda **kw: guard.clear() or True)
    b.start_course_scan = Mock()
    launch = Mock()
    monkeypatch.setattr(course_guard, "handle", launch)
    guard.check()
    launch.assert_not_called()
    assert not guard.path.exists()


def test_failed_save_does_not_arm_task(guard, monkeypatch):
    guard.clear()
    monkeypatch.setattr(Path, "replace", Mock(side_effect=OSError("disk full")))
    with pytest.raises(OSError):
        guard.track("lesson", "ai")
    assert guard.record is None


def test_targeted_resume_does_not_fall_back_to_another_page():
    ctl = CourseController(lambda *_: None)
    ctl.eval_js = Mock(return_value=None)
    assert ctl._return_to_course_start({"page": "1"}, "12") is None
    assert ctl.eval_js.call_args.args[0].endswith('("12")')


def test_supervisor_restarts_only_its_crashed_worker(tmp_path):
    env = dict(os.environ, YXY_DATA_DIR=str(tmp_path), PYTHONUTF8="1",
               PYTHONPATH=os.pathsep.join([str(ROOT / "backend/src"), str(ROOT)]))
    script = """
from dgutbot.app import yxy_mutex
from dgutbot.agent.supervisor import supervise
from uuid import uuid4
yxy_mutex.APP_MUTEX += str(uuid4())
raise SystemExit(supervise())
"""
    checkpoint = tmp_path / "cli-course.json"
    checkpoint.write_text(json.dumps(dict(item="demo", account="test", course="lesson", page="12",
                                          rate=1, mode="ai", pending=True)), encoding="utf-8")
    proc = subprocess.Popen([sys.executable, "-c", script], cwd=ROOT, env=env)
    def wait_instance(old=None):
        for _ in range(200):
            if proc.poll() is not None:
                pytest.fail("守护进程提前退出")
            if runtime_path(tmp_path).exists():
                info = load_runtime(tmp_path, verify_pid=False)
                if info.instance_id != old:
                    return info
            time.sleep(.1)
        pytest.fail("未等到服务启动")
    try:
        first = wait_instance()
        os.kill(first.pid, signal.SIGTERM)
        second = wait_instance(first.instance_id)
        assert second.pid != first.pid
        assert checkpoint.exists()
        result = subprocess.run([sys.executable, "dgutctl.py", "quit"], env=env, cwd=ROOT,
                                capture_output=True, timeout=10)
        assert json.loads(result.stdout)["ok"]
        assert proc.wait(timeout=18) == 0
        assert not runtime_path(tmp_path).exists()
        assert not checkpoint.exists()
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=8)
