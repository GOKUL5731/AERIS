import sqlite3
import pytest
from fastapi import HTTPException
from backend import live_skills, live_reports, presence


@pytest.fixture
def session(tmp_path,monkeypatch):
    monkeypatch.setattr(live_skills,"DB",tmp_path/"case.db")
    monkeypatch.setattr(presence,"DATA",tmp_path)
    approvals=[]
    monkeypatch.setattr(presence,"confirm",lambda source,label:approvals.append(label) or True)
    monkeypatch.setattr(presence,"answer",lambda *a,**kw:pytest.fail("Unexpected model"))
    def ask(text,remote=False,**kw):
        turn=next(r.endpoint for r in presence.routes(remote=remote).routes if r.path.endswith("/turn"))
        return turn(presence.Conversation(text=text,**kw))
    return ask,approvals


def test_version_lifecycle(session):
    ask,prompts=session
    ask("Add task Prepare confidential itinerary")
    created=ask("Create agent Morning for tasks and reminders")
    assert created["verified"] and created["private"] and created["silent"]
    assert "confidential itinerary" in created["reply"]
    assert ask("Update agent Morning for notes")["verified"]
    assert ask("Update agent Morning for reminders")["verified"]
    assert len(prompts)==3
    assert ask("List agents")["agent_profile"]["names"]==["morning"]
    assert ask("Inspect agent Morning")["agent_profile"]["versions"]==[2,1]
    assert "No earlier" not in ask("Run agent Morning")["reply"]
    assert len(prompts)==3
    restored=ask("Restore agent Morning version 1")
    assert restored["verified"] and restored["agent_profile"]["version"]==4
    assert "confidential itinerary" in restored["reply"] and len(prompts)==4
    result=ask("Benchmark agent Morning")
    assert result["verified"] and "3/3 verified" in result["reply"]
    info=ask("Inspect agent Morning")
    assert "4/4 verified" in info["reply"] and "median" in info["reply"]
    assert "confidential" not in str(result)+str(info)
    assert not ask("Restore agent Morning version 99")["verified"]
    assert ask("Inspect agent Morning")["agent_profile"]["version"]==4
    with sqlite3.connect(live_skills.DB) as db:
        assert "confidential" not in str(db.execute("SELECT * FROM direct_agent_checks").fetchall())


def test_failed_agent_is_not_completed(session,monkeypatch):
    ask,_=session
    result=ask("Run agent Missing")
    assert not result["verified"] and "No such" in result["reply"]
    assert ask("Create agent Daily for tasks")["verified"]
    original=live_reports.delegate
    attempts=[]
    def flaky(*a,**kw):
        attempts.append(1)
        if len(attempts) in (2,4):
            raise ValueError("sensitive contents")
        return original(*a,**kw)
    monkeypatch.setattr(live_reports,"delegate",flaky)
    result=ask("Benchmark agent Daily")
    assert not result["verified"] and "2/3 verified" in result["reply"]
    assert not ask("Update agent Daily for notes")["verified"]
    info=ask("Inspect agent Daily")
    assert "3/4 verified" in info["reply"] and "sensitive" not in info["reply"]
    assert info["agent_profile"]["version"]==1
    with sqlite3.connect(live_skills.DB) as db:
        assert db.execute("SELECT COUNT(*) FROM direct_agent_checks").fetchone()==(4,)


def test_local_only(session):
    ask,_=session
    assert ask("Create agent Daily for tasks")["verified"]
    for prompt in ("Inspect agent Daily","Benchmark agent Daily","Restore agent Daily version 1"):
        with pytest.raises(HTTPException) as exc:
            ask(prompt,remote=True)
        assert exc.value.status_code==403
    assert "Say Aeris" in ask("Run agent Daily",conversation_only=True)["reply"]
    assert ask("Run agent Daily",conversation_only=True,wake_detected=True)["verified"]


def test_recovered_run_keeps_failed_metric(session,monkeypatch):
    ask,_=session
    ask("Add task Check invoices")
    assert ask("Create agent Daily for tasks and reminders")["verified"]
    original=live_reports.delegate
    def fail_group(name, tools, stop, **kwargs):
        summary=original(name,tools,stop,**kwargs)
        if name=="daily":
            raise ValueError("private validation data")
        return summary
    monkeypatch.setattr(live_reports,"delegate",fail_group)
    result=ask("Run agent Daily")
    assert result["verified"] and "Check invoices" in result["reply"]
    assert [c["agent"] for c in result["agents"]]==["tasks","reminders"]
    assert result["briefing_ref"] and "private validation data" not in result["reply"]
    info=ask("Inspect agent Daily")["reply"]
    assert "1/2 verified" in info and "1 recovered" in info


def test_partial_failure_and_retry(session,monkeypatch):
    ask,_=session
    ask("Add task Prepare slides")
    assert ask("Create agent Daily for tasks and reminders")["verified"]
    execute = live_skills.execute
    seen=[]
    def unavailable(step):
        seen.append(step.kind)
        if step.kind=="list reminders":
            raise OSError("private data")
        return execute(step)
    monkeypatch.setattr(live_skills,"execute",unavailable)
    result=ask("Run agent Daily")
    assert not result["verified"] and "Prepare slides" in result["reply"]
    assert seen.count("list tasks")==1
    assert [c["verified"] for c in result["agents"]]==[True,False]
    monkeypatch.setattr(live_skills,"execute",execute)
    ask("Add task Later change")
    retry=ask("Retry failed checks",briefing_ref=result["briefing_ref"])
    assert retry["verified"] and "Prepare slides" in retry["reply"] and "Later change" not in retry["reply"]
