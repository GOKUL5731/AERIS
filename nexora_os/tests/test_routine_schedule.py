from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
import sys
import time

import pytest
from fastapi import HTTPException

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend import live_routines as routines, live_skills as skills, presence, routine_schedule as schedule

MONDAY = datetime(2026,12,21,9).timestamp()


@pytest.fixture(autouse=True)
def isolated(tmp_path,monkeypatch):
    monkeypatch.setattr(skills,"DB",tmp_path/"data.db")
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(presence,"confirm",lambda *_: True)
    monkeypatch.setattr(schedule.live_watch,"enabled",lambda:True)


def stop():
    pass


def ask(text,remote=False,**kwargs):
    return presence.routes(remote=remote).routes[0].endpoint(presence.Conversation(text=text,**kwargs))


def save(command="Add task Breakfast then List tasks"):
    routines.manage(routines.resolve("Save routine morning check: "+command)[0])


def setup(rule="daily at 09:00",command=None):
    save(*([command] if command else []))
    return schedule.configure("schedule","morning check",rule,stop,presence.confirm,MONDAY-120)


def run(now=MONDAY):
    return schedule.tick(stop,now)


def reports():
    return routines.library()[0]["schedule"]["runs"]


def test_time_and_concurrent_monitors():
    setup()
    assert run(MONDAY-1) is None
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes=list(pool.map(run,[MONDAY,MONDAY]))
    assert sum(bool(v) for v in outcomes)==1
    assert "Breakfast" in reports()[0]["result"]
    assert run(MONDAY+3600) is None
    assert run(MONDAY+86400)
    assert skills.notebook(skills.Step("list tasks")).count("Breakfast")==2
    assert "done" in ask("Show history for routine morning check")["reply"]


def test_conditional_and_edit_invalidation():
    setup(command="If there are open tasks then List tasks otherwise Add task Water plants")
    assert run() and "No" in reports()[0]["result"]
    assert run(MONDAY+86400) and "Yes" in reports()[0]["result"]
    with routines.database() as db:
        db.execute("UPDATE routines SET commands='Add task Replacement'")
    assert "schedule" not in routines.library()[0] and not run(MONDAY+2*86400)
    assert "Replacement" not in skills.notebook(skills.Step("list tasks"))


def test_edit_during_confirmation():
    save()
    def change(*_):
        with routines.database() as db:
            db.execute("UPDATE routines SET commands='List notes'")
        return True
    with pytest.raises(ValueError,match="changed"):
        schedule.configure("schedule","morning check","daily at 09:00",stop,change,MONDAY-5)
    assert not run()


def test_permission_and_cancellation(monkeypatch):
    save()
    cmd="Schedule routine morning check weekdays at 5:20 pm"
    with pytest.raises(HTTPException) as errors:
        ask(cmd,remote=True)
    assert errors.value.status_code == 403
    assert ask(cmd,conversation_only=True)["suggestion"]
    monkeypatch.setattr(presence,"confirm",lambda *_:False)
    assert "not changed" in ask(cmd)["reply"]
    assert "No scheduled" in ask("list schedules")["reply"]
    monkeypatch.setattr(presence,"confirm",lambda *_:True)
    assert "17:20" in ask(cmd)["reply"]
    assert "weekdays" in ask("list schedules")["reply"]
    assert "Cancelled" in ask("Unschedule routine morning check")["reply"]
    assert "schedule" not in routines.library()[0]


def test_remove_and_recreate():
    setup()
    routines.manage(skills.Step("routine_remove","morning check"))
    save()
    assert not run() and "schedule" not in routines.library()[0]


def test_startup(monkeypatch):
    monkeypatch.setattr(schedule.psutil,"boot_time",lambda: 1000)
    setup("at Windows startup")
    assert not run()
    monkeypatch.setattr(schedule.psutil,"boot_time",lambda: 3000)
    assert run() and not run(MONDAY+50)


def test_app_edges(monkeypatch):
    apps={"vlc.exe"}
    monkeypatch.setattr(schedule,"running_apps",lambda:apps)
    setup("when vlc opens")
    assert not run()
    apps.clear()
    assert not run(MONDAY+1)
    apps.add("vlc.exe")
    assert run(MONDAY+2)
    assert not run(MONDAY+3)


def test_retry_rolls_back_and_replays_once(monkeypatch):
    setup(command="Add task Breakfast then System health")
    def fail():
        raise OSError()
    monkeypatch.setattr(skills,"health",fail)
    assert "retry" in run()
    assert not run(MONDAY+29)
    assert "retry" in run(MONDAY+30)
    assert "failed" in run(MONDAY+60)
    assert "Breakfast" not in skills.notebook(skills.Step("list tasks"))
    monkeypatch.setattr(skills,"health",lambda:"Good")
    assert "queued" in ask("Retry scheduled routine morning check")["reply"]
    assert "done" in run(MONDAY+90)
    assert skills.notebook(skills.Step("list tasks")).count("Breakfast")==1


def test_stop_rolls_back():
    setup()
    counter=0
    def interrupt():
        nonlocal counter
        counter+=1
        if counter==4:
            raise InterruptedError()
    with pytest.raises(InterruptedError):
        schedule.tick(interrupt,MONDAY)
    assert "Breakfast" not in skills.notebook(skills.Step("list tasks"))
    assert not reports()
    assert run()


@pytest.mark.parametrize("rule,expected",[("every monday at 09:00",False),("weekdays at 09:00",True)])
def test_calendars(rule,expected):
    setup(rule)
    assert run()
    assert bool(run(MONDAY+86400)) is expected
    assert not run(MONDAY+5*86400)


@pytest.mark.parametrize("command",["Open Notepad","If there are open tasks then List tasks otherwise Open Paint"])
def test_no_unattended_interactive_steps(command):
    with pytest.raises(ValueError,match="interactive"):
        setup(command=command)


def test_invalid_clock():
    with pytest.raises(HTTPException) as error:
        ask("Schedule routine morning check daily at 25:04")
    assert error.value.status_code==422


def test_background_worker(monkeypatch):
    now = time.time()
    save()
    clock = datetime.fromtimestamp(now).strftime("%H:%M")
    schedule.configure("schedule","morning check","daily at "+clock,stop,presence.confirm,now-120)
    from threading import Thread
    worker = schedule.live_watch.Monitor()
    thread=Thread(target=worker.run,args=(None,stop,.05),daemon=True)
    thread.start()
    try:
        assert "done" in worker.messages.get(timeout=4)
    finally:
        worker.quit.set()
        thread.join(2)
    assert len(reports())==1


@pytest.mark.parametrize("phrase,expected",[
    ("Every weekday at 9 am, run my morning check routine","weekdays at 09:00"),
    ("Kai, every Friday at 6 PM run routine morning check","every friday at 18:00"),
    ("Schedule my morning check routine every day at 12 pm","daily at 12:00"),
    ("Whenever I launch VS Code, run routine morning check","when vs code opens"),
    ("When I open VLC run my morning check routine","when vlc opens"),
    ("At startup, run my morning check routine","at Windows startup"),
])
def test_natural_request(phrase,expected):
    assert schedule.parse(phrase)==("schedule","morning check",expected)


@pytest.mark.parametrize("phase",["midway","committed"])
def test_recover_after_process_exit(phase):
    import subprocess
    setup(command="Add task Breakfast then System health")
    code = """
import os,sys
from pathlib import Path
from backend import routine_schedule,live_skills
live_skills.DB=Path(sys.argv[1])
def check():
    if sys.argv[2]=="midway":
        os._exit(73)
    return "Good"
live_skills.health=check
routine_schedule.tick(lambda:None,float(sys.argv[3]))
os._exit(74)
"""
    result=subprocess.run([sys.executable,"-c",code,str(skills.DB),phase,str(MONDAY)],
                          cwd=Path(__file__).resolve().parents[1],timeout=20)
    assert result.returncode==(73 if phase=="midway" else 74)
    assert bool(run())==(phase=="midway")
    assert not run()
    assert len(reports())==1
    assert skills.notebook(skills.Step("list tasks")).count("Breakfast")==1


def test_file_watcher_survives_schedule_error(tmp_path,monkeypatch):
    from threading import Thread
    from backend import live_watch
    folder = tmp_path / "Downloads"
    folder.mkdir()
    monkeypatch.setattr(live_watch,"DOWNLOADS",folder)
    live_watch.configure(skills.Step("watch","downloads"))
    def broken(stop):
        raise OSError("schedule unavailable")
    monkeypatch.setattr(schedule,"tick",broken)
    original = live_watch.tick
    clock=iter(range(0,500,10))
    monkeypatch.setattr(live_watch,"tick",lambda stop:original(stop,clock=lambda:next(clock)))
    (folder/"download.txt").write_text("example")
    worker = live_watch.Monitor()
    thread=Thread(target=worker.run,args=(None,stop,.05),daemon=True)
    thread.start()
    try:
        assert "new file" in worker.messages.get(timeout=4)
    finally:
        worker.quit.set()
        thread.join(2)


def test_schedule_visible_in_automations():
    setup()
    assert "morning check" in ask("List automations")["reply"]
    ask("Cancel schedule for morning check")
    assert "morning check" not in ask("List automations")["reply"]
