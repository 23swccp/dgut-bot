"""复用桌面命令层，不向终端开放任意命令转发。"""

from dgutbot.agent.protocol import AgentError
from dgutbot.agent.terminal import validate
from dgutbot.agent.tasks import TERMINAL
from dgutbot.app.commands import AGENT_SERVICE, EVENT_BUFFER, handle
from dgutbot.logs import redact


def dispatch(name, payload):
    command = validate(name, payload)
    if name == "logs":
        return EVENT_BUFFER.terminal_lines(payload.get("afterSeq"))
    if name == "course.stop":
        return AGENT_SERVICE.stop_course()
    if name == "login":
        payload = {"url": "https://lms.dgut.edu.cn"}
    if name == "load":
        payload = {"waitSeconds": 5}
    quiz_mode = payload.pop("quizMode", None)
    result = handle(command, payload, quiz_mode=quiz_mode)
    if name in {"course.scan", "homework.scan"}:
        scan = result.get("scan") or result.get("homeworkScan") or {}
        if scan.get("state") == "auth_required":
            raise AgentError("AUTH_REQUIRED", "请先登录并执行 load")
    if not result.pop("ok"):
        raise AgentError("COMMAND_FAILED", redact(result.get("error") or f"{name} 未成功，请查看 logs"))
    if name in {"course.status", "course.list"} and AGENT_SERVICE.task_id:
        task = AGENT_SERVICE.tasks.get(AGENT_SERVICE.task_id)
        if task["state"] not in TERMINAL:
            result["agentTask"] = task
    return result
