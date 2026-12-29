from pathlib import Path
import sys

import pytest
from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import build_watch as build, live_skills as skills, presence, live_watch


@pytest.fixture(autouse=True)
def fixture(tmp_path, monkeypatch):
    monkeypatch.setattr(skills, "DB", tmp_path/"test.sqlite")
    monkeypatch.setattr(presence, "DATA", tmp_path)
    monkeypatch.setattr(build, "ROOT", tmp_path)
    monkeypatch.setattr(build, "running", lambda: {})
    monkeypatch.setattr(build, "probe_running_revision", lambda: {"status":"SOURCE_CHANGED"})
    monkeypatch.setattr(live_watch, "enabled", lambda: True)
    monkeypatch.setattr(presence, "confirm", lambda *_: pytest.fail("No manual approval expected"))
    (tmp_path/"backend").mkdir()


def ask(text, remote=False, **kwargs):
    return presence.routes(remote=remote).routes[0].endpoint(presence.Conversation(text=text, **kwargs))["reply"]


@pytest.mark.parametrize("text", ["watch codex aeris built and report", "Monitor the Aeris build in Codex",
                                  "Watch Codex build Aeris and report to me", "Keep an eye on Codex"])
def test_start_and_stop(text):
    assert "watching" in ask(text, conversation_only=True)
    assert "restart" in ask("Aeris build status")
    assert "Codex" in ask("List automations")
    assert live_watch.history()["active"] == ["codex"]
    assert "Stopped" in ask("Stop watching Codex")
    assert "off" in ask("How is the Aeris build going?")
    assert not live_watch.history()["active"]


@pytest.mark.parametrize("text", ["Open Codex", "Check my last Codex build", "Ask Codex to build Aeris",
                                  "Watch a movie", "Stop monitoring", "Monitor downloads", "Watch Codex and delete files"])
def test_no_capture(text):
    assert build.parse(text) is None


def test_source_change_and_cleanup(tmp_path):
    ask("watch codex")
    one, two = build.Observer(), build.Observer()
    (tmp_path/"backend"/"module.py").write_text("personal text")
    message = one.poll(lambda:None)
    assert "backend" in message and "personal" not in message
    assert two.poll(lambda:None) is None
    assert "project file" in ask("Report Codex progress")
    assert "module.py" not in ask("Report Codex progress")
    ask("Stop watching Codex")
    assert "project file" not in ask("Aeris build status")
    assert not one.poll(lambda:None)


def test_scope(tmp_path):
    args = ["python.exe", "-m", "pytest"]
    assert build.classify(tmp_path, args) == "Python tests"
    assert build.classify(tmp_path/"elsewhere", args) is None
    assert build.classify(tmp_path, ["python.exe", "unknown.py"]) is None
    assert build.classify(tmp_path/"frontend", ["node.exe", "dir/npm-cli.js", "run","build"]) == "UI build"


def test_remote_and_stop(tmp_path):
    with pytest.raises(HTTPException) as exc:
        ask("watch codex", remote=True)
    assert exc.value.status_code == 403
    (tmp_path/"emergency_stop.json").write_text('{"active":true}')
    with pytest.raises(HTTPException) as exc:
        ask("watch codex")
    assert exc.value.status_code == 423


def test_unknown_exit_is_not_a_success(monkeypatch):
    monkeypatch.setattr(build, "running", lambda: {"7:8":"UI build"})
    ask("watch codex")
    monkeypatch.setattr(build, "running", lambda: {})
    assert "unknown" in build.Observer().poll(lambda:None)
    assert "passed" not in ask("Aeris build status")

@pytest.mark.parametrize("text", ["stop notification for codex aeris build", "Mute Codex build notifications",
                                  "Turn off notifications for the Aeris build", "Silence Codex alerts"])
def test_mute_preserves_watch_and_events(text):
    ask("watch codex")
    with live_watch.store() as db:
        db.execute("INSERT INTO build_events VALUES(?,0,'test event')", (build.current(db),))
    before=build.recent()
    assert "muted" in ask(text, conversation_only=True)
    assert build.muted() and build.recent()==before
    assert "muted" in ask("build status")
    assert "enabled" in ask("resume codex build notifications")
    assert not build.muted()


def test_mute_registered_phone():
    with pytest.raises(HTTPException) as exc:
        ask("stop notification for codex aeris build", remote=True)
    assert exc.value.status_code==403
    turn=presence.routes(remote=True,registered=True).routes[0].endpoint
    answer=turn(presence.Conversation(text="stop notification for codex aeris build",conversation_only=True))
    assert "muted" in answer["reply"] and "build_watch" not in answer
    with pytest.raises(HTTPException):
        turn(presence.Conversation(text="stop watching codex"))


@pytest.mark.parametrize("quiet",[False,True])
def test_observer_delivery(monkeypatch,quiet):
    import queue
    from types import SimpleNamespace
    waits=iter([False,True])
    monitor=SimpleNamespace(messages=queue.Queue(),quit=SimpleNamespace(
        wait=lambda _:next(waits),is_set=lambda:False))
    monkeypatch.setattr(build.Observer,"poll",lambda *_:"UI build started.")
    if quiet: ask("stop notification for codex aeris build")
    build.run(monitor,None,lambda:None)
    assert monitor.messages.empty()==quiet
