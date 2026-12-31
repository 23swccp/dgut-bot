from unittest.mock import Mock, patch

from dgutbot.course.yxy_course import CourseConfig, CourseController


def controller():
    c = CourseController(Mock())
    c._active_config = CourseConfig()
    c._running = True
    c._last_progress_at = 0
    c._emit_event = Mock()
    return c


def run_ticks(c, times):
    with patch("dgutbot.course.yxy_course.time.monotonic") as clock:
        ticks = iter(times)

        def advance(_):
            clock.return_value = next(ticks, None)
            return clock.return_value is None

        c._stop_event.wait = advance
        c._watchdog_loop()
    assert c._running and not c._stop_event.is_set()


def test_connection_retries_original_tab_after_third_failure_while_ai_waits():
    c = controller()
    c._active_config.quiz_mode = "ai"
    c._quiz_busy = True
    c._connection_lost.set()
    c.ws_url = "ws://localhost/devtools/page/original"
    c._enable_cdp = Mock()
    c._restore_script = Mock(return_value=True)
    with patch("dgutbot.course.yxy_course.create_connection",
               side_effect=[OSError(), OSError(), OSError(), Mock()]) as connect:
        run_ticks(c, [5, 10, 15, 20, 25, 40, 45])
    assert [call.args[0] for call in connect.call_args_list] == [c.ws_url] * 4
    assert not c._connection_lost.is_set() and not c._stall_active


def test_missing_identity_rejects_start_before_injection():
    c = CourseController(Mock())
    c.find_course_tab = Mock(return_value="ws://localhost/devtools/page/original")
    c.attach = Mock(return_value=True)
    c._read_course_identity = Mock(return_value="")
    c.inject_main_script = Mock()
    assert not c.start(CourseConfig(), current_page=True)
    c.inject_main_script.assert_not_called()


def test_reconnect_does_not_inject_into_repurposed_tab():
    c = controller()
    c._course_identity = "first"
    c._read_course_identity = Mock(return_value="second")
    c.inject_main_script = Mock()
    assert not c._restore_script()
    c.inject_main_script.assert_not_called()


def test_read_failure_recovers_without_media_progress():
    c = controller()
    ok = {"readOk": True, "state": {"page": "one"}}
    c._last_progress_signature = c._progress_signature(ok)
    c.status_snapshot = Mock(side_effect=[{"readOk": False, "readFailures": 3}] * 5 + [ok])
    c._restore_script = Mock()
    run_ticks(c, [5, 30, 55, 60, 85, 90])
    assert c._restore_script.call_count == 4
    assert not c._stall_active


def test_stalled_video_reloads_then_resets_backoff_on_playback():
    c = controller()
    status = {"readOk": True, "state": {"page": "one"}, "videos": [{"currentTime": 10}]}
    c.status_snapshot = Mock(side_effect=[status] * 6 + [dict(status, videos=[{"currentTime": 11}])])
    c.eval_js = Mock()
    c.action_executor.navigation_target = Mock(return_value=None)
    run_ticks(c, [5, 30, 55, 80, 85, 110, 115])
    assert ["recover(true)" in call.args[0] for call in c.eval_js.call_args_list] == [False, False, True, True]
    assert c._watchdog_recoveries == 0


def test_resource_reload_only_targets_failed_frame_and_checks_page():
    c = controller()
    c._quiz_busy_now = Mock(return_value=False)
    c._read_bootstrap_state = Mock(return_value={"page": "p"})
    item = {"id": "frame", "url": "https://docs.ulearning.cn/slides", "sessionId": "child"}
    error = {"resource": "r", "state": "slides-error"}
    c._cdp_eval = Mock(return_value={"result": {"value": error}})
    c._cdp_call = Mock()
    with patch("dgutbot.course.yxy_course.time.monotonic", side_effect=[0, 29, 30, 31, 60]):
        for _ in range(4):
            c._retry_slide_resource(item, ("p", "r"), None)
        c._read_bootstrap_state.return_value = {"page": "other"}
        c._retry_slide_resource(item, ("p", "r"), None)
    c._cdp_call.assert_called_once_with("Page.navigate", {"frameId": "frame", "url": item["url"]},
                                        timeout=5.0, session_id="child")
