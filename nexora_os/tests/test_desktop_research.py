from contextlib import closing
import pytest
from fastapi import HTTPException
from backend import desktop_research as report, live_skills as skills, presence
from backend.learning.research_store import ResearchStore

REQUEST="G, research the latest AI frameworks, compare them, create a report and save it on my desktop."
KEY="1"*32


@pytest.fixture
def session(tmp_path,monkeypatch):
    monkeypatch.setattr(skills,"DB",tmp_path/"book.sqlite")
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(report,"target_dir",lambda:tmp_path)
    monkeypatch.setattr(presence,"confirm",lambda source,label: "GitHub" in label and "Desktop" in label)
    def release(name,repo):
        return report.sources.Source(name,"https://github.com/"+repo+"/releases/tag/v1",
                                     "v1 published 2026-03-05. Sample.","GitHub")
    monkeypatch.setattr(report,"release",release)
    progress=[]
    def observe(topic,payload,source):
        progress.append((topic,payload["status"]))
    handlers={r.path:r.endpoint for r in presence.routes(publish=observe).routes}
    def ask(text=REQUEST):
        return handlers["/api/presence/turn"](presence.Conversation(text=text,activity_id=KEY))
    return ask,progress


def test_verified_workflow_and_reopen(session,tmp_path):
    ask,events=session
    data=ask()
    assert data["verified"] and data["reaction"]=="success"
    (file,)=tmp_path.glob("*.txt")
    text=file.read_text(encoding="utf8")
    assert text in data["reply"] and str(file) in data["reply"]
    assert all(repo in text for repo in report.FRAMEWORKS.values())
    assert "https://" not in data["spoken_summary"]
    for phase in ("research","comparison","document","saving","verification"):
        assert ("presence."+phase,"5") in events
    ref=data["research"]["save"]
    assert "PyTorch" in ask("Show "+ref)["reply"]
    with closing(ResearchStore(tmp_path/"live_research.db")) as db:
        row=db.get(ref)
        assert row["result"]==text and row["state"]=="READY" and len(row["sources"])==5
    assert ask("Research JAX and PyTorch and save a report to my desktop")["verified"]
    assert len(list(tmp_path.glob("*.txt")))==2
    assert file.read_text(encoding="utf8")==text


def test_no_access(session,tmp_path,monkeypatch):
    ask,_=session
    monkeypatch.setattr(presence,"confirm",lambda *_:False)
    monkeypatch.setattr(report,"release",lambda *_:pytest.fail("No permission"))
    assert not ask()["verified"]
    with pytest.raises(HTTPException) as denied:
        presence.routes(remote=True).routes[0].endpoint(presence.Conversation(text=REQUEST))
    assert denied.value.status_code==403
    assert not list(tmp_path.glob("*.txt"))


def test_failed_providers(session,tmp_path,monkeypatch):
    ask,_=session
    def offline(*_):
        raise OSError("offline")
    monkeypatch.setattr(report,"release",offline)
    data=ask()
    assert not data["verified"] and data["reaction"]=="error"
    assert not list(tmp_path.glob("*.txt"))


def test_failed_readback(session,tmp_path,monkeypatch):
    ask,_=session
    from pathlib import Path
    original=Path.read_bytes
    monkeypatch.setattr(Path,"read_bytes",lambda p:b"changed" if p.suffix==".txt" else original(p))
    data=ask()
    assert not data["verified"] and "did not match" in data["reply"]
    with closing(ResearchStore(tmp_path/"live_research.db")) as db:
        assert db.list()[0]["state"]=="BLOCKED"


def test_general_research(session,tmp_path,monkeypatch):
    def gather(jobs,stop):
        name=jobs[0][0].__name__
        assert jobs[0][1]=="robotics"
        return [report.sources.Source(name,"https://example.org/"+name,"Source "+name,name)],[]
    monkeypatch.setattr(report.sources,"gather",gather)
    monkeypatch.setattr(presence,"answer",lambda body:"Design [1] and motion [2].")
    ask,_=session
    data=ask("Research robotics, compare the sources and save a report on my desktop.")
    assert data["verified"] and "Design [1]" in data["reply"]
    assert skills.plan("Research robotics")[0].kind=="research"
    with pytest.raises(ValueError):
        skills.plan("Research private@example.net and save a report on my desktop.")


def test_office_history_and_changes(session,tmp_path,monkeypatch):
    from docx import Document
    from pptx import Presentation
    ask,_=session
    current={"PyTorch":"v1","JAX":"v1","Keras":"v1"}
    def release(name,repo):
        tag=current[name]
        return report.Release(name,f"https://github.com/{repo}/releases/tag/{tag}",
                              f"{tag} published 2026-01-01. Public release.\nRepository snapshot · 100 stars · SPDX MIT\nExample\nhttps://api.github.com/repos/{repo}",
                              "GitHub",100,"MIT","Example")
    monkeypatch.setattr(report,"release",release)
    data=ask("Research PyTorch, JAX and Keras, compare them, create a Word report and save it on my desktop.")
    assert data["verified"],data["reply"]
    table=Document(next(tmp_path.glob("*.docx"))).tables[0]
    assert len(table.rows)==4 and table.cell(1,4).text=="100"
    current["JAX"]="v2"
    updated=ask("Research Keras and JAX and PyTorch and save a PowerPoint presentation on my desktop.")
    assert updated["verified"] and "v1 → v2" in updated["reply"] and updated["reply"].count("Same release tag")==2,updated["reply"][:300]
    deck=Presentation(next(tmp_path.glob("*.pptx")))
    assert any(s.has_table for slide in deck.slides for s in slide.shapes)
    assert "Changes since" in deck.slides[2].shapes[1].text
    different=ask("Research JAX and PyTorch and save a report on my desktop")
    assert "Changes since" not in different["reply"]


def test_mismatching_repository_never_attached(monkeypatch):
    def fetch(url):
        if url.endswith("latest"):
            return dict(tag_name="v1",published_at="2026-01-01T12:00:00Z",
                        html_url="https://github.com/pytorch/pytorch/releases/tag/v1")
        return dict(full_name="other/other",stargazers_count=123,private=False,description="wrong project")
    monkeypatch.setattr(report.sources,"get_json",fetch)
    item=report.release("PyTorch","pytorch/pytorch")
    assert item.stars is None and "wrong project" not in item.excerpt


def test_unverified_artifact_blocks_publication(session,tmp_path,monkeypatch):
    from backend import research_office
    monkeypatch.setattr(research_office,"verified",lambda *args:False)
    result=session[0]("Research JAX and PyTorch and save a Word report on my desktop")
    assert not result["verified"] and not list(tmp_path.glob("*.docx"))


def test_custom_repository_report(session,tmp_path):
    ask,_=session
    result=ask("Compare pallets/flask and fastapi/fastapi and save a Word report on my desktop")
    assert result["verified"]
    from docx import Document
    contents=" ".join(p.text for p in Document(next(tmp_path.glob("*.docx"))).paragraphs)
    for project in ("pallets/flask","fastapi/fastapi"):
        assert "https://github.com/"+project+"/releases/tag/v1" in contents


@pytest.mark.parametrize("topic",["org/a and org/a","foo/../evil and owner/repo","user/key?secret and owner/repo",
                                  "https://github.com/foo/bar and x/y","x/a and x/b and x/c and x/d and x/e and x/f"])
def test_invalid_projects(topic):
    with pytest.raises(ValueError):
        report.parse_request("Compare "+topic+" and save a PDF report on my desktop")


def test_pdf_invalid_output(session,tmp_path,monkeypatch):
    from backend import office_export
    monkeypatch.setattr(office_export,"render_pdf",lambda *a:(b"invalid",{}))
    data=session[0]("Compare JAX and Keras and save it as a PDF on my desktop")
    assert not data["verified"] and "pdf_token" not in data
    assert not list(tmp_path.glob("*.pdf"))


def test_pdf_conversion_failure(session,tmp_path,monkeypatch):
    from backend import office_export
    def fail(*a):
        raise office_export.ExportError("worker unavailable")
    monkeypatch.setattr(office_export,"render_pdf",fail)
    data=session[0]("Research PyTorch and JAX, compare them, create a PDF report and save it on my desktop.")
    assert not data["verified"] and "worker unavailable" in data["reply"]
    assert not list(tmp_path.glob("*.pdf"))
