import subprocess
import sys
from pathlib import Path
import pytest
import win32con
import win32gui

from backend import live_routines, live_skills, presence, setting_routines
from .test_control_followups import pair, ask
from .test_setting_planner import state


@pytest.mark.parametrize("label", [
    "Preview then select tab Details", "Preview and verify Done appears",
    "Email user@example.net", "Password", "Account 123456", "Popup\nSave", "Preview then use X to check Y"
])
def test_no_ambiguous_draft(label):
    assert not setting_routines.draft("Editor", [("check", {"name": label})])


@pytest.mark.parametrize("action", [
    "check Preview then uncheck Preview", "click Apply and verify Done appears",
    "fill Name with Hello", "select tab A then select tab B", "check Preview then Use Word to check Details",
])
def test_invalid_setting_routine(action):
    with pytest.raises(ValueError):
        live_routines.validated("Settings together: Use Editor to " + action)


def test_native_save_and_rebind(pair, tmp_path, monkeypatch):
    targets, _ = pair
    monkeypatch.setattr(live_skills, "DB", tmp_path / "routines.sqlite")
    reviews = []
    def approve(source, text):
        reviews.append(text)
        return "Save routine" in text or "routine" in text.lower() or any(str(t.pid) in text for t in targets)
    monkeypatch.setattr(presence, "confirm", approve)

    def offline(*args, **kwargs):
        raise presence.HTTPException(503, "unavailable")
    monkeypatch.setattr(presence, "answer", offline)
    result = ask("2", ask("In Python, enable Preview then choose Large"))
    assert result["verified"] and state(targets[1]) == (1, 1, 0)
    draft = result["routine_draft"]
    assert draft == "Settings together: Use Python to check Preview then select option Large"
    assert not live_routines.library()
    reply = ask("Save routine Show layout: " + draft, result)
    assert "Saved" in reply["reply"], (reply, reviews)
    assert live_routines.library()[0]["steps"] == 2
    assert not live_routines.resolve("show layout")
    check = """from pathlib import Path
from backend import live_skills,live_routines
import sys
live_skills.DB = Path(sys.argv[1])
print(live_routines.resolve("Run routine Show layout")[0].value)"""
    loaded = subprocess.check_output([sys.executable, "-c", check, str(live_skills.DB)],
        cwd=Path(__file__).resolve().parents[1],text=True)
    assert loaded.strip() == draft
    monkeypatch.setattr(presence, "answer", lambda *a, **k: pytest.fail("Replay must not call an LLM"))
    target = targets[0]
    option = win32gui.GetDlgItem(target.hwnd,121)
    win32gui.ShowWindow(option,win32con.SW_HIDE)
    reviews.clear()
    blocked = ask("first", ask("Run routine Show layout"))
    assert not blocked["verified"] and "Large" in blocked["reply"], blocked
    assert not reviews and state(target) == (0, 0, 0)
    win32gui.ShowWindow(option,win32con.SW_SHOWNA)
    replay = ask("first", ask("Run routine Show layout"))
    assert replay["verified"] and state(target) == (1, 1, 0), replay
    assert len(reviews) == 1 and "saved settings" in reviews[0]
    reviews.clear()
    same = ask("first", ask("Run routine Show layout"))
    assert same["verified"] and "already" in same["reply"] and not reviews
    assert state(targets[1]) == (1, 1, 0)


def test_recover_changed_setting(pair, tmp_path, monkeypatch):
    targets, reviews = pair
    monkeypatch.setattr(live_skills, "DB", tmp_path / "rename.db")
    command = "Settings together: Use Python to check Live Preview then select option Large"
    live_routines.manage(live_routines.prepare("old layout", command)[0])
    def choose():
        result = ask("second", ask("Run routine old layout"))
        assert result["choices"] == ["Preview", "Cancel"], result
        assert "Live Preview" in result["reply"] and result["private"]
        assert not reviews and state(targets[1]) == (0, 0, 0)
        return result
    prompt = choose()
    assert not ask("2", prompt)["verified"]
    assert not ask("1", prompt)["verified"]
    prompt = choose()
    checkbox = win32gui.GetDlgItem(targets[1].hwnd,101)
    win32gui.SendMessage(checkbox, win32con.BM_SETCHECK, 1, 0)
    stale = ask("1", prompt)
    assert not stale["verified"] and not reviews
    win32gui.SendMessage(checkbox, win32con.BM_SETCHECK, 0, 0)
    result = ask("Preview", choose())
    assert result["verified"] and state(targets[1]) == (1, 1, 0)
    assert len(reviews) == 1 and "saved settings" in reviews[0]
    assert result["routine_draft"] == command.replace("Live Preview","Preview")
    assert live_routines.library()[0]["command"] == command
    assert state(targets[0]) == (0,0,0)


def test_chrome_requires_profile_before_launch(monkeypatch, tmp_path):
    from backend import app_work, app_continuation
    monkeypatch.setattr(presence, "DATA", tmp_path)
    monkeypatch.setattr(app_work,"find_windows",lambda *args: [])
    monkeypatch.setattr(app_work,"chrome_profiles",lambda: (("Default","Personal"),("Profile 1","Work")))
    monkeypatch.setattr(presence,"launch",lambda *args: pytest.fail("no profile chosen"))
    command = "Settings together: Use Chrome to check Preview"
    ok, prompt = setting_routines.run(command, "the local dashboard", lambda:None, lambda *_:True)
    assert not ok and prompt["choices"] == ["Personal","Work"]
    assert prompt["choice"] not in app_continuation._persisted
    ask("cancel",prompt)


def test_native_loop_across_two_processes(pair, tmp_path, monkeypatch):
    from backend import app_work
    targets, _ = pair
    monkeypatch.setattr(live_skills, "DB", tmp_path / "loops.sqlite")
    # Both fixture processes are python.exe. Give each a distinct application
    # name while keeping real process identity checks and native controls.
    aliases = {"editor":targets[0], "studio":targets[1]}
    monkeypatch.setattr(app_work,"find_windows",lambda name,*a:[aliases[name.lower()]])
    approvals=[]
    def approve(source, description):
        approvals.append(description)
        return "routine" in description.lower() or any(str(t.pid) in description for t in targets)
    monkeypatch.setattr(presence,"confirm",approve)
    command="For each app Editor, Studio: check Preview then select tab Details"
    assert "Saved" in ask("Save routine shared layout: "+command)["reply"]
    assert all(state(t)==(0,0,0) for t in targets)
    approvals.clear()
    result=ask("Run routine shared layout")
    assert result["verified"],result
    assert [state(t) for t in targets]==[(1,0,1),(1,0,1)]
    assert len(approvals)==2
    assert all(str(t.pid) in prompt for t,prompt in zip(targets,approvals))
    assert win32gui.GetWindowText(win32gui.GetDlgItem(targets[0].hwnd,101))=="Preview"
