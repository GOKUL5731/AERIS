"""Use actual UI Automation with temporary, transparent Windows applications."""
from pathlib import Path
import subprocess
import sys
import pytest
import win32gui
import win32con

from backend import app_continuation as flow, desktop_context, live_apps, presence


@pytest.fixture
def pair(monkeypatch, tmp_path):
    monkeypatch.setattr(presence, "DATA", tmp_path)
    children, targets = [], []
    try:
        for _ in range(2):
            child = subprocess.Popen(
                [sys.executable, "-I", str(Path(__file__).with_name("control_fixture.py")), "--transparent"],
                stdout=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW,
            )
            children.append(child)
            handle = int(child.stdout.readline())
            assert win32gui.GetClassName(handle) == "AerisControlTest"
            targets.append(desktop_context.target_for(handle))
        monkeypatch.setattr(live_apps, "windows", lambda: targets)
        prompts = []

        def approve(source, description):
            prompts.append(description)
            return str(targets[1].pid) in description and "window image" not in description

        monkeypatch.setattr(presence, "confirm", approve)
        yield targets, prompts
    finally:
        flow.clear()
        for child in children:
            child.terminate()
            child.wait(5)
            child.stdout.close()


def ask(text, previous=None):
    previous = previous or {}
    return presence.routes().routes[0].endpoint(presence.Conversation(
        text=text, choice=previous.get("choice", ""), window_ref=previous.get("window_ref", "")
    ))


def test_real_native_followups(pair):
    targets, prompts = pair
    prompt = ask("List controls in python")
    assert len(prompt["choices"]) == 2
    labels = ask("second", prompt)
    assert labels["silent"] and labels["private"] and "Preview" in labels["reply"]
    assert not prompts and not labels.get("delivery")
    shown = ask("Mira, show me its controls", labels)
    assert shown["silent"] and shown["verified"] and "Apply preview" in shown["reply"]
    assert not prompts
    result = ask("Now fill Project name with North Star.X then check Preview", shown)
    assert result["verified"], result
    assert "North Star.X" in prompts[0]
    assert len(prompts) == 1
    for i, target in enumerate(targets):
        box = win32gui.GetDlgItem(target.hwnd,101)
        assert win32gui.SendMessage(box, win32con.BM_GETCHECK, 0, 0) == i
    result = ask("click Apply preview and verify Done appears", result)
    assert result["verified"] and "window_ref" in result, result
    assert "routine_draft" in result
    assert len(prompts) == 2
    for i, target in enumerate(targets):
        assert win32gui.SendMessage(target.hwnd, win32con.WM_APP + 1, 0, 0) == i
    result = ask("adhula controls kaatu", result)
    assert "Done" in result["reply"]


def test_reject_sensitive_followup(pair):
    targets, prompts = pair
    labels = ask("2", ask("List controls in python"))
    result = ask("fill Password with secret", labels)
    assert not result["verified"] and not prompts


@pytest.mark.parametrize("text", ["click Save in Word", "check firewall status", "press enter", "open Paint", "check reminders"])
def test_unrelated(text):
    assert flow.control_reference(text) is None


def test_display_order_and_duplicate_labels(pair):
    targets, prompts = pair
    labels = ask("second", ask("Show controls in Python"))
    assert not prompts
    result = ask("select the second tab", labels)
    assert result["verified"], result
    for index, target in enumerate(targets):
        tabs = win32gui.GetDlgItem(target.hwnd, 110)
        assert win32gui.SendMessage(tabs, 0x130B, 0, 0) == index
    labels = ask("what buttons can you see?", result)
    assert labels["verified"]
    before = len(prompts)
    buttons = [row.split(" · ",1)[1] for row in labels["reply"].splitlines() if row.startswith("button · ")]
    assert buttons.count("Same") == 2
    refused = ask(f"click the {buttons.index('Same')+1} button", labels)
    assert not refused["verified"] and len(prompts) == before


def test_control_choice_and_followup(pair):
    targets, prompts = pair
    prompt = ask("Check Preview in Python")
    assert not prompts and len(prompt["choices"]) == 2
    result = ask("rendu", prompt)
    assert result["verified"]
    labels = ask("show me its controls", result)
    assert "Preview" in labels["reply"]
    answer = ask("uncheck the first checkbox", labels)
    assert answer["verified"]
    assert len(prompts) == 2
    for target in targets:
        assert not win32gui.SendMessage(win32gui.GetDlgItem(target.hwnd, 101), win32con.BM_GETCHECK, 0, 0)


def test_untrusted_labels_and_literal_input():
    assert not flow.listed_action("click the first button", [("button", "Start then check Toggle")])
    assert not flow.listed_action("click the third button", [("button", "Start")])
    assert flow.listed_action("fill the first field with Project X.", [("field", "Name")]) == "fill Name with Project X."
    assert flow.listed_action("check Preview", [("checkbox", "Preview")]) == "check Preview"
