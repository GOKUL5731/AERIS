import json
from pathlib import Path
import pytest
from fastapi import HTTPException
from backend import live_projects, live_skills, presence
from backend.ide import live_site, site_revision, site_check


@pytest.fixture
def local(tmp_path,monkeypatch):
    monkeypatch.setattr(live_projects,"ROOT",tmp_path/"projects")
    monkeypatch.setattr(live_skills,"DB",tmp_path/"history.db")
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(presence,"confirm",lambda *_:pytest.fail("unexpected confirmation"))
    monkeypatch.setattr(presence,"answer",lambda *a,**k:json.dumps({f:"Original "+f for f in live_site.FIELDS}))
    turn=presence.routes().routes[0].endpoint
    return lambda text,ref="":turn(presence.Conversation(text=text,site_ref=ref))


def test_versions(local,monkeypatch):
    original=local("Build a website for a flower shop")
    initial=original["sitePreview"]
    path=Path(original["reply"].splitlines()[-1])
    changed=local("Change the headline to Tulips & <Roses>",initial["sha256"])
    assert changed["verified"],changed
    new=changed["sitePreview"]
    assert "<h1>Tulips &amp; &lt;Roses&gt;</h1>" in new["html"]
    assert all(c["faq"] and c["links"]==4 for c in new["checks"])
    assert new["revision"] and path.read_text(encoding="utf8")==initial["html"]
    assert not local("Make it dark",initial["sha256"])["verified"]
    dark=local("Make my last website dark")
    assert dark["verified"] and 'aeris-theme' in dark["sitePreview"]["html"]
    assert local("Reopen my last website")["sitePreview"]==dark["sitePreview"]
    assert local("Undo last website edit")["sitePreview"]==new
    assert local("Undo last website edit")["sitePreview"]==initial
    assert not local("Undo last website edit")["verified"]
    monkeypatch.setattr(site_check,"verify",lambda *_:{"passed":False})
    assert not local("Change my last website headline to Failed")["verified"]
    assert local("Reopen my last website")["sitePreview"]==initial
    path.write_text("changed elsewhere")
    assert not local("Make my last website dark")["verified"]


def test_scope(local):
    assert not site_revision.parse("Make it dark")
    assert not site_revision.parse("Change the headline to Tulips")
    assert not site_revision.parse("Do not change my website headline to Tulips")
    remote=presence.routes(remote=True,registered=True).routes[0].endpoint
    with pytest.raises(HTTPException) as exc:
        remote(presence.Conversation(text="Make my last website dark"))
    assert exc.value.status_code==403


def test_all_fields():
    html=live_site.render("Demo",lambda *_:json.dumps({f:"Original "+f for f in live_site.FIELDS}))
    for name in site_revision.FIELDS:
        edited=site_revision.transform(html,name,"<script>not markup</script>")
        assert edited.count("&lt;script&gt;")==1 and "<script>" not in edited
    for theme in site_revision.PALETTES:
        html=site_revision.transform(html,"theme",theme)
        assert html.count('id="aeris-theme"')==1


def test_starter_and_changed_ancestor(local):
    first=local("Build a starter website for my shop")
    assert first["verified"]
    before=Path(first["reply"].splitlines()[-1])
    missing=local("Change the FAQ answer to Sunday",first["sitePreview"]["sha256"])
    assert not missing["verified"] and "unavailable" in missing["reply"]
    update=local("Change my last website about text to Visit on Sunday")
    assert update["verified"] and "Visit on Sunday" in update["sitePreview"]["html"]
    before.write_text("external changes")
    assert not local("Undo last website edit")["verified"]
    assert local("Show my last website")["sitePreview"]==update["sitePreview"]


def test_multi_page_create_edit_and_undo(local):
    from zipfile import ZipFile
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from backend.ide import site_bundle
    result=local("Build a three-page website for Studio Lotus")
    assert result.get("verified"),result
    initial=result["sitePreview"]
    folder=Path(result["reply"].splitlines()[-1]).parent
    assert all(c["links"]==10 and c["faq"] for c in initial["checks"])
    with ZipFile(folder/"site.zip") as archive:
        assert {n:archive.read(n) for n in archive.namelist()}==site_bundle.read(folder)
    app=FastAPI()
    app.include_router(presence.routes())
    client=TestClient(app)
    base="/api/presence/site/"+initial["bundle"]+"/"
    assert client.get(base+"site.zip").status_code==404
    for name,data in site_bundle.read(folder).items():
        response=client.get(base+name)
        assert response.content==data
        assert "default-src 'none'" in response.headers["Content-Security-Policy"]
    change=local("Change the about text to Clay & <Glaze>",initial["sha256"])
    assert change["verified"],change
    second=change["sitePreview"]
    assert second["sha256"]!=initial["sha256"] and second["html"]==initial["html"]
    assert "Clay &amp; &lt;Glaze&gt;" in client.get(base.replace(initial["bundle"],second["bundle"])+"about.html").text
    assert "Glaze" not in client.get(base+"about.html").text
    assert not local("Make it ember",initial["sha256"])["verified"]
    assert local("Undo last website edit")["sitePreview"]==initial
    archive=(folder/"site.zip").read_bytes()
    (folder/"site.zip").write_bytes(b"altered archive")
    assert not local("Reopen my last website")["verified"]
    (folder/"site.zip").write_bytes(archive)
    assert local("Reopen my last website")["verified"]
    (folder/"overview.html").write_text("changed elsewhere")
    assert not local("Reopen my last website")["verified"]


def test_multi_page_conversion_and_clarification(local):
    from backend.ide import site_turn
    original=local("Create a website for Field notes")["sitePreview"]
    copy=local("Split it into three pages",original["sha256"])
    assert copy["verified"] and copy["sitePreview"]["bundle"]
    assert local("Undo last website edit")["sitePreview"]==original
    ask=local("Make a multi-page website")
    assert "three-page" in ask["reply"]
    step,error=site_turn.subject(ask["choice"],"Bicycle shop",as_step=True)
    assert not error and step.multipage and step.value=="Bicycle shop"
