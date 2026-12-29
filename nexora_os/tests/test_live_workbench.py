import json
import os
from pathlib import Path
import sys
import time
from zipfile import ZipFile
import pytest
from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import live_skills as skills, live_organize, live_workbench as tools, project_memory
from backend import live_learning, live_reports, live_lab, live_data, live_watch, live_routines, presence
from backend.ide import live_site


def stop():
    pass


@pytest.fixture(autouse=True)
def isolate(tmp_path, monkeypatch):
    monkeypatch.setattr(skills, "DB", tmp_path / "data" / "notes.db")
    monkeypatch.setattr(presence, "DATA", tmp_path)
    monkeypatch.setattr(live_watch, "OUTPUT", tmp_path / "Reports")
    monkeypatch.setattr(live_watch, "DOWNLOADS", tmp_path)


@pytest.mark.parametrize(
    "command,kind",
    [
        ("Why is my laptop slow?", "diagnose"),
        ("List Windows services", "services"),
        ("Analyze this Excel file and create a report", "data_report"),
        ("Create a report from this workbook", "data_report"),
        ("Analyze this Excel workbook and generate an analysis report", "data_report"),
        ("Compare two documents", "compare_docs"),
        ("Analyze my Python project", "inspect_code"),
        ("Back up my important project files", "backup_code"),
        ("Read the error on my screen", "screen_read"),
        ("Describe my screen", "screen_describe"),
        ("Explain this research paper", "pdf_report"),
        ("Read the text in this image", "image_report"),
        ("Transcribe this recording", "audio_report"),
        ("Show automation history", "watch_list"),
        ("Generate a daily performance report", "watch"),
        ("Resume my project", "project_resume"),
        ("Organize my Downloads folder", "sort_files"),
        ("Train local candidates", "train_models"),
        ("Build a complete website for pottery", "site"),
    ],
)
def test_local_only(command, kind):
    (step,) = skills.plan(command)
    assert step.kind == kind and step.describe()
    with pytest.raises(HTTPException) as exc:
        presence.routes(remote=True).routes[0].endpoint(presence.Conversation(text=command))
    assert exc.value.status_code == 403


def test_table(tmp_path):
    import openpyxl

    book = openpyxl.Workbook()
    book.active.append(["<script>", "Total"])
    for i in [1, 1, 1, 1, 100]:
        book.active.append(["row", i])
    source = tmp_path / "sample.xlsx"
    book.save(source)
    result = live_data.analyze(source, stop, tmp_path)
    report = Path(result.split("saved in ")[-1]).read_text(encoding="utf8")
    assert "3 duplicate rows" in report and "1 potential outliers" in report
    assert "&lt;script&gt;" in report and "<script>" not in report
    data = tmp_path / "table.json"
    data.write_text('[{"name":"x","qty":3},{"name":"y"}]')
    assert live_data.load(data, stop)[1][-1] == ("y", "")
    data = tmp_path / "a.csv"
    data.write_text("a,a\n1,2")
    with pytest.raises(ValueError):
        live_data.analyze(data, stop, tmp_path)


def test_sort_and_undo(tmp_path):
    old = time.time() - 600
    for name in ("first.pdf", "second.txt", "picture.png", "not-source.exe"):
        path = tmp_path / name
        path.write_bytes(b"hello")
        os.utime(path, (old, old))
    run = lambda k, yes=True: live_organize.organize(k, stop, lambda *_: yes, tmp_path)
    assert "first.pdf" in run("preview_sort")
    assert not run("sort_files", False) and (tmp_path / "first.pdf").exists()
    assert "Verified 3" in run("sort_files")
    assert (tmp_path / "not-source.exe").exists()
    (tmp_path / "first.pdf").write_bytes(b"existing")
    (tmp_path / "Aeris Pictures" / "picture.png").write_bytes(b"replacement")
    assert "Verified 1" in run("undo_sort")
    assert (tmp_path / "first.pdf").read_bytes() == b"existing"
    assert (tmp_path / "second.txt").read_bytes() == b"hello"


def test_source_and_projects(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.py").write_text("import os\nraise Exception('no')")
    (root / ".env").write_text("secret")
    (root / "credentials.py").write_text("secret")
    assert "imports · os" in tools.source_report(root, stop)
    project_memory.manage(root, "Continue report", stop)
    (root / "a.py").write_text("def fail(")
    assert "parsing issues" in tools.source_report(root, stop)
    assert "Modified (1)" in project_memory.manage(root, "", stop)
    assert "No checkpoint" in project_memory.manage(tmp_path, "", stop)
    tools.backup(root, stop, tmp_path)
    (archive,) = tmp_path.glob("*.zip")
    with ZipFile(archive) as z:
        assert z.namelist() == ["a.py"] and z.read("a.py") == b"def fail("


def test_learning_private():
    step = skills.Step("document", "private.txt hidden request")
    live_learning.record(step, True, "the local dashboard")
    assert not skills.DB.exists()
    live_learning.manage("enable", stop)
    live_learning.record(step, True, "a paired browser")
    live_learning.record(step, True, "the local dashboard")
    assert "1 verified episodes" in live_learning.manage("train", stop)
    store = live_learning.store()
    try:
        assert "hidden request" not in str(store.list())
    finally:
        store.close()
    live_learning.manage("disable", stop)
    assert not live_learning.setting()


def test_automation(tmp_path):
    live_watch.configure(skills.plan("Analyze new spreadsheets")[0])
    (tmp_path / "data.csv").write_text("price\n24\n45")
    assert not live_watch.tick(stop, clock=lambda: 0)
    assert "spreadsheet" in live_watch.tick(stop, clock=lambda: 9)
    assert "done" in live_watch.configure(skills.plan("Show automation history")[0])
    assert len(list(live_watch.OUTPUT.glob("*.html"))) == 1
    (tmp_path / "mismatch.csv").write_text("a,b\n1")
    live_watch.tick(stop, clock=lambda: 20)
    assert "could not finish" in live_watch.tick(stop, clock=lambda: 29)
    assert "Queued 1" in live_watch.configure(skills.plan("Retry failed automations")[0])


def test_agent_and_editor(monkeypatch):
    monkeypatch.setattr(tools, "run", lambda kind, *a: "healthy " + kind)
    monkeypatch.setattr("backend.live_apps.operate", lambda *a: (True, "Notepad"))
    (step,) = skills.plan("Create agent Engineer for performance and services and windows")
    response = live_reports.agent(*step.value.split(" ", 1), stop)
    assert "Notepad" in response and "healthy diagnose" in response
    assert "engineer" in live_reports.agent("list", "all", stop)
    command = "Save routine work mode: Check performance then list tasks"
    live_routines.manage(live_routines.resolve(command)[0])
    assert [s.kind for s in live_routines.resolve("Run routine work mode")] == ["diagnose", "list tasks"]


def test_lab_and_site():
    assert live_lab.simulate("simulate a bell pair").count("50.00%") == 2
    assert "|1" in live_lab.simulate("demonstrate interference")
    with pytest.raises(ValueError):
        live_lab.simulate("simulate circuit CX00")
    page = live_site.render("Studio", lambda *a: json.dumps({k: "<test>" for k in live_site.FIELDS}))
    assert "<test>" not in page and "&lt;test&gt;" in page and 'href="#about"' in page


def test_research_comparison(tmp_path, monkeypatch):
    import httpx

    urls = []

    def fetch(url, **kwargs):
        urls.append(url)
        return httpx.Response(
            200,
            request=httpx.Request("GET", url),
            json={"title": url.split("/")[-1], "type": "standard", "extract": "A database."},
        )

    monkeypatch.setattr(httpx, "get", fetch)
    monkeypatch.setattr(presence, "answer", lambda body: "Local comparison.")
    (step,) = skills.plan("Compare SQLite, MySQL and PostgreSQL")
    assert presence.needs_confirmation([step], "the local dashboard")
    result = live_reports.research(step, stop, None)
    assert len(urls) == 3 and result.count("Wikipedia contributors") == 3
    assert "Local comparison" in result
    assert len(list(live_watch.OUTPUT.glob("*.txt"))) == 1
    assert "READY" in live_reports.research(skills.Step("research_index"), stop, None)
    assert "No matching" in skills.notebook(skills.Step("list notes"))
