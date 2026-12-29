"""Exercise the Windows API against isolated routine and task databases."""
from fastapi.testclient import TestClient
import pytest
from backend import live_skills, presence, server

@pytest.fixture
def library(tmp_path,monkeypatch):
    monkeypatch.setattr(live_skills,"DB",tmp_path/"test.db")
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(server,"EMERGENCY_STOP_FILE",tmp_path/"emergency_stop.json")
    monkeypatch.setattr(server,"SECURITY_AUDIT_FILE",tmp_path/"test-log")
    monkeypatch.setattr(server.workflow_engine,"list_workflows",lambda:[])
    monkeypatch.setattr(presence,"confirm",lambda *_:False)
    return TestClient(server.app)


def test_background_workflows(library,monkeypatch,tmp_path):
    import json
    from pathlib import Path
    from backend import live_watch as watch
    monkeypatch.setattr(watch,"DOWNLOADS",tmp_path)
    monkeypatch.setattr(watch,"BACKGROUND_PAUSED",tmp_path/"pause")
    monkeypatch.setattr(watch,"AUTO_SETTING",tmp_path/"auto")
    def snapshot():
        response=library.get("/api/workflows/background")
        assert response.status_code==200,response.text
        assert "private" not in response.text
        return response.json()
    rules=snapshot()["rules"]
    catalog=Path(__file__).resolve().parents[1]/"frontend/src/lib/backgroundRules.json"
    assert json.loads(catalog.read_text("utf8"))==[
        {k:r[k] for k in ("id","title","command","steps")} for r in rules]
    assert {r["id"] for r in rules}==set(watch.RULES)-{"codex"}
    for rule in rules:
        key=rule["id"]
        for command,kind in [(rule["command"],"watch"),("Stop "+key+" automation","unwatch"),
                             ("Retry failed "+key+" automations","watch_retry")]:
            step,=live_skills.plan(command)
            assert (step.kind,step.value)==(kind,key),command
    watch.configure(live_skills.Step("watch","pdf"))
    with watch.store() as db:
        db.execute("""INSERT INTO automation_events SELECT rule,version,'private','failed',10,'private content'
                      FROM automation_rules""")
    first=snapshot()["rules"][0]
    assert first["active"] and first["retryable"]==1 and first["events"][0]["current"]
    with watch.store() as db:
        db.execute("UPDATE automation_events SET status='pending',details='File access was denied. private path'")
        db.execute("INSERT INTO watch_retries SELECT rule,version,entry,1,123456 FROM automation_events")
    event=snapshot()["rules"][0]["events"][0]
    assert "Close apps" in event["hint"] and event["retryAt"]==123456
    with watch.store() as db:
        db.execute("UPDATE automation_events SET status='failed'")
    watch.configure(live_skills.Step("unwatch","pdf"))
    watch.configure(live_skills.Step("watch","pdf"))
    watch.BACKGROUND_PAUSED.touch()
    updated=snapshot()
    assert not updated["enabled"]
    assert updated["rules"][0]["retryable"]==0 and not updated["rules"][0]["events"][0]["current"]


def test_save_execute_and_remove(library,monkeypatch):
    api="/api/workflows"
    body={"name":"Daily check","text":"Add task Try Aeris then List tasks"}
    assert library.get(api).json()["workflows"]==[]
    preview=library.post(api,json=dict(body,preview=True)).json()["workflow"]
    assert preview["status"]=="draft" and len(preview["nodes"])==2
    assert not live_skills.DB.exists()
    assert library.post(api,json=body).status_code==403
    assert library.get(api).json()["total"]==0
    monkeypatch.setattr(presence,"confirm",lambda *_:True)
    res=library.post(api,json=body)
    assert res.status_code==200,res.text
    assert library.get(api).json()["workflows"]==[res.json()["workflow"]]
    assert library.post(api,json=body).status_code==409
    def turn(text):
        return library.post("/api/presence/turn",json={"text":text}).json()["reply"]
    assert "Try Aeris" not in turn("List tasks")
    assert "Try Aeris" in turn("Run routine daily check")
    assert "Try Aeris" in turn("List tasks")
    assert "Removed" in turn("Remove routine daily check")
    assert not library.get(api).json()["total"]


def test_preview_windows_and_safety(library):
    api="/api/workflows"
    body={"name":"Preview mode","text":"Use Editor to click Apply and verify Done appears then check Preview","preview":True}
    row=library.post(api,json=body).json()["workflow"]
    assert row["steps"]==2 and row["nodes"][0]["expected"]=="Done"
    for bad in ["Email my contacts","Use Editor to fill Name with Secret","Run routine work","Turn off WiFi"]:
        assert library.post(api,json=dict(body,text=bad)).status_code==422
    assert library.post(api,json=body,headers={"Origin":"https://untrusted.example"}).status_code==403
    server._set_emergency(True)
    assert library.post(api,json=body).status_code==423
    assert not live_skills.DB.exists()



def test_edit_requires_approval_and_current_version(library,monkeypatch):
    url="/api/workflows"
    body={"name":"Morning check","text":"List tasks"}
    monkeypatch.setattr(presence,"confirm",lambda *_:True)
    assert library.post(url,json=body).status_code==200
    edit=dict(body,previous=body["text"],text="List reminders")
    monkeypatch.setattr(presence,"confirm",lambda *_:False)
    assert library.post(url,json=edit).status_code==403
    assert not presence.desktop.locked()
    monkeypatch.setattr(presence,"confirm",lambda *_:True)
    assert library.post(url,json=edit).status_code==200
    assert library.post(url,json=dict(edit,text="System health")).status_code==409
    assert library.get(url).json()["workflows"][0]["command"]=="List reminders"


def test_decide_at_run_time(library,monkeypatch):
    from backend import live_routines
    monkeypatch.setattr(presence,"confirm",lambda *_:True)
    body={"name":"Task check","text":"If there are open tasks then List tasks otherwise Add task Start here"}
    preview=library.post("/api/workflows",json=dict(body,preview=True)).json()["workflow"]
    assert preview["steps"]==2 and set(preview["branches"])=={"yes","no"}
    assert not live_skills.DB.exists()
    assert library.post("/api/workflows",json=body).status_code==200
    assert not live_routines.resolve("task check")
    with monkeypatch.context() as m:
        m.setattr(live_routines,"matches",lambda *_:pytest.fail("Preview must not evaluate a branch"))
        inspection=library.post("/api/presence/turn",json={"text":"What does my task check routine do?"}).json()
        assert inspection["private"] and "Otherwise" in inspection["reply"] and "Start here" in inspection["reply"]
    for expected in [False,True]:
        result=library.post("/api/presence/turn",json={"text":"Run routine Task check"}).json()
        assert result["decision"]["matched"] is expected, result
        if expected:
            assert "Start here" in result["reply"]
    with live_routines.database() as db:
        assert db.execute("SELECT count(*) FROM items").fetchone()==(1,)
    for invalid in ["If unknown then List tasks otherwise List reminders",
                    "If there are open tasks then List tasks otherwise Run routine task check",
                    "If a reminder is due then List tasks otherwise "+body["text"],
                    "If there are open tasks then List tasks"]:
        assert library.post("/api/workflows",json=dict(body,text=invalid,preview=True)).status_code==422


def test_live_conditions(library,monkeypatch):
    import psutil
    from types import SimpleNamespace
    from backend import live_routines as routines
    tasks,due,battery,disk=routines.CONDITIONS[:4]
    monkeypatch.setattr(psutil,"sensors_battery",lambda:None)
    with pytest.raises(ValueError):
        routines.matches(battery)
    for flag in (False,True):
        monkeypatch.setattr(psutil,"sensors_battery",lambda:SimpleNamespace(power_plugged=not flag))
        monkeypatch.setattr(routines.shutil,"disk_usage",lambda _:SimpleNamespace(free=10**10-int(flag)))
        assert routines.matches(battery) is flag
        assert routines.matches(disk) is flag
    with routines.database() as db:
        db.execute("CREATE TABLE items(kind TEXT,due REAL,done INTEGER)")
        db.execute("INSERT INTO items VALUES ('task',0,1),('reminder',0,1),('reminder',9999999999,0)")
    assert not routines.matches(tasks) and not routines.matches(due)
    with routines.database() as db:
        db.execute("INSERT INTO items VALUES ('reminder',1,0)")
    assert routines.matches(due)


def test_each_app_preview_and_limits(library,monkeypatch):
    from backend import routine_schedule
    cmd="For each app Editor, Studio: check Preview then click Apply and verify Done appears"
    body={"name":"Batch Preview","text":cmd}
    plan=library.post("/api/workflows",json=dict(body,preview=True)).json()["workflow"]
    assert plan["steps"]==4 and plan["loop"]["apps"]==["Editor","Studio"]
    assert [n["expected"] for n in plan["nodes"]]==["","Done","","Done"]
    assert not live_skills.DB.exists()
    with pytest.raises(ValueError):
        routine_schedule.validate(cmd)
    for bad in ["Editor: check Preview","Editor, editor: check Preview","A,B,C,D,E: check Preview",
                "Editor, Studio: click Delete","Editor, Studio: fill Search with Words",
                "Editor, Studio: check Preview then use Player to check Loop",
                "Editor, Studio: check Password","Editor, Studio: run routine dangerous",
                "A,B,C,D: check One then check Two then check Three then check Four"]:
        res=library.post("/api/workflows",json=dict(body,text="For each app "+bad,preview=True))
        assert res.status_code==422,(bad,res.text)
    monkeypatch.setattr(presence,"confirm",lambda *_:True)
    assert library.post("/api/workflows",json=body).status_code==200
    row=library.get("/api/workflows").json()["workflows"][0]
    assert row["loop"]==plan["loop"] and row["command"]==cmd


def test_direct_live_window_branch(library,monkeypatch):
    api="/api/presence/turn"
    command="If Notepad is open then Add task Inspect otherwise Add task Start"
    assert "Notepad is open" in library.get("/api/workflows").json()["conditions"]
    for handles in (set(),{17}):
        monkeypatch.setattr(presence,"app_windows",lambda app:(handles,0))
        reply=library.post(api,json={"text":command}).json()
        assert reply["decision"]=={"condition":"Notepad is open","matched":bool(handles)}
        assert "Saved task" in reply["reply"]
    results=library.post(api,json={"text":"List tasks"}).json()["reply"]
    assert results.count("Inspect")==1 and results.count("Start")==1


def test_check_both_branches_before_running(library,monkeypatch):
    monkeypatch.setattr(presence,"app_windows",lambda app:pytest.fail("checked before validation"))
    for text in ["If Paint is open then Add task Demo otherwise Delete all files",
                 "If unknown is open then Add task Demo otherwise List tasks"]:
        assert library.post("/api/presence/turn",json={"text":text}).status_code==422
    assert not live_skills.DB.exists()


def test_avoid_duplicate_window(library,monkeypatch):
    monkeypatch.setattr(presence,"launch",lambda *_:pytest.fail("unexpected launch"))
    monkeypatch.setattr(presence,"app_windows",lambda app:({17,18},0))
    for text in ("Ensure Notepad is open","Open Notepad if it's not already open","Make sure Chrome is running"):
        reply=library.post("/api/presence/turn",json={"text":text}).json()
        assert reply["verified"] and "didn't launch another" in reply["reply"]


def test_closed_window_uses_verified_launch(library,monkeypatch):
    attempts=[]
    monkeypatch.setattr(presence,"app_windows",lambda app:(set(),0))
    monkeypatch.setattr(presence,"launch",lambda app:attempts.append(app) or False)
    result=library.post("/api/presence/turn",json={"text":"Ensure Notepad is open"}).json()
    assert attempts==["notepad"] and "could not verify" in result["reply"]
    assert not result.get("verified")


def test_branch_profiles_and_remote(library,monkeypatch):
    from backend import browser_choice
    from fastapi import HTTPException
    monkeypatch.setattr(presence,"app_windows",lambda app:(set(),0))
    monkeypatch.setattr(browser_choice,"profiles",lambda:[("Default","First"),("Profile 3","Second")])
    command="If Chrome is open then List tasks otherwise Open Chrome"
    reply=library.post("/api/presence/turn",json={"text":command}).json()
    assert reply["choice"].startswith("chrome-") and not reply["decision"]["matched"]
    route=next(r.endpoint for r in presence.routes(remote=True,registered=True).routes if r.path.endswith("/turn"))
    with pytest.raises(HTTPException) as exc:
        route(presence.Conversation(text=command))
    assert exc.value.status_code==403
