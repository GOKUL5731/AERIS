import os
import pytest
from fastapi import HTTPException
from backend import app_continuation as flow,app_work,desktop_context,presence

COMMAND=("Use Editor to fill Project name with April then click Apply prevew and verify Done appears "
         "then check Preview then use Studio to uncheck Preview then use Player to check Loop")


@pytest.fixture
def session(tmp_path,monkeypatch):
    import win32gui
    from backend import live_skills
    monkeypatch.setattr(live_skills,"DB",tmp_path/"routines.db")
    monkeypatch.setattr(presence,"DATA",tmp_path)
    flow.clear()
    apps={"editor":[10],"studio":[20,21],"player":[30],"chrome":[40,41]}
    windows={h:desktop_context.Target(h,os.getpid(),app) for app,ids in apps.items() for h in ids}
    titles={h:f"Demo {h}" for h in windows}
    monkeypatch.setattr(app_work,"find_windows",lambda app,*args:[windows[h] for h in apps[app]])
    monkeypatch.setattr(desktop_context,"target_for",lambda h:windows.get(h))
    monkeypatch.setattr(win32gui,"GetWindowText",lambda h:titles[h])
    actions=[]
    prompts=[]
    def run(data,*args):
        actions.append((data["hwnd"],data["verb"],data["label"]))
        if data["label"]=="Apply prevew":
            return False,{"nearby":["Apply preview"]}
        return True,"Verified"
    monkeypatch.setattr(app_work,"run_step",run)
    monkeypatch.setattr(app_work,"request_worker",lambda *_:(True,["Apply preview","Apply preview password"]))
    monkeypatch.setattr(presence,"confirm",lambda _,desc:prompts.append(desc) or True)
    def turn(text,choice="",remote=False):
        return presence.routes(remote=remote).routes[0].endpoint(presence.Conversation(text=text,choice=choice))
    yield turn,actions,prompts,titles
    flow.clear()


def test_resume_unavailable_does_not_claim_success(session,monkeypatch):
    turn,actions,_,_=session
    question=turn(COMMAND)
    assert question["verified"] is False
    before=list(actions)
    def unavailable(*args):
        raise OSError("window disappeared")
    monkeypatch.setattr(flow,"resume",unavailable)
    result=turn("second",choice=question["choice"])
    assert result["verified"] is False and "unavailable" in result["reply"]
    assert actions==before


def test_chain_resume_and_correct_without_replay(session):
    turn,actions,prompts,titles=session
    question=turn(COMMAND)
    assert question["choices"]==["Apply preview"],question
    assert "April" not in str(question)
    assert len(actions)==2
    token=question["choice"]
    question=turn("9",token)
    assert question["choice"]!=token and len(actions)==2
    assert "expired" in turn("one",token)["reply"]
    question=turn("first one",question["choice"])
    assert len(question["choices"])==2 and "Demo 21" in question["choices"][1]
    assert "April" not in prompts[-1] and "Apply preview" in prompts[-1]
    result=turn("rendu",question["choice"])
    assert result["verified"] and "3 · Player" in result["reply"]
    assert "routine_draft" not in result  # contains a filled field
    assert "remaining steps" in result["spoken_summary"]
    assert "April" not in str(result["delivery"])
    assert actions==[(10,"fill","Project name"),(10,"click","Apply prevew"),(10,"click","Apply preview"),
                     (10,"check","Preview"),(21,"uncheck","Preview"),(30,"check","Loop")]
    assert not flow._pending and not presence.desktop.locked()


@pytest.mark.parametrize("reason",["cancel","expired","window","deny","emergency","remote"])
def test_continuation_stops(session,monkeypatch,reason):
    turn,actions,prompts,titles=session
    token=turn(COMMAND)["choice"]
    if reason=="remote":
        with pytest.raises(HTTPException) as e:
            turn("one",token,True)
        assert e.value.status_code==403
        assert token in flow._pending
        return
    if reason=="expired":
        from dataclasses import replace
        flow._pending[token]=replace(flow._pending[token],deadline=0)
    if reason=="window":
        titles[10]="Other project"
    if reason=="deny":
        monkeypatch.setattr(presence,"confirm",lambda *_:False)
    if reason=="emergency":
        flow.clear()
    result=turn("cancel" if reason=="cancel" else "1",token)
    assert not result["verified"] and len(actions)==2
    assert not flow._pending and not presence.desktop.locked()


def test_never_retry_unverified_click(session,monkeypatch):
    turn,actions,_,_=session
    def unverified(data,*args):
        actions.append(data["verb"])
        return False,"Sent the click but did not verify the result."
    monkeypatch.setattr(app_work,"run_step",unverified)
    reply=turn("Use Editor to click Apply and verify Ready appears then check Preview")
    assert "choice" not in reply and actions==["click"]


def test_bind_adjacent_verification_before_running():
    command="Use Editor to click Apply then verify Ready is visible then check Preview"
    assert app_work.workflow(command)
    assert app_work.parse(command)[1][0]=={"verb":"click","label":"Apply","expected":"Ready"}
    with pytest.raises(ValueError):
        app_work.workflow("Use Editor to click Apply then check Preview")


def test_pending_data_released_when_expired():
    import time
    q=flow.Question((),("Option",))
    state=flow.Checkpoint(("Use Editor to list controls",),0,q,time.monotonic()+.03)
    token=state.prompt()["choice"]
    timer=flow._timers[token]
    timer.join(timeout=1)
    assert token not in flow._pending and token not in flow._timers

@pytest.mark.skipif(os.name!="nt",reason="Windows controls")
def test_real_workflow_choice(tmp_path,monkeypatch):
    import subprocess,sys
    from pathlib import Path
    import win32gui as gui
    import win32con as con
    from backend import live_apps
    children=[]
    targets=[]
    try:
        for _ in range(3):
            child=subprocess.Popen([sys.executable,"-I",str(Path(__file__).with_name("control_fixture.py"))],
                                   stdout=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
            children.append(child)
            hwnd=int(child.stdout.readline())
            assert gui.GetClassName(hwnd)=="AerisControlTest"
            targets.append(desktop_context.target_for(hwnd))
        assert len({t.pid for t in targets})==3
        monkeypatch.setattr(live_apps,"windows",lambda:targets)
        monkeypatch.setattr(live_apps,"match_target",lambda w,name:w in {"editor":targets[:1],"studio":targets[1:]}[name])
        from backend import live_skills
        monkeypatch.setattr(live_skills,"DB",tmp_path/"routines.db")
        monkeypatch.setattr(presence,"DATA",tmp_path)
        approvals=[]
        monkeypatch.setattr(presence,"confirm",lambda _,question:approvals.append(question) or True)
        turn=presence.routes().routes[0].endpoint
        def checked():
            return [gui.SendMessage(gui.GetDlgItem(t.hwnd,101),con.BM_GETCHECK,0,0) for t in targets]
        assert checked()==[0,0,0]
        question=turn(presence.Conversation(text="Use Editor to check Preview then use Studio to check Preview then use Editor to uncheck Preview"))
        assert checked()==[1,0,0] and len(question["choices"])==2,question
        assert len(approvals)==1
        response=turn(presence.Conversation(text="second one",choice=question["choice"]))
        assert response["verified"] and checked()==[0,0,1],response
        assert len(approvals)==3
        replay=turn(presence.Conversation(text="first",choice=question["choice"]))
        assert "expired" in replay["reply"] and checked()==[0,0,1]
        draft=response["routine_draft"]
        saved=turn(presence.Conversation(text="Save routine preview test: "+draft))
        assert "Saved" in saved["reply"] and checked()==[0,0,1]
        probe="""from backend import live_routines,live_skills
from pathlib import Path
import sys
live_skills.DB=Path(sys.argv[1])
step,=live_routines.resolve("Run routine preview test")
assert step.kind=="app_work"
print(step.value)"""
        loaded=subprocess.check_output([sys.executable,"-c",probe,str(live_skills.DB)],
                                       cwd=Path(__file__).resolve().parents[1],text=True)
        assert loaded.strip()==draft
        question=turn(presence.Conversation(text="Run routine preview test"))
        assert checked()==[1,0,1] and "choices" in question
        done=turn(presence.Conversation(text="first",choice=question["choice"]))
        assert done["verified"] and checked()==[0,1,1]
        removed=turn(presence.Conversation(text="Remove routine preview test"))
        assert "Removed" in removed["reply"]
    finally:
        for t in targets:
            if t and gui.IsWindow(t.hwnd):
                gui.PostMessage(t.hwnd,con.WM_CLOSE,0,0)
        for child in children:
            child.wait(timeout=5)


def test_save_corrected_recipe_and_resolve_again(session,monkeypatch):
    from backend import live_routines
    turn,actions,prompts,titles=session
    q=turn("Use Editor to click Apply prevew and verify Done appears then use Studio to check Preview")
    assert "routine_draft" not in q
    q=turn("first",q["choice"])
    result=turn("second",q["choice"])
    expected="Use Editor to click Apply preview and verify Done appears then Use Studio to check Preview"
    assert result["routine_draft"]==expected
    assert "No saved" in turn("List routines")["reply"]
    assert "Saved" in turn("Save routine preview mode: "+expected)["reply"]
    assert expected in prompts[-1]
    assert live_routines.resolve("preview mode")==[]
    assert "preview mode" in turn("List routines")["reply"]
    actions.clear()
    replay=turn("Run routine preview mode")
    assert replay["choices"] and actions==[(10,"click","Apply preview")]
    assert "Demo 20" in replay["choices"][0]
    assert turn("1",replay["choice"])["verified"]
    assert actions[-1]==(20,"check","Preview")
    monkeypatch.setattr(presence,"confirm",lambda *_:False)
    actions.clear()
    assert "Cancelled" in turn("Run routine preview mode")["reply"]
    assert not actions


@pytest.mark.parametrize("unsafe",[
    "Use Editor to fill Name with Private",
    "Use Editor to click Delete",
    "Use Editor to check Password",
    "Copy field Name from Editor to field Target in Studio",
    "Use Editor to verify 987654 is visible",
])
def test_private_or_unchecked_steps_are_not_saved(session,unsafe):
    from backend import live_routines
    with pytest.raises(ValueError):
        live_routines.resolve("Save routine example: "+unsafe)


def test_correction_cannot_inject_steps():
    from backend.live_routines import replay_command
    assert replay_command(("Use Editor to click Preview and verify Done appears",),
                          [(0,0,"Preview then check Publish")]) is None


@pytest.mark.parametrize("mode", ["ok", "changed", "unverified", "cancel"])
def test_profile_workflow_preserves_progress(session,monkeypatch,mode):
    from backend import browser_choice
    turn,actions,prompts,titles=session
    profiles=[("Default","Personal"),("Profile 8","Work")]
    monkeypatch.setattr(browser_choice,"profiles",lambda:profiles)
    launched=[]
    def launch(app,folder):
        launched.append((app,folder))
        return False if mode=="unverified" else 41
    monkeypatch.setattr(presence,"launch",launch)
    question=turn("Use Player to check Loop then open Chrome and list controls")
    assert question["choices"]==["Personal","Work"],question
    assert len(actions)==1
    if mode=="changed":
        profiles.reverse()
    result=turn("cancel" if mode=="cancel" else "open 2 profile",question["choice"])
    assert not flow._pending
    if mode=="ok":
        assert launched==[("chrome","Profile 8")]
        assert browser_choice.preference()=="Profile 8"
        assert actions==[(30,"check","Loop"),(41,"list","")]
        assert result["verified"]
    else:
        assert len(actions)==1 and not browser_choice.preference()
        assert bool(launched)==(mode=="unverified")


@pytest.mark.parametrize("method",["accessible","visual"])
def test_delayed_effect_recheck_preserves_verified_steps(session,monkeypatch,method):
    turn,actions,prompts,titles=session
    checks=[]
    def run(data,*args):
        actions.append(data["verb"])
        if data["verb"]=="click":
            return False,{"check_effect":method}
        return True,"done"
    def inspect(data,*args):
        checks.append(data)
        return len(checks)>=3,"checked"
    monkeypatch.setattr(app_work,"run_step",run)
    monkeypatch.setattr(app_work,"request_worker",inspect)
    response=turn("Use Editor to fill Project name with April then click Apply and verify Ready appears then check Preview then use Player to check Loop")
    assert response["choices"]==["Check again","Cancel"]
    assert response["workflow"]==dict(app=1,apps=2,total=4,verified=1,state="waiting",checking=True)
    assert "April" not in str(response)
    assert actions==["fill","click"]
    token=response["choice"]
    waiting=turn("check again",token)
    assert waiting["choice"]!=token and "expired" in turn("1",token)["reply"]
    assert actions==["fill","click"]
    response=turn("yes",waiting["choice"])
    assert waiting["workflow"]==dict(app=1,apps=2,total=4,verified=1,state="waiting",checking=True)
    assert response["workflow"]==dict(app=2,apps=2,total=4,verified=4,state="completed",checking=False)
    assert response["verified"] and actions==["fill","click","check","check"]
    assert len(checks)==3 and not flow._pending
    assert all(c["hwnd"]==10 and c["verb"]==("verify_text" if method=="visual" else "verify_effect") for c in checks)
    assert all("April" not in p and "Apply" not in p for p in prompts[1:])


@pytest.mark.parametrize("reason",["cancel","window","expired","remote"])
def test_check_only_never_resends(session,monkeypatch,reason):
    turn,actions,_,titles=session
    def run(data,*args):
        actions.append(data["verb"])
        return False,{"check_effect":"accessible"}
    monkeypatch.setattr(app_work,"run_step",run)
    monkeypatch.setattr(app_work,"request_worker",lambda *_:(False,"not ready"))
    question=turn("Use Editor to click Apply and verify Ready appears then check Preview")
    token=question["choice"]
    if reason=="remote":
        with pytest.raises(HTTPException) as exc:
            turn("check again",token,True)
        assert exc.value.status_code==403
    else:
        if reason=="window":
            titles[10]="Different file"
        elif reason=="expired":
            from dataclasses import replace
            flow._pending[token]=replace(flow._pending[token],deadline=0)
        result=turn("2" if reason=="cancel" else "1",token)
        assert not result["verified"] and not flow._pending
    assert actions==["click"]


def test_readonly_probe_rejects_ambiguous_and_wrong_state():
    from types import SimpleNamespace
    from backend.control_worker import observed
    toggle=SimpleNamespace(ToggleState=1)
    control=SimpleNamespace(ProcessId=11,IsPassword=False,IsEnabled=True,GetPattern=lambda _:toggle)
    patterns=SimpleNamespace(TogglePattern=1)
    data=dict(operation="check",label="Loop",expected="Ready",pid=11)
    items=[("checkbox","Loop",control),("button","Ready",control)]
    assert observed(items,data,patterns)
    assert not observed(items+items,data,patterns)
    toggle.ToggleState=0
    assert not observed(items,data,patterns)
    assert not observed(items,dict(data,operation="click",expected=""),patterns)


@pytest.mark.parametrize("mode",["cancel","changed","emergency","remote","corrupt","expiry","resume"])
def test_local_recovery_receipt(session,mode):
    from backend import desktop_recovery as recovery
    import sqlite3
    from contextlib import closing
    turn,actions,_,titles=session
    prompt=turn("Use Studio to check Preview then use Player to check Loop")
    token=prompt["choice"]
    assert recovery.available() and token in flow._persisted
    raw=recovery.location().read_bytes()
    assert b"Preview" not in raw and token.encode() not in raw and b"Demo 20" not in raw
    if mode=="remote":
        with pytest.raises(HTTPException) as exc:
            turn("Resume desktop task",remote=True)
        assert exc.value.status_code==403 and recovery.available()
        return
    if mode=="changed":
        titles[20]="Different window"
    if mode=="emergency":
        (presence.DATA/"emergency_stop.json").write_text('{"active":false}')
    if mode in {"corrupt","expiry"}:
        with closing(sqlite3.connect(recovery.location())) as db, db:
            db.execute("UPDATE choices SET body=x'00'" if mode=="corrupt" else "UPDATE choices SET expires=0")
    restored=turn("Cancel desktop task" if mode=="cancel" else "Mira, resume my last desktop task")
    assert actions==[]
    assert "expired" in turn("1",token)["reply"]
    if mode=="resume":
        assert restored["choices"]==prompt["choices"] and restored["choice"]!=token
        assert turn("2",restored["choice"])["verified"]
        assert actions==[(21,"check","Preview"),(30,"check","Loop")]
    else:
        assert not restored["verified"]
    assert not recovery.available()


def test_fields_never_saved_for_desktop_recovery(session):
    from backend import desktop_recovery as recovery
    turn,_,_,_=session
    prompt=turn(COMMAND)
    assert prompt["choice"] not in flow._persisted
    assert not recovery.available()
    assert "No recent" in turn("Resume desktop task")["reply"]


@pytest.mark.parametrize("failure",["owner","deadline","stop","expired"])
def test_worker_guard_blocks_invalid_request(session,failure):
    import psutil
    import time
    from backend import desktop_recovery as recovery,dispatch_guard
    from pathlib import Path
    pid=os.getpid()
    record=dict(path=str(recovery.location()),id="test",expires=time.time()+60,body="ab",
                owner=pid,born=psutil.Process().create_time())
    data=dict(deadline=time.monotonic()+60,stop_file=str(presence.DATA/"emergency_stop.json"),
              recovery=record)
    if failure=="owner":
        record["born"]-=2
    elif failure=="deadline":
        data["deadline"]=0
    elif failure=="expired":
        record["expires"]=0
    else:
        Path(data["stop_file"]).write_text('{"active":true}')
    assert not dispatch_guard.commit(data)
    assert not recovery.available()


def test_field_workflows_never_prepare_dispatch_records(session,monkeypatch):
    from backend import desktop_recovery as recovery
    import time
    turn,_,_,_=session
    question=turn(COMMAND)
    state=flow._pending[question["choice"]]
    @recovery.journal
    def prepare():
        return recovery.dispatch_record(state,False)
    assert not prepare()
    assert not recovery.location().exists()


def test_loop_continues_at_selected_window_only(session):
    turn,actions,prompts,titles=session
    command="For each app Editor, Studio, Player: check Preview then select tab Details"
    assert "Saved" in turn("Save routine view check: "+command)["reply"]
    question=turn("Run routine view check")
    assert question["workflow"]==dict(app=2,apps=3,total=6,verified=2,state="waiting",checking=False)
    assert len(question["choices"])==2 and "Demo 21" in question["choices"][1]
    assert actions==[(10,"check","Preview"),(10,"select tab","Details")]
    result=turn("rendu",question["choice"])
    assert result["verified"],result
    assert actions==[(h,op,label) for h in (10,21,30) for op,label in
                     (("check","Preview"),("select tab","Details"))]
    assert "expired" in turn("1",question["choice"])["reply"]
    assert len(actions)==6


def test_loop_stops_after_cancel_and_rejects_remote(session):
    turn,actions,_,_=session
    command="For each app Editor, Studio, Player: check Preview"
    with pytest.raises(HTTPException) as exc:
        turn(command,remote=True)
    assert exc.value.status_code==403 and not actions
    question=turn(command)
    cancelled=turn("cancel",question["choice"])
    assert cancelled["workflow"]==dict(app=2,apps=3,total=3,verified=1,state="cancelled",checking=False)
    assert actions==[(10,"check","Preview")]


def test_live_stop_keeps_verified_progress(session,monkeypatch):
    _,actions,_,_=session
    key="d"*32
    def run(data,*args):
        actions.append(data["verb"])
        assert presence.request_desktop_stop(key)
        return True,"Verified"
    monkeypatch.setattr(app_work,"run_step",run)
    turn=presence.routes().routes[0].endpoint
    reply=turn(presence.Conversation(text="Use Editor to fill Project name with April then check Preview then use Player to check Loop",activity_id=key))
    assert actions==["fill"]
    assert not reply["verified"] and reply["stopped"]
    assert reply["workflow"]["verified"]==1 and reply["workflow"]["state"]=="stopped"
    assert "1 of 3" in reply["reply"] and "April" not in str(reply)


def test_live_progress_and_failure_do_not_expose_content(session,monkeypatch):
    turn,actions,_,_=session
    router=presence.routes()
    stage=next(r.endpoint for r in router.routes if "activity/" in r.path)
    send=next(r.endpoint for r in router.routes if r.path.endswith("/turn"))
    key="a"*32
    def run(data,*args):
        info=stage(key)
        assert info["workflow"]==dict(total=3,verified=len(actions),app=1,apps=2,
                                      state="running",checking=False)
        assert "April" not in str(info)
        actions.append(data["verb"])
        return len(actions)==1,"Failed to verify"
    monkeypatch.setattr(app_work,"run_step",run)
    result=send(presence.Conversation(text="Use Editor to fill Project name with April then check Preview then use Player to check Loop",activity_id=key))
    assert actions==["fill","check"] and not result["verified"]
    assert result["workflow"]==dict(total=3,verified=1,app=1,apps=2,state="stopped",checking=False)
    assert "1 of 3" in result["spoken_summary"]
    assert stage(key)=={"phase":""}
    assert "workflow" not in turn("List tasks")


def test_review_pending_without_consuming_or_replaying(session):
    import re
    turn,actions,_,titles=session
    first=turn("Use Player to check Loop then use Studio to check Preview")
    second=turn("Use Studio to check Loop then use Player to check Preview")
    assert actions==[(30,"check","Loop")]
    before=dict(flow._pending)
    report=turn("Mira, where did we leave off on my PC?")
    assert report["private"] and "1 of 2 steps verified" in report["reply"],report
    assert "Demo" not in str(report) and "Preview" not in str(report)
    assert before==flow._pending and "choice" not in report
    numbers=re.findall(r"Task (\d{6})",report["reply"])
    assert len(numbers)==2 and len(set(numbers))==2
    assert "Several" in turn("Resume desktop task for Studio")["reply"]
    assert "couldn't find" in turn("Cancel desktop task for Player")["reply"]
    assert before==flow._pending
    result=turn("Resume desktop task "+numbers[1])
    assert result["choices"]==first["choices"] and result["choice"]!=first["choice"]
    assert first["choice"] not in flow._pending and second["choice"] in flow._pending
    assert turn("1",result["choice"])["verified"]
    assert actions==[(30,"check","Loop"),(20,"check","Preview")]
    assert "Cancelled" in turn("Cancel desktop task #"+numbers[0])["reply"]
    assert not flow._pending


def test_pending_review_revalidates_and_stays_local(session):
    turn,actions,_,titles=session
    question=turn("Use Studio to check Preview then use Player to check Loop")
    with pytest.raises(HTTPException) as exc:
        turn("Show my unfinished desktop tasks",remote=True)
    assert exc.value.status_code==403
    assert "Task " in turn("What was I doing on my desktop?")["reply"]
    titles[20]="Another project"
    assert "No recent" in turn("list pending desktop tasks")["reply"]
    assert "couldn't find" in turn("Resume desktop task for Studio")["reply"]
    assert question["choice"] in flow._pending and not actions


def test_pending_review_in_live_question_preserves_selection(session,monkeypatch):
    turn,actions,_,_=session
    prompt=turn("Use Studio to check Preview then use Player to check Loop")
    monkeypatch.setattr(presence,"answer",lambda *_:pytest.fail("Sent a local status request to chat"))
    report=turn("Where did we leave off on my PC?",prompt["choice"])
    assert report["aside"] and report["private"] and "choose a window" in report["reply"]
    assert not actions and prompt["choice"] in flow._pending
    assert turn("1",prompt["choice"])["verified"]
    assert actions==[(20,"check","Preview"),(30,"check","Loop")]


def test_recover_by_app_after_losing_live_state(session):
    turn,actions,_,_=session
    prompt=turn("Use Player to check Loop then use Studio to check Preview")
    token=prompt["choice"]
    with flow._lock:
        flow._timers.pop(token).cancel()
        flow._pending.pop(token)
        flow._persisted.remove(token)
    report=turn("Show my unfinished desktop tasks")
    assert "1 of 2" in report["reply"]
    restored=turn("Aeris, resume my desktop task for Studio")
    assert restored["choice"]!=token and restored["choices"]==prompt["choices"]
    assert turn("2",restored["choice"])["verified"]
    assert actions==[(30,"check","Loop"),(21,"check","Preview")]


def test_deferred_stores_only_remaining_steps_and_claims_once(session,monkeypatch):
    from backend import desktop_recovery, deferred_work
    import re, time
    turn,actions,_,titles=session
    question=turn("Use Player to check Loop then use Studio to check Preview")
    saved=turn("Save this task for later",question["choice"])
    assert "seven days" in saved["reply"],saved
    number=re.search(r"\d{6}",saved["reply"])[0]
    assert not flow._pending and not desktop_recovery.available()
    assert b"Preview" not in desktop_recovery.location().read_bytes()
    with deferred_work.storage() as db:
        assert deferred_work.read(db.execute("SELECT * FROM deferred").fetchone())==("Use Studio to check Preview",)
    assert "expired" in turn("1",question["choice"])["reply"]
    tomorrow=time.time()+86400
    monkeypatch.setattr(time,"time",lambda:tomorrow)
    titles[20]="Tomorrow"
    report=turn("Show my saved desktop tasks")
    assert number in report["reply"] and "Tomorrow" not in str(report)
    review=turn("Resume saved desktop task "+number)
    assert "Tomorrow" in review["reply"] and "Demo 20" not in str(review)
    other=turn("Continue my saved desktop task")
    assert actions==[(30,"check","Loop")]
    assert turn("1",review["choice"])["verified"]
    assert not turn("2",other["choice"])["verified"]
    assert actions==[(30,"check","Loop"),(20,"check","Preview")]
    assert "No matching" in turn("List saved desktop tasks")["reply"]


@pytest.mark.parametrize("mode",["remote","forget","changed","expiry","cancel","corrupt","stop"])
def test_deferred_guards(session,mode):
    from backend import deferred_work
    turn,actions,_,titles=session
    q=turn("Use Studio to check Preview then use Player to check Loop")
    saved=turn("Pause this workflow for later",q["choice"])
    assert "seven days" in saved["reply"]
    if mode=="remote":
        with pytest.raises(HTTPException) as e:
            turn("Resume saved desktop task",remote=True)
        assert e.value.status_code==403
        return
    review=turn("Resume saved desktop task")
    if mode=="cancel":
        assert "still saved" in turn("Cancel",review["choice"])["reply"]
        assert "Task " in turn("Show saved desktop tasks")["reply"]
        return
    if mode=="changed":
        titles[20]="Switched"
    if mode=="forget":
        assert "Removed" in turn("Forget saved desktop task")["reply"]
    if mode=="stop":
        flow.clear()
    if mode in {"expiry","corrupt"}:
        with deferred_work.storage() as db:
            db.execute("UPDATE deferred SET expires=0" if mode=="expiry" else "UPDATE deferred SET body=x'00'")
    assert not turn("1",review["choice"])["verified"]
    assert not actions


def test_deferred_rejects_form_fields_and_preserves_question(session):
    turn,actions,_,_=session
    q=turn(COMMAND)
    result=turn("Save this task for later",q["choice"])
    assert result["aside"] and "April" not in str(result)
    assert q["choice"] in flow._pending
    assert "No matching" in turn("List saved desktop tasks")["reply"]


def test_remaining_plan_preserves_correction_without_replaying_prefix():
    from backend.live_routines import replay_command
    parts=("Use Studio to check A then check B then check C","Use Player to uncheck Loop")
    assert replay_command(parts,((0,2,"Corrected"),),offset=1)=="Use Studio to check B then check Corrected then Use Player to uncheck Loop"


def test_saved_task_indicator_is_local_and_does_not_decrypt(session,monkeypatch):
    from backend import deferred_work
    turn,_,_,_=session
    prompt=turn("Use Studio to check Preview then use Player to check Loop")
    assert prompt["can_defer"]
    saved=turn("Save this task for later",prompt["choice"])
    assert saved["verified"] and deferred_work.available()
    report=turn("Show my saved desktop tasks")
    assert report["private"] and report["verified"] is None
    assert report["saved_tasks"][0]["steps"]==2
    assert report["saved_tasks"][0]["app"]=="Studio"
    assert "Demo 20" not in str(report)
    monkeypatch.setattr(deferred_work,"read",lambda row:pytest.fail("Unexpected decryption during polling"))
    monkeypatch.setattr(presence,"notebook",lambda *_:[])
    due=next(r.endpoint for r in presence.routes().routes if r.path.endswith("/due"))
    assert due("live")=={"items":[],"desktop_saved":True}
    assert due("other")=={"items":[]}
    with deferred_work.storage() as db:
        db.execute("UPDATE deferred SET expires=0")
    assert due("live")=={"items":[]}


CORRECTABLE="Use Editor to click Apply prevew and verify Done appears then check Preview"


def test_verified_control_correction_reused_and_forgotten(session):
    from backend import control_memory
    turn,actions,prompts,_=session
    q=turn(CORRECTABLE)
    assert q["choices"]==["Apply preview"]
    assert not control_memory.location().exists()
    assert turn("first",q["choice"])["verified"]
    assert b"Apply preview" not in control_memory.location().read_bytes()
    report=turn("Show control corrections")
    assert report["private"] and report["silent"] and "Apply preview" in report["reply"]
    actions.clear()
    prompts.clear()
    repeated=turn(CORRECTABLE)
    assert repeated["verified"] and "Apply preview" in repeated["routine_draft"]
    assert actions==[(10,"click","Apply preview"),(10,"check","Preview")]
    assert len(prompts)==1 and "previous run" in prompts[0] and "Apply preview" in prompts[0]
    assert "Cleared 1" in turn("Forget control corrections")["reply"]
    assert turn(CORRECTABLE)["choices"]==["Apply preview"]


@pytest.mark.parametrize("reason",["expected","duplicate","refuse","absent","corrupt","expired","original","remote"])
def test_corrected_label_requires_live_evidence(session,reason,monkeypatch):
    from backend import control_memory
    from contextlib import closing
    import sqlite3
    turn,actions,prompts,_=session
    q=turn(CORRECTABLE)
    assert turn("1",q["choice"])["verified"]
    actions.clear()
    prompts.clear()
    if reason=="remote":
        with pytest.raises(HTTPException) as e:
            turn("Show saved control corrections",remote=True)
        assert e.value.status_code==403
        return
    if reason in ("duplicate","absent","original"):
        items={"duplicate":["Apply preview","Apply preview"],"absent":["Other"],"original":["Apply prevew","Apply preview"]}[reason]
        monkeypatch.setattr(app_work,"request_worker",lambda *_:(True,items))
    if reason=="refuse":
        monkeypatch.setattr(presence,"confirm",lambda *_:False)
    if reason in ("expired","corrupt"):
        with closing(sqlite3.connect(control_memory.location())) as db,db:
            db.execute("UPDATE corrections SET stamp=0" if reason=="expired" else "UPDATE corrections SET body=x'00'")
    result=turn(CORRECTABLE.replace("Done","Ready") if reason=="expected" else CORRECTABLE)
    assert not result.get("verified") and all(row[2]!="Apply preview" for row in actions)
    if reason=="refuse":
        assert not actions


def test_correction_late_in_workflow_does_not_repeat_completed_steps(session):
    turn,actions,_,_=session
    text=CORRECTABLE.replace("to click","to check Loop then click")
    q=turn(text)
    assert turn("1",q["choice"])["verified"]
    actions.clear()
    assert turn(text)["verified"]
    assert actions==[(10,"check","Loop"),(10,"click","Apply preview"),(10,"check","Preview")]


def test_no_control_learning_from_workflow_with_form_values(session):
    from backend import control_memory
    turn,_,_,_=session
    q=turn(COMMAND)
    turn("1",q["choice"])
    assert not control_memory.location().exists()
