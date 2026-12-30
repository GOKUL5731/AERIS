import os
import time
import pytest
from backend import download_inbox as box, live_watch, presence
from .test_live_watch import home, pdf


@pytest.fixture
def ask(home,monkeypatch):
    monkeypatch.setattr(presence,"DATA",home.parent/"data")
    def answer(body,**options):
        assert "control_plan" in options
        return "[]"
    monkeypatch.setattr(presence,"answer",answer)
    def turn(text,remote=False,**kw):
        return presence.routes(remote=remote).routes[0].endpoint(presence.Conversation(text=text,**kw))
    return turn


def test_arrivals(home,ask):
    for name in ("data.csv","new.pdf.crdownload",".private","~$test.docx","partial.partial"):
        (home/name).write_bytes(b"demo")
    time.sleep(.03)
    pdf(home/"plan.pdf")
    result=ask("Mira, what did I download today?")
    assert result["private"] and result["silent"] and result["verified"]
    assert "2 of 2" in result["reply"] and "plan.pdf" in result["reply"]
    assert "crdownload" not in result["reply"]
    assert "data.csv" not in ask("Show me my latest download")["reply"]
    assert "No matching" in ask("What did I download yesterday?")["reply"]
    assert "data.csv" not in ask("List my PDF downloads this week")["reply"]


def test_document(home,ask):
    (home/"earlier.pdf").write_bytes(b"bad")
    time.sleep(.03)
    pdf(home/"review.pdf")
    result=ask("Summarize the last PDF I downloaded")
    assert result["private"] and result["silent"] and result["verified"]
    assert "review.pdf" in result["reply"] and "Friday at noon" in result["reply"]
    assert not live_watch.OUTPUT.exists()


@pytest.mark.parametrize("kind",["Word","PowerPoint"])
def test_office(home,ask,kind):
    text="Design review deadline is 12 March 2027."
    if kind=="Word":
        from docx import Document
        doc=Document()
        doc.add_paragraph(text)
        doc.save(home/"meeting.docx")
    else:
        from pptx import Presentation
        doc=Presentation()
        slide=doc.slides.add_slide(doc.slide_layouts[0])
        slide.shapes.title.text=text
        doc.save(home/"meeting.pptx")
    result=ask(f"Summarize my latest downloaded {kind} file")
    assert result["verified"] and text in result["reply"]


def test_mixed_or_remote(home,ask,monkeypatch):
    assert not box.parse("Show my downloads and delete them")
    assert not box.parse("Whenever I download a PDF, summarize it and save the summary.")
    monkeypatch.setattr(box,"recent",lambda *_:pytest.fail("Private query"))
    for kwargs in (dict(remote=True),dict(conversation_only=True)):
        assert not ask("What did I download today?",**kwargs)["verified"]


def test_changed_source(home,ask,monkeypatch):
    source=home/"review.pdf"
    pdf(source)
    original=live_watch.summarize
    def replace(path,stop):
        result=original(path,stop)
        path.write_bytes(b"changed")
        return result
    monkeypatch.setattr(live_watch,"summarize",replace)
    assert not ask("Summarize my latest downloaded PDF")["verified"]

def test_selection_snapshot_and_follow_up(home,ask):
    pdf(home/"meeting.pdf")
    time.sleep(.04)
    (home/"image.png").write_bytes(b"not a document")
    listing=ask("List my recent downloads")
    ref=listing["download_ref"]
    assert "2." in listing["reply"]
    (home/"newer.pdf").write_bytes(b"new arrival")
    assert not ask("Summarize the first one",download_ref=ref)["verified"]
    assert not ask("Summarize number 3",download_ref=ref)["verified"]
    result=ask("Summarize the second one",download_ref=ref)
    assert result["verified"] and "meeting.pdf" in result["reply"]
    follow=result["download_ref"]
    for text in ("When is the design review?", "Show page 1", "Search this document for Friday"):
        answer=ask(text,download_ref=follow)
        assert answer["verified"] and "Friday at noon" in answer["reply"] and "[Page 1]" in answer["reply"]
    source=home/"meeting.pdf"
    stat=source.stat()
    source.write_bytes(source.read_bytes().replace(b"Friday",b"Sunday"))
    os.utime(source,ns=(stat.st_atime_ns,stat.st_mtime_ns))
    assert not ask("When is the review?",download_ref=follow)["verified"]


def test_follow_up_limits(home,ask,monkeypatch):
    pdf(home/"meeting.pdf")
    ref=ask("List downloads")["download_ref"]
    assert not ask("Summarize it",download_ref=ref,remote=True)["verified"]
    assert not ask("Summarize it",download_ref=ref,conversation_only=True)["verified"]
    assert box.follow("What time is it?") is None
    assert box.follow("Summarize it and delete the file") is None
    from types import SimpleNamespace
    monkeypatch.setattr(box,"time",SimpleNamespace(monotonic=lambda:time.monotonic()+601))
    assert "expired" in ask("Summarize it",download_ref=ref)["reply"]


def test_office_lookup(home,ask):
    from docx import Document
    doc=Document()
    doc.add_paragraph("Project alpha")
    doc.add_paragraph("The deadline is 12 March 2027.")
    doc.save(home/"agenda.docx")
    ref=ask("Summarize my latest downloaded Word document")["download_ref"]
    for question in ("What is the deadline?", "Show paragraph 2"):
        result=ask(question,download_ref=ref)
        assert result["verified"] and "[Paragraph 2]" in result["reply"] and "12 March 2027" in result["reply"]


@pytest.fixture
def target(home,monkeypatch):
    from backend import desktop_research,office_export,live_workbench
    folder=home.parent/"exports"
    folder.mkdir()
    monkeypatch.setattr(desktop_research,"target_dir",lambda:folder)
    monkeypatch.setattr(office_export,"exports_folder",lambda:folder)
    monkeypatch.setattr(live_workbench,"picker",lambda *_:pytest.fail("Unexpected picker"))
    return folder


def test_summary_snapshot(home,ask,target):
    from docx import Document
    pdf(home/"meeting.pdf")
    summary=ask("Summarize the latest PDF I downloaded")
    question=ask("When is the review?",download_ref=summary["download_ref"])
    result=ask("Save the summary as Word",download_ref=question["download_ref"])
    assert result["verified"] and result["private"] and result["silent"]
    doc,=target.glob("*.docx")
    assert "\n".join(p.text for p in Document(doc).paragraphs)==summary["reply"]
    (home/"meeting.pdf").write_bytes(b"changed")
    assert not ask("Save that summary as Word",download_ref=result["download_ref"])["verified"]
    assert len(list(target.iterdir()))==1


def test_summary_source_changed_during_render(home,ask,target,monkeypatch):
    import hashlib
    from backend import office_export
    source=home/"meeting.pdf"
    pdf(source)
    ref=ask("Summarize the latest PDF I downloaded")["download_ref"]
    def render(*args):
        previous=source.stat()
        source.write_bytes(b"x"*previous.st_size)
        os.utime(source,ns=(previous.st_atime_ns,previous.st_mtime_ns))
        return b"snapshot",{"digest":hashlib.sha256(b"snapshot").hexdigest(),"previews":[]}
    monkeypatch.setattr(office_export,"render_pdf",render)
    result=ask("Save that summary as PDF",download_ref=ref)
    assert not result["verified"] and "changed" in result["reply"]
    assert not list(target.iterdir())


def test_download_conversion_boundaries(home,ask,target,monkeypatch):
    from backend import office_export
    from .test_office_export import sample
    source=home/"orders.docx"
    sample(source)
    ref=ask("Summarize the latest Word file I downloaded")["download_ref"]
    monkeypatch.setattr(office_export,"render_pdf",lambda *_:pytest.fail("Unexpected conversion"))
    for kwargs in (dict(remote=True),dict(conversation_only=True)):
        assert not ask("Convert it to PDF",download_ref=ref,**kwargs)["verified"]
    assert not box.export_request("convert it to pdf and email the team",ref)
    assert not box.export_request("save it as pdf","")
    assert not box.export_request("convert my Word document to PDF","")
    assert not ask("convert number 7 to PDF",download_ref=ref)["verified"]
    with open(str(source)+":Zone.Identifier","w") as stream:
        stream.write("[ZoneTransfer]\nZoneId=3\n")
    protected=ask("Convert my latest downloaded Word file to PDF")
    assert not protected["verified"] and "protection" in protected["reply"],protected
    assert not list(target.iterdir())


def test_conversion_rechecks_file_after_render(home,ask,target,monkeypatch):
    from backend import office_export
    from .test_office_export import sample
    path=home/"proposal.docx"
    sample(path)
    ref=ask("List my downloads")["download_ref"]
    def replace(*_):
        path.write_bytes(b"new contents")
        return b"unused",{}
    monkeypatch.setattr(office_export,"render_pdf",replace)
    result=ask("Convert the first one to a PDF",download_ref=ref)
    assert not result["verified"] and "changed" in result["reply"] and not list(target.iterdir())


def test_compare_list_filter_and_save(home,ask,target):
    from docx import Document
    old=home/"first.txt"
    old.write_text("Deadline Friday\nBudget 200")
    time.sleep(.05)
    new=home/"second.md"
    new.write_text("Deadline Monday\nBudget 350")
    token=ask("Show my downloads")["download_ref"]
    (home/"unexpected.md").write_text("Different document")
    for text in ("compare 1 and 1","compare 1 and 3"):
        assert not ask(text,download_ref=token)["verified"]
    for kw in (dict(remote=True),dict(conversation_only=True)):
        assert not ask("Compare 1 and 2",download_ref=token,**kw)["verified"]
    result=ask("Compare the second one with the first one",download_ref=token)
    assert result["verified"] and result["private"] and result["silent"],result
    assert "First selection [Line 1] Deadline Friday" in result["reply"]
    assert "Second selection [Line 2] Budget 350" in result["reply"]
    assert "Different document" not in result["reply"]
    assert ask("Compare both",download_ref=token)["reply"]==result["reply"]
    ref=result["download_ref"]
    focus=ask("Only show deadline changes",download_ref=ref)
    assert focus["verified"] and "Friday" in focus["reply"] and "Budget" not in focus["reply"]
    saved=ask("Save the comparison as Word on my desktop",download_ref=focus["download_ref"])
    assert saved["verified"]
    path,=target.glob("*.docx")
    assert "\n".join(p.text for p in Document(path).paragraphs)==focus["reply"]
    assert ask("Show all changes",download_ref=saved["download_ref"])["reply"]==result["reply"]
    old.write_text("Deadline Sunday")
    stale=ask("Show all changes",download_ref=ref)
    assert not stale["verified"] and "changed" in stale["reply"] and "Sunday" not in stale["reply"]
    assert not ask("Compare files 1 and 2",download_ref=token)["verified"]


@pytest.mark.parametrize("when",["before","render","removed"])
def test_stale_comparison_export(home,ask,target,monkeypatch,when):
    import hashlib
    from backend import office_export
    first=home/"start.txt"
    second=home/"end.txt"
    first.write_text("Arrival Monday")
    second.write_text("Arrival Sunday")
    ref=ask("Show my downloads")["download_ref"]
    report=ask("Compare files 1 and 2",download_ref=ref)
    assert report["verified"]
    if when=="before":
        second.write_text("Arrival Wednesday")
    if when=="removed":
        first.unlink()
    def render(*args):
        assert when=="render","stale inputs reached Word"
        first.write_text("Arrival Friday")
        return b"pdf",{"digest":hashlib.sha256(b"pdf").hexdigest(),"previews":[]}
    monkeypatch.setattr(office_export,"render_pdf",render)
    result=ask("Export the comparison as Word and PDF",download_ref=report["download_ref"])
    assert not result["verified"] and "changed" in result["reply"]
    assert not list(target.iterdir())


def test_compare_latest_downloaded_versions(home,ask,target):
    from docx import Document
    for day in ("Friday","Monday"):
        doc=Document()
        doc.add_paragraph("Deadline "+day)
        doc.save(home/(day+".docx"))
        time.sleep(.05)
    result=ask("Mira, compare my last two downloaded Word documents",conversation_only=True)
    assert result["verified"] and "Earlier download [Paragraph 1] Deadline Friday" in result["reply"]
    assert "Later download [Paragraph 1] Deadline Monday" in result["reply"]
    assert not ask("Compare my last two downloaded PDFs")["verified"]


@pytest.mark.skipif(not os.getenv("AERIS_OFFICE_TEST"),reason="requires desktop Office")
@pytest.mark.parametrize("ext,command",[
    ("docx","Aeris, turn it into a PDF on my desktop"),
    ("pptx","The second one"),
    ("xlsx","Convert my latest downloaded Excel workbook to PDF")])
def test_download_conversion(home,ask,target,ext,command):
    from .test_office_export import sample
    from pypdf import PdfReader
    source=home/("orders."+ext)
    sample(source)
    original=source.read_bytes()
    time.sleep(.04)
    (home/"another.txt").write_text("not selected")
    ref=ask("List my downloads")["download_ref"]
    if ext=="docx":
        ref=ask("Summarize number two",download_ref=ref)["download_ref"]
        ref=ask("Show paragraph 1",download_ref=ref)["download_ref"]
    elif ext=="pptx":
        choice=ask("Convert that to PDF on my desktop",download_ref=ref)
        assert not choice["verified"] and "2. orders.pptx" in choice["reply"]
        ref=choice["download_ref"]
        assert box.export_request(command,ref).desktop
    (home/"newest.txt").write_text("later arrival")
    result=ask(command,download_ref=ref,conversation_only=ext=="docx")
    assert result["verified"] and result["pdf_previews"] and result["pdf_token"],result["reply"]
    output,=target.glob("*.pdf")
    pages=PdfReader(output).pages
    assert pages and "Sales overview" in " ".join(p.extract_text() for p in pages)
    assert source.read_bytes()==original
