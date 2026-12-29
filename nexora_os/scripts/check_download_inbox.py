"""Exercise the built dashboard against real Downloads queries and a temporary PDF."""
from pathlib import Path
import sys
import tempfile
from urllib.parse import urlsplit


from playwright.sync_api import sync_playwright, expect

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from backend import live_skills, presence

dist=root/"frontend/dist"
with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
    live_skills.DB=Path(folder)/"test.db"
    presence.DATA=Path(folder)
    presence.confirm=lambda *_:False
    turn=next(r.endpoint for r in presence.routes().routes if r.path.endswith("/turn"))
    from backend import live_watch
    from tests.test_live_watch import pdf
    live_watch.DOWNLOADS=Path(folder)/"Downloads"
    live_watch.DOWNLOADS.mkdir()
    pdf(live_watch.DOWNLOADS/"design.pdf")
    import time
    time.sleep(.05)
    (live_watch.DOWNLOADS/"newer.txt").write_text("Example")
    (live_watch.DOWNLOADS/"partial.pdf.crdownload").write_bytes(b"partial")
    browser=pw.chromium.launch(channel="msedge",headless=True)
    page=browser.new_page(reduced_motion="reduce")
    page.add_init_script("localStorage.setItem('aeris-auto-speak','off')")
    results=[]
    errors=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    def route(r):
        req=r.request
        path=urlsplit(req.url).path
        if req.method=="GET":
            file=(dist/(path.lstrip("/") or "index.html")).resolve()
            if file.is_relative_to(dist) and file.is_file():
                return r.fulfill(path=file)
        if path=="/api/presence/turn":
            result=turn(presence.Conversation(**req.post_data_json))
            results.append(result)
            return r.fulfill(json=result)
        return r.fulfill(json={})
    page.route("**/*",route)
    page.goto("http://127.0.0.1:8000")
    field=page.get_by_label("Message Aeris",exact=True)
    for question,expected in [("What did I download today?","design.pdf"),
                              ("Summarize the second one","Friday at noon"),
                              ("When is the design review?","Matching passages"),
                              ("Show page 1","[Page 1]")]:
        before=len(results)
        field.fill(question)
        field.press("Enter")
        expect(page.locator("body")).to_contain_text(expected,timeout=25000)
        for _ in range(100):
            if len(results)>before: break
            page.wait_for_timeout(100)
        assert len(results)>before
        assert expected in results[-1]["reply"]
        assert results[-1]["private"] and results[-1]["verified"]
        assert "partial.pdf" not in page.locator("body").inner_text()
    assert not errors,errors
    print("PASS dashboard download listing and PDF summary")
    from backend import office_export,live_workbench
    from docx import Document
    from pypdf import PdfReader
    from unittest.mock import patch
    with patch.object(office_export,"exports_folder",return_value=Path(folder)), \
         patch.object(live_workbench,"picker",side_effect=AssertionError("Unexpected picker")):
        field.fill("Save that summary as Word")
        field.press("Enter")
        expect(page.locator("body")).to_contain_text("Aeris summary-",timeout=15000)
        summary,=Path(folder).glob("*.docx")
        assert "Friday at noon" in "\n".join(p.text for p in Document(summary).paragraphs)
        doc=Document()
        doc.add_heading("Launch review",0)
        doc.add_paragraph("The project deadline is 15 January 2027.")
        doc.save(live_watch.DOWNLOADS/"schedule.docx")
        for command,expected in [("Summarize my latest downloaded Word file","schedule.docx"),
                                 ("What is the deadline?","Matching passages"),
                                 ("Turn that into a PDF","Exported schedule.docx")]:
            field.fill(command)
            field.press("Enter")
            expect(page.locator("body")).to_contain_text(expected,timeout=90000)
            assert results[-1]["verified"] and expected in results[-1]["reply"]
        expect(page.get_by_role("button",name="Open PDF",exact=True)).to_be_visible()
        output,=Path(folder).glob("*.pdf")
        assert "15 January 2027" in PdfReader(output).pages[0].extract_text()
        assert not errors,errors
        print("PASS summary saved and selected Word source exported after follow-up with Open PDF control")
        doc.paragraphs[1].text="The project deadline is 27 February 2027."
        doc.add_paragraph("Budget approved")
        doc.save(live_watch.DOWNLOADS/"revised.docx")
        for command,expected in [("List my Word downloads","revised.docx"),
                                 ("Compare files 2 and 1","Budget approved"),
                                 ("Only show deadline changes","Filtered by keyword"),
                                 ("Save that comparison as PDF","Aeris comparison-")]:
            field.fill(command)
            field.press("Enter")
            expect(page.locator("body")).to_contain_text(expected,timeout=90000)
            assert results[-1]["verified"] and expected in results[-1]["reply"]
        comparison,=Path(folder).glob("Aeris comparison-*.pdf")
        text=" ".join(page.extract_text() for page in PdfReader(comparison).pages)
        assert "15 January" in text and "27 February" in text and "Budget approved" not in text,text
        assert not errors,errors
        print("PASS dashboard compared two Word downloads and exported only deadline changes to PDF")
    browser.close()
