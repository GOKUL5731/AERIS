from unittest.mock import patch
import pytest

from nexora_os import edge_agent


@pytest.fixture(autouse=True)
def isolated_runtime(tmp_path, monkeypatch):
    monkeypatch.setattr(edge_agent, "RUNTIME_DIRECTORY", tmp_path)
    monkeypatch.setattr(edge_agent, "open_self_repair_prompt", lambda *args: None)


def fake_observation(label="test"):
    return {
        "ok": True,
        "label": label,
        "screen": {"ok": True, "hash": f"{label}-hash"},
        "cursor": {"ok": True, "x": 10, "y": 20},
        "active_window": {"ok": True, "process": "test", "title": "Test"},
    }


@pytest.mark.parametrize("case,verified,clicked", [
    ("new_control", True, True), ("already_visible", False, False),
    ("incomplete_baseline", False, False), ("duplicate_result", False, True),
    ("wrong_process", False, True), ("missing_result", False, True),
    ("incomplete_result", False, True), ("appeared_before_click", False, False),
])
def test_ocr_click_requires_independent_same_window_semantic_result(case, verified, clicked):
    snapshot = {"ok": True, "native_handle": 20, "pid": 1, "process_started": 10,
                "process": "widget", "title": "Widget", "left": 0, "top": 0, "right": 800, "bottom": 600}
    selected = {"name": "Tools", "source": "ocr", "score": 1000, "expect_visible": "Tool options",
                "left": 10, "top": 10, "right": 60, "bottom": 40}
    expected = {"name": "Tool options"}
    baseline = {"ok": True, "truncated": case == "incomplete_baseline",
                "controls": [expected] if case == "already_visible" else []}
    pre_click = {"ok": True, "truncated": False, "controls": [expected] if case == "appeared_before_click" else []}
    after = {"ok": True, "truncated": case == "incomplete_result",
             "controls": [] if case == "missing_result" else [expected, expected] if case == "duplicate_result" else [expected]}
    after_window = {**snapshot, "pid": 2} if case == "wrong_process" else snapshot
    sent = []
    def click(x, y, pre_click_check):
        if not pre_click_check():
            return {"ok": False, "input_sent": False}
        sent.append((x, y))
        return {"ok": True, "input_sent": True}
    with patch.object(edge_agent, "observe_desktop", side_effect=fake_observation), \
         patch.object(edge_agent, "focus_window", return_value={"ok": True}), \
         patch.object(edge_agent, "active_window_snapshot", return_value=snapshot), \
         patch.object(edge_agent, "window_snapshot", side_effect=[snapshot, after_window]), \
         patch.object(edge_agent, "_safe_perceive_window", return_value=({"ok": True}, None)), \
         patch.object(edge_agent, "visible_controls_with_bounds", side_effect=[baseline, pre_click, after]), \
         patch.object(edge_agent, "_rank_grounded_candidates", return_value=[selected]), \
         patch.object(edge_agent, "_ocr_target_is_current", return_value=True), \
         patch.object(edge_agent, "click_mouse", side_effect=click), \
         patch.object(edge_agent.time, "sleep"):
        result = edge_agent.visual_autonomous_action("click Tools", "widget")
    assert result["ok"] is verified
    assert result["verification"]["verified"] is verified
    assert bool(sent) is clicked
    if verified:
        assert result["verification"]["method"] == "ocr_bounds_click_uia_postcondition"


@pytest.mark.parametrize("cursor,guard", [({"ok": True, "x": 0, "y": 0}, True),
                                        ({"ok": True, "x": 100, "y": 200}, False)])
def test_click_checks_arrival_and_target_before_dispatch(cursor, guard):
    with patch.object(edge_agent, "ensure_cursor_marker", return_value={}), \
         patch.object(edge_agent, "_set_cursor_position", return_value=True), \
         patch.object(edge_agent, "cursor_position", return_value=cursor), \
         patch.object(edge_agent.time, "sleep"), \
         patch.object(edge_agent, "_send_left_click") as send:
        result = edge_agent.click_mouse(100, 200, pre_click_check=lambda: guard)
    send.assert_not_called()
    assert result["input_sent"] is False


def test_move_reports_real_before_and_after_cursor_coordinates():
    positions = iter([
        {"ok": True, "x": 10, "y": 20},
        {"ok": True, "x": 300, "y": 400},
    ])
    with patch.object(edge_agent, "ensure_cursor_marker", return_value={"ok": True}), \
         patch.object(edge_agent, "cursor_position", side_effect=lambda: next(positions)), \
         patch.object(edge_agent, "_set_cursor_position", return_value=True), \
         patch.object(edge_agent.time, "sleep"):
        result = edge_agent.move_mouse(300, 400)

    assert result["verification"]["verified"] is True
    assert result["cursor_before"] == {"ok": True, "x": 10, "y": 20}
    assert result["cursor_after"] == {"ok": True, "x": 300, "y": 400}


@pytest.mark.parametrize("changed", ["pid", "process_started", "native_handle", "left"])
def test_ocr_guard_rejects_changed_window_before_recapture(changed):
    before = {"ok": True, "pid": 1, "process_started": 10, "native_handle": 20,
              "left": 0, "top": 0, "right": 800, "bottom": 600}
    after = {**before, changed: before[changed] + 1}
    with patch.object(edge_agent, "active_window_snapshot", return_value=after), \
         patch.object(edge_agent, "_safe_perceive_window") as capture:
        assert edge_agent._ocr_target_is_current(before, {"name": "File"}) is False
    capture.assert_not_called()


def test_ocr_guard_requires_same_text_bounds_and_final_window():
    window = {"ok": True, "pid": 1, "process_started": 10, "native_handle": 20,
              "left": 0, "top": 0, "right": 800, "bottom": 600}
    target = {"name": "File", "left": 20, "top": 30, "right": 50, "bottom": 60}
    for observed, expected in [(target, True), ({**target, "left": 25}, False), ({**target, "name": "Delete"}, False)]:
        with patch.object(edge_agent, "active_window_snapshot", return_value=window), \
             patch.object(edge_agent, "_safe_perceive_window", return_value=({"ok": True, "ocr": {"elements": [observed]}}, None)):
            assert edge_agent._ocr_target_is_current(window, target) is expected


def test_failed_focus_never_types():
    with patch.object(edge_agent, "focus_window", return_value={"ok": False}), \
         patch.object(edge_agent, "run_powershell") as shell:
        result = edge_agent.type_text("private content", "missing")
    shell.assert_not_called()
    assert not result["ok"]
    assert "no text was sent" in result["verification"]["reason"]


def test_typing_requires_target():
    with patch.object(edge_agent, "run_powershell") as shell:
        result = edge_agent.type_text("private content")
    shell.assert_not_called()
    assert not result["ok"]


@pytest.mark.parametrize("expression,expected", [("40+80", 120.0), ("67+85/7", 79.14285714285714), ("(7-2)*3", 15.0)])
def test_calculator_expression_expectation_is_limited_to_safe_arithmetic(expression, expected):
    assert edge_agent._calculator_value(expression) == pytest.approx(expected)


def test_calculator_button_expression_preserves_operator_precedence():
    assert edge_agent._calculator_button_expression("67+85/7") == "(67+(85/7))"


def test_calculator_basic_mode_uses_verified_precedence_stages():
    assert edge_agent._calculator_button_segments("67+85/7", False) == [
        ("85/7", pytest.approx(12.142857142857142)),
        ("67+12.1428571428571", pytest.approx(79.14285714285714)),
    ]


@pytest.mark.parametrize("expression", ["1/0", "__import__('os').system('calc')", "2**8", "abc", ""])
def test_calculator_expression_rejects_unsafe_or_unsupported_syntax(expression):
    with pytest.raises(ValueError):
        edge_agent._calculator_value(expression)


def test_desktop_observation_reads_foreground_without_starting_marker():
    calls = []
    window = {"ok": True, "native_handle": 42, "process": "notepad", "title": "Untitled - Notepad"}
    with patch.object(edge_agent, "active_window_snapshot", side_effect=lambda: calls.append("active") or window), \
         patch.object(edge_agent, "screen_fingerprint", side_effect=lambda: calls.append("screen") or {"ok": True}), \
         patch.object(edge_agent, "cursor_position", side_effect=lambda: calls.append("cursor") or {"ok": True, "x": 1, "y": 2}), \
         patch.object(edge_agent, "cursor_marker_status", side_effect=lambda: calls.append("marker_status") or {"ok": True, "status": "inactive"}), \
         patch.object(edge_agent, "ensure_cursor_marker") as start_marker:
        result = edge_agent.observe_desktop("foreground-order")

    assert result["active_window"] == window
    start_marker.assert_not_called()
    assert calls.index("active") < calls.index("marker_status")


def test_new_document_requires_verified_notepad_focus():
    with patch.object(edge_agent, "focus_window", return_value={"ok": False}), \
         patch.object(edge_agent, "run_powershell") as shell:
        result = edge_agent.new_notepad_document()
    shell.assert_not_called()
    assert not result["ok"]
    assert result["action"] == "document.new"


def test_open_application_binds_new_window_when_old_window_exists():
    old = {"native_handle": 10, "name": "Old - Notepad"}
    new = {"native_handle": 20, "name": "Untitled - Notepad"}
    with patch.object(edge_agent, "discover_application", return_value={"best": {"path": "notepad.exe"}}), \
         patch.object(edge_agent, "visible_window_candidates", side_effect=[[old], [old, new]]), \
         patch.object(edge_agent.subprocess, "Popen"), \
         patch.object(edge_agent.time, "sleep"), \
         patch.object(edge_agent, "process_exists", return_value=True), \
         patch.object(edge_agent, "focus_window", return_value={"ok": True, "verification": {"verified": True}}) as focus:
        result = edge_agent.open_application("notepad")
    assert result["ok"]
    assert result["window_handle"] == 20
    focus.assert_called_once_with("notepad", 20)


def test_open_application_fails_when_multiple_windows_remain_ambiguous():
    windows = [{"native_handle": 10, "name": "One - Notepad"},
               {"native_handle": 20, "name": "Two - Notepad"}]
    with patch.object(edge_agent, "discover_application", return_value={"best": {"path": "notepad.exe"}}), \
         patch.object(edge_agent, "visible_window_candidates", return_value=windows), \
         patch.object(edge_agent.subprocess, "Popen"), \
         patch.object(edge_agent.time, "sleep"), \
         patch.object(edge_agent, "process_exists", return_value=True), \
         patch.object(edge_agent, "focus_window") as focus:
        result = edge_agent.open_application("notepad")
    assert not result["ok"]
    focus.assert_not_called()


def test_empty_and_malformed_tasks_do_not_succeed():
    with patch.object(edge_agent, "observe_desktop", side_effect=fake_observation), \
         patch.object(edge_agent, "append_experience"):
        for actions in ([], [None], ["open"]):
            result = edge_agent.execute_task({"actions": actions})
            assert result["status"] == "FAILED"
            assert result["verification"]["verified"] is False


def test_failed_launch_prevents_typing_in_unrelated_window():
    with patch.object(edge_agent, "open_application", return_value={"ok": False}), \
         patch.object(edge_agent, "open_self_repair_prompt"), \
         patch.object(edge_agent, "type_text") as typing, \
         patch.object(edge_agent, "observe_desktop", side_effect=fake_observation), \
         patch.object(edge_agent, "append_experience"):
        result = edge_agent.execute_task({"actions": [
            {"type": "application.open", "target": "missing"},
            {"type": "keyboard.type", "text": "private content"},
        ]})
    typing.assert_not_called()
    assert result["status"] == "FAILED"


def test_missing_cloud_preflight_never_opens_app_or_types():
    with patch.object(edge_agent, "get_json", side_effect=RuntimeError("Expected JSON from cloud API")), \
         patch.object(edge_agent, "open_application") as launch, \
         patch.object(edge_agent, "type_text") as typing, \
         patch.object(edge_agent, "observe_desktop", side_effect=fake_observation), \
         patch.object(edge_agent, "append_experience"):
        result = edge_agent.execute_task({
            "_cloud_url": "https://example.test",
            "actions": [
                {"type": "application.open", "target": "notepad"},
                {"type": "keyboard.type", "text": "hi", "target": "notepad"},
            ],
        })
    launch.assert_not_called()
    typing.assert_not_called()
    assert result["status"] == "FAILED"
    assert result["results"][0]["action"] == "security.preflight"
    assert result["verification"]["verified"] is False


def test_malformed_cloud_preflight_never_opens_app():
    with patch.object(edge_agent, "get_json", return_value={"ok": True, "clients": 3}), \
         patch.object(edge_agent, "open_application") as launch, \
         patch.object(edge_agent, "observe_desktop", side_effect=fake_observation), \
         patch.object(edge_agent, "append_experience"):
        result = edge_agent.execute_task({
            "_cloud_url": "https://example.test",
            "actions": [{"type": "application.open", "target": "notepad"}],
        })
    launch.assert_not_called()
    assert result["status"] == "FAILED"
    assert "unavailable or malformed" in result["results"][0]["verification"]["reason"]


def test_visual_profile_selection_dispatches_without_center_click():
    with patch.object(edge_agent, "select_first_profile", return_value={"ok": True, "verification": {"verified": True}}), \
         patch.object(edge_agent, "click_window_center") as center_click, \
         patch.object(edge_agent, "observe_desktop", side_effect=fake_observation), \
         patch.object(edge_agent, "append_experience"):
        result = edge_agent.execute_task({"actions": [
            {"type": "visual.select_first_profile", "target": "chrome", "ordinal": 1},
        ]})
    center_click.assert_not_called()
    assert result["status"] == "SUCCESS"


def test_profile_picker_must_be_observed_before_clicking():
    with patch.object(edge_agent, "focus_window", return_value={"ok": True}), \
         patch.object(edge_agent, "visible_window_candidates", return_value=[]), \
         patch.object(edge_agent, "window_snapshot", return_value={"ok": True, "left": 0, "top": 0, "right": 1200, "bottom": 900}), \
         patch.object(edge_agent, "_safe_perceive_window", return_value=({"ok": True, "ocr": {"available": True, "elements": []}}, None)), \
         patch.object(edge_agent, "visible_controls_with_bounds", return_value={"ok": True, "controls": []}), \
         patch.object(edge_agent, "click_mouse") as click:
        result = edge_agent.select_first_profile("chrome")
    click.assert_not_called()
    assert not result["ok"]
    assert "not observed" in result["verification"]["reason"]


def test_profile_picker_uses_leftmost_ocr_card_and_requires_picker_to_close():
    before = {"ok": True, "fingerprint": "before", "ocr": {"available": True, "elements": [
        {"name": "Who's using Chrome?", "role": "OcrLine", "left": 380, "top": 200, "right": 820, "bottom": 250},
        {"name": "Gokul M", "role": "OcrLine", "left": 210, "top": 500, "right": 390, "bottom": 550},
        {"name": "Gokul", "role": "OcrLine", "left": 510, "top": 500, "right": 690, "bottom": 550},
        {"name": "Add", "role": "OcrText", "left": 820, "top": 500, "right": 900, "bottom": 550},
    ]}}
    after = {"ok": True, "fingerprint": "after", "ocr": {"available": True, "elements": [
        {"name": "New Tab", "role": "OcrLine", "left": 50, "top": 50, "right": 150, "bottom": 80},
    ]}}
    with patch.object(edge_agent, "focus_window", return_value={"ok": True}), \
         patch.object(edge_agent, "visible_window_candidates", return_value=[]), \
         patch.object(edge_agent, "window_snapshot", return_value={"ok": True, "left": 0, "top": 0, "right": 1200, "bottom": 900}), \
         patch.object(edge_agent, "_safe_perceive_window", side_effect=[(before, None), (after, None)]), \
         patch.object(edge_agent, "visible_controls_with_bounds", return_value={"ok": True, "controls": []}), \
         patch.object(edge_agent, "click_mouse", return_value={"ok": True, "verification": {"verified": True}}) as click:
        result = edge_agent.select_first_profile("chrome")
    x, y = click.call_args.args
    assert 250 <= x <= 350
    assert y == 531
    assert result["ok"] is True
    assert result["verification"]["method"] == "fresh_ocr_uia_profile_picker_leftmost_cluster"


def test_mouse_move_requires_cursor_readback():
    with patch.object(edge_agent, "ensure_cursor_marker", return_value={"ok": True, "status": "running"}), \
         patch.object(edge_agent, "_set_cursor_position", return_value=True), \
         patch.object(edge_agent, "cursor_position", return_value={"ok": True, "x": 200, "y": 100}):
        result = edge_agent.move_mouse(200, 100)
    assert result["ok"] is True
    assert result["verification"]["method"] == "dpi_aware_direct_setcursorpos_readback"
    assert result["verification"]["cursor_arrived"] is True


def test_visual_autonomous_refuses_blind_click_without_control_match():
    with patch.object(edge_agent, "observe_desktop", side_effect=fake_observation), \
         patch.object(edge_agent, "focus_window", return_value={"ok": True}), \
         patch.object(edge_agent, "active_window_snapshot", return_value={"ok": True, "process": "chrome", "title": "Google Chrome"}), \
         patch.object(edge_agent, "visible_controls_with_bounds", return_value={"ok": True, "controls": [
             {"name": "Settings", "role": "Button", "enabled": True, "left": 10, "top": 10, "right": 60, "bottom": 30},
         ]}), \
         patch.object(edge_agent, "click_mouse") as click:
        result = edge_agent.visual_autonomous_action("choose first account", "chrome")
    click.assert_not_called()
    assert result["ok"] is False
    assert "did not send a blind click" in result["verification"]["reason"]


def test_generic_control_ranking_requires_semantic_match():
    controls = [
        {"name": "Delete", "role": "ButtonControl", "enabled": True},
        {"name": "Save", "role": "ButtonControl", "enabled": True},
    ]
    ranked = edge_agent._rank_grounded_candidates("click Save", controls, [])
    assert [item["name"] for item in ranked] == ["Save"]
    assert edge_agent._rank_grounded_candidates("click Export", controls, []) == []


def test_generic_control_ranking_uses_rendered_screen_text_when_uia_has_no_match():
    ocr = [{
        "name": "Gokul M",
        "role": "OcrText",
        "enabled": True,
        "left": 210,
        "top": 500,
        "right": 390,
        "bottom": 550,
        "source": "ocr",
    }]
    ranked = edge_agent._rank_grounded_candidates("click Gokul M", [], ocr)
    assert len(ranked) == 1
    assert ranked[0]["name"] == "Gokul M"
    assert ranked[0]["source"] == "ocr"


def test_passive_observation_does_not_start_cursor_marker():
    with patch.object(edge_agent, "active_window_snapshot", return_value={"ok": True}), \
         patch.object(edge_agent, "screen_fingerprint", return_value={"ok": True}), \
         patch.object(edge_agent, "cursor_position", return_value={"ok": True, "x": 1, "y": 2}), \
         patch.object(edge_agent, "cursor_marker_status", return_value={"ok": True, "status": "inactive"}), \
         patch.object(edge_agent, "ensure_cursor_marker") as start_marker:
        observation = edge_agent.observe_desktop()
    start_marker.assert_not_called()
    assert observation["cursor_marker"]["status"] == "inactive"


def test_process_probe_failure_does_not_raise_or_block_window_verification():
    with patch.object(edge_agent, "run_powershell", side_effect=RuntimeError("probe unavailable")):
        assert edge_agent.process_exists("chrome.exe") is False


def test_execute_task_records_observation_and_experience():
    with patch.object(edge_agent, "observe_desktop", side_effect=fake_observation), \
         patch.object(edge_agent, "append_experience") as learn, \
         patch.object(edge_agent, "open_application", return_value={"ok": True, "verification": {"verified": True}}):
        result = edge_agent.execute_task({"task_id": "t1", "actions": [{"type": "application.open", "target": "notepad"}]})
    assert result["status"] == "SUCCESS"
    assert result["verification"]["method"] == "observe_act_verify_learn"
    assert result["observation"]["before"]["label"] == "task_before"
    learn.assert_called_once()
