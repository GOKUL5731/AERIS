import json
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import live_projects, live_skills, presence
from backend.ide import records_builder as builder


@pytest.mark.skipif(sys.platform!="win32",reason="Windows task runner")
def test_student_management_end_to_end(tmp_path,monkeypatch):
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(live_projects,"ROOT",tmp_path/"apps")
    monkeypatch.setattr(live_skills,"DB",tmp_path/"memory.sqlite")
    monkeypatch.setattr(presence,"confirm",lambda *_:False)
    request={"text":"G, build me a student management system."}
    endpoint="/api/presence/turn"
    for remote in (True,False):
        app=FastAPI()
        app.include_router(presence.routes(remote=remote))
        with TestClient(app) as client:
            result=client.post(endpoint,json=request)
            if remote:
                assert result.status_code==403
                continue
            assert "declined" in result.json()["reply"]
            assert not live_projects.ROOT.exists()
            monkeypatch.setattr(presence,"confirm",lambda *_:True)
            response=client.post(endpoint,json=request).json()["reply"]
            project=Path(response.splitlines()[-1])
            assert project.parent==live_projects.ROOT
            assert str(project) in client.post(endpoint,json={"text":"show my projects"}).json()["reply"]
            assert (project/"Start.cmd").is_file()
            assert not list(project.glob("*.sqlite3"))
            report=json.loads((project/"build.json").read_text())
            roles=[s["role"] for s in report["workers"]]
            assert roles==["Architecture","Database","Backend","Frontend","Review","Verification"]
            assert "persistence" in report["workers"][-1]["evidence"]
            assert {"delete", "layout 390px", "layout 1366px", "JSON export", "UI edit across restart",
                    "cancel deletion", "UI delete"} <= set(report["workers"][-1]["evidence"])


def test_dynamic_fields_and_rollback(tmp_path,monkeypatch):
    step,=live_skills.plan("Create a book tracker with author, genre, shelf")
    assert builder.design(step.value)["fields"]==["Book ID","Title","Author","Genre","Shelf"]
    for unsafe in ("../demo","student with bad <tag>","a with bad .path"):
        with pytest.raises(ValueError):
            builder.design(unsafe)
    def reject(*args):
        raise OSError("test failure")
    monkeypatch.setattr(builder,"verify",reject)
    with pytest.raises(OSError):
        builder.build_application(tmp_path,step.value,lambda:None)
    assert list(tmp_path.iterdir())==[]



def test_broken_ui_cannot_ship(tmp_path, monkeypatch):
    original = builder.template

    def broken(name):
        content = original(name)
        if name == "main.js":
            return content.replace("render();", 'render(); document.body.style.width="2000px";')
        return content

    monkeypatch.setattr(builder, "template", broken)
    with pytest.raises((OSError, ValueError), match="overflows|Worker failed"):
        builder.build_application(tmp_path, "inventory", lambda: None)
    assert not list(tmp_path.iterdir())


def test_booking_builder(tmp_path):
    for prompt, expected in [
        ("build a booking website for a ceramics studio", "ceramics studio booking"),
        ("create an appointment scheduling app","booking"),
        ("build and open a salon booking app","salon booking"),
        ("reopen my salon booking app","open salon booking"),
    ]:
        assert live_skills.parse(prompt).value == expected
    project, _ = builder.build_application(tmp_path, "salon booking with email", lambda: None)
    spec = json.loads((project/"project.json").read_text())
    assert spec["fields"][2:6] == ["Resource","Date","Start time","End time"]
    assert spec["fields"][-1]=="Email"
    report=json.loads((project/"build.json").read_text())
    assert {"overlap","adjacent","cancel","reactivation","concurrent writers","dates",
            "UI overlapping slot","date filter 390px"} <= set(report["workers"][-1]["evidence"])
