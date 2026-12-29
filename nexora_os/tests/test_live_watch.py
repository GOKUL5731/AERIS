from datetime import datetime,timedelta
from pathlib import Path
import sys
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend import live_watch as watch, live_skills as skills, presence


@pytest.fixture
def home(tmp_path,monkeypatch):
    folder=tmp_path/"Downloads"
    folder.mkdir()
    monkeypatch.setattr(skills,"DB",tmp_path/"items.db")
    monkeypatch.setattr(watch,"DOWNLOADS",folder)
    monkeypatch.setattr(watch,"OUTPUT",tmp_path/"Reports")
    return folder


def pdf(path):
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject,NameObject,DecodedStreamObject
    writer=PdfWriter()
    page=writer.add_blank_page(400,300)
    font=DictionaryObject({NameObject("/Type"):NameObject("/Font"),NameObject("/Subtype"):NameObject("/Type1"),
                           NameObject("/BaseFont"):NameObject("/Helvetica")})
    page[NameObject("/Resources")]=DictionaryObject({NameObject("/Font"):DictionaryObject({NameObject("/F1"):font})})
    content=DecodedStreamObject()
    content.set_data(b"BT /F1 12 Tf 20 150 Td (The design review is on Friday at noon.) Tj ET")
    page[NameObject("/Contents")]=content
    writer.write(path)


def test_pdf_download_event(home,monkeypatch):
    pdf(home/"already here.pdf")
    command=skills.plan("Whenever I download a PDF, summarize it and save the summary.")
    assert command[0].kind in skills.LOCAL_ACTIONS and presence.needs_confirmation(command,"the local dashboard")
    watch.configure(command[0])
    pdf(home/"new.pdf")
    def answer(body):
        assert "Friday at noon" in body.document
        return "Design review on Friday."
    monkeypatch.setattr(presence,"answer",answer)
    assert not watch.tick(lambda:None,clock=lambda:0)
    assert not watch.tick(lambda:None,clock=lambda:2)
    assert "saved" in watch.tick(lambda:None,clock=lambda:8)
    assert not watch.tick(lambda:None,clock=lambda:18)
    report,=watch.OUTPUT.glob("*.txt")
    assert "The design review is on Friday at noon." in report.read_text() and "new.pdf" in report.read_text()
    watch.configure(skills.plan("Stop PDF automation")[0])
    assert "No active" in watch.configure(skills.plan("List automations")[0])


def test_weekly_and_emergency(home):
    now=datetime(2026,1,5)
    watch.configure(skills.plan("Generate a weekly system report")[0])
    def halt():
        raise InterruptedError()
    with pytest.raises(InterruptedError):
        watch.tick(halt,now)
    assert not watch.OUTPUT.exists()
    assert "weekly" in watch.tick(lambda:None,now)
    assert not watch.tick(lambda:None,now+timedelta(days=3))
    assert "weekly" in watch.tick(lambda:None,now+timedelta(days=7))
    assert len(list(watch.OUTPUT.glob("*.txt")))==2


@pytest.mark.parametrize("staged",[False,True])
def test_pause_and_resume_document(home,monkeypatch,staged):
    watch.configure(skills.Step("watch","pdf"))
    pdf(home/"incoming.pdf")
    monkeypatch.setattr(presence,"answer",lambda *args,**kwargs:"[]")
    calls=[]
    paused=False
    def stop():
        if paused:
            raise watch.AutomationPaused()
    summarize=watch.summarize
    def read(path,check):
        nonlocal paused
        calls.append(path)
        paused=not staged and len(calls)==1
        check()
        return summarize(path,check)
    monkeypatch.setattr(watch,"summarize",read)
    def pause(*args):
        nonlocal paused
        paused=True
        stop()
    assert not watch.tick(stop,clock=lambda:1)
    with monkeypatch.context() as patch:
        patch.setattr(watch.reports,"publish",pause)
        with pytest.raises(watch.AutomationPaused):
            watch.tick(stop,clock=lambda:9)
    assert watch.history()["events"][0]["status"]=="pending"
    assert not list(watch.OUTPUT.glob("*.txt"))
    paused=False
    assert "saved" in watch.tick(stop,clock=lambda:18)
    assert not watch.tick(stop,clock=lambda:27)
    assert len(calls)==(1 if staged else 2)
    report,=watch.OUTPUT.iterdir()
    assert "Friday at noon" in report.read_text()


@pytest.mark.parametrize("restart",[False,True])
def test_revised_document_reanalyzed_before_publication(home,monkeypatch,restart):
    import os
    watch.configure(skills.Step("watch","pdf"))
    source=home/"incoming.pdf"
    pdf(source)
    monkeypatch.setattr(presence,"answer",lambda *args,**kwargs:"[]")
    def revise():
        stat=source.stat()
        source.write_bytes(source.read_bytes().replace(b"Friday",b"Sunday"))
        os.utime(source,ns=(stat.st_atime_ns,stat.st_mtime_ns))
    def interrupted(*args):
        raise SystemExit
    summarize=watch.summarize
    def change(path,stop):
        result=summarize(path,stop)
        revise()
        return result
    tick=lambda now:watch.tick(lambda:None,clock=lambda:now)
    assert not tick(1)
    with monkeypatch.context() as patch:
        if restart:
            patch.setattr(watch.reports,"publish",interrupted)
            with pytest.raises(SystemExit):
                tick(10)
            revise()
        else:
            patch.setattr(watch,"summarize",change)
        assert "discarded" in tick(20)
    assert not list(watch.OUTPUT.iterdir())
    assert not tick(34)
    assert "saved" in tick(35)
    report,=watch.OUTPUT.iterdir()
    assert "Sunday at noon" in report.read_text() and "Friday" not in report.read_text()
    assert not tick(60)


def test_new_files_trigger_once(home):
    watch.configure(skills.plan("Monitor my downloads folder")[0])
    (home/"download.part").write_text("x")
    assert watch.tick(lambda:None,clock=lambda:2) is None
    (home/"download.part").rename(home/"download.txt")
    assert not watch.tick(lambda:None,clock=lambda:10)
    assert "new file" in watch.tick(lambda:None,clock=lambda:18)
    assert not watch.tick(lambda:None,clock=lambda:26)



def test_pdf_report_quotes_only_source(monkeypatch):
    text="[Page 1] Alpha. Bravo. Charlie. Delta. Echo. Foxtrot."
    monkeypatch.setattr(watch,"extract",lambda path:{"text":text,"sampled":1,"pages":1})
    monkeypatch.setattr(presence,"answer",lambda body,**kwargs:"Invented commentary")
    result=watch.summarize(Path("sample.pdf"),lambda:None)
    assert "Invented" not in result and "Alpha." in result
    monkeypatch.setattr(presence,"answer",lambda body,**kwargs:"[2,3,4,5,6]")
    result=watch.summarize(Path("sample.pdf"),lambda:None)
    assert "Alpha." not in result and "Bravo." in result

def test_background_only_monitor_and_notifications(home, monkeypatch):
    import threading
    monkeypatch.setattr(watch, "AUTO_SETTING", home.parent/"auto")
    monkeypatch.setattr(watch, "BACKGROUND_PAUSED", home.parent/"pause")
    watch.configure(skills.Step("watch", "weekly"))
    monkeypatch.setattr(skills,"health",lambda:"system status")
    watch.AUTO_SETTING.write_bytes(b"paused")
    assert not watch.enabled()
    watch.AUTO_SETTING.write_bytes(b"enabled")
    watch.BACKGROUND_PAUSED.touch()
    assert not watch.enabled()
    watch.BACKGROUND_PAUSED.unlink()
    monitor = watch.Monitor()
    task = threading.Thread(target=monitor.run, args=(None, lambda:None, .01))
    task.start()
    try:
        assert "weekly" in monitor.messages.get(timeout=4)
    finally:
        monitor.quit.set()
        task.join(2)
    assert not task.is_alive()
    assert watch.history()["events"][0]["status"]=="done"
    assert len(list(watch.OUTPUT.glob("*.txt")))==1
    skills.notebook(skills.Step("reminder","private text",1))
    assert watch.reminder_notice(now=0)==0
    assert watch.reminder_notice(now=10**10)==1
    assert watch.reminder_notice(now=10**10)==0


def test_parallel_watchers_and_cancellation(home,monkeypatch):
    watch.configure(skills.Step("watch","weekly"))
    def health():
        # A second process cannot reclaim a job even after a long inference.
        assert watch.tick(lambda:None,clock=lambda:900) is None
        assert watch.history()["events"][0]["status"]=="running"
        watch.configure(skills.Step("unwatch","weekly"))
        return "cancelled"
    monkeypatch.setattr(skills,"health",health)
    assert not watch.tick(lambda:None,clock=lambda:0)
    assert not watch.OUTPUT.exists()
    assert watch.history()["events"][0]["status"]=="cancelled"


def test_crash_recovery_waits_for_retry(home,monkeypatch):
    watch.configure(skills.Step("watch","weekly"))
    now=datetime(2026,1,5)
    with watch.store() as db:
        db.execute("INSERT INTO automation_events SELECT rule,version,'2026-W02','running',1,'private' FROM automation_rules")
    assert not watch.tick(lambda:None,now,clock=lambda:1200)
    assert watch.history()["events"]==[{"time":1,"status":"interrupted","rule":"weekly"}]
    assert "Queued 1" in watch.configure(skills.Step("watch_retry"))
    monkeypatch.setattr(skills,"health",lambda:"system status")
    assert "weekly" in watch.tick(lambda:None,now,clock=lambda:10**10)
    assert watch.history()["events"][0]["status"]=="done"


def test_browser_shared_status_never_includes_details(home,monkeypatch):
    pytest.importorskip("win32crypt")
    import aeris_devices as devices
    monkeypatch.setattr(devices,"STORE",home.parent/"clients.bin")
    monkeypatch.setattr(devices,"SHARE_RUNS",home.parent/"shared")
    token=devices.register("browser")
    assert "history" not in devices.sync(token,{"history":True})[1]
    devices.SHARE_RUNS.touch()
    assert "history" not in devices.sync(token,{})[1]
    assert devices.sync("other",{"history":True})[0]==401
    with watch.store() as db:
        db.execute("INSERT INTO automation_events VALUES('pdf','v','private','done',10,'private')")
    snapshot=devices.sync(token,{"history":True})[1]["history"]
    assert snapshot["events"]==[{"time":10,"rule":"pdf","status":"done"}]
    assert "private" not in str(snapshot)



@pytest.mark.parametrize("published", [False, True])
def test_receipt_recovery_does_not_repeat_analysis(home,monkeypatch,published):
    watch.configure(skills.Step("watch","pdf"))
    source=home/"private.pdf"
    source.write_bytes(b"fixture")
    calls=[]
    monkeypatch.setattr(watch,"summarize",lambda *_:calls.append(1) or "Saved private text")
    publish=watch.reports.publish
    class Crash(BaseException):
        pass
    def crash(*args):
        if published:
            publish(*args)
        raise Crash
    monkeypatch.setattr(watch.reports,"publish",crash)
    assert watch.tick(lambda:None,clock=lambda:1) is None
    with pytest.raises(Crash):
        watch.tick(lambda:None,clock=lambda:10)
    assert watch.history()["events"][0]["status"]=="running"
    assert len(list(watch.OUTPUT.glob("*.txt")))==int(published)
    if published:
        source.unlink()
    monkeypatch.setattr(watch.reports,"publish",publish)
    assert "saved" in watch.tick(lambda:None,clock=lambda:20)
    assert not watch.tick(lambda:None,clock=lambda:30)
    report,=watch.OUTPUT.iterdir()
    assert report.read_text()=="Saved private text"
    assert calls==[1] and watch.history()["events"][0]["status"]=="done"
    assert "private" not in str(watch.history())


def test_windows_file_lock_backoff_and_manual_retry(home,monkeypatch):
    watch.configure(skills.Step("watch","weekly"))
    calls=[]
    monkeypatch.setattr(skills,"health",lambda:calls.append(1) or "ok")
    original=watch.reports.publish
    def locked(*args):
        raise PermissionError("C:/confidential/location")
    monkeypatch.setattr(watch.reports,"publish",locked)
    def tick(t):
        return watch.tick(lambda:None,datetime(2026,2,2),clock=lambda:t)
    assert "15 seconds" in tick(0)
    assert not tick(14)
    assert "60 seconds" in tick(15)
    assert not tick(74)
    assert "300 seconds" in tick(75)
    assert not tick(374)
    assert "access was denied" in tick(375)
    assert watch.history()["events"][0]["status"]=="failed"
    assert not tick(1000)
    history=watch.configure(skills.Step("watch_list","history"))
    assert "folder permissions" in history and "confidential" not in history
    assert "Queued 1" in watch.configure(skills.Step("watch_retry"))
    monkeypatch.setattr(watch.reports,"publish",original)
    assert "weekly" in tick(10**10)
    assert calls==[1] and len(list(watch.OUTPUT.iterdir()))==1


def test_tampered_output_not_overwritten_or_duplicated(home,monkeypatch):
    watch.configure(skills.Step("watch","weekly"))
    monkeypatch.setattr(skills,"health",lambda:"fixture")
    def interrupted(folder,receipt,stop):
        target,_=watch.reports.paths(folder,receipt)
        target.write_bytes(b"Owner edit")
        raise SystemExit()
    with monkeypatch.context() as patch:
        patch.setattr(watch.reports,"publish",interrupted)
        with pytest.raises(SystemExit):
            watch.tick(lambda:None)
    assert "changed or is missing" in watch.tick(lambda:None)
    assert watch.history()["events"][0]["status"]=="failed"
    assert "Queued 1" in watch.configure(skills.Step("watch_retry"))
    assert "changed or is missing" in watch.tick(lambda:None,clock=lambda:10**10)
    watch.configure(skills.Step("unwatch","weekly"))
    report,=watch.OUTPUT.iterdir()
    assert report.read_bytes()==b"Owner edit"


def test_spreadsheet_recovery_and_source_change(home,monkeypatch):
    watch.configure(skills.Step("watch","tables"))
    path=home/"sales.csv"
    path.write_text("Item,Qty\nBooks,5\nPens,10\n")
    assert not watch.tick(lambda:None,clock=lambda:1)
    with monkeypatch.context() as patch:
        patch.setattr(watch.reports,"publish",lambda *_:(_ for _ in ()).throw(PermissionError()))
        assert "15 seconds" in watch.tick(lambda:None,clock=lambda:8)
    path.write_text("Item,Qty\nErasers,5\nRulers,12\n")
    assert "Cancelled" in watch.tick(lambda:None,clock=lambda:25)
    assert "spreadsheet" in watch.tick(lambda:None,clock=lambda:34)
    report,=watch.OUTPUT.iterdir()
    assert report.suffix==".html" and "2 data rows" in report.read_text(encoding="utf8")


def test_nontransient_pdf_error_explained_once(home,monkeypatch):
    watch.configure(skills.Step("watch","pdf"))
    (home/"private.pdf").write_bytes(b"fixture")
    monkeypatch.setattr(watch,"extract",lambda _:{"text":""})
    assert not watch.tick(lambda:None,clock=lambda:0)
    assert "searchable PDF" in watch.tick(lambda:None,clock=lambda:8)
    assert not watch.tick(lambda:None,clock=lambda:500)
    assert watch.history()["events"][0]["status"]=="failed"


def test_only_selected_rule_retried(home):
    for rule in ("pdf","weekly"):
        watch.configure(skills.Step("watch",rule))
    with watch.store() as db:
        db.execute("""INSERT INTO automation_events SELECT rule,version,'a','failed',10,
                      rule||' diagnostic' FROM automation_rules""")
        db.execute("""INSERT INTO watch_retries SELECT rule,version,'a',3,90 FROM automation_rules""")
    detail=watch.configure(skills.plan("Why did my weekly report fail?")[0])
    assert "weekly diagnostic" in detail and "pdf diagnostic" not in detail
    assert "Queued 1" in watch.configure(skills.plan("Retry failed PDF summaries")[0])
    with watch.store() as db:
        assert list(db.execute("SELECT rule,status FROM automation_events ORDER BY rule"))==[
            ("pdf","pending"),("weekly","failed")]
        assert list(db.execute("SELECT rule FROM watch_retries"))==[("weekly",)]


@pytest.mark.parametrize("phase", ["before", "after"])
def test_restart_after_abrupt_worker_exit(home,phase):
    import subprocess
    program = """
import os,sys
from pathlib import Path
from backend import live_watch as watch,live_skills as skills
home=Path(sys.argv[1])
skills.DB=home.parent/"items.db"
watch.DOWNLOADS=home
watch.OUTPUT=home.parent/"Reports"
watch.configure(skills.Step("watch","weekly"))
skills.health=lambda:"first computation"
original=watch.reports.publish
def crash(*args):
    if sys.argv[2]=="after":
        original(*args)
    os._exit(73)
watch.reports.publish=crash
watch.tick(lambda:None)
"""
    result=subprocess.run([sys.executable,"-c",program,str(home),phase],
                          cwd=Path(__file__).resolve().parents[1],timeout=20)
    assert result.returncode==73
    assert watch.history()["events"][0]["status"]=="running"
    original=skills.health
    try:
        skills.health=lambda:pytest.fail("Analysis repeated after restart")
        assert "weekly" in watch.tick(lambda:None)
        assert watch.tick(lambda:None) is None
    finally:
        skills.health=original
    report,=watch.OUTPUT.iterdir()
    assert "first computation" in report.read_text()
    assert watch.history()["events"][0]["status"]=="done"


@pytest.mark.skipif(sys.platform != "win32", reason="Uses local Windows OCR")
def test_scanned_download_and_document_learning(home):
    from backend import learned_documents
    from PIL import Image, ImageDraw, ImageFont
    from pypdf import PdfWriter
    from winrt.windows.media.ocr import OcrEngine

    if not OcrEngine.try_create_from_user_profile_languages():
        pytest.skip("Windows OCR language pack unavailable")
    typed = home.parent / "typed.pdf"
    pdf(typed)
    image = Image.new("RGB", (1200, 600), "white")
    ImageDraw.Draw(image).text((90, 200), "Project delivery on Monday.", fill="black",
                               font=ImageFont.truetype("arial.ttf", 56))
    scan = home.parent / "scan.pdf"
    image.save(scan, "PDF")
    watch.configure(skills.Step("watch", "pdf"))
    source = home / "combined.pdf"
    writer = PdfWriter()
    writer.append(typed)
    writer.append(scan)
    writer.add_blank_page(400, 300)
    writer.write(source)
    assert not watch.tick(lambda: None, clock=lambda: 0)
    assert "saved" in watch.tick(lambda: None, clock=lambda: 8)
    report, = watch.OUTPUT.glob("*.txt")
    text = report.read_text("utf8")
    assert "[Page 1] The design review" in text
    assert "[Page 2] Project delivery on Monday" in text
    assert "Windows OCR on pages 2." in text and "No text recovered on pages 3." in text
    lines, unit = learned_documents.extract(source)
    assert unit == "page" and len(lines) == 3
    assert lines[1].startswith("[OCR] Project delivery on Monday") and not lines[2]

def make_report(path,count):
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject,NameObject,DecodedStreamObject
    writer=PdfWriter()
    font=DictionaryObject({NameObject("/Type"):NameObject("/Font"),NameObject("/Subtype"):NameObject("/Type1"),
                           NameObject("/BaseFont"):NameObject("/Helvetica")})
    for i in range(1,count+1):
        page=writer.add_blank_page(620,800)
        page[NameObject("/Resources")]=DictionaryObject({NameObject("/Font"):DictionaryObject({NameObject("/F1"):font})})
        lines=["Quarterly project review.",f"Team {i} presented its work."]
        if i==10:
            lines+=["We reviewed the progress made by each team during this cycle."]*40
            lines+=["The submission deadline is 2027-04-22."]
        if i==count:
            lines+=["The board approved the second phase."]
        content=DecodedStreamObject()
        content.set_data(("BT /F1 11 Tf 20 760 Td 15 TL "+" ".join("("+line+") Tj T*" for line in lines)+" ET").encode())
        page[NameObject("/Contents")]=content
    writer.write(path)


def test_late_deadlines_and_duplicate_headers(home,monkeypatch):
    watch.configure(skills.Step("watch","pdf"))
    make_report(home/"long.pdf",25)
    def answer(body,control_plan):
        assert control_plan[1]["items"]["enum"]==list(range(1,len(body.document.splitlines())+1))
        assert "2027-04-22" in body.document and "[Page 25] The board" in body.document
        assert len(body.document)<=6000
        return "[1,2,3,4,5]"
    monkeypatch.setattr(presence,"answer",answer)
    assert not watch.tick(lambda:None,clock=lambda:0)
    assert "saved" in watch.tick(lambda:None,clock=lambda:8)
    report,=watch.OUTPUT.glob("*.txt")
    text=report.read_text("utf8")
    assert text.count("Quarterly project review.")<=1
    assert "[Page 10] The submission deadline is 2027-04-22." in text
    assert "[Page 25] The board approved the second phase." in text
    assert "Pages sampled  25 of 25" in text
    assert not watch.tick(lambda:None,clock=lambda:18)


def test_partial_document_and_invalid_choice(home,monkeypatch):
    path=home/"budget.pdf"
    make_report(path,141)
    def answer(body,control_plan):
        assert len(body.document)<=6000
        return "[1,2,3,4,141]"
    monkeypatch.setattr(presence,"answer",answer)
    text=watch.summarize(path,lambda:None)
    assert "120 of 141" in text and "Partial coverage" in text
    assert "[Page 141] The board approved the second phase." in text


@pytest.mark.parametrize("selection", [None, [3,4,5,6,7]])
def test_summary_diverse_templates(selection):
    from backend import pdf_summary
    text="[Page 1] Meet in Maple Hall.\n[Page 2] Registration is due by 12 August.\n"
    text+="\n".join(f"[Page {n+2}] The board approved proposal {n}." for n in range(1,100))
    summary=pdf_summary.render({"text":text},lambda:None,lambda _:selection)
    key=summary.split("\n\n")[0]
    assert "[Page 1] Meet in Maple Hall." in key
    assert "[Page 2] Registration is due by 12 August." in key
    assert key.count("approved proposal")==3


def test_large_reference_shortlist(monkeypatch):
    from backend import pdf_summary
    text="\n".join(f"[Page {i}] "+("Ordinary background material. "*25)+f"Team {i} reviewed performance." for i in range(1,121))
    text+=" The release deadline is 2028-11-05."
    def choose(prompt):
        assert len(prompt)<=6000 and "[Page 120] The release deadline" in prompt
        return [1,1,2,3,4]
    report=pdf_summary.render(dict(text=text),lambda:None,choose)
    assert "[Page 120] The release deadline is 2028-11-05." in report
    with pytest.raises(InterruptedError):
        pdf_summary.render(dict(text=text),lambda:(_ for _ in ()).throw(InterruptedError()),choose)

@pytest.mark.parametrize("kind,extension,marker",[("Word","docx","Paragraph"),("PowerPoint","pptx","Slide")])
def test_office_automation(home,monkeypatch,kind,extension,marker):
    monkeypatch.setattr(presence,"DATA",home.parent/"data")
    approved=[]
    monkeypatch.setattr(presence,"confirm",lambda _,label:approved.append(label) or True)
    turn=presence.routes().routes[0].endpoint
    def send(text,**kw):
        return turn(presence.Conversation(text=text,**kw))
    (home/("old."+extension)).write_bytes(b"ignore existing")
    reply=send(f"Whenever I download a {kind} file, summarize it and save the summary.")
    assert "Enabled" in reply["reply"] and len(approved)==1
    path=home/("private."+extension)
    if extension=="docx":
        from docx import Document
        doc=Document()
        doc.add_paragraph("Project planning and meeting notes.")
        p=doc.add_paragraph()
        p.add_run("Deadline is").add_break()
        p.add_run("12 March 2027.").bold=True
        doc.add_table(rows=1,cols=1).cell(0,0).text="Risk reduced by 20%."
        doc.save(path)
    else:
        from pptx import Presentation
        deck=Presentation()
        for sentence in ("Deadline is 12 March 2027.","Project planning and meeting notes."):
            slide=deck.slides.add_slide(deck.slide_layouts[0])
            slide.shapes.title.text=sentence
            slide.notes_slide.notes_text_frame.text="Private speaker notes"
        order=deck.slides._sldIdLst
        order.insert(0,order[1])
        hidden=deck.slides.add_slide(deck.slide_layouts[0])
        hidden.shapes.title.text="Hidden internal budget."
        hidden.element.set("show","0")
        deck.save(path)
    assert not watch.tick(lambda:None,clock=lambda:0)
    message=watch.tick(lambda:None,clock=lambda:8)
    assert "saved" in message and "private" not in message,message
    assert not watch.tick(lambda:None,clock=lambda:19)
    report=send(f"Show my latest {kind} summary")
    assert report["verified"] and f"[{marker} 2] Deadline is 12 March 2027." in report["reply"]
    assert "Private speaker notes" not in report["reply"]
    assert "Hidden internal budget" not in report["reply"]
    if extension=="docx":
        assert "[Paragraph 3] Risk reduced by 20%." in report["reply"]
    assert len(list(watch.OUTPUT.glob("*.txt")))==1
    assert send("Ask this report Deadline",report_ref=report["report_ref"])["verified"]
    assert "Disabled" in send(f"Stop {kind} automation")["reply"]
    assert not watch.history()["active"]

def test_reject_office_active_content(home):
    import zipfile
    from docx import Document
    watch.configure(skills.Step("watch","word"))
    path=home/"unsafe.docx"
    doc=Document()
    doc.add_paragraph("Do not process.")
    doc.save(path)
    with zipfile.ZipFile(path,"a") as z:
        z.writestr("word/vbaProject.bin",b"invalid placeholder")
    watch.tick(lambda:None,clock=lambda:0)
    watch.tick(lambda:None,clock=lambda:10)
    assert watch.history()["events"][0]["status"]=="failed"
    assert not list(watch.OUTPUT.glob("*"))

@pytest.mark.parametrize("text",["Do not summarize new Word downloads","Summarize new PowerPoint downloads and email them","When I download a Word document, delete it","Summarize this PDF"])
def test_no_unrequested_subscription(text):
    assert not watch.parse_watch(text.lower())

@pytest.mark.parametrize("kind,ext,label",[("Word","docx","paragraph"),("PowerPoint","pptx","slide")])
def test_office_original_lookup(home,monkeypatch,kind,ext,label):
    import os
    from fastapi import HTTPException
    monkeypatch.setattr(presence,"DATA",home.parent/"data")
    monkeypatch.setattr(presence,"answer",lambda *a,**k:"[1,2,3,4,5]")
    watch.configure(skills.Step("watch",kind.lower()))
    path=home/("sample."+ext)
    # Distinct topics keep the coordinator outside the five selected excerpts
    # even when the summarizer diversifies repeated numbered sentences.
    lines=[f"Discussion of {topic} concerned the workshop timetable."
           for topic in ("travel","breaks","lectures","practice","lunch","check-in")]
    lines.append("The workshop coordinator is Latha.")
    if ext=="docx":
        from docx import Document
        doc=Document()
        for line in lines:
            doc.add_paragraph(line)
    else:
        from pptx import Presentation
        doc=Presentation()
        for line in lines:
            doc.slides.add_slide(doc.slide_layouts[0]).shapes.title.text=line
    doc.save(path)
    watch.tick(lambda:None,clock=lambda:0)
    assert "saved" in watch.tick(lambda:None,clock=lambda:9)
    turn=presence.routes().routes[0].endpoint
    missing=turn(presence.Conversation(text=f"Ask original {kind} {label} 7"))
    assert not missing["verified"] and f"Show my latest {kind} summary" in missing["reply"]
    summary=turn(presence.Conversation(text=f"Show my latest {kind} summary"))
    assert summary["verified"] and "Latha" not in summary["reply"]
    def ask(text,remote=False):
        endpoint=presence.routes(remote=True,registered=True).routes[0].endpoint if remote else turn
        return endpoint(presence.Conversation(text=text,report_ref=summary["report_ref"]))
    for text in [f"Ask original {kind} coordinator",f"Show me {label} 7",f"What is on {label} 7?","Who is the workshop coordinator?"]:
        result=ask(text)
        assert result["verified"] and "Latha" in result["reply"] and f"[{label.title()} 7]" in result["reply"],result
    assert not ask(f"Show {label} 99")["verified"]
    with pytest.raises(HTTPException) as err:
        ask(f"Ask original {kind} workshop",True)
    assert err.value.status_code==403
    original=path.stat()
    raw=path.read_bytes()
    path.write_bytes(raw[:-1]+bytes([raw[-1]^1]))
    os.utime(path,ns=(original.st_atime_ns,original.st_mtime_ns))
    changed=ask(f"Show {label} 7")
    assert not changed["verified"] and "Latha" not in changed["reply"]
    assert turn(presence.Conversation(text=f"Show my latest {kind} summary"))["verified"]

@pytest.mark.parametrize("kind,ext,label",[("Word","docx","Paragraph"),("PowerPoint","pptx","Slide"),("PDF","pdf","Page")])
def test_compare_originals(home,monkeypatch,kind,ext,label):
    import os
    from fastapi import HTTPException
    monkeypatch.setattr(presence,"DATA",home.parent/"data")
    monkeypatch.setattr(presence,"answer",lambda *a,**k:"[1,2,3,4,5]")
    watch.configure(skills.Step("watch",kind.lower()))
    turn=presence.routes().routes[0].endpoint
    for index,name in enumerate(("Latha","Maya")):
        path=home/(name+"-agenda."+ext)
        lines=[f"The workshop agenda includes {topic}."
               for topic in ("travel","breaks","lectures","practice","lunch","check-in")]+[f"Coordinator is {name}."]
        if ext=="docx":
            from docx import Document
            doc=Document()
            for line in lines:
                doc.add_paragraph(line)
            doc.save(path)
        elif ext=="pptx":
            from pptx import Presentation
            doc=Presentation()
            for line in lines:
                doc.slides.add_slide(doc.slide_layouts[0]).shapes.title.text=line
            doc.save(path)
        else:
            pdf(path)
            if index:
                data=path.read_bytes()
                assert b"Friday" in data
                path.write_bytes(data.replace(b"Friday",b"Monday"))
        watch.tick(lambda:None,clock=lambda:index*20)
        assert "saved" in watch.tick(lambda:None,clock=lambda:index*20+9)
        report=turn(presence.Conversation(text=f"Show my latest {kind} summary"))
        if ext!="pdf":
            assert "Coordinator" not in report["reply"]
        if index==0:
            assert not turn(presence.Conversation(text="Compare originals",report_ref=report["report_ref"]))["verified"]
    query="Compare my last two "+kind+{"pdf":"s","docx":" documents","pptx":" presentations"}[ext]
    for request in [presence.Conversation(text=query),presence.Conversation(text="Compare originals",report_ref=report["report_ref"])]:
        result=turn(request)
        assert result["verified"] and result["private"],result
        for phrase in (("Friday","Monday","[Page 1]") if ext=="pdf" else ("Coordinator is Latha","Coordinator is Maya",f"[{label} 7]")):
            assert phrase in result["reply"]
    with pytest.raises(HTTPException) as error:
        presence.routes(remote=True,registered=True).routes[0].endpoint(request)
    assert error.value.status_code==403
    old=path.stat()
    raw=path.read_bytes()
    path.write_bytes(raw[:-1]+bytes([raw[-1]^1]))
    os.utime(path,ns=(old.st_atime_ns,old.st_mtime_ns))
    result=turn(request)
    assert not result["verified"] and "Coordinator" not in result["reply"]

def test_original_change_context():
    from backend.original_comparison import changes
    def doc(parts):
        return {"text":"\n".join(f"[Page {i}] {part}" for i,part in enumerate(parts,1))}
    a="Same words "*500
    old=doc(["Budget", "Date","Timeline",a+"Approved"])
    new=doc(["Date","Budget","Timeline",a+"Rejected"])
    ok,output=changes(old,new,"Slide","",lambda:None)
    assert ok and "Moved" in output and "Approved" in output and "Rejected" in output
    assert "Moved" not in changes(old,new,"Slide","approved",lambda:None)[1]
