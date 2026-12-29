from pathlib import Path
from backend import embedded_browser as browser,desktop_research, research_office, research_sources,presence
import pytest
from fastapi import HTTPException


@pytest.mark.parametrize("phrase,fmt",[
    ("Research solar energy and create a PowerPoint presentation","pptx"),
    ("Research solar energy in the browser then prepare a Word report on my desktop","docx"),
    ("Research solar energy and save it as a PowerPoint","pptx"),
    ("Research solar energy and create a PDF report","pdf"),
])
def test_parse(phrase,fmt):
    assert browser.parse(phrase)==("research",("solar energy",fmt))


@pytest.mark.parametrize("fmt",["pptx","docx",pytest.param("pdf",marks=pytest.mark.skipif(
    __import__("os").getenv("AERIS_OFFICE_TEST")!="1",reason="requires installed Word"))])
def test_one_request(monkeypatch,tmp_path,fmt):
    monkeypatch.setattr(desktop_research,"target_dir",lambda:tmp_path)
    monkeypatch.setattr(presence,"DATA",tmp_path/"data")
    monkeypatch.setattr(presence,"answer",lambda _:"Shared theme [1]. Difference [2].")
    monkeypatch.setattr(browser.available,"is_set",lambda:True)
    def visit(job):
        assert job.verb=="capture"
        job.finish(True,(job.value,"Example article","A sample source excerpt from "+job.value+" with data and details."))
    monkeypatch.setattr(browser.requests,"put_nowait",visit)
    ask=next(r.endpoint for r in presence.routes().routes if r.path.endswith("/turn"))
    result=ask(presence.Conversation(text=f"Compare https://one.org and https://two.org and create a {fmt}"))
    assert result["verified"] and result["private"]
    report=browser.saved_report(result["browser_ref"])
    saved,=tmp_path.glob("*."+fmt)
    if fmt=="pdf":
        from pypdf import PdfReader
        contents="".join("".join(p.extract_text().split()) for p in PdfReader(saved).pages)
        assert result["pdf_token"] and result["pdf_previews"]
        assert len(report.items)==2 and all(item.url in contents for item in report.items)
    else:
        assert research_office.verified(saved.read_bytes(),fmt,report)
    assert str(saved) in result["reply"]
    browser.discard(result["browser_ref"])
    expired=ask(presence.Conversation(text="Save this research as a Word document",browser_ref=result["browser_ref"]))
    assert not expired["verified"] and "expired" in expired["reply"]


def test_reject_remote_and_mismatched_exports(monkeypatch,tmp_path):
    turn=next(r.endpoint for r in presence.routes(remote=True,registered=True).routes if r.path.endswith("/turn"))
    with pytest.raises(HTTPException) as err:
        turn(presence.Conversation(text="Save this research as a PowerPoint"))
    assert err.value.status_code==403
    monkeypatch.setattr(desktop_research,"target_dir",lambda:tmp_path)
    source=research_sources.Source("Title","https://example.org","Evidence","Origin")
    report=browser.BrowserReport("","Item",[source],"Summary")
    other=browser.BrowserReport("","Item",[research_sources.Source("Title","https://other.org","Evidence","Origin")],"Summary")
    monkeypatch.setattr(research_office,"deck",lambda _:research_office_original(other))
    ok,msg=research_office.export(report,"pptx",lambda:None,lambda *_:None)
    assert not ok and "Nothing saved" in msg and not list(tmp_path.iterdir())


research_office_original=research_office.deck
