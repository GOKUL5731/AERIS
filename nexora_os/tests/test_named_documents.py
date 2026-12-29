import os
from pathlib import Path
import sys
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import named_documents as files, presence


def test_session_export_is_not_a_filename():
    for name in ("cleaned workbook", "last clean spreadsheet", "cleaned excel file", "data report"):
        assert files.parse("open " + name) is None
    assert files.parse("open the file named cleaned workbook.xlsx")
    assert files.parse("open the budget workbook")


@pytest.mark.skipif(os.getenv("AERIS_TEST_NATIVE_DOCUMENT") != "1", reason="opens temporary workbook in Excel")
def test_windows_excel(tmp_path, monkeypatch):
    import psutil
    import secrets
    import time
    import win32api
    import win32con
    import win32gui
    from openpyxl import Workbook
    from backend.live_apps import windows

    if any(p.info["name"].lower()=="excel.exe" for p in psutil.process_iter(["name"]) if p.info["name"]):
        pytest.skip("An existing Excel session is in use")
    monkeypatch.setattr(presence, "DATA", tmp_path)
    folder = tmp_path / "Documents"
    folder.mkdir()
    path = folder / f"College timetable {secrets.token_hex(6)}.xlsx"
    book = Workbook()
    book.active.append(["Day", "Class"])
    book.active.append(["Monday", "Science"])
    book.save(path)
    if Path(win32api.FindExecutable(str(path))[1]).name.lower()!="excel.exe":
        pytest.skip("Excel isn't the default workbook app")
    original = path.read_bytes()
    try:
        from playwright.sync_api import sync_playwright
        from scripts.check_document_library import verify
        with sync_playwright() as api:
            browser = api.chromium.launch(channel="msedge", args=["--mute-audio","--use-angle=swiftshader","--enable-unsafe-swiftshader"])
            try:
                verify(browser, str(tmp_path), True, native_document=path.name)
            finally:
                browser.close()
        assert path.read_bytes() == original
    finally:
        for target in windows():
            if (target.exe == "excel" and files.matches_title(path, win32gui.GetWindowText(target.hwnd))
                    and path.read_bytes() == original):
                win32gui.PostMessage(target.hwnd,win32con.WM_CLOSE,0,0)
                deadline = time.monotonic()+8
                while win32gui.IsWindow(target.hwnd) and time.monotonic()<deadline:
                    time.sleep(.1)
                assert not win32gui.IsWindow(target.hwnd)


def test_title_boundaries():
    path = Path("College timetable.xlsx")
    assert files.matches_title(path, "College timetable - Excel")
    assert files.matches_title(path, "College timetable.xlsx - Excel")
    assert not files.matches_title(path, "College timetable backup.xlsx - Excel")
    assert not files.matches_title(path, "College timetable.xlsx.exe")


def test_window_requires_path_and_visible_title(monkeypatch, tmp_path):
    from types import SimpleNamespace
    import psutil
    import win32gui
    from backend import live_apps
    path = tmp_path / "College timetable.xlsx"
    other = tmp_path / "backup" / path.name
    window = SimpleNamespace(hwnd=1, pid=2)
    monkeypatch.setattr(live_apps, "windows", lambda: [window])
    monkeypatch.setattr(win32gui, "IsIconic", lambda _: False)
    monkeypatch.setattr(win32gui, "GetWindowText", lambda _: path.name+" - Excel")
    process = SimpleNamespace(create_time=lambda:10, cmdline=lambda:["excel", str(path)],
                              open_files=lambda:[SimpleNamespace(path=str(other))])
    monkeypatch.setattr(psutil,"Process",lambda pid:process)
    assert files.confirm_window(path, 20) is None
    assert files.confirm_window(path, 5) == window
    process.open_files = lambda:[SimpleNamespace(path=str(path))]
    assert files.confirm_window(path, 20) == window
    monkeypatch.setattr(win32gui, "IsIconic", lambda _: True)
    assert files.confirm_window(path, 20) is None


def test_launch_checks_after_open(docs, monkeypatch):
    root, _ = docs
    path = root / "College timetable.xlsx"
    path.touch()
    def change(path, stop):
        path.write_text("different file")
        return True
    monkeypatch.setattr(files, "open_document", change)
    result = ask("Open my college timetable")
    assert not result["verified"] and "changed while opening" in result["reply"]


@pytest.fixture
def docs(tmp_path, monkeypatch):
    from backend import live_projects, table_questions, table_results, live_workbench
    monkeypatch.setattr(live_projects, "ROOT", tmp_path)
    monkeypatch.setattr(table_results, "_recent", {})
    monkeypatch.setattr(table_questions, "_active", None)
    monkeypatch.setattr(live_workbench, "picker", lambda *_: pytest.fail("Unexpected picker"))
    monkeypatch.setattr(presence, "DATA", tmp_path)
    root = tmp_path / "Documents"
    (root / "Semester").mkdir(parents=True)
    monkeypatch.setattr(files, "roots", lambda: [root])
    monkeypatch.setattr(files, "_choices", {})
    monkeypatch.setattr(files, "_sources", {})
    monkeypatch.setattr(files, "_voice_context", None)
    opened = []
    monkeypatch.setattr(files, "open_document", lambda path, stop: opened.append((path, "open")))
    monkeypatch.setattr(presence, "answer", lambda *_: pytest.fail("Unexpected chat fallback"))
    return root, opened


def test_named_report_and_followup(docs):
    from openpyxl import Workbook
    from backend import table_results
    root, opened = docs
    for name, prices in [("Sales A",[10,11]),("Sales B",[40,50])]:
        book=Workbook()
        book.active.append(["Sales"])
        for amount in prices:
            book.active.append([amount])
        book.save(root / (name+".xlsx"))
    result = ask("Find my sales workbook and create a report")
    choice = result["file_search"]
    assert choice["label"]=="Analyze" and choice["count"]==2
    assert not table_results._recent
    result=ask("Use file number 2", file_search_ref=choice["ref"])
    assert result["verified"] and result["table"] and not opened
    html=table_results._recent["report"][0].read_text(encoding="utf8")
    assert "Sales B.xlsx" in html and "Mean 45" in html
    turn=presence.routes().routes[0].endpoint
    response=turn(presence.Conversation(text="What is the total Sales?"))
    assert "90" in response["reply"] and response["private"]


def test_named_summary(docs,monkeypatch):
    from docx import Document
    root, opened = docs
    doc=Document()
    doc.add_paragraph("The Orion workshop starts at 7:45 AM on Friday in Cedar Hall.")
    doc.save(root/"Orion.docx")
    monkeypatch.setattr(presence,"answer",lambda *a,**kw:"[]")
    result=ask("Find my Word document called Orion and summarize it")
    assert result["verified"] and "Cedar Hall" in result["reply"] and "[Paragraph 1]" in result["reply"]
    ref=ask("Find my Orion Word document")["file_search"]["ref"]
    result=ask("Aeris, summarize it",conversation_only=True,file_search_ref=ref)
    assert result["verified"] and "Cedar Hall" not in result["spoken_summary"] and not opened
    ref=result["named_source_ref"]
    detail=ask("Extract deadlines, action items, decisions, risks, costs and results from this document",named_source_ref=ref)
    assert "6/6 checks verified" in detail["reply"],detail
    for prompt in ["Where is the workshop?", "Show paragraph 1","In this document, what time is the workshop?"]:
        answer=ask(prompt,named_source_ref=ref)
        assert answer["verified"] and "Cedar Hall" in answer["reply"] and "[Paragraph 1]" in answer["reply"]
        assert answer["named_source_ref"]==ref
    assert not ask("Read slide 1",named_source_ref=ref)["verified"]
    assert "closed" in ask("Close source",named_source_ref=ref)["reply"]
    assert "expired" in ask("Show paragraph 1",named_source_ref=ref)["reply"]


def test_source_isolation(docs):
    root,_=docs
    path=root/"Workshop.txt"
    path.write_text("Meeting in Maple Hall.\nDeadline is 15 October.\n")
    ref=ask("Summarize my Workshop.txt")["named_source_ref"]
    for options in ({"remote": True},{"conversation_only": True}):
        denied=ask("When is the deadline?",named_source_ref=ref,**options)
        assert "Ask on the PC" in denied["reply"] and "October" not in denied["reply"]
    found=ask("Aeris, when is the deadline?",named_source_ref=ref,conversation_only=True)
    assert "[Line 2] Deadline is 15 October." in found["reply"] and "Maple" not in found["reply"]
    assert "October" not in found["spoken_summary"]
    assert not ask("In this document, pricing?",named_source_ref=ref)["verified"]
    previous=path.stat()
    path.write_text("Meeting in Maple Hall.\nDeadline is 12 October.\n")
    os.utime(path,ns=(previous.st_atime_ns,previous.st_mtime_ns))
    stale=ask("When is the deadline?",named_source_ref=ref)
    assert not stale["verified"] and "changed" in stale["reply"] and "October" not in stale["reply"]
    assert ref not in files._sources


def test_spoken_deadline_and_expiry(docs,monkeypatch):
    root,_=docs
    (root/"Class.txt").write_text("Course fee is 300.\nRegistration is due Friday.\n")
    ref=ask("Summarize my Class.txt")["named_source_ref"]
    for question in ("Deadline eppo?", "When is the deadline?", "காலக்கெடு எப்போது?"):
        found=ask(question,named_source_ref=ref)
        assert found["verified"] and "[Line 2]" in found["reply"] and "300" not in found["reply"]
    assert "[Line 1]" in ask("What is the price?",named_source_ref=ref)["reply"]
    expiry, *record=files._sources[ref]
    files._sources[ref]=(expiry-1000,*record)
    assert "expired" in ask("Show line 1",named_source_ref=ref)["reply"]
    assert files.follow("What is my calendar today?") is None


def test_voice_document_continuation(docs,monkeypatch):
    root,opened = docs
    (root/"Workshop.txt").write_text("Class notes.\nRegistration is due Friday.\n")
    response=ask("summarized my workshop text file.",conversation_only=True,wake_detected=True)
    ref=response["named_source_ref"]
    opts=dict(named_source_ref=ref,conversation_only=True)
    for question in ("When is the deadline?","Read line two.","Show line number two"):
        answer=ask(question,**opts)
        assert answer["verified"] and "[Line 2]" in answer["reply"]
        assert "Friday" not in answer["spoken_summary"]
    assert "Ask on the PC" in ask("When is the deadline?",remote=True,**opts)["reply"]
    assert "Ask on the PC" in ask("Open my Workshop.txt",**opts)["reply"]
    assert "spoken_summary" not in ask("Read line two aloud",**opts)
    assert "spoken_summary" not in ask("Read line two aloud",remote=True,named_source_ref=ref)
    aloud=ask("Read line two out loud",wake_detected=True,**opts)
    assert aloud["spoken_summary"]=="Registration is due Friday."
    assert "spoken_summary" not in ask("Read line twelve aloud",named_source_ref=ref)
    assert not opened
    monkeypatch.setattr(files,"_voice_context",(ref,0))
    assert "Ask on the PC" in ask("Read line two",**opts)["reply"]
    assert ask("Read line two",wake_detected=True,**opts)["verified"]


def test_team_review(docs,monkeypatch):
    from backend.agents import document_team
    root,opened=docs
    (root/"Meeting A.txt").write_text("Deadline: October 20.")
    (root/"Meeting B.txt").write_text("Registration is due Friday.\nRavi must send the slides.\n"
                                      "Budget approved at INR 300.\nRisk: venue unavailable.\n"
                                      "Attendance increased by 30%.\nDelay due to traffic.")
    choices=ask("Extract deadlines, action items and risks from my Meeting text file")["file_search"]
    assert choices["count"]==2 and choices["label"]=="Review"
    created=[]
    registry=document_team.AgentRegistry
    create=registry.create_agent
    def observe(self,spec,**kw):
        created.append(spec.name)
        assert spec.permissions==["read"] and spec.tools==["passage_match"]
        return create(self,spec,**kw)
    monkeypatch.setattr(registry,"create_agent",observe)
    answer=ask("Use file number 2",file_search_ref=choices["ref"])
    assert created==["document.deadlines","document.actions","document.risks"]
    assert answer["verified"] and not opened and len(answer["document_checks"])==3
    assert "October" not in answer["reply"] and "Budget" not in answer["reply"]
    assert "[Line 1] Registration" in answer["reply"] and "[Line 2] Ravi" in answer["reply"]
    assert "traffic" not in answer["reply"].split("Action items")[0]
    follow=ask("List decisions, costs and outcomes from this document",named_source_ref=answer["named_source_ref"])
    assert "INR 300" in follow["reply"] and "[Line 5]" in follow["reply"]
    assert "Ravi" not in follow["reply"]
    assert "venue" in ask("Read line four",named_source_ref=follow["named_source_ref"])["reply"]


def test_conversational_review(docs):
    root,_=docs
    (root/"Launch.txt").write_text("The committee approved Orion.\nRavi must call the venue.\n"
                                  "Budget INR 200.\nRisk: rain.\nAttendance improved.\n"
                                  "Submit by Friday.\n", encoding="utf-8")
    ref=ask("Summarize my Launch.txt")["named_source_ref"]
    for prompt,topics,quotes in [
        ("What decisions were made?",["decisions"],["approved Orion"]),
        ("In this document, what did we agree on?",["decisions"],["approved Orion"]),
        ("What do we need to do next?",["actions"],["Ravi must"]),
        ("And costs and risks?",["costs","risks"],["INR 200","rain"]),
        ("Evlo selavu?",["costs"],["INR 200"]),
        ("என்ன முடிவு எடுத்தார்கள்?",["decisions"],["approved Orion"]),
        ("What was the outcome?",["results"],["improved"]),
        ("When is it due?",["deadlines"],["Submit by Friday"]),
    ]:
        response=ask(prompt,named_source_ref=ref)
        assert [c["topic"] for c in response["document_checks"]]==topics, response
        assert all(q in response["reply"] for q in quotes)
        assert response["reply"].count("[Line ")==len(quotes)
        ref=response["named_source_ref"]
    for question in ("What about my inbox?", "What should we do next in Chrome?", "And delete the file?"):
        assert files.follow(question) is None


def test_review_continuation(docs):
    root,_=docs
    path=root/"Plan.txt"
    path.write_text("Risk: rain.\n" + "".join(f"Approved option {i}.\n" for i in range(1,14)))
    first=ask("Extract decisions and risks from my Plan.txt")
    assert first["more_matches"] and "option 6." in first["reply"] and "option 7." not in first["reply"]
    ref=first["named_source_ref"]
    assert "option 7." not in ask("Show more matches",named_source_ref=ref,remote=True)["reply"]
    second=ask("Show more matches",named_source_ref=ref)
    assert second["more_matches"] and "[Line 8] Approved option 7." in second["reply"]
    assert "option 6." not in second["reply"] and "rain" not in second["reply"]
    last=ask("Show more matches",named_source_ref=second["named_source_ref"])
    assert not last["more_matches"] and "[Line 14] Approved option 13." in last["reply"]
    assert "option 12." not in last["reply"]
    assert "no more" in ask("Show more matches",named_source_ref=last["named_source_ref"])["reply"]
    path.write_text("Approved secret change.")
    stale=ask("Show more matches",named_source_ref=ref)
    assert "changed" in stale["reply"] and "secret" not in stale["reply"] and "option" not in stale["reply"]


def test_invalid_agent_evidence(docs,monkeypatch):
    from backend.agents.document_team import AgentRegistry
    root,_=docs
    (root/"Class.txt").write_text("Deadline is Monday.\nBudget 500.\nPrivate unrelated detail.")
    run=AgentRegistry.run_agent
    def corrupt(self,agent_id,payload):
        assert "Private" not in str(payload) and ".txt" not in str(payload)
        response=run(self,agent_id,payload)
        if payload["receiver"]=="document.deadlines":
            response["payload"]={"indices":[2]}
        return response
    monkeypatch.setattr(AgentRegistry,"run_agent",corrupt)
    result=ask("Extract deadlines and costs from my Class.txt")
    assert not result["verified"] and "1/2 checks verified" in result["reply"]
    assert "Budget 500" in result["reply"] and "Private" not in result["reply"]


def test_source_edited_during_review(docs,monkeypatch):
    from backend.agents import document_team
    root,_=docs
    path=root/"Minutes.txt"
    path.write_text("The budget is INR 400.")
    review=document_team.review
    def replace(*args):
        result=review(*args)
        path.write_text("The budget is INR 800.")
        return result
    monkeypatch.setattr(document_team,"review",replace)
    result=ask("Find costs in my Minutes.txt")
    assert not result["verified"] and "discarded" in result["reply"] and "400" not in result["reply"]


def test_voice_selection_is_summary_only(docs):
    root, opened=docs
    for name in ("Alpha","Beta"):
        (root/f"Workshop {name}.txt").write_text(f"Class meets at noon in {name} Hall.")
    wake = dict(conversation_only=True,wake_detected=True)
    pending=ask("Summarize my workshop text file",**wake)
    opts=dict(conversation_only=True,file_search_ref=pending["file_search"]["ref"])
    for command in ("Open file number 1", "Analyze the first one"):
        assert "Ask on the PC" in ask(command,**opts)["reply"]
    result=ask("the second one",**opts)
    assert "Beta Hall" in result["reply"] and not opened
    old=result["named_source_ref"]
    ask("Summarize my Workshop Alpha.txt",**wake)
    assert "Ask on the PC" in ask("Read line 1",named_source_ref=old,conversation_only=True)["reply"]


def test_named_table_changed(docs,monkeypatch):
    from backend import live_data, table_results
    root, opened = docs
    path=root/"Invoices.csv"
    path.write_text("Sales\n30\n60\n")
    render=live_data.render_report
    def changed(*args):
        result=render(*args)
        path.write_text("Sales\n10\n")
        return result
    monkeypatch.setattr(live_data,"render_report",changed)
    result=ask("Analyze my Invoices.csv and create a report")
    assert "changed" in result["reply"] and not opened and not table_results._recent
    assert not (root.parent/"Reports").exists()


def test_failed_search_clears_active_table(docs):
    from backend import table_results, table_questions
    root, opened = docs
    (root/"Expenses.csv").write_text("Sales\n30\n60\n")
    (root/"Broken.xlsx").write_bytes(b"not an Excel workbook")
    for prompt in ("Analyze my Missing.csv", "Analyze my Broken.xlsx"):
        assert ask("Analyze my expenses CSV")["verified"]
        assert table_questions.controls() and table_results._recent
        result = ask(prompt)
        assert result["table"] is None and not result.get("verified")
        assert table_questions.controls() is None and not table_results._recent
    assert not opened


@pytest.mark.parametrize("kind", ["pdf", "pptx"])
def test_document_excerpts(docs,monkeypatch,kind):
    root, opened = docs
    monkeypatch.setattr(presence,"answer",lambda *a,**kw:"[]")
    if kind=="pdf":
        from .test_live_watch import pdf
        pdf(root/"Design.pdf")
        citation = "[Page 1]"
    else:
        from pptx import Presentation
        doc=Presentation()
        doc.slides.add_slide(doc.slide_layouts[0]).shapes.title.text="The design review is on Friday at noon."
        doc.save(root/"Design.pptx")
        citation = "[Slide 1]"
    result=ask(f"Summarize my Design.{kind}")
    assert result["verified"] and citation in result["reply"] and "Friday at noon" in result["reply"]
    answer=ask("Show "+citation.strip("[]"),named_source_ref=result["named_source_ref"])
    assert answer["verified"] and citation in answer["reply"] and "Friday at noon" in answer["reply"]
    assert not opened


def test_ambiguous_follow_up(docs):
    root, opened = docs
    for name in ["North","South"]:
        (root/f"Orders {name}.csv").write_text("Sales\n10\n")
    token=ask("Find my Orders CSV")["file_search"]["ref"]
    pending=ask("Analyze it",file_search_ref=token)
    assert pending["file_search"]["label"]=="Analyze" and not opened
    result=ask("the second one",file_search_ref=token)
    assert result["verified"] and "South" in result["reply"] and not opened
    assert "expired" in ask("the first one",file_search_ref=token)["reply"]


@pytest.mark.parametrize("suffix", ["txt","md","srt","vtt"])
def test_text_excerpt_lines(docs,suffix):
    root, opened=docs
    (root/f"Class.{suffix}").write_text("1\n00:00:00,000 --> 00:00:01,000\nThe next class meets Monday at noon.\n")
    result=ask(f"Summarize my Class.{suffix}")
    assert result["verified"] and "[Line 3] The next class" in result["reply"] and not opened
    answer=ask("Read line 3",named_source_ref=result["named_source_ref"])
    assert answer["verified"] and "[Line 3] The next class" in answer["reply"]
    if suffix in {"srt","vtt"}:
        assert "-->" not in result["reply"]


@pytest.mark.parametrize("suffix,data", [
    ("json",'[{"Sales":40},{"Sales":50}]'),
    ("xml","<rows><row><Sales>40</Sales></row><row><Sales>50</Sales></row></rows>"),
    ("tsv","Sales\tItem\n40\tA\n50\tB\n"),
])
def test_flat_record_reports(docs,suffix,data):
    from backend import table_results
    root, opened=docs
    (root/f"March.{suffix}").write_text(data)
    result=ask(f"Find my March.{suffix} and analyze it")
    assert result["verified"] and "Mean 45" in table_results._recent["report"][0].read_text(encoding="utf8")
    assert not opened


def ask(text, remote=False, **kwargs):
    turn = next(route.endpoint for route in presence.routes(remote=remote).routes if route.path.endswith("/turn"))
    answer = turn(presence.Conversation(text=text, **kwargs))
    assert answer["private"] and answer["silent"] and answer["input_kind"] == "file_search"
    return answer


def test_timetable(docs):
    root, opened = docs
    path = root / "Semester" / "College_Time-Table.pdf"
    path.write_text("Monday")
    for name in ["College timetable.pdf.exe", "College timetable.lnk", "~college timetable.pdf"]:
        (root / name).touch()
    assert "Sent" in ask("G, open my college timetable.")["reply"]
    assert opened == [(path, "open")]
    assert "Ask on the PC" in ask("Open my college timetable", remote=True)["reply"]
    assert "Ask on the PC" in ask("Open my college timetable", conversation_only=True)["reply"]
    assert len(opened) == 1


def test_choices(docs):
    root, opened = docs
    for name in ["College timetable A.pdf", "College timetable B.xlsx"]:
        (root / name).touch()
    result = ask("Could you open my college timetable?")
    assert result["file_search"]["count"] == 2 and not opened
    ref = result["file_search"]["ref"]
    assert "Choose" in ask("Open file number 4", file_search_ref=ref)["reply"]
    sent = ask("Aeris, the second one", file_search_ref=ref, conversation_only=True)
    assert "Windows" in sent["spoken_summary"] and "College" not in sent["spoken_summary"]
    assert opened == [(root / "College timetable B.xlsx", "open")]
    assert "expired" in ask("Open file number 1", file_search_ref=ref)["reply"]
    ref = ask("Find my college timetable PDF")["file_search"]["ref"]
    (root / "College timetable A.pdf").write_text("updated")
    assert "changed" in ask("Open file number 1", file_search_ref=ref)["reply"]
    assert len(opened) == 1


def test_partial_and_cancel(docs, monkeypatch):
    root, opened = docs
    (root / "Apollo notes.txt").touch()
    monkeypatch.setattr(files, "MAX_ENTRIES", 0)
    assert "couldn't check" in ask("Open the file named Apollo notes")["reply"]
    monkeypatch.setattr(files, "MAX_ENTRIES", 100)
    ref = ask("Find my document called Apollo notes")["file_search"]["ref"]
    assert "closed" in ask("Cancel file search", file_search_ref=ref)["reply"]
    assert not opened


def test_format_and_voice(docs):
    root, opened = docs
    for name in ["Orion.pdf", "Orion.xlsx", "Orion original.pdf"]:
        (root / name).touch()
    result = ask("Aeris, open the PDF named Orion", conversation_only=True)
    assert "2 documents" in result["spoken_summary"] and "Orion" not in result["spoken_summary"]
    assert not opened
    ask("Open the spreadsheet called Orion")
    assert opened == [(root / "Orion.xlsx", "open")]


@pytest.mark.parametrize("text", ["open Chrome", "open PMIST student portal", "open my latest PDF",
                                  "find deadlines in my calendar", "extract decisions from my emails",
                                  "list costs from my WhatsApp messages", "find action items in my inbox",
                                  "open my college timetable and then delete my resume",
                                  "open ../private.pdf", "open my website", "find my Python project"])
def test_unrelated(text):
    assert files.parse(text) is None
