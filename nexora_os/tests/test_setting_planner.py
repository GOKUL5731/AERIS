"""Exercise native Windows settings with either the installed LLM or deterministic plans."""
import json
import os
import pytest
import win32con
import win32gui
from backend import control_goals, presence
from .test_control_followups import pair, ask


def state(target):
    def value(i, message=win32con.BM_GETCHECK):
        return win32gui.SendMessage(win32gui.GetDlgItem(target.hwnd, i), message, 0, 0)
    return value(101), value(121), value(110, 0x130B)


def test_ambiguous_choice_and_stale_state(pair, monkeypatch):
    targets, prompts = pair
    monkeypatch.setattr(presence, "answer", lambda *a, **k: pytest.fail("Ambiguous request should ask"))
    first = ask("In Python, turn it on")
    prompt = ask("2", first)
    assert prompt["choices"] == ["Preview"]
    assert "Which setting" in prompt["reply"]
    assert state(targets[1]) == (0, 0, 0)
    answer = ask("Preview", prompt)
    assert answer["verified"] and state(targets[1]) == (1, 0, 0)
    assert state(targets[0]) == (0, 0, 0)
    prompt = ask("turn it off", answer)
    win32gui.SendMessage(win32gui.GetDlgItem(targets[1].hwnd, 101), win32con.BM_SETCHECK, 0, 0)
    refused = ask("1", prompt)
    assert not refused["verified"] and "changed during review" in refused["reply"]
    assert not ask("1", prompt)["verified"]


def test_local_planner_down(pair, monkeypatch):
    targets, prompts = pair
    def down(*args, **kwargs):
        raise presence.HTTPException(503, "unavailable")
    monkeypatch.setattr(presence, "answer", down)
    labels = ask("2", ask("List controls in Python"))
    result = ask("turn on preview then choose Large", labels)
    assert result["verified"], result
    assert state(targets[1]) == (1, 1, 0)
    assert state(targets[0]) == (0, 0, 0)
    assert len(prompts) == 1 and "requested settings" in prompts[0]
    failed = ask("turn off preview and choose the purple card", result)
    assert not failed["verified"] and state(targets[1]) == (1, 1, 0)


@pytest.mark.parametrize("goal,steps", [
    ("turn it on", ["check_1"]),
    ("enable Preview and hide the toolbar", ["check_1"]),
    ("disable Preview", ["check_1"]),
    ("enable Preview", ["select_tab_2"]),
    ("enable Preview", ["check_1", "select_tab_2"]),
    ("do not enable Preview", ["check_1"]),
    ("enable Preview then switch to Details", ["select_tab_2", "check_1"]),
])
def test_invalid_plan(goal, steps, monkeypatch):
    controls = [dict(kind="checkbox", name="Preview", id=[1], state="uncheck"),
                dict(kind="tab", name="Details", id=[2], state="inactive")]
    monkeypatch.setattr(presence, "answer", lambda *a, **k: json.dumps({"steps": steps}))
    assert control_goals.propose_states(goal, controls) == []


@pytest.mark.skipif(not os.environ.get("AERIS_NATIVE_MODEL_TEST"), reason="requires local reasoning model")
def test_real_setting_model(pair):
    targets, prompts = pair
    prompt = ask("In Python, make the preview visible and choose the bigger size")
    first = ask("second", prompt)
    assert first["verified"], first
    assert state(targets[1]) == (1, 1, 0)
    assert state(targets[0]) == (0, 0, 0)
    second = ask("Preview off pannu, Details tab ku po", first)
    assert second["verified"], second
    assert state(targets[1]) == (0, 1, 1)
    assert state(targets[0]) == (0, 0, 0)
    assert len(prompts) == 4
    third = ask("enable Preview and hide the missing toolbar", second)
    assert not third["verified"] and state(targets[1]) == (0, 1, 1)
    assert len(prompts) == 5


def test_exact_plan_skips_model_and_rechecks(pair,monkeypatch):
    targets,prompts=pair
    monkeypatch.setattr(presence,"answer",lambda *a,**kw:pytest.fail("Exact request contacted a model"))
    task="In Python, enable Preview then go to the Details tab"
    denied=ask("first",ask(task))
    assert not denied["verified"] and "declined" in denied["reply"]
    assert state(targets[0])==(0,0,0)
    approved=ask("second",ask(task))
    assert approved["verified"] and state(targets[1])==(1,0,1)
    assert len(prompts)==2 and all("Preview" in p and "Details" in p for p in prompts)
    repeat=ask("second",ask(task))
    assert repeat["verified"] and "already" in repeat["reply"]
    assert len(prompts)==2
