"""CLI 课件断点。只保存可复核的目录标识，不保存浏览器地址、登录信息或题目。"""

import json
import threading
import time
from pathlib import Path

from dgutbot.app.paths import checkpoint_path
from dgutbot.app.commands import AGENT_SERVICE, EVENT_BUFFER, backend, emit, handle


class CourseGuard:
    def __init__(self, path: Path, stop) -> None:
        self.path = path
        self.stop = stop
        self.lock = threading.RLock()
        self.record = None
        self.restoring = False
        self.last_change = time.monotonic()
        self.signature = None
        self.offline_since = None
        self.next_attempt = 0
        self.blocked = ""
        self.restarting = False

    def save(self, **updates) -> None:
        with self.lock:
            if not self.record or all(self.record.get(k) == v for k, v in updates.items()):
                return
            data = {**self.record, **updates}
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._write(data)

    def _write(self, data: dict) -> None:
        if self.stop.is_set():
            raise RuntimeError("CLI 正在退出，已停止保存断点")
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        tmp.replace(self.path)
        if self.stop.is_set():
            self.clear()
            return
        self.record = data

    def track(self, item_id: str, mode: str | None) -> None:
        with self.lock:
            if self.record:
                raise ValueError("已有课件任务，请先执行 course.stop")
            item = backend.course_scan.item(item_id)
            if not item or not backend.user_id:
                raise ValueError("请登录后重新扫描课件")
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._write(dict(item=item_id, account=str(backend.user_id), course=item["ocId"],
                             mode=mode or ("ai" if backend.config.course_quiz_auto_answer else "disabled"),
                             page="", rate=backend.config.course_playback_rate, pending=False))
            self.blocked = ""
            self.signature = self.offline_since = None
            self.last_change = time.monotonic()

    def on_stop(self) -> None:
        if not self.restarting:
            self.clear()

    def clear(self) -> None:
        with self.lock:
            self.path.unlink(missing_ok=True)
            self.record = None
            self.restoring = False
            self.blocked = ""

    def on_event(self, event: dict) -> None:
        if not self.record or self.restarting or event["sessionId"] != backend.course_controller._session_id:
            return
        code = event["code"]
        if code in {"CHAPTER_EXPIRED", "COURSE_COMPLETED"}:
            self.clear()
        elif code == "QUIZ_SUBMITTED":
            self.save(pending=False)
        elif code in {"PAGE_ENTERED", "PAGE_CHANGED"}:
            page = event["page"].get("id")
            if page and self.record and not self.record.get("pending"):
                self.save(page=str(page))

    def before_submit(self, page: str) -> None:
        self.save(page=str(page), pending=True)

    def load(self) -> None:
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if (not isinstance(data, dict) or not all(isinstance(data.get(k), str) and data[k]
                    for k in ("item", "account", "course")) or not isinstance(data.get("page"), str)
                    or data.get("mode") not in ("disabled", "ai", "agent")
                    or type(data.get("pending")) is not bool or not 1 <= float(data["rate"]) <= 16):
                raise ValueError("无效的课件断点")
        except (ValueError, KeyError, TypeError, OSError) as error:
            emit(str(error), "warn", module="course")
            return
        self.record = data
        self.restoring = True
        if data["pending"]:
            self.block("上次提交结果尚未确认，已暂停恢复，请核对后执行 course.stop 再启动。")

    def block(self, reason: str) -> None:
        if self.blocked != reason:
            emit(reason, "warn", module="course")
        self.blocked = reason

    def restore(self, record: dict) -> None:
        if not backend._get_ws_url():
            backend.start_browser("https://lms.dgut.edu.cn")
        if not backend.load_session_and_courses(wait_seconds=5, automatic=True):
            self.block("正在等待原账号登录，30 秒后再检查。")
            return
        if self.stop.is_set() or self.record is not record:
            return
        if str(backend.user_id) != record["account"]:
            self.block("当前账号与课件断点不符，已暂停恢复。")
            return
        backend.start_course_scan()
        for _ in range(60):
            if self.stop.is_set() or self.record is not record:
                return
            item = backend.course_scan.item(record["item"])
            if item:
                break
            if backend.course_scan_status()["state"] != "scanning":
                break
            self.stop.wait(0.5)
        if not item or item["ocId"] != record["course"]:
            self.block("未找到原课件，等待重新扫描。")
            return
        with self.lock:
            if self.stop.is_set() or self.record is not record or str(backend.user_id) != record["account"]:
                return
            self.blocked = ""
            self.restoring = False
            self.last_change = time.monotonic()
            emit("已核对账号和课件，正在恢复原学习页。", "info", module="course")
            result = handle("open_scanned_course", {"itemId": record["item"]},
                            quiz_mode=record["mode"], resume=record)
            if not result["ok"]:
                self.restoring = True
                self.block(result["error"])

    def check(self) -> str:
        record = self.record
        if not record:
            return ""
        now = time.monotonic()
        if self.restoring:
            if not record["pending"] and now >= self.next_attempt:
                self.next_attempt = now + 30
                self.restore(record)
            return ""
        controller = backend.course_controller
        if not controller._running:
            phase = backend.course_scan_status()["openPhase"]
            if phase == "auth_required":
                self.restoring = True
                self.next_attempt = now + 30
                return ""
            if phase in {"failed", "timeout"} or controller._course_completed_emitted:
                self.clear()
                return ""
            if now - self.last_change > (15 if phase in {"started", "idle"} else 300):
                return "课件工作线程已退出或长时间未能启动"
            return ""
        status = controller.status_snapshot()
        if status["completed"] or status.get("chapterExpired"):
            self.clear()
            return ""
        if not status["connected"] or not status["readOk"]:
            if self.offline_since is None:
                self.offline_since = now
                emit("课件连接中断，45 秒后尝试重开。关闭运行终端或按 Ctrl+C 退出 CLI。", "warn", module="course")
            return "课件连接持续中断" if now - self.offline_since >= 45 else ""
        self.offline_since = None
        page = status["page"]["id"]
        if page and not record["pending"]:
            self.save(page=str(page))
        if controller._manual_quiz_session or (status.get("dialogState") or {}).get("policy") == "blocked":
            self.last_change = now
            return ""
        threads = [controller._event_thread, controller._watchdog_thread, controller._recv_thread]
        if controller._active_config.document_scroll_enabled:
            threads.append(controller._document_scroll_thread)
        if any(t is not None and not t.is_alive() for t in threads):
            return "课件工作线程异常退出"
        signature = controller._progress_signature(status)
        if signature != self.signature:
            self.signature, self.last_change = signature, now
        if now - self.last_change > 900:
            if record["mode"] == "disabled" and status.get("quizUnfinished", 0) > 0:
                return ""
            return "课件连续 15 分钟没有实际进展"
        return ""


def install(stop) -> CourseGuard:
    guard = CourseGuard(checkpoint_path(), stop)
    guard.load()
    backend.course_controller.before_submit = guard.before_submit
    AGENT_SERVICE.on_stop = guard.on_stop
    EVENT_BUFFER.subscribe(guard.on_event)
    return guard
