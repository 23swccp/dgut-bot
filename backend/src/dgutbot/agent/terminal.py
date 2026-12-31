"""本机终端命令白名单。参数在客户端和服务端使用同一份定义。"""

from dgutbot.agent.protocol import AgentError

COMMANDS = {
    "quit": ("quit", ""),
    "login": ("start_browser", ""),
    "load": ("load_session_and_courses", ""),
    "status": ("get_login_status", ""),
    "courses": ("refresh_courses", ""),
    "course.scan": ("start_course_scan", ""),
    "course.cancel": ("cancel_course_scan", ""),
    "course.list": ("get_course_scan_status", ""),
    "course.open": ("open_scanned_course", "itemId"),
    "course.start": ("start_course_helper", ""),
    "course.status": ("get_course_helper_status", ""),
    "course.stop": ("stop_course_helper", ""),
    "course.speed": ("set_course_speed", "rate"),
    "homework.scan": ("start_homework_scan", ""),
    "homework.status": ("get_homework_scan_status", ""),
    "homework.cancel": ("cancel_homework_scan", ""),
    "review.get": ("get_homework_review", "itemId"),
    "review.submit": ("submit_homework_reviews", "itemId"),
    "review.pending": ("get_pending_homework_review_candidates", ""),
    "export.list": ("get_courseware_export_catalog", ""),
    "export.start": ("start_courseware_export", "courseId"),
    "export.status": ("get_courseware_export_status", ""),
    "export.cancel": ("cancel_courseware_export", ""),
    "logs": ("get_log_events", ""),
}

HELP = """dgutctl 命令行
  serve                         Windows 弹出运行终端，关窗或 Ctrl+C 退出
  serve --foreground            在当前终端运行
  quit                          退出独立服务并清除续跑断点
  login / load / status         打开登录页 / 读取登录和课程 / 查看登录状态
  courses                       刷新课程
  course.scan [--force] / course.list     扫描课件 / 查看进度与条目
  course.open <itemId> [--quiz disabled|ai|agent]  打开指定课件并开始
  course.start [--quiz disabled|ai|agent]          从已打开的课件开始
  course.status / course.stop   查看刷课状态 / 停止刷课
  course.speed <倍速>           修改运行中的播放速度（1 至 16）
  homework.scan [--force] / homework.status  扫描作业 / 查看结果
  review.get <itemId> / review.submit <itemId> --input <含 drafts 数组的 JSON 文件>
  export.start <courseId>       导出指定课程
  logs [-f]                     显示最近 100 条原始消息，-f 持续跟随
  capabilities / call <tool> [--input <JSON 文件>]  原 Agent 接口
  --help [--json]               查看帮助，省略 --quiz 时沿用桌面设置
全部快捷命令
  """ + "  ".join(COMMANDS)


def validate(name, payload):
    if name not in COMMANDS:
        raise AgentError("TOOL_INPUT_INVALID", "未知终端命令")
    command, key = COMMANDS[name]
    fields = {key} if key else set()
    if name in {"course.start", "course.open"} and "quizMode" in payload:
        if payload["quizMode"] not in ("disabled", "agent", "ai"):
            raise AgentError("TOOL_INPUT_INVALID", "答题模式应为 disabled、ai 或 agent")
        fields.add("quizMode")
    if name in {"course.scan", "homework.scan"} and payload.get("force") is True:
        fields.add("force")
    if name == "course.speed":
        rate = payload.get("rate")
        if type(rate) not in (str, float, int):
            raise AgentError("TOOL_INPUT_INVALID", "倍速应为数字")
        try:
            payload["rate"] = float(rate)
        except (ValueError, OverflowError) as error:
            raise AgentError("TOOL_INPUT_INVALID", "倍速应为数字") from error
        if not 1 <= payload["rate"] <= 16:
            raise AgentError("TOOL_INPUT_INVALID", "倍速应为 1 到 16")
        key = ""
    if name == "review.submit":
        fields.add("drafts")
        if not isinstance(payload.get("drafts"), list) or not payload["drafts"]:
            raise AgentError("TOOL_INPUT_INVALID", "请提供非空互评草稿数组")
    if name == "logs" and "afterSeq" in payload:
        fields.add("afterSeq")
        if type(payload.get("afterSeq")) is not int or payload["afterSeq"] < 0:
            raise AgentError("TOOL_INPUT_INVALID", "日志游标无效")
    if fields != payload.keys() or (key and (not isinstance(payload[key], str) or not payload[key].strip())):
        raise AgentError("TOOL_INPUT_INVALID", f"{name} 参数有误，请查看 --help")
    return command
