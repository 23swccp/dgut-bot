"""仅在独立 CLI 终端显示命令和作答，不将其放入日志或导出报告。"""

import json
import queue
import re
import threading
from typing import TextIO

from dgutbot.logs import redact


_SENSITIVE = re.compile(
    r"password|secret|cookie|authorization|token|apikey|account|username|userid|displayname|"
    r"greeting|headers|idempotencykey|url|drafts|comment|email|phone", re.I,
)
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def _public(value):
    if isinstance(value, dict):
        return {k: _public(v) for k, v in value.items() if not _SENSITIVE.search(k.replace("_", ""))}
    if isinstance(value, list):
        return [_public(item) for item in value[:8]] + ([f"…共 {len(value)} 项"] if len(value) > 8 else [])
    if isinstance(value, str):
        return redact(value)[:500]
    return value


def summary(value) -> str:
    text = json.dumps(_public(value), ensure_ascii=False, separators=(", ", ": "))
    return text if len(text) <= 1600 else text[:1600] + "…"


class ConsoleFeed:
    def __init__(self, stream: TextIO):
        self.stream = stream
        self.lines = queue.Queue(maxsize=1000)
        threading.Thread(target=self._write, daemon=True, name="cli-output").start()

    def show(self, text: str) -> None:
        try:
            self.lines.put_nowait(text)
        except queue.Full:
            pass  # 用户暂停终端滚动时，课件线程仍需正常运行。

    def _write(self) -> None:
        while True:
            text = self.lines.get()
            try:
                print(_CONTROL.sub("", text), file=self.stream, flush=True)
            except (OSError, ValueError):
                return

    def event(self, event: dict) -> None:
        self.show(redact(event["message"]))

    def request(self, tool: str, payload: dict, agent: bool) -> None:
        if tool != "logs":
            command = "call " + tool if agent else tool
            self.show(f"\n> dgutctl {command}" + (" " + summary(payload) if payload else ""))

    def response(self, envelope: dict) -> None:
        tool = envelope.get("tool")
        if not tool or tool == "logs" or "ok" not in envelope:
            return
        ok = envelope["ok"]
        data = envelope.get("result" if ok else "error")
        if ok and tool == "course.status" and isinstance(data, dict) and isinstance(data.get("status"), dict):
            status = data["status"]
            data = {key: status.get(key) for key in (
                "courseName", "page", "currentTask", "running", "completed", "connected", "stalled",
            )} | {"recovery": data.get("recovery")}
        self.show(f"< {tool} {'成功' if ok else '失败'}  {summary(data)}")

    def answers(self, values: list) -> None:
        def label(value):
            if isinstance(value, bool):
                return "正确" if value else "错误"
            if isinstance(value, list):
                return "、".join(map(str, value))
            return str(value)
        self.show("[课程 AI] 准备填写\n" + "\n".join(
            f"  {i}. {redact(label(value))}" for i, value in enumerate(values, 1)
        ))


feed: ConsoleFeed | None = None
