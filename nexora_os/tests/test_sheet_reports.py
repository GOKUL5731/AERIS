from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import openpyxl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import live_data as data, live_skills


def stop():
    pass


def test_sheets(tmp_path):
    wb = openpyxl.Workbook()
    first = wb.active
    first.title = "Secret"
    first.append(["private"])
    first.append(["Never include this"])
    first.sheet_state = "hidden"
    tab = wb.create_sheet("Orders")
    tab.append(["Day", "Value", "Fee", "Region"])
    tab.append(["2026-01-05", 1, "=B2/2", "<img src=x>"])
    tab.append(["2026-01-05", 1, 2, "North"])
    tab.append([None] * 4)
    tab.append(["2026-01-05", 1, 2, "North"])
    tab.append(["2026-02-05", 1, 2, "North"])
    tab.append(["2026-02-05", 100, "#DIV/0!", "South"])
    second = wb.create_sheet("Returns")
    second.append(["Count"])
    second.append(["n/a"])
    second.append([3])
    wb.create_sheet("Broken").append(["a", "a"])
    path = tmp_path / "shop.xlsx"
    wb.save(path)
    original = path.read_bytes()
    headline, raw = data.render_report(path, stop)
    html = raw.decode()
    assert path.read_bytes() == original
    assert "7 data rows across 2 worksheets" in headline
    for evidence in [
        "1 skipped",
        "1 hidden",
        "Skipped Broken",
        "Repeated rows</b> 5",
        "Check rows</b> 7",
        "No saved result</b> C2",
        "Excel errors</b> C7",
        "Non-numeric on rows</b> 2",
        "Monthly mean",
        "2026-02 · 50.5",
        "Most frequent",
        "&lt;img src=x&gt;",
    ]:
        assert evidence in html, evidence
    for forbidden in ("Secret", "Never include", "=B2/2", "<img"):
        assert forbidden not in html


def test_db(tmp_path):
    path = tmp_path / "sample.db"
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""CREATE TABLE "a""b" (number INTEGER);
          INSERT INTO "a""b" VALUES (5),(10);
          CREATE VIEW not_a_table AS SELECT 123;
          CREATE TABLE binary_values(x BLOB);
          INSERT INTO binary_values VALUES (x'00');
          CREATE TABLE calculated(a INTEGER,b AS (a+2));
          CREATE TABLE teams(team TEXT);
          INSERT INTO teams VALUES ('A'),('A'),('B');""")
    original = path.read_bytes()
    headline, raw = data.render_report(path, stop)
    assert "5 data rows across 2 tables" in headline and "2 skipped" in headline
    assert (
        b"Mean 7.5" in raw
        and b"not_a_table" not in raw
        and b"Generated or hidden" in raw
    )
    assert path.read_bytes() == original and list(tmp_path.iterdir()) == [path]


def test_xml(tmp_path):
    path = tmp_path / "test.xml"
    path.write_text(
        '<items><item id="A"><cost>4</cost></item><item id="B"><cost>8</cost></item></items>'
    )
    html = data.render_report(path, stop)[1]
    assert b"@id" in html and b"Mean 6" in html
    for bad in [
        "<r><a><x>2</x><x>1</x></a></r>",
        "<!DOCTYPE a><r/>",
        "<r><a><b><c/></b></a></r>",
    ]:
        path.write_text(bad)
        with pytest.raises(data.TableError):
            data.render_report(path, stop)


@pytest.mark.parametrize(
    "command",
    [
        "Analyze this SQLite database",
        "Analyze my XML file and generate a report",
        "Analyze this Excel file and create a report",
    ],
)
def test_route(command):
    assert live_skills.plan(command)[0].kind == "data_report"


def test_cancel(tmp_path):
    path = tmp_path / "rows.csv"
    path.write_text("a,b\n" + "1,2\n" * 400)
    ticks = []

    def check():
        ticks.append(1)
        if len(ticks) > 3:
            raise InterruptedError()

    with pytest.raises(InterruptedError):
        data.analyze(path, check, tmp_path)
    assert not list(tmp_path.glob("*.html"))


def test_report_review_and_identifiers(tmp_path):
    path = tmp_path/"data.csv"
    path.write_text("Date,Order ID,<Fee>,Sales\n2026-01-03,001,,10\n2026-02-01,002,2,14\n2026-04-01,003,3,18\n2026-04-01,003,3,18\n")
    _, raw = data.render_report(path,stop)
    html = raw.decode()
    assert "Check 1 repeated row" in html
    assert "&lt;Fee&gt; has 1 missing value across 4 rows (25.0%)." in html
    assert "treated as identifiers" in html and "Mean 2.25" not in html
    assert "+8 · 1 missing month" in html and html.count("<line ")==1
    assert "<Fee>" not in html


def test_flat_trend_and_negative_change():
    dates = ("Period",["2025-12","2026-01"])
    assert "First to last mean · 0" in data.trend(dates,[2,2])
    assert "First to last mean · -3" in data.trend(dates,[0,-3])
