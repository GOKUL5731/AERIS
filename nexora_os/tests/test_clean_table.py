from datetime import datetime
from pathlib import Path
import sys

import pytest
from openpyxl import Workbook, load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import live_clean, live_projects, live_skills, live_workbench, presence


def stop():
    pass


def output(reply):
    return Path(reply.split("saved in ")[-1])


@pytest.mark.parametrize(
    "command,remove",
    [
        ("Clean this spreadsheet", False),
        ("Clean up my Excel workbook and remove duplicate rows", True),
        ("Remove duplicates from my CSV", True),
        ("Convert my JSON to a clean Excel workbook", False),
    ],
)
def test_local_action(tmp_path, monkeypatch, command, remove):
    path = tmp_path / "notes.csv"
    path.write_text(
        " Code ,Name,Value,Link\n 001 , வணக்கம் ,=1+2,https://example.com\n\n001,வணக்கம்,=1+2,https://example.com\n002, Other ,,+90\n",
        encoding="utf8",
    )
    original = path.read_bytes()
    monkeypatch.setattr(live_projects, "ROOT", tmp_path)
    monkeypatch.setattr(
        live_workbench, "picker", lambda mode: path if mode == "clean_table" else None
    )
    steps = live_skills.plan(command)
    assert len(steps) == 1 and steps[0].kind == (
        "dedup_table" if remove else "clean_table"
    )
    assert not presence.needs_confirmation(steps, "the local dashboard")
    result = live_workbench.run(steps[0].kind, stop)
    book = load_workbook(output(result))
    data = book["Data"]
    assert data.max_row == (3 if remove else 4)
    assert (
        data["A1"].value == "Code"
        and data["A2"].value == "001"
        and data["B2"].value == "வணக்கம்"
    )
    assert (
        data["C2"].data_type == "s"
        and data["C2"].value == "=1+2"
        and data["D2"].hyperlink is None
    )
    assert data.cell(data.max_row, 3).value is None
    audit = list(book["Cleaning log"].values)
    assert any(row[1] == 3 and "Blank" in row[3] for row in audit)
    assert any(
        row[1] == 4 and ("Duplicate removed" if remove else "Duplicate kept") in row[3]
        for row in audit
    )
    assert path.read_bytes() == original


def test_sheets_types_and_repeat(tmp_path):
    src = tmp_path / "book.xlsx"
    b = Workbook()
    primary = b.active
    primary.title = "Cleaning log"
    primary.append(["ID", "Value", "Test", "Date"])
    for v in [True, 1, "1", True]:
        primary.append(["001", v, 1.25, datetime(2026, 4, 12)])
    extra = b.create_sheet("More")
    extra.append(["Name"])
    extra.append(["  Chennai  "])
    secret = b.create_sheet("Private")
    secret.sheet_state = "hidden"
    secret.append(["Exclude"])
    b.save(src)
    old = src.read_bytes()
    reply = live_clean.clean(src, stop, True, tmp_path)
    assert "Hidden sheets were excluded" in reply
    path = output(reply)
    imported = load_workbook(path)
    assert imported.sheetnames == ["Cleaning log", "More", "Cleaning log 2"]
    tab = imported.active
    assert tab.max_row == 4 and tab["D2"].value == datetime(2026, 4, 12)
    assert [tab.cell(i, 2).data_type for i in (2, 3, 4)] == ["b", "n", "s"]
    assert imported["More"]["A2"].value == "Chennai"
    assert (
        output(live_clean.clean(src, stop, True, tmp_path)) != path
        and src.read_bytes() == old
    )


def test_refuse_formula_without_writing(tmp_path):
    b = Workbook()
    b.active.append(["Score"])
    b.active.append(["=1+1"])
    path = tmp_path / "formula.xlsx"
    b.save(path)
    with pytest.raises(live_clean.TableError, match="A2"):
        live_clean.clean(path, stop, True, tmp_path)
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize(
    "extension,content",
    [
        ("json", '[{"Code":" 009 ","Score":1},{"Code":"009","Score":1}]'),
        ("xml", "<records><r><Code> 009 </Code></r><r><Code>009</Code></r></records>"),
        ("tsv", "Code\tOther\n 009 \t x\n009\tx\n"),
    ],
)
def test_flat_records(tmp_path, extension, content):
    src = tmp_path / ("source." + extension)
    src.write_text(content, encoding="utf8")
    sheet = load_workbook(output(live_clean.clean(src, stop, True, tmp_path))).active
    assert sheet.max_row == 2 and sheet["A2"].value == "009"


def test_stop_during_verification(tmp_path):
    path = tmp_path / "rows.csv"
    path.write_text("a,b\n1,2\n")

    def abort():
        if sys._getframe(1).f_code.co_name == "verify":
            raise InterruptedError()

    with pytest.raises(InterruptedError):
        live_clean.clean(path, abort, True, tmp_path)
    assert list(tmp_path.iterdir()) == [path]


def test_real_chat_and_followups(tmp_path, monkeypatch):
    from backend import table_results
    from fastapi import HTTPException

    src = tmp_path / "input.csv"
    src.write_text("ID,Status\n1, Done\n1,Done\n2,Ready\n")
    opened = []
    monkeypatch.setattr(table_results, "_recent", {})
    monkeypatch.setattr(table_results.os, "startfile", opened.append, raising=False)
    monkeypatch.setattr(live_skills, "DB", tmp_path / "items.db")
    monkeypatch.setattr(presence, "DATA", tmp_path / "state")
    monkeypatch.setattr(
        presence, "confirm", lambda *_: pytest.fail("Unexpected confirmation")
    )
    monkeypatch.setattr(live_projects, "ROOT", tmp_path)
    monkeypatch.setattr(live_workbench, "picker", lambda mode: src)
    handler = presence.routes().routes[0].endpoint

    def ask(text):
        return handler(presence.Conversation(text=text))

    assert "No verified" in ask("Open the cleaned workbook")["reply"]
    export = ask("Clean this spreadsheet and remove duplicates")
    assert (
        "2 rows saved" in export["spoken_summary"]
        and str(tmp_path) not in export["spoken_summary"]
    )
    file = output(export["reply"])
    report = output(ask("Analyze my CSV")["reply"])
    ask("Open the cleaned workbook")
    ask("Open the data report")
    assert opened == [str(file), str(report)]
    report.write_text("Changed")
    assert "Nothing opened" in ask("Open my data report")["reply"]
    assert len(opened) == 2
    with pytest.raises(HTTPException) as err:
        presence.routes(remote=True).routes[0].endpoint(
            presence.Conversation(text="Open the cleaned workbook")
        )
    assert err.value.status_code == 403
    monkeypatch.setattr(live_workbench, "picker", lambda mode: None)
    ask("Clean this spreadsheet")
    assert "No verified" in ask("Open the clean copy")["reply"]
    assert len(opened) == 2
