import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from fastapi import HTTPException
from playwright.sync_api import expect,sync_playwright

from backend import presence,live_projects,live_skills
from backend.ide import app_session,records_builder,records_revision
from contextlib import contextmanager


@contextmanager
def running(folder):
    _,manifest=app_session._lookup("student")
    session=app_session.Session(folder,app_session._snapshot(folder,manifest),lambda:None)
    try:
        yield session.http.origin,session.http.ticket
    finally:
        session.close()


@pytest.fixture
def ask(tmp_path, monkeypatch):
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(live_projects,"ROOT",tmp_path/"projects")
    monkeypatch.setattr(live_skills,"DB",tmp_path/"test.sqlite")
    monkeypatch.setattr(presence,"confirm",lambda *_:True)
    turn=presence.routes().routes[0].endpoint
    return lambda text:turn(presence.Conversation(text=text))


def test_revision_from_conversation_and_ui(ask):
    project=Path(ask("Build a student tracker")["reply"].splitlines()[-1])
    original=project/"records.sqlite3"
    with closing(sqlite3.connect(original)) as db,db:
        db.executescript(records_builder.SCHEMA)
        db.execute("INSERT INTO records VALUES(7,'s1',?,'On leave',3)",(json.dumps(["S1","Ravi","Science","2",""]),))
        db.execute("UPDATE sqlite_sequence SET seq=13 WHERE name='records'")
    before=original.read_bytes()
    result=ask("Add phone and address fields to my last app")
    assert result["verified"] and "1 saved record" in result["reply"],result
    folder=Path(result["reply"].splitlines()[-1])
    assert folder!=project and folder==app_session._lookup("student")[0]
    assert original.read_bytes()==before
    evidence=json.loads((folder/"build.json").read_text())
    assert evidence["workers"][-1]["role"]=="Migration"
    assert "Ravi" not in str(evidence)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="msedge",headless=True)
        page=browser.new_page(viewport={"width":390,"height":844})
        page.set_default_timeout(5000)
        with running(folder) as (base,key):
            page.goto(base+"/#"+key)
            row=page.locator("tbody tr")
            expect(row).to_contain_text("Ravi")
            row.get_by_role("button").click()
            expect(page.locator("#state")).to_have_value("On leave")
            expect(page.get_by_label("Phone",exact=True)).to_have_value("")
            page.get_by_label("Phone",exact=True).fill("12345")
            page.locator("#save").click()
            expect(row).to_contain_text("12345")
        with running(folder) as (base,key):
            page.goto(base+"/#"+key)
            expect(page.locator("tbody tr")).to_contain_text("12345")
        browser.close()
    with closing(sqlite3.connect(folder/"records.sqlite3")) as db:
        assert db.execute("SELECT id,revision FROM records").fetchall()==[(7,4)]
        assert db.execute("SELECT seq FROM sqlite_sequence WHERE name='records'").fetchone()==(13,)
    assert original.read_bytes()==before
    assert not ask("Add phone field to my student tracker")["verified"]
    (folder/"project.json").write_text("{}")
    assert not ask("Add grade field to my last app")["verified"]
    assert len(list(live_projects.ROOT.iterdir()))==2


def test_no_remote_or_unapproved_copies(ask,monkeypatch):
    command="Add a phone field to my student tracker"
    remote=presence.routes(remote=True,registered=True).routes[0].endpoint
    with pytest.raises(HTTPException) as e:
        remote(presence.Conversation(text=command))
    assert e.value.status_code==403
    monkeypatch.setattr(presence,"confirm",lambda *_:False)
    result=ask(command)
    assert not result["verified"] and "declined" in result["reply"]
    assert not live_projects.ROOT.exists()


@pytest.mark.parametrize("fault",["custom","bad_json","invalid_length","sequence","missing"])
def test_invalid_source_never_promoted(ask,tmp_path,monkeypatch,fault):
    from backend.ide import records_ui
    # Exercise the staging rollback path without starting a browser per corrupt fixture.
    monkeypatch.setattr(records_ui,"check_ui",lambda *_:[])
    monkeypatch.setattr(records_builder,"verify",lambda *_:[])
    source=Path(ask("Build a book tracker")["reply"].splitlines()[-1])
    database=source/"records.sqlite3"
    if fault=="missing":
        (source/"records.sqlite3-journal").touch()
    else:
        with closing(sqlite3.connect(database)) as db,db:
            db.executescript(records_builder.SCHEMA)
            data="invalid" if fault=="bad_json" else json.dumps(["B1","Poems"]+[""]*(2 if fault=="invalid_length" else 3))
            db.execute("INSERT INTO records VALUES(8,'b1',?,'Available',1)",(data,))
            if fault=="custom":
                db.execute("ALTER TABLE records ADD COLUMN fee INTEGER")
            if fault=="sequence":
                db.execute("UPDATE sqlite_sequence SET seq=2 WHERE name='records'")
    reply=ask("Add cost field to my book tracker")
    assert not reply["verified"],reply
    assert app_session._lookup("book")[0]==source
    assert list(live_projects.ROOT.iterdir())==[source]
