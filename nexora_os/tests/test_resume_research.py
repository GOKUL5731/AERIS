"""Exercise session loss, disambiguation, older library snapshots, and deletion."""
import sqlite3
from contextlib import closing
import pytest
from fastapi import HTTPException
from backend import embedded_browser as eb, learned_documents as docs, presence, personal_memory
from backend.research_sources import Source


@pytest.fixture
def library(tmp_path,monkeypatch):
    monkeypatch.setattr(docs,"location",lambda:tmp_path/"evidence.db")
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(docs,"embeddings",lambda chunks,stop:[None]*len(chunks))
    monkeypatch.setattr(eb,"_reports",{})
    monkeypatch.setattr(presence,"answer",lambda *_:pytest.fail("Unexpected model request"))
    def turn(text,remote=False,**options):
        route=presence.routes(remote=remote).routes[0].endpoint
        return route(presence.Conversation(text=text,**options))
    return turn


def save(turn,topic):
    items=[Source("Study "+i,"https://example.org/"+i,(topic+" "+i+" ")*71,"Article") for i in ("one","two")]
    ref=eb.remember(eb.BrowserReport("Unused",topic,items,"untrusted summary",retrieved="Retrieved 2026-11-01"))
    assert turn("Save these sources to my library",browser_ref=ref)["verified"]
    eb.discard(ref)
    return items


def test_reopen(library):
    items=save(library,"Solar forecast")
    assert not eb._reports
    result=library("Continue my previous research")
    assert result["private"] and result["silent"] and result["verified"]
    report=eb.saved_report(result["browser_ref"])
    assert report.items==tuple(items) and report.retrieved=="Retrieved 2026-11-01"
    assert "untrusted summary" not in str(report) and "untrusted summary" not in report.summary
    assert b"Solar forecast" not in docs.location().read_bytes()
    with pytest.raises(HTTPException) as error:
        library("Resume research #1",remote=True)
    assert error.value.status_code==403
    assert "Forgot" in library("forget document #1")["reply"]
    with pytest.raises(ValueError):
        eb.saved_report(result["browser_ref"])


def test_choose(library):
    save(library,"Solar energy")
    save(library,"Solar power")
    assert library("Resume research on solar")["saved_research"]==[2,1]
    assert "Solar energy" in library("Reopen research #1")["reply"]
    assert "Solar power" in library("Resume my last research")["reply"]
    assert "browser_ref" not in library("Resume research on wind")


@pytest.mark.parametrize("mode",["legacy","damaged"])
def test_migration(library,mode):
    save(library,"Solar energy")
    with closing(sqlite3.connect(docs.location())) as db,db:
        doc=personal_memory.unseal(db.execute("SELECT record FROM documents").fetchone()[0])
        if mode=="legacy":
            del doc["browser_sources"]
        else:
            doc["browser_sources"]["sources"][0]["excerpt"]="modified"
        db.execute("UPDATE documents SET record=?",(personal_memory.seal(doc),))
    result=library("Resume research #1")
    if mode=="legacy":
        assert len(eb.saved_report(result["browser_ref"]).items)==2
        assert "https://example.org/one" in result["reply"]
    else:
        assert "browser_ref" not in result and "did not match" in result["reply"]


def test_refresh(library,monkeypatch):
    items=save(library,"Solar energy")
    original=library("Resume my last research")["browser_ref"]
    monkeypatch.setattr(eb.available,"is_set",lambda:True)
    def capture(req):
        assert req.verb=="capture"
        item=next(i for i in items if i.url==req.value)
        text=item.excerpt
        if item==items[0]:
            text=text.replace("energy","efficiency",1)
        req.finish(True,(item.url,item.title,text))
    monkeypatch.setattr(eb.requests,"put_nowait",capture)
    result=library("Recheck these sources",browser_ref=original)
    assert result["verified"] and "Possible change" in result["reply"] and "still visible" in result["reply"]
    assert "efficiency" in eb.saved_report(result["browser_ref"]).items[0].excerpt
    reopened=library("Resume my last research")
    assert eb.saved_report(reopened["browser_ref"]).items==tuple(items)
    monkeypatch.setattr(eb.requests,"put_nowait",lambda req:req.finish(True,("https://redirect.org","Redirect","abc"*90)))
    failed=library("Recheck these sources",browser_ref=original)
    assert failed["verified"] is False and failed["browser_ref"]==original and "Unverified" in failed["reply"]


def test_refresh_cancel(library,monkeypatch):
    save(library,"Solar energy")
    ref=library("Resume my last research")["browser_ref"]
    calls=[]
    monkeypatch.setattr(eb.available,"is_set",lambda:True)
    def cancel(req):
        calls.append(req.value)
        req.finish(False,"Browser hidden.")
    monkeypatch.setattr(eb.requests,"put_nowait",cancel)
    assert not library("Refresh these sources",browser_ref=ref)["verified"]
    assert len(calls)==1

def test_single_article_reopen_and_export(library,monkeypatch,tmp_path):
    from backend import desktop_research,research_office
    monkeypatch.setattr(desktop_research,"target_dir",lambda:tmp_path)
    monkeypatch.setattr(eb.requests,"put_nowait",lambda req:pytest.fail("No live navigation"))
    text="Solar research in Tamil Nadu. "*22+"The final solar panel reading was 802."
    source=Source("Daylight experiment","https://example.org/panels",text,"Article")
    key=eb.remember(eb.BrowserReport("Example","Trial",[source],"generated claim",retrieved="Retrieved yesterday"))
    assert library("Save these sources to my library",browser_ref=key)["verified"]
    eb.discard(key)
    result=library("Make slides from my saved research on daylight")
    assert result["verified"] and result["workflow"]["verified"]==2
    report=eb.saved_report(result["browser_ref"])
    assert report.summary==text and report.items==(source,)
    deck,=tmp_path.glob("*.pptx")
    assert research_office.verified(deck.read_bytes(),"pptx",report)
    assert "generated claim" not in report.summary
    assert "802" in library("Resume research #1")["reply"]


def test_select_saved_for_export(library,monkeypatch,tmp_path):
    from backend import desktop_research,research_office
    monkeypatch.setattr(desktop_research,"target_dir",lambda:tmp_path)
    first=save(library,"Solar energy")
    save(library,"Solar power")
    ask=library("Turn my saved research about solar into Word and PowerPoint")
    assert len(ask["choices"])==2 and not list(tmp_path.glob("*.docx"))
    assert library("What time is it?",choice=ask["choice"])["aside"]
    again=library("third",choice=ask["choice"])
    selected=library("second one",choice=again["choice"])
    assert selected["verified"]
    report=eb.saved_report(selected["browser_ref"])
    assert report.items==tuple(first)
    for fmt in ("docx","pptx"):
        path,=tmp_path.glob("*."+fmt)
        assert research_office.verified(path.read_bytes(),fmt,report)
    assert "expired" in library("second one",choice=again["choice"])["reply"]


def test_removed_before_selection(library,monkeypatch,tmp_path):
    from backend import desktop_research
    monkeypatch.setattr(desktop_research,"target_dir",lambda:tmp_path)
    save(library,"Solar energy")
    save(library,"Solar power")
    ask=library("Make slides from my saved research on solar")
    library("Forget document #1")
    assert not library("#1",choice=ask["choice"])["verified"]
    assert not list(tmp_path.glob("*.pptx"))


def test_library_export_remote_is_rejected(library):
    with pytest.raises(HTTPException) as exc:
        library("Make slides from my saved research on solar",remote=True)
    assert exc.value.status_code==403 and not docs.location().exists()
