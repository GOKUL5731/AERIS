import sqlite3
import os
import pytest
from fastapi import HTTPException
from backend import live_skills as skills, presence, report_team, live_reports


@pytest.fixture()
def local(monkeypatch,tmp_path):
    monkeypatch.setattr(skills,"DB",tmp_path/"test.db")
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(presence,"confirm",lambda *_:pytest.fail("Unexpected prompt"))
    monkeypatch.setattr(presence,"answer",lambda *_args,**_kw:pytest.fail("Unexpected AI"))
    turn=next(r.endpoint for r in presence.routes().routes if r.path.endswith("/turn"))
    return lambda text:turn(presence.Conversation(text=text,conversation_only=True))


def test_delegate_to_saved_workers_and_protect_notes(local,monkeypatch):
    local("Add task Read the draft")
    local("Remember details of private note")
    for spec in ["alpha tasks notes", "beta tasks reminders", "gamma health"]:
        live_reports.agent("create",spec,lambda:None)
    calls=[]
    original=skills.execute
    def observe(step):
        calls.append(step.kind)
        return original(step)
    monkeypatch.setattr(skills,"execute",observe)
    result=local("Use my agents to check my tasks, reminders and PC health")
    assert result["verified"] and "Read the draft" in result["reply"],result
    assert [r["agent"] for r in result["agents"]]==["beta","gamma"]
    assert calls==["list tasks","list reminders","health"]
    assert "private note" not in str(result)
    history=local("Show agent history")["reply"]
    assert "beta v1" in history and "Read the draft" not in history
    assert "Read the draft" not in result["spoken_summary"]
    result=local("Check my tasks and reminders")
    assert len(result["agents"])==1 and result["agents"][0]["agent"]=="beta"


def test_live_morning_briefing_and_partial_failure(local,monkeypatch):
    local("Add task Check equipment")
    def broken():
        raise OSError("private diagnostic")
    monkeypatch.setattr(skills,"health",broken)
    result=local("Give me a morning briefing")
    assert not result["verified"] and "Verified 2 of 3" in result["reply"],result
    assert "Check equipment" in result["reply"] and "private diagnostic" not in result["reply"]
    assert "failed" in local("show team history")["reply"]
    for phrase in ["use my agents to check tasks and delete files", "use my agents to check tasks without notes", "use my agents to run powershell"]:
        with pytest.raises(ValueError,match="No actions ran"):
            skills.plan(phrase)


def test_stop_and_remote_boundary(local):
    def stop():raise HTTPException(409,"Emergency stop")
    with pytest.raises(HTTPException):
        report_team.run("tasks health",stop)
    with sqlite3.connect(skills.DB) as db:
        assert db.execute("SELECT count(*) FROM report_runs").fetchone()==(0,)
    remote=next(r.endpoint for r in presence.routes(remote=True,registered=True).routes if r.path.endswith("/turn"))
    with pytest.raises(HTTPException) as exc:
        remote(presence.Conversation(text="Use my agents to check tasks and notes"))
    assert exc.value.status_code==403


def test_failed_group_is_split_and_only_requested_topics_are_read(local,monkeypatch):
    local("Add task Check equipment")
    live_reports.agent("create","office tasks reminders notes",lambda:None)
    real=skills.execute
    observed=[]
    def flaky(step):
        observed.append(step.kind)
        if step.kind=="list reminders":
            raise OSError
        return real(step)
    monkeypatch.setattr(skills,"execute",flaky)
    result=local("Check tasks and reminders")
    assert not result["verified"] and "Check equipment" in result["reply"]
    assert [c["sources"] for c in result["agents"] if not c["verified"]]==[["reminders"]]
    assert "list notes" not in observed
    assert observed.count("list tasks")==1
    assert observed.count("list reminders")==2
    assert local("Check tasks and reminders")["verified"] is False
    assert "Using another route" not in local("Show agent performance")["reply"]


def test_bad_group_changes_route_temporarily_without_repeating_reads(local,monkeypatch):
    from backend.agents.registry import AgentRegistry
    now=10000
    monkeypatch.setattr(report_team,"time",lambda:now)
    local("Add task Review private drawings")
    live_reports.agent("create","alpha tasks reminders notes",lambda:None)
    live_reports.agent("create","bravo tasks reminders",lambda:None)
    real=AgentRegistry.run_agent
    read=skills.execute
    calls=[]
    workers=[]
    def observe(step):
        calls.append(step.kind)
        return read(step)
    def broken(registry,agent_id,payload):
        worker=registry._agents[agent_id].spec
        assert list(payload)==worker.tools
        workers.append(worker.name)
        result=real(registry,agent_id,payload)
        if worker.name=="alpha" and len(payload)>1:
            result["summary"]="wrong data"
        return result
    monkeypatch.setattr(skills,"execute",observe)
    monkeypatch.setattr(AgentRegistry,"run_agent",broken)
    for _ in range(2):
        calls.clear()
        workers.clear()
        response=local("Check tasks and reminders")
        assert response["verified"] and "wrong data" not in response["reply"]
        assert "Review private drawings" in response["reply"]
        assert calls==["list tasks","list reminders"]
        assert workers==["alpha","tasks","reminders"]
    stats=local("Show agent performance")["reply"]
    assert "Using another route" in stats and "2 recovered" in stats
    assert "private drawings" not in stats and "wrong data" not in stats
    workers.clear()
    local("Add task A later reading")
    response=local("Check tasks and reminders")
    assert response["verified"] and workers==["bravo"]
    assert "A later reading" in response["reply"]
    assert local("Team briefing on tasks")["agents"][0]["agent"]=="alpha"
    full=report_team.run("tasks reminders",lambda:None,full=True)
    assert full.verified and workers[-3:]==["alpha","tasks","reminders"]
    with sqlite3.connect(skills.DB) as db:
        rows=list(db.execute("SELECT * FROM report_attempts"))
        assert "private drawings" not in str(rows) and "wrong data" not in str(rows)
        assert all(row[-1]>=0 for row in rows)
        db.execute("INSERT INTO report_agents VALUES('alpha',2,'tasks reminders')")
    monkeypatch.setattr(AgentRegistry,"run_agent",real)
    assert local("Check tasks and reminders")["agents"][0]["version"]==2
    now+=1801
    assert "Using another route" not in local("Show agent performance")["reply"]
    now+=86400
    assert "No recent attempts" in local("Show agent performance")["reply"]


def test_cancelled_report_never_trains_routing(local,monkeypatch):
    live_reports.agent("create","alpha tasks reminders",lambda:None)
    def abort(*args,**kw):
        raise HTTPException(423,"Stopped")
    monkeypatch.setattr(report_team,"delegate",abort)
    with pytest.raises(HTTPException):
        report_team.run("tasks reminders",lambda:None)
    assert "No recent attempts" in local("Show agent performance")["reply"]


def test_local_briefing_document(local,tmp_path,monkeypatch):
    from backend import office_export
    from docx import Document
    monkeypatch.setattr(office_export,"exports_folder",lambda:tmp_path)
    local("Add task Inspect telescope")
    for i in range(12):
        skills.notebook(skills.Step("task",f"Record observation {i}"))
    local("Remember details of private note")
    command="Prepare a Word report of my tasks and reminders"
    assert local(command)["suggestion"]==command
    assert not list(tmp_path.glob("*.docx"))
    result=local("Mira, "+command)
    assert result["verified"] and result["private"] and result["silent"],result
    doc=Document(next(tmp_path.glob("Aeris briefing-*.docx")))
    text="\n".join(p.text for p in doc.paragraphs)
    assert "Inspect telescope" in text and "private note" not in text and text in result["reply"]
    assert text.count("Record observation")==12
    def offline(*args,**kwargs):
        raise OSError()
    monkeypatch.setattr(report_team,"delegate",offline)
    result=local("Mira, "+command)
    assert not result["verified"] and "Nothing exported" in result["reply"]
    assert len(list(tmp_path.glob("*.docx")))==1
    remote=next(r.endpoint for r in presence.routes(remote=True,registered=True).routes if r.path.endswith("/turn"))
    with pytest.raises(HTTPException) as exc:
        remote(presence.Conversation(text=command))
    assert exc.value.status_code==403


@pytest.mark.skipif(os.getenv("AERIS_OFFICE_TEST")!="1",reason="requires Word")
def test_briefing_pdf(local,tmp_path,monkeypatch):
    from backend import desktop_research
    from pypdf import PdfReader
    monkeypatch.setattr(desktop_research,"target_dir",lambda:tmp_path)
    local("Add task Inspect telescope")
    local("Remind me in 10 minutes to Review invoices")
    result=local("Aeris, check my tasks, reminders and PC health, then save the results as Word and PDF on my desktop")
    assert result["verified"] and result["pdf_token"] and result["pdf_previews"],result
    text=" ".join(p.extract_text() for p in PdfReader(next(tmp_path.glob("*.pdf"))).pages)
    assert "Inspect telescope" in text and "Review invoices" in text and "Health" in text
    assert len(list(tmp_path.glob("*.docx")))==1


def test_constrained_export(local):
    for phrase in ("save my tasks and delete files as PDF","make a PDF report on my tasks and payroll",
                   "export my notes as PDF and email everyone"):
        result=local("Mira, "+phrase)
        assert not result["verified"] and "verify every topic" in result["reply"]
    assert report_team.export_request("export it as Word") is None


def test_retry_preserves_success_and_export_snapshot(local,tmp_path,monkeypatch):
    from backend import office_export
    from docx import Document
    monkeypatch.setattr(office_export,"exports_folder",lambda:tmp_path)
    local("Add task Review drawings")
    turn=next(r.endpoint for r in presence.routes().routes if r.path.endswith("/turn"))
    def follow(result,text):
        return turn(presence.Conversation(text=text,briefing_ref=result["briefing_ref"]))
    calls=[]
    def health():
        calls.append("health")
        if len(calls)==1:
            raise OSError()
        return "Battery at 80%"
    monkeypatch.setattr(skills,"health",health)
    original=local("Check my tasks and PC health")
    assert original["private"] and not original["verified"]
    blocked=follow(original,"save that as Word")
    assert not blocked["verified"] and not list(tmp_path.glob("*.docx"))
    local("Add task Later change")
    retry=follow(blocked,"retry only failed checks")
    assert not list(tmp_path.glob("*.docx"))
    assert retry["verified"] and "Later change" not in retry["reply"]
    assert "Review drawings" in retry["reply"] and "Battery at 80%" in retry["reply"]
    saved=follow(retry,"Could you turn that into a Word document?")
    assert saved["verified"] and len(calls)==2
    doc=Document(next(tmp_path.glob("*.docx")))
    assert "\n".join(p.text for p in doc.paragraphs)==retry["reply"].split("\n\nRechecked only")[0]
    remote=next(r.endpoint for r in presence.routes(remote=True,registered=True).routes if r.path.endswith("/turn"))
    with pytest.raises(HTTPException) as exc:
        remote(presence.Conversation(text="Save it as PDF",briefing_ref=retry["briefing_ref"]))
    assert exc.value.status_code==403
    monkeypatch.setattr(report_team,"monotonic",lambda:float("inf"))
    expired=follow(retry,"save this briefing as Word")
    assert not expired["verified"] and "expired" in expired["reply"]
    assert len(list(tmp_path.glob("*.docx")))==1


def test_retry_completes_pending_save_once(local,tmp_path,monkeypatch):
    from backend import desktop_research
    from docx import Document
    monkeypatch.setattr(desktop_research,"target_dir",lambda:tmp_path)
    local("Add task Check samples")
    def offline():
        raise OSError()
    monkeypatch.setattr(skills,"health",offline)
    failed=local("Aeris, check tasks and health then save the results as Word on my desktop")
    assert not failed["verified"] and not list(tmp_path.glob("*.docx"))
    local("Add task New sample")
    monkeypatch.setattr(skills,"health",lambda:"Battery full")
    turn=next(r.endpoint for r in presence.routes().routes if r.path.endswith("/turn"))
    body=presence.Conversation(text="try again",briefing_ref=failed["briefing_ref"])
    assert turn(body)["verified"]
    assert not turn(body)["verified"]
    doc,=tmp_path.glob("*.docx")
    text="\n".join(p.text for p in Document(doc).paragraphs)
    assert "Check samples" in text and "Battery full" in text and "New sample" not in text


@pytest.mark.skipif(os.getenv("AERIS_OFFICE_TEST")!="1",reason="requires Word")
def test_voice_followup_pdf(local,tmp_path,monkeypatch):
    from backend import desktop_research
    from pypdf import PdfReader
    monkeypatch.setattr(desktop_research,"target_dir",lambda:tmp_path)
    local("Add task Inspect telescope")
    original=local("Check my tasks and reminders")
    local("Add task Later change")
    turn=next(r.endpoint for r in presence.routes().routes if r.path.endswith("/turn"))
    request=presence.Conversation(text="Aeris, now save that as a PDF on my desktop",
                                  briefing_ref=original["briefing_ref"],conversation_only=True)
    result=turn(request)
    assert result["verified"] and result["pdf_token"] and result["pdf_previews"]
    text=" ".join(p.extract_text() for p in PdfReader(next(tmp_path.glob("*.pdf"))).pages)
    assert "Inspect telescope" in text and "Later change" not in text
