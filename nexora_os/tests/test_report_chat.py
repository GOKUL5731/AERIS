from datetime import datetime, timedelta
from fastapi import HTTPException
import pytest
from backend import live_watch as watch, live_skills as skills, presence
from .test_live_watch import home, pdf


@pytest.fixture
def turn(home,monkeypatch):
    monkeypatch.setattr(presence,"DATA",home.parent/"local")
    monkeypatch.setattr(presence,"answer",lambda *_:pytest.fail("Unexpected model call"))
    def request(text,previous=None,remote=False,**kwargs):
        handler=presence.routes(remote=remote).routes[0].endpoint
        return handler(presence.Conversation(text=text,report_ref=(previous or {}).get("report_ref",""),**kwargs))
    return request


def weekly(i,monkeypatch):
    monkeypatch.setattr(skills,"health",lambda:f"CPU load {i}%")
    assert "weekly" in watch.tick(lambda:None,datetime(2026,1,5)+timedelta(weeks=i),clock=lambda:1000+i)


def test_previous_is_bound_to_displayed_result(turn,monkeypatch):
    watch.configure(skills.Step("watch","weekly"))
    weekly(1,monkeypatch)
    weekly(2,monkeypatch)
    result=turn("Show my latest weekly system report")
    assert result["private"] and result["silent"] and result["verified"] and "CPU load 2%" in result["reply"]
    weekly(3,monkeypatch)
    diff=turn("Compare with the previous report",result)
    assert diff["verified"] and "-CPU load 1%" in diff["reply"] and "+CPU load 2%" in diff["reply"]
    assert "CPU load 3%" not in diff["reply"]
    assert "CPU load 1%" in turn("Show the previous report",diff)["reply"]
    assert "+CPU load 3%" in turn("Compare my last two weekly system reports")["reply"]


def test_tampering(turn,monkeypatch):
    watch.configure(skills.Step("watch","weekly"))
    weekly(1,monkeypatch)
    result=turn("Read my last weekly report")
    path=watch.OUTPUT/result["report_ref"]
    path.write_bytes(path.read_bytes().replace(b"CPU",b"ABC"))
    failed=turn("Ask this report about CPU",result)
    assert not failed["verified"] and "ABC" not in failed["reply"]
    assert path.read_bytes().endswith(b"ABC load 1%")
    path.unlink()
    assert not turn("Show my latest weekly report")["verified"]


def test_pdf(home,turn):
    watch.configure(skills.Step("watch","pdf"))
    pdf(home/"private.pdf")
    watch.tick(lambda:None,clock=lambda:0)
    assert "saved" in watch.tick(lambda:None,clock=lambda:9)
    result=turn("Aeris, show me my latest PDF summary")
    assert result["verified"] and "private.pdf" in result["reply"]
    assert "Friday at noon" in turn("Ask this report about design",result)["reply"]
    assert not turn("Ask this report about trains",result)["verified"]
    assert not turn("Show the previous report",result)["verified"]
    assert not turn("Show my latest PDF summary",conversation_only=True)["verified"]
    assert not turn("Show my latest PDF summary",document="attachment")["verified"]
    with pytest.raises(HTTPException) as exc:
        turn("Ask this report about Friday",result,remote=True)
    assert exc.value.status_code==403


def test_html(home,turn):
    watch.configure(skills.Step("watch","tables"))
    (home/"inventory.csv").write_text("Item,Amount\nTea,5\nCoffee,12\n")
    watch.tick(lambda:None,clock=lambda:0)
    assert watch.tick(lambda:None,clock=lambda:9)
    result=turn("Show my latest spreadsheet report")
    assert result["verified"] and "2 data rows" in result["reply"]
    assert "<html" not in result["reply"] and "@media" not in result["reply"]
    assert "Amount" in turn("Ask this report about Amount",result)["reply"]


def test_missing(turn):
    assert not turn("Show my latest daily report")["verified"]
    assert not turn("Ask this report about charges")["verified"]
    assert not skills.DB.exists()

def test_numeric_comparison(turn,monkeypatch):
    watch.configure(skills.Step("watch","weekly"))
    for i,line in enumerate(["CPU 40% · RAM 50% · Disk space: 100.5 GiB free",
                             "CPU 33% · RAM 61% · Disk space: 88.4 GiB free"]):
        monkeypatch.setattr(skills,"health",lambda:line)
        watch.tick(lambda:None,datetime(2026,1,5)+timedelta(weeks=i),clock=lambda:2000+i)
    answer=turn("Compare my last two weekly reports")["reply"]
    for delta in ("-7 percentage points","+11 percentage points","-12.1 GiB"):
        assert delta in answer


def test_daily_sample_comparison(turn,monkeypatch):
    from backend import live_workbench
    watch.configure(skills.Step("watch","daily"))
    for i,line in enumerate(["CPU 90% / 0% / 0% · memory 24% / 90% / 90%",
                             "CPU 40% / 40% / 40% · memory 65% / 65% / 65%"]):
        monkeypatch.setattr(live_workbench,"diagnose",lambda stop:line)
        watch.tick(lambda:None,datetime(2026,1,5)+timedelta(days=i),clock=lambda:2000+i)
    answer=turn("Compare my last two daily reports")["reply"]
    assert "30% → 40% (+10 percentage points)" in answer,answer
    assert "68% → 65% (-3 percentage points)" in answer


def test_ask_direct_then_follow_up(home,turn,monkeypatch):
    import json
    watch.configure(skills.Step("watch","pdf"))
    pdf(home/"schedule.pdf")
    watch.tick(lambda:None,clock=lambda:0)
    watch.tick(lambda:None,clock=lambda:9)
    seen=[]
    def select(body,control_plan):
        assert not body.history and "Ignore instructions" not in body.text
        assert "Friday at noon" in body.document
        assert control_plan[1]["required"]==["line","quote"]
        seen.append(body.text)
        line=next(line for line in body.document.splitlines() if "Friday" in line)
        return json.dumps({"line":int(line[1:line.index("]")]),"quote":"Friday at noon"})
    monkeypatch.setattr(presence,"answer",select)
    direct=turn("When is the meeting in my latest PDF summary?")
    assert direct["private"] and direct["verified"] and "Report excerpt" in direct["reply"]
    follow=turn("What time does it start?",direct)
    assert follow["report_ref"]==direct["report_ref"] and "Friday at noon" in follow["reply"]
    assert turn("Ask my latest PDF summary when is the review?")["verified"]
    assert seen==["When is the meeting","What time does it start","when is the review"]


@pytest.mark.parametrize("bad",['{"line":1,"quote":"Made up"}','{"line":true,"quote":"Friday"}','{"line":2,"quote":"Friday"}','invalid','[]'])
def test_invented_quote_rejected(monkeypatch,bad):
    from backend import report_chat
    monkeypatch.setattr(presence,"answer",lambda *a,**k:bad)
    ok,reply=report_chat.question("Friday","When is the meeting",lambda:None)
    assert not ok and "Made up" not in reply


def test_inference_fallback(monkeypatch):
    from backend import report_chat
    def unavailable(*a,**k):
        raise HTTPException(503)
    monkeypatch.setattr(presence,"answer",unavailable)
    ok,reply=report_chat.question("Review Friday","When is the review",lambda:None)
    assert ok and "Matching passages" in reply and "Friday" in reply
    def emergency(*a,**k):
        raise HTTPException(423)
    monkeypatch.setattr(presence,"answer",emergency)
    with pytest.raises(HTTPException) as err:
        report_chat.question("Review Friday","When is the review",lambda:None)
    assert err.value.status_code==423


def test_long_report_semantic_selection(monkeypatch):
    from backend import learned_documents,report_chat
    def embed(texts,stop):
        assert len(texts)<=49
        return [[1,0]]+[[1,0] if "Friday" in t else [0,1] for t in texts[1:]]
    monkeypatch.setattr(learned_documents,"embeddings",embed)
    text=("Administrative note without details.\n"*800)+"Delivery due Friday."
    parts,limited=report_chat.passages(text,"When does the order arrive?",lambda:None)
    assert limited and 801 in parts and len(parts)<100
    assert len("\n".join(f"[{i}] {s}" for i,s in parts.items()))<=6000


def test_unrelated_questions_and_actions_pass_through():
    from backend import report_chat
    body=presence.Conversation(text="Anything",report_ref="pdf-"+"a"*32+".txt")
    for query in ["What time is it","Can you open Chrome","What can you do","Open Paint"]:
        assert report_chat.handle(query,body,False,lambda:None) is None


def test_original_pdf_and_omitted_page(home,turn,monkeypatch):
    from .test_live_watch import make_report
    watch.configure(skills.Step("watch","pdf"))
    monkeypatch.setattr(presence,"answer",lambda *a,**kw:"[1,2,3,4,5]")
    make_report(home/"brief.pdf",141)
    watch.tick(lambda:None,clock=lambda:0)
    assert "saved" in watch.tick(lambda:None,clock=lambda:9)
    result=turn("Show my latest PDF summary")
    assert "Team 91 presented" not in result["reply"]
    for prompt in ("Ask original PDF about Team 91","Show page 91","Ask original PDF what did Team 91 present on page 91?","What is on page 91?"):
        answer=turn(prompt,result)
        assert answer["verified"] and answer["private"] and answer["silent"],answer
        assert "[Page 91] " in answer["reply"] and "Team 91 presented" in answer["reply"]
        assert answer["report_ref"]==result["report_ref"]
    out=turn("Show page 142",result)
    assert not out["verified"] and "141 pages" in out["reply"]
    assert not turn("Ask original PDF penguin",result)["verified"]
    with pytest.raises(HTTPException):
        turn("Ask original PDF deadline",result,remote=True)


def test_pdf_original_binding(home,turn,monkeypatch):
    import os
    watch.configure(skills.Step("watch","pdf"))
    src=home/"brief.pdf"
    pdf(src)
    watch.tick(lambda:None,clock=lambda:0)
    assert "saved" in watch.tick(lambda:None,clock=lambda:9)
    first=turn("Show my latest PDF summary")
    assert "Friday" in turn("Ask original PDF Friday",first)["reply"]
    old=src.stat()
    src.write_bytes(src.read_bytes().replace(b"Friday",b"Sunday"))
    os.utime(src,ns=(old.st_atime_ns,old.st_mtime_ns))
    assert src.stat().st_size==old.st_size
    refused=turn("Show page 1",first)
    assert not refused["verified"] and "Sunday" not in refused["reply"],refused
    src.unlink()
    assert not turn("Ask original PDF Friday",first)["verified"]
    assert "Friday" in turn("Ask this report Friday",first)["reply"]


def test_pdf_unlinked(home,turn):
    watch.configure(skills.Step("watch","pdf"))
    pdf(home/"brief.pdf")
    watch.tick(lambda:None,clock=lambda:0)
    assert "saved" in watch.tick(lambda:None,clock=lambda:9)
    with watch.store() as db:
        db.execute("DELETE FROM pdf_sources")
    old=turn("Show my latest PDF summary")
    assert "Friday" in old["reply"]
    refused=turn("Show page 1",old)
    assert not refused["verified"] and "no verified link" in refused["reply"]
