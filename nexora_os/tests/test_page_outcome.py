import json
import pytest
from backend import page_outcome as outcomes, presence


@pytest.mark.parametrize("request_text",[
    "How do I make slides from this page?",
    "Make a Word report from this page and email it to my teacher",
    "Give me the word count of this article",
    "Give me a 500-word summary of this page",
    "Make a PowerPoint from https://example.org/login",
    "Use this page or this article for my slides",
    "I need a Word report without slides from this page",
    "Please do not create slides from this page",
    "Make me a slide deck from https://example.org/?secret=1",
    "Make notes from http://example.org/",
    "Make slides from https://127.0.0.1/",
    "Give me one word from this page",
    "Create a Word document from this page then delete my notes",
])
def test_no_planning_for_ambiguous_or_unsafe(request_text):
    assert outcomes.plan(request_text,lambda *a,**kw:pytest.fail("unexpected model call")) is None


@pytest.mark.parametrize("changes",[
    {"topic":"unrequested subject"}, {"topic":"this page"}, {"outputs":["docx","pptx"]},
    {"url":"https://example.org"}, {"intent":"other"}, {"outputs":["pptx","pptx"]},
    {"outputs":{"pptx":True}}, {"intent":"summary"},
])
def test_reject_model_changes(changes):
    raw=json.dumps({"intent":"focused","topic":"fees","outputs":["pptx"],**changes})
    assert not outcomes.plan("Make slides about fees from this page",lambda *a,**kw:raw)


def test_no_source_or_history_sent_to_planner():
    def extract(body,control_plan):
        assert body.text=="Make slides on tuition fees from this page"
        assert not body.history and not body.document
        return json.dumps(dict(intent="focused",topic="tuition fees",outputs=["pptx"]))
    steps=outcomes.plan("Make slides on tuition fees from https://school.edu/word/",extract).steps
    assert steps==(("capture","https://school.edu/word/"),("digest","tuition fees"),("save_digest","pptx"))


def test_unavailable_model(monkeypatch):
    from backend import live_learning
    monkeypatch.setattr(live_learning,"setting",lambda:False)
    def offline(*a,**kw):
        raise presence.HTTPException(503)
    result=outcomes.plan("Turn this article into slides",offline)
    assert result.planner=="offline" and result.steps==(("snapshot",""),("digest",""),("save_digest","pptx"))
    assert not outcomes.plan("Make slides from this page with custom illustrations",offline)

@pytest.fixture
def followup(monkeypatch,tmp_path):
    from backend import embedded_browser as browser,desktop_research,research_sources,live_skills
    monkeypatch.setattr(desktop_research,"target_dir",lambda:tmp_path)
    monkeypatch.setattr(presence,"DATA",tmp_path/"data")
    monkeypatch.setattr(live_skills,"DB",tmp_path/"items.db")
    monkeypatch.setattr(browser.requests,"put_nowait",lambda *_:pytest.fail("unexpected navigation"))
    monkeypatch.setattr(presence,"answer",lambda *a,**k:pytest.fail("unexpected model call"))
    items=[research_sources.Source(name,f"https://{name}.edu/","General information from "+name,"Captured")
           for name in ("northwind","southwind")]
    pages=["Northwind has teaching labs.","Introductory information.\n"*450+
           "Scholarships cover 8500 rupees for eligible students in the final year."]
    report=browser.BrowserReport("Overview","Colleges",items,"A general overview.",[],"Retrieved earlier",pages)
    ref=browser.remember(report)
    turn=presence.routes().routes[0].endpoint
    def send(text,key=ref):
        return turn(presence.Conversation(text=text,browser_ref=key))
    return send,ref


def test_focused_followup_keeps_previous_passage(followup,tmp_path):
    from backend import embedded_browser as browser,research_office
    send,ref=followup
    answer=send("Show the passage about scholarships")
    assert "8500" in answer["reply"] and answer["browser_ref"]!=ref
    done=send("Turn that into Word and PowerPoint",answer["browser_ref"])
    assert done["verified"] and done["workflow"]["verified"]==3
    result=browser.saved_report(done["browser_ref"])
    assert browser._reports[ref][0]==browser._reports[done["browser_ref"]][0]
    assert len(result.items)==1 and "8500" in result.summary and result.retrieved=="Retrieved earlier"
    assert not hasattr(browser.saved_report(ref),"last_focus")
    for fmt in ("docx","pptx"):
        path,=tmp_path.glob("*."+fmt)
        assert research_office.verified(path.read_bytes(),fmt,result)


def test_numbered_and_expired(followup,tmp_path):
    from backend import embedded_browser as browser
    send,ref=followup
    assert not send("Make slides from the third source")["verified"]
    assert not send("Make slides about penguins from the second source")["verified"]
    assert not list(tmp_path.glob("*.pptx"))
    done=send("Make slides from source 2")
    assert done["verified"] and browser.saved_report(done["browser_ref"]).items[0].title=="southwind"
    browser.discard(ref)
    expired=send("Make slides from that")
    assert not expired["verified"] and "expired" in expired["reply"]
    assert len(list(tmp_path.glob("*.pptx")))==1


@pytest.mark.parametrize("text",["Make slides from this page","How do I make slides from that?",
    "Do not make slides from it","Turn it into notes and send them","Make a Word document from https://example.org"])
def test_followup_is_specific(text):
    assert not outcomes.follow(text,"a"*32)
    assert not outcomes.follow("Make slides from it","")

def test_verified_reuse_different_source_topic_and_output(tmp_path,monkeypatch):
    from backend import embedded_browser as browser,desktop_research,live_learning,live_skills,page_recipes
    from contextlib import closing
    monkeypatch.setattr(live_skills,"DB",tmp_path/"tasks.db")
    monkeypatch.setattr(presence,"DATA",tmp_path/"data")
    monkeypatch.setattr(desktop_research,"target_dir",lambda:tmp_path)
    monkeypatch.setattr(browser.available,"is_set",lambda:True)
    live_learning.setting("enable")
    plans=[]
    def answer(body,control_plan):
        if "intent" not in control_plan[1]["properties"]:
            return '{"findings":[]}'
        plans.append(body.text)
        return '{"intent":"focused","topic":"lunar geology","outputs":["pptx"]}'
    visits=[]
    def visit(job):
        visits.append(job.value)
        subject="Lunar geology" if "alpha" in job.value else "Solar energy"
        job.finish(True,(job.value,subject,subject+" is the main subject of this university course."))
    monkeypatch.setattr(browser.requests,"put_nowait",visit)
    monkeypatch.setattr(presence,"answer",answer)
    turn=presence.routes().routes[0].endpoint
    def send(text):
        return turn(presence.Conversation(text=text))
    first=send("Make slides about lunar geology from https://alpha.edu/classes")
    assert first["verified"] and len(plans)==1
    assert page_recipes.verified("subject_first")
    second=send("Prepare a Word document about solar energy from https://beta.edu/research")
    assert second["verified"] and "Reused" in second["reply"] and len(plans)==1
    assert visits==["https://alpha.edu/classes","https://beta.edu/research"]
    assert "Lunar" not in second["reply"] and "Solar energy" in second["reply"]
    assert len(list(tmp_path.glob("*.docx")))==len(list(tmp_path.glob("*.pptx")))==1
    with closing(live_learning.store()) as store:
        rows=store.list()
        assert len(rows)==2
        assert all(word not in str(rows).lower() for word in ["lunar","alpha.edu","solar","beta.edu"])
    assert "patterns" in live_learning.manage("status",lambda:None)
    live_learning.setting("disable")
    assert not page_recipes.verified("subject_first")
    assert send("Make slides about lunar geology from https://alpha.edu/classes")["verified"]
    assert len(plans)==2


def test_no_learning_after_partial_export(tmp_path,monkeypatch):
    from backend import live_learning,live_skills,page_recipes,page_digest,mixed_sequence
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(live_skills,"DB",tmp_path/"tasks.db")
    live_learning.setting("enable")
    def answer(*a,**k):
        return '{"intent":"summary","topic":"","outputs":["docx","pptx"]}'
    seq=outcomes.plan("Turn this page into Word and PowerPoint",answer)
    assert seq.recipe=="source_first"
    def capture(body,task,capture_into):
        capture_into.append(("https://school.edu/","Example","A public article with one sentence long enough to summarize.",()))
        return dict(verified=True,reply="Loaded")
    def partial(report,fmt,*a,destination):
        assert destination=="auto"
        return fmt=="docx",fmt
    monkeypatch.setattr(page_digest,"save",partial)
    result=mixed_sequence.run(seq,presence.Conversation(text="test"),"the local dashboard",capture)
    assert not result["verified"] and result["workflow"]["verified"]==3
    assert not page_recipes.verified("source_first")
