import sqlite3
from contextlib import closing
import pytest
from backend import presence,live_skills,live_apps,site_navigation as sites,embedded_browser as panel,mixed_sequence as seq

@pytest.fixture
def local(monkeypatch,tmp_path):
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(live_skills,"DB",tmp_path/"tasks.db")
    monkeypatch.setattr(live_apps,"absent",lambda name:True)
    monkeypatch.setattr(presence,"confirm",lambda *_:pytest.fail("unexpected approval"))
    monkeypatch.setattr(panel.available,"is_set",lambda:True)
    monkeypatch.setattr(sites,"_cache",{})
    monkeypatch.setattr(seq,"_pending",{})
    monkeypatch.setattr(sites,"search",lambda q:["https://northwind.edu/"])
    monkeypatch.setattr(sites,"product_page",lambda u:(u,'<title>Northwind</title><a href="/login">Student Portal</a>'))
    visits=[]
    def go(job):
        visits.append(job.value)
        job.finish(True,"Loaded (northwind.edu).")
    monkeypatch.setattr(panel.requests,"put_nowait",go)
    endpoint=presence.routes().routes[0].endpoint
    def send(text,choice=""):
        return endpoint(presence.Conversation(text=text,choice=choice))
    return send,visits

def bound_launch(text,name,handle):
    assert handle==12
    return live_apps.WindowResult(text,name,object())


def tasks():
    with closing(sqlite3.connect(live_skills.DB)) as db:
        return db.execute("select body from items order by id").fetchall()


@pytest.fixture
def office(local,tmp_path,monkeypatch):
    from backend import live_projects,workbook_register,table_questions
    monkeypatch.setattr(live_projects,"ROOT",tmp_path/"Projects")
    monkeypatch.setattr(workbook_register,"_receipts",{})
    table_questions.forget()
    yield local[0],live_projects.ROOT/"Exports"
    table_questions.forget()


def test_correct_row_without_replay(office):
    from docx import Document
    from pptx import Presentation
    send,folder=office
    question=send("Add a task to check stock then make an Excel inventory tracker with Item, Quantity and Price "
                  "then add row: Paper, 10 then add a Total column multiplying Quantity by Price "
                  "then create a Word report and slides then list tasks")
    assert question["workflow"]["verified"]==2
    token=question["choice"]
    assert send("What time is it?",token)["aside"]
    done=send("Paper, 10, 15",token)
    assert done["verified"] and done["workflow"]["verified"]==6
    assert len(list(folder.glob("*.xlsx")))==3
    assert "150.00" in Document(next(folder.glob("*.docx"))).tables[0].rows[-1].cells[-1].text
    assert any("150.00" in s.text for s in Presentation(next(folder.glob("*.pptx"))).slides[0].shapes if s.has_text_frame)
    assert "150" in send("Total of Total")["reply"]
    assert "expired" in send("Paper, 10, 15",token)["reply"]
    assert tasks()==[("check stock",)]


def test_cancel_row(office):
    send,folder=office
    q=send("Make an Excel inventory tracker with Item, Price then add row: Paper then add task to review")
    again=send("open chrome",q["choice"])
    assert "Cancelled" in send("cancel",again["choice"])["reply"]
    assert len(list(folder.glob("*.xlsx")))==1 and not live_skills.DB.exists()


def test_unsupported_tail_does_not_enter_cell(office):
    send,folder=office
    result=send("Add task to review then create a workbook for inventory with Item, Cost then delete my files")
    assert not result["verified"] and not live_skills.DB.exists() and not folder.exists()


def test_choose_and_resume_book(office):
    send,folder=office
    for name in ["Travel","Office"]:
        send(f"Create a {name} equipment workbook with Item, Quantity")
    q=send("Add task to check supplies then resume my equipment workbook then add row: Laptop, 2 then list tasks")
    assert len(q["choices"])==2
    result=send("second one",q["choice"])
    assert result["verified"] and "Travel equipment" in result["reply"]
    assert tasks()==[("check supplies",)]


def test_app_purpose_and_clarification(local,monkeypatch):
    from contextlib import nullcontext
    send,_=local
    launches=[]
    monkeypatch.setattr(live_apps,"catalog",lambda:nullcontext([("Calculator",None)]))
    monkeypatch.setattr(presence,"launch",lambda *args:launches.append(args) or 12)
    monkeypatch.setattr(live_apps,"launched_result",bound_launch)
    result=send("Open something to do basic sums then add task to review expenses")
    assert result["verified"] and launches==[("calculator",)]
    question=send("Add task to plan then open something for my stuff then list tasks")
    assert question["workflow"]["verified"]==1
    result=send("calculator",question["choice"])
    assert result["verified"] and launches==[("calculator",),("calculator",)]
    assert tasks()==[("review expenses",),("plan",)]

def test_interrupt_and_resume_once(local):
    send,visits=local
    result=send("Add task to study then open Northwind then add task to revise then list tasks")
    assert result["workflow"]["verified"]==1 and not visits
    ref=result["choice"]
    assert send("What time is it?",ref)["aside"]
    assert tasks()==[("study",)]
    done=send("yes",ref)
    assert done["verified"] and done["workflow"]["verified"]==4
    assert "revise" in done["reply"] and "study" in done["reply"]
    assert "expired" in send("yes",ref)["reply"]
    assert tasks()==[("study",),("revise",)]
    assert visits==["https://northwind.edu/"]
    again=send("Open Northwind then system health")
    assert again["verified"] and len(visits)==2 and "GiB" in again["reply"]

def test_named_portal_followup(local):
    send,visits=local
    first=send("Open my student portal then add task to study")
    assert not live_skills.DB.exists()
    result=send("Northwind",first["choice"])
    assert result["verified"] and visits==["https://northwind.edu/login"]
    assert result["routine_draft"]=="open northwind student portal then add a task to study"
    assert tasks()==[("study",)]


def test_browser_routine_rechecks_source(local,monkeypatch):
    from backend import live_routines as routines,routine_schedule
    send,visits=local
    result=send("Open Northwind student portal and add a task to review grades then list tasks")
    command=result["routine_draft"]
    assert "northwind student portal" in command and "https" not in command
    assert routines.library()==[]
    approvals=[]
    monkeypatch.setattr(presence,"confirm",lambda source,label:approvals.append(label) or True)
    saved=send("Save routine grade review: "+command)
    assert "Saved." in saved["reply"],saved
    assert len(approvals)==1 and command in approvals[0]
    assert len(visits)==1 and tasks()==[("review grades",)]
    assert not routines.resolve("grade review")
    for text in ("What will my grade review routine do?","Preview routine grade review",
                 "Show the steps in my grade review routine"):
        info=send(text)
        assert info["private"] and "Recheck the source" in info["reply"] and "review grades" in info["reply"]
    passive=presence.routes().routes[0].endpoint(presence.Conversation(text="run routine grade review",conversation_only=True))
    assert passive.get("suggestion") and len(visits)==1 and tasks()==[("review grades",)]
    assert [n["group"] for n in routines.library()[0]["nodes"]]==["Browser","Windows","Windows"]
    with pytest.raises(ValueError):
        routine_schedule.validate(command)
    monkeypatch.setattr(sites,"product_page",lambda url:(url,'<title>Northwind</title><a href="/new">Student Portal</a>'))
    sites._cache.clear()
    replay=send("Could you run my grade review routine?")
    assert replay["verified"] and replay["workflow"]["verified"]==3 and "routine_draft" not in replay
    assert visits==["https://northwind.edu/login","https://northwind.edu/new"]
    assert tasks()==[("review grades",)]*2
    remote=presence.routes(remote=True,registered=True).routes[0].endpoint
    with pytest.raises(presence.HTTPException) as exc:
        remote(presence.Conversation(text="Run routine grade review"))
    assert exc.value.status_code==403 and len(visits)==2


@pytest.mark.parametrize("bad",["open Northwind website then add task to use password 1234",
    "open Northwind website then open UnlistedTool","open my student portal then list tasks",
    "open Northwind website then delete files","open Northwind website then type text"])
def test_browser_routine_exclusions(bad):
    from backend import live_routines
    with pytest.raises(ValueError):
        live_routines.prepare("unsafe",bad)


@pytest.mark.parametrize("link",[" and ",", and ",", after that, ",". Next up, "," then, "])
def test_natural_transitions(local,link):
    send,visits=local
    result=send("Open Northwind student portal"+link+"add a task to review and open the workbook")
    assert result["verified"] and result["workflow"]["verified"]==2
    assert visits==["https://northwind.edu/login"]
    assert tasks()==[("review and open the workbook",)]


def test_indirect_sequence_with_missing_name(local):
    send,visits=local
    start=send("I need to access my student portal and add a task to check my scores")
    assert start["workflow"]["verified"]==0 and not live_skills.DB.exists()
    done=send("Northwind",start["choice"])
    assert done["verified"] and visits==["https://northwind.edu/login"]
    assert tasks()==[("check my scores",)]


@pytest.mark.skipif(__import__("os").getenv("AERIS_PORTAL_TEST")!="1",reason="requires local model")
def test_purpose_in_workflow(local,monkeypatch):
    send,visits=local
    queries=[]
    monkeypatch.setattr(sites,"search",lambda q:queries.append(q) or ["https://northwind.edu/"])
    done=send("Take me to where I can check my grades at Northwind and add a task to revise")
    assert done["verified"] and visits==["https://northwind.edu/login"]
    assert tasks()==[("revise",)]
    assert queries==["northwind student portal official website"]

def test_cancel_invalid_and_remote(local):
    send,visits=local
    ref=send("Add task to study then open Northwind then add task to revise")["choice"]
    remote=presence.routes(remote=True,registered=True).routes[0].endpoint
    with pytest.raises(presence.HTTPException) as error:
        remote(presence.Conversation(text="yes",choice=ref))
    assert error.value.status_code==403
    again=send("open calculator",ref)
    assert again["choice"]!=ref
    assert not send("cancel",again["choice"])["verified"]
    assert tasks()==[("study",)] and not visits

def test_failed_navigation_does_not_continue(local,monkeypatch):
    send,visits=local
    monkeypatch.setattr(panel.requests,"put_nowait",lambda job:job.finish(True,"Loaded (other.edu)."))
    result=send("Open Northwind website then add task to study")
    assert not result["verified"] and not live_skills.DB.exists()


@pytest.mark.parametrize("failure,count,success",[("network",2,True),("persistent",2,False),
    ("changed",1,False),("timeout",1,False),("redirect",1,False)])
def test_recovery_only_retries_verified_navigation(local,monkeypatch,failure,count,success):
    send,visits=local
    reads=[]
    def read(url):
        path="/login" if not reads or failure!="changed" else "/another"
        reads.append(url)
        return url,f'<title>Northwind</title><a href="{path}">Student Portal</a>'
    def visit(job):
        visits.append(job.value)
        if failure=="timeout":
            return job.finish(False,"The page took too long.")
        if failure=="redirect":
            return job.finish(True,"Loaded (other.edu).")
        if len(visits)==1 or failure=="persistent":
            return job.finish(False,panel.ConnectionFailure("connection failed"))
        job.finish(True,"Loaded (northwind.edu).")
    monkeypatch.setattr(sites,"product_page",read)
    monkeypatch.setattr(panel.requests,"put_nowait",visit)
    result=send("Add a task to study then open Northwind student portal and add a task to revise")
    assert result["verified"] is success
    assert visits==["https://northwind.edu/login"]*count
    assert len(reads)==(1 if failure in ("timeout","redirect") else 2)
    assert tasks()==[("study",)]+([("revise",)] if success else [])

def test_no_capture_of_dependent_or_unsupported_commands():
    for text in ("Open Northwind then minimize it","Open Northwind then delete my files","Open Chrome then list tasks"):
        assert seq.parse(text) is None

def test_nested_questions_and_chrome(local,monkeypatch):
    send,visits=local
    from backend import browser_choice as chrome
    monkeypatch.setattr(chrome,"profiles",lambda:[("Default","Home"),("Profile 2","Work")])
    monkeypatch.setattr(chrome,"preference",lambda *_:"")
    monkeypatch.setattr(sites,"search",lambda q:["https://northwind.edu/","https://northwind.org/"])
    launches=[]
    monkeypatch.setattr(presence,"launch",lambda *a:launches.append(a) or 12)
    monkeypatch.setattr(live_apps,"launched_result",bound_launch)
    first=send("Add task to study then open Northwind then open Chrome then list tasks")
    question=send("yes",first["choice"])
    assert len(question["choices"])==2 and not visits
    profile=send("1",question["choice"])
    assert profile["choices"]==["Home","Work"] and not launches
    done=send("second one",profile["choice"])
    assert done["verified"] and launches==[("chrome","Profile 2")]
    assert tasks()==[("study",)] and len(visits)==1

def test_invalid_chrome_answer_never_launches(local,monkeypatch):
    send,visits=local
    from backend import browser_choice as chrome
    monkeypatch.setattr(chrome,"profiles",lambda:[("Default","Home"),("Profile 2","Work")])
    monkeypatch.setattr(chrome,"preference",lambda *_:"")
    monkeypatch.setattr(presence,"launch",lambda *a:pytest.fail("unexpected launch"))
    first=send("Open Chrome then open Northwind")
    assert not send("launch paint",first["choice"])["verified"]
    assert not visits

def test_export_across_chrome_interruption(local,monkeypatch,tmp_path):
    from backend import browser_choice as chrome,desktop_research,research_office
    send,visits=local
    monkeypatch.setattr(desktop_research,"target_dir",lambda:tmp_path)
    monkeypatch.setattr(chrome,"profiles",lambda:[("Default","Home"),("Profile 2","Work")])
    monkeypatch.setattr(chrome,"preference",lambda *_:"")
    launches=[]
    monkeypatch.setattr(presence,"launch",lambda *a:launches.append(a) or 12)
    monkeypatch.setattr(live_apps,"launched_result",bound_launch)
    def visit(job):
        assert job.verb=="capture"
        visits.append(job.value)
        job.finish(True,(job.value,"Campus report","The university plans to open three new libraries this year."))
    monkeypatch.setattr(panel.requests,"put_nowait",visit)
    first=send("Add task to prepare then open Northwind website then summarize it and save it as Word then open Chrome then save the summary as PowerPoint then add task to review")
    assert first["choices"]==["Home","Work"] and first["workflow"]["verified"]==4
    assert tasks()==[("prepare",)] and len(list(tmp_path.glob("*.docx")))==1
    assert not list(tmp_path.glob("*.pptx"))
    assert send("What time is it?",first["choice"])["aside"]
    done=send("second one",first["choice"])
    assert done["verified"] and done["workflow"]["verified"]==7 and launches==[("chrome","Profile 2")]
    assert len(visits)==1 and tasks()==[("prepare",),("review",)]
    report=panel.saved_report(done["browser_ref"])
    for fmt in ["docx","pptx"]:
        document,=tmp_path.glob("*."+fmt)
        assert research_office.verified(document.read_bytes(),fmt,report)
    assert "expired" in send("second one",first["choice"])["reply"]

def test_combined_formats_are_separate_steps():
    for clause in ("then summarize it and save it as Word and PowerPoint",
                   "then summarize it then save it as Word and a PowerPoint presentation",
                   "and summarize it and save it as a Word document and PowerPoint"):
        parsed=seq.parse("Open Northwind website "+clause)
        assert parsed.steps==( ("site","northwind"),("digest",""),("save_digest","docx"),("save_digest","pptx"))
    assert not seq.parse("Open Northwind website then summarize it then open my student portal then save it to notes")

def test_failed_export_stops_later_steps(local,monkeypatch):
    from backend import page_digest
    send,_=local
    monkeypatch.setattr(panel.requests,"put_nowait",lambda job:job.finish(True,(job.value,"Research","The students recorded the local rainfall every day for a month.")))
    monkeypatch.setattr(page_digest,"save",lambda *args:(False,"Could not save."))
    result=send("Open https://northwind.edu/ then summarize it then save it to notes then add task to review")
    assert not result["verified"] and result["workflow"]["verified"]==2
    assert panel.saved_report(result["browser_ref"]).topic=="Research"
    assert not live_skills.DB.exists()


@pytest.fixture
def export_run(local,monkeypatch,tmp_path):
    from backend import live_projects,desktop_research
    send,visits=local
    monkeypatch.setattr(live_projects,"ROOT",tmp_path/"Projects")
    desktop=tmp_path/"Desktop"
    monkeypatch.setattr(desktop_research,"target_dir",lambda:desktop)
    def visit(job):
        visits.append(job.value)
        job.finish(True,(job.value,"Research","The students recorded the local rainfall every day for a month."))
    monkeypatch.setattr(panel.requests,"put_nowait",visit)
    def start(explicit):
        return send("Open https://northwind.edu/ then summarize it then save it as Word"+
                    (" on my desktop" if explicit else "")+" then save it as PowerPoint then add task to review")
    return start,send,visits,desktop,live_projects.ROOT/"Exports"


def test_auto_recovery(export_run):
    from backend import research_office
    start,_,visits,desktop,exports=export_run
    result=start(False)
    assert result["verified"] and result["workflow"]["verified"]==5,result
    assert len(visits)==1 and tasks()==[("review",)] and not desktop.exists()
    assert "Desktop was unavailable" in result["spoken_summary"]
    for fmt in ("docx","pptx"):
        file,=exports.glob("*."+fmt)
        assert research_office.verified(file.read_bytes(),fmt,panel.saved_report(result["browser_ref"]))


@pytest.mark.parametrize("answer",["retry desktop","2","cancel","expired"])
def test_retry_explicit_destination(export_run,answer):
    start,send,visits,desktop,exports=export_run
    result=start(True)
    assert result["workflow"]["verified"]==2 and result["choices"]==["Retry Desktop","Save in Aeris Exports"]
    assert not exports.exists() and not live_skills.DB.exists()
    ref=result["choice"]
    if answer=="retry desktop":
        desktop.mkdir()
    if answer=="expired":
        panel.discard(seq._pending[ref][1].report_ref)
    final=send(answer,ref)
    assert len(visits)==1
    assert "expired" in send("2",ref)["reply"]
    if answer in ("expired","cancel"):
        assert not final["verified"] and not exports.exists() and not live_skills.DB.exists()
    else:
        assert final["verified"] and tasks()==[("review",)]
        folder=desktop if answer=="retry desktop" else exports
        assert sorted(p.suffix for p in folder.iterdir())==[".docx",".pptx"]


def test_no_replay_after_word(export_run,monkeypatch):
    from pathlib import Path
    start,send,visits,desktop,exports=export_run
    desktop.mkdir()
    original=Path.open
    def fail(path,*args,**kwargs):
        if path.parent==desktop and path.suffix==".pptx" and args==("xb",):
            raise PermissionError()
        return original(path,*args,**kwargs)
    monkeypatch.setattr(Path,"open",fail)
    result=start(True)
    assert result["workflow"]["verified"]==3
    word,=desktop.glob("*.docx")
    before=word.read_bytes()
    final=send("Save in Aeris Exports",result["choice"])
    assert final["verified"] and len(visits)==1 and tasks()==[("review",)]
    assert list(desktop.iterdir())==[word] and word.read_bytes()==before
    deck,=exports.iterdir()
    assert deck.suffix==".pptx"


def test_no_retry_on_uncertain_write(export_run,monkeypatch):
    from backend import live_files
    start,_,_,desktop,exports=export_run
    desktop.mkdir()
    monkeypatch.setattr(live_files,"regular",lambda path:(1,2,0,0))
    result=start(False)
    assert not result["verified"] and "choice" not in result and "before retrying" in result["reply"]
    assert not exports.exists() and not live_skills.DB.exists()
    assert len(list(desktop.iterdir()))==1


def test_pdf_failure_keeps_word(export_run,monkeypatch):
    from backend import office_export,research_office
    start,send,visits,desktop,exports=export_run
    desktop.mkdir()
    def fail(*args):
        raise office_export.ExportError("Word unavailable")
    monkeypatch.setattr(office_export,"render_pdf",fail)
    result=send("Open https://northwind.edu/ then summarize it then save it as Word and PDF then add task to review")
    assert not result["verified"] and result["workflow"]["verified"]==3,result
    assert "Word unavailable" in result["reply"] and "pdf_token" not in result
    assert not live_skills.DB.exists() and len(visits)==1
    file,=desktop.iterdir()
    assert file.suffix==".docx" and research_office.verified(file.read_bytes(),"docx",panel.saved_report(result["browser_ref"]))


def test_pdf_intents():
    from backend import page_outcome
    assert page_outcome.follow("Save that report as a PDF","b"*32).steps==(("save_digest","pdf"),)
    assert page_outcome.library("Turn my saved research into PDF and PowerPoint").steps[1:]==(
        ("save_digest","pdf"),("save_digest","pptx"))
    assert not page_outcome.follow("Do not save this as PDF","b"*32)
    assert page_outcome.formats("PDF, Word and a presentation")==["pdf","docx","pptx"]
    assert seq.parse("Summarize https://example.org and save it as a PDF").steps[-1]==("save_digest","pdf")


@pytest.mark.skipif(__import__("os").getenv("AERIS_OFFICE_TEST")!="1",reason="requires installed Word")
def test_pdf_web_live(export_run,monkeypatch):
    import base64
    from pypdf import PdfReader
    from backend import office_export
    monkeypatch.setattr(office_export,"_exports",{})
    start,send,visits,desktop,exports=export_run
    result=send("Open https://northwind.edu/ then summarize it then save it as Word and PDF then add task to review")
    assert result["verified"] and result["workflow"]["verified"]==5,result["reply"]
    assert tasks()==[("review",)] and len(visits)==1 and not desktop.exists()
    pdf,=exports.glob("*.pdf")
    reader=PdfReader(pdf)
    words="".join("".join(page.extract_text().split()) for page in reader.pages)
    assert "studentsrecordedthelocalrainfall" in words and "https://northwind.edu/" in words
    assert office_export._exports[result["pdf_token"]][0]==pdf
    assert base64.b64decode(result["pdf_previews"][0]["image"]).startswith(b"\xff\xd8")
    assert result["pdf_previews"][-1]["page"]==len(reader.pages)
    pdf.write_bytes(b"changed")
    with pytest.raises(office_export.ExportError,match="changed"):
        office_export.open_export("Open exported PDF #"+result["pdf_token"],lambda:None)


def test_inventory_conversation(office):
    send,folder=office
    waiting=send("Add a task to check stock, then create an Excel inventory tracker with Product, Quantity and Price, then add Paper with quantity 10, calculate the total, create a Word report and PowerPoint presentation, then list tasks.")
    assert "What is the Price for Paper?" in waiting["reply"]
    done=send("15",waiting["choice"])
    assert done["verified"] and done["workflow"]["verified"]==6
    assert "150.00" in done["reply"] and len(tasks())==1

def test_field_mapping():
    from types import SimpleNamespace
    from backend import workbook_fields as fields
    layout=SimpleNamespace(columns=("Price","Product","Quantity"),calculation=None)
    assert fields.assign(layout,fields.parse("Add 4 pens at 3 each"))==("3","pens","4")
    values=fields.assign(layout,fields.parse("Add Product: pens"))
    assert fields.complete(layout.columns,fields.complete(layout.columns,values,"3"),"4")==("3","pens","4")
    layout.columns=("Cost","Product","Quantity","Price")
    with pytest.raises(ValueError):
        fields.total(layout)
    assert list(seq.clauses("add a task to check stock, calculate the total",True))==["add a task to check stock, calculate the total"]
