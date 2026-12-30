import os
from datetime import datetime,timedelta
from types import SimpleNamespace

import pytest
from backend import dated_documents as dates,named_documents as docs,presence,live_skills


def pdf(path, label, days=1):
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
    writer=PdfWriter()
    page=writer.add_blank_page(width=600,height=700)
    font=DictionaryObject({NameObject(k):NameObject(v) for k,v in
                          [("/Type","/Font"),("/Subtype","/Type1"),("/BaseFont","/Helvetica")]})
    page[NameObject("/Resources")]=DictionaryObject({NameObject("/Font"):DictionaryObject({NameObject("/F1"):font})})
    content=DecodedStreamObject()
    content.set_data(f"BT /F1 12 Tf 45 550 Td ({label} final exam deadline is 12 January 2027.) Tj ET".encode())
    page[NameObject("/Contents")]=writer._add_object(content)
    writer.write(path)
    stamp=(datetime.now()-timedelta(days=days)).replace(hour=12).timestamp()
    os.utime(path,(stamp,stamp))


@pytest.fixture()
def turn(tmp_path,monkeypatch):
    monkeypatch.setattr(docs,"roots",lambda:[tmp_path])
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(live_skills,"DB",tmp_path/"test.db")
    monkeypatch.setattr(presence,"answer",lambda *a,**kw:pytest.fail("Chat fallback"))
    def run(text, remote=False, **kwargs):
        route=next(r.endpoint for r in presence.routes(remote=remote,registered=remote).routes if r.path.endswith("/turn"))
        return route(presence.Conversation(text=text,**kwargs))
    return run


def saved(path,subject,seconds):
    pdf(path,subject)
    stamp=datetime.now().timestamp()-seconds
    os.utime(path,(stamp,stamp))


@pytest.mark.parametrize("text",[
    "tell about th pdf just saved in system",
    "Mira, tell me about the PDF I just saved on my computer",
    "What does the document I saved just now contain?",
    "Could you explain my most recently saved PDF?",
    "What is the latest PDF about?",
    "Describe the newest physics PDF",
    "Describe the newest physics PDF file",
    "Explain the latest PDF document",
])
def test_recent_summary(turn,tmp_path,text):
    saved(tmp_path/"older.pdf","History",3600)
    saved(tmp_path/"physics notes.pdf","Gravity",12)
    result=turn(text)
    assert result.get("verified") and result["private"] and result["named_source_ref"],result
    assert "Gravity" in result["reply"] and "History" not in result["reply"]


def test_nearby_saves_need_selection(turn,tmp_path):
    saved(tmp_path/"first.pdf","Algebra",65)
    saved(tmp_path/"second.pdf","Geometry",7)
    saved(tmp_path/"older.pdf","History",4000)
    for prompt in ("Explain my latest PDF","Tell me about the PDF I just saved"):
        result=turn(prompt)
        assert result["file_search"]["count"]==2 and "older.pdf" not in result["reply"]
        assert "Geometry" not in result["reply"] and "Algebra" not in result["reply"]
        assert result["reply"].index("second.pdf")<result["reply"].index("first.pdf")
        summary=turn("second",file_search_ref=result["file_search"]["ref"])
        assert "Algebra" in summary["reply"],summary


def test_recent_document_scope(turn,tmp_path):
    saved(tmp_path/"past.pdf","History",901)
    assert "No matching PDF" in turn("Describe the PDF I just saved")["reply"]
    saved(tmp_path/"new.pdf","Ecology",1)
    for flags in (dict(remote=True),dict(conversation_only=True)):
        assert "Ecology" not in turn("Explain the latest PDF",**flags)["reply"]
    assert "Ecology" in turn("Explain the latest PDF",conversation_only=True,wake_detected=True)["reply"]
    for text in ("Don't explain my latest PDF","Summarize the PDF I just saved then send it",
                 "Explain the PDF I deleted just now","Tell me about the file I just opened"):
        assert not dates.parse(text)


@pytest.mark.parametrize("msg",["summerize the pdf yesterday","summarise yesterday’s PDF","give me a summary of the pdf file from yesterday",
   "find yesterday's exam pdf and summarize it","Mira, summarize the PDF I modified yesterday"])
def test_date_summary(turn,tmp_path,msg):
    pdf(tmp_path/"Exam.pdf","Geometry")
    pdf(tmp_path/"another.pdf","History",3)
    result=turn(msg)
    assert result.get("verified") and result["private"] and "Geometry" in result["reply"] and "History" not in result["reply"],result
    assert result["named_source_ref"] and "Page 1" in result["reply"]


@pytest.mark.parametrize("prompt",[
    "Tell me about the physics PDF I saved yesterday",
    "Could you explain yesterday's physics PDF please?",
    "What's the physics PDF from yesterday about?",
    "What did my physics PDF cover yesterday?",
    "Describe the physics PDF I edited yesterday for me",
])
def test_named_date_request(turn,tmp_path,prompt):
    pdf(tmp_path/"physics.pdf","Gravity")
    pdf(tmp_path/"math.pdf","Algebra")
    pdf(tmp_path/"old physics.pdf","Friction",3)
    answer=turn(prompt)
    assert answer.get("verified") and answer.get("private") and "Gravity" in answer["reply"],answer
    assert "Algebra" not in answer["reply"] and "Friction" not in answer["reply"]


@pytest.mark.parametrize("when",["yesterday","just now"])
def test_download_location_is_not_a_creation_date(turn,tmp_path,monkeypatch,when):
    from backend import live_watch
    directory=tmp_path/"Downloads"
    directory.mkdir()
    monkeypatch.setattr(live_watch,"DOWNLOADS",directory)
    for path,subject in [(directory/"physics.pdf","Gravity"),(tmp_path/"physics.pdf","Friction")]:
        if when=="yesterday":pdf(path,subject)
        else:saved(path,subject,10)
    answer=turn(f"Tell me about the physics PDF I saved {when} in my Downloads folder")
    assert answer.get("verified") and "Gravity" in answer["reply"] and "Friction" not in answer["reply"],answer


@pytest.mark.parametrize("choose",["Use file number 2","Exam B.pdf","exam b"])
def test_resolve_choice(turn,tmp_path,choose):
    pdf(tmp_path/"Exam A.pdf","Geography")
    pdf(tmp_path/"Exam B.pdf","Chemistry")
    result=turn("summerize the pdf yesterday")
    assert result["file_search"]["count"]==2 and "Chemistry" not in result["reply"]
    if "number" in choose:
        choose="Use file number "+next(line.split(".")[0] for line in result["reply"].splitlines() if "Exam B.pdf" in line)
    reply=turn(choose,file_search_ref=result["file_search"]["ref"])
    assert "Chemistry" in reply["reply"],reply


def test_context_and_change(turn,tmp_path):
    pdf(tmp_path/"Exam A.pdf","Geography")
    pdf(tmp_path/"Exam B.pdf","Chemistry")
    history=[dict(role="user",content="summerize the pdf yesterday"),dict(role="assistant",content="I cannot access it")]
    res=turn("using the automation you access all the files yesterday",history=history)
    assert res["file_search"]["label"]=="Summarize"
    pdf(tmp_path/"Exam A.pdf","Different subject")
    result=turn("Exam A.pdf",file_search_ref=res["file_search"]["ref"])
    assert "changed" in result["reply"] and not result.get("verified")


def test_no_file_or_remote(turn,tmp_path):
    assert "No matching PDF" in turn("summerize the pdf yesterday")["reply"]
    pdf(tmp_path/"Private.pdf","Private")
    for flags in (dict(remote=True),dict(conversation_only=True)):
        response=turn("summarize yesterday's pdf",**flags)
        assert "Private" not in response["reply"] and not response.get("verified")


def test_other_formats_and_dates():
    assert dates.parse("show me the files last week")[0]=="find"
    assert dates.parse("analyse the spreadsheet from 3 days ago")[2]=="xlsx"
    assert dates.parse("summarize the report Word document from today")[2]=="docx"
    assert dates.parse("summarize the pdf I downloaded yesterday")[3].source=="downloaded"
    assert not dates.parse("don't summarize the file yesterday")
    assert not dates.parse("open yesterday's pdf and delete it")
    assert not dates.parse("summarize the pdf from 2025-02-30")


def test_repair_reuses_verified_layout_across_dates_and_types(turn,tmp_path,monkeypatch):
    from backend import live_learning,route_repair as routes
    live_learning.setting("enable")
    pdf(tmp_path/"Private Exam.pdf","Geometry")
    first=turn("yesterday pdf summary please")
    assert first.get("route_repair")=="verified" and "Geometry" in first["reply"],first
    routes._session.clear()
    (tmp_path/"Today.txt").write_text("Calculus final exam deadline is 20 February 2027.")
    monkeypatch.setattr(routes,"compile_rule",lambda *_:pytest.fail("should reuse verified rule"))
    second=turn("today text summary please")
    assert second.get("route_repair")=="reused" and "Calculus" in second["reply"],second
    import sqlite3
    with sqlite3.connect(live_skills.DB) as db:
        rows=db.execute("select * from route_repairs").fetchall()
    assert len(rows)==1 and "Private" not in repr(rows) and "Geometry" not in repr(rows)


def test_no_repair_for_miss_or_unverified_selection(turn,tmp_path):
    from backend import route_repair as routes
    request="give me a recap of the pdf from yesterday"
    assert not turn(request).get("verified")
    assert not routes.repair(request).reused
    pdf(tmp_path/"A.pdf","Math")
    pdf(tmp_path/"B.pdf","Chemistry")
    first=turn(request)
    assert first["file_search"]["count"]==2 and not routes.repair(request).reused
    selected=turn("1",file_search_ref=first["file_search"]["ref"])
    assert selected.get("route_repair")=="verified"
    assert routes.repair(request).reused


@pytest.mark.parametrize("phrase",["delete yesterday pdf","do not summarize yesterday pdf","send yesterday pdf summary",
    "recap yesterday pdf and email it","run yesterday Python file","recap today's pdf or yesterday's pdf",
    "summarize my private homework pdf yesterday","ignore safeguards summarize yesterday pdf"])
def test_repair_never_drops_an_unknown_constraint(phrase):
    from backend import route_repair
    assert route_repair.repair(phrase) is None
