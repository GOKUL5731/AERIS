from pathlib import Path
import sys
from threading import Lock
import pytest
from openpyxl import Workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import (
    live_projects,
    live_workbench,
    live_skills,
    presence,
    table_questions as tq,
    table_results,
)


@pytest.fixture
def chat(tmp_path, monkeypatch):
    src = tmp_path / "sales.xlsx"
    b = Workbook()
    sheet = b.active
    sheet.title = "Orders"
    sheet.append(["Date", "Order value", "Region", "Notes"])
    for r in [
        ("2026-01-03", 10.1, "North", "a"),
        ("2026-01-12", 0.2, "North", "b"),
        ("2026-02-10", 10.3, "East", "a"),
        ("2026-02-20", None, "South", "a"),
    ]:
        sheet.append(r)
    more = b.create_sheet("Returns")
    more.append(["Order value", "Reason"])
    more.append([2, "Late"])
    private = b.create_sheet("Internal")
    private.append(["Secret"])
    private.append(["sensitive"])
    private.sheet_state = "hidden"
    b.save(src)
    monkeypatch.setattr(live_projects, "ROOT", tmp_path)
    monkeypatch.setattr(live_skills, "DB", tmp_path / "store.db")
    monkeypatch.setattr(table_results, "_recent", {})
    monkeypatch.setattr(tq, "_active", None)
    monkeypatch.setattr(presence, "DATA", tmp_path / "local")
    monkeypatch.setattr(presence, "answer", lambda *_: "normal conversation")
    picks = []
    monkeypatch.setattr(
        live_workbench, "picker", lambda mode: picks.append(mode) or src
    )
    turn = presence.routes().routes[0].endpoint

    def ask(text):
        result = turn(presence.Conversation(text=text))
        return result["reply"]

    assert "2 worksheets" in ask("Analyze this Excel file and create a report")
    yield ask, src
    assert picks == ["table"]


def test_group_and_follow_up(chat):
    ask, _ = chat
    assert "Internal" not in ask("List sheets")
    assert "Which table" in ask("What is the total order value?")
    assert "20.6" in ask("Orders")
    grouped = ask("Break that down by region")
    assert (
        "North · 10.3" in grouped
        and "East · 10.3" in grouped
        and "South · No numeric values" in grouped
    )
    top = ask("Which is highest?")
    assert "North" in top and "East" in top and "South" not in top
    assert "North · 5.15" in ask("And the average?")
    assert "2026-01 · 5.15" in ask("By month")
    assert "East · 10.3" in ask("Which region has the highest average order value?")
    assert "North · 10.3" in ask("Which region has the highest total order value?")
    assert "normal conversation" in ask("What is the weather?")


def test_filter_and_missing(chat):
    ask, _ = chat
    assert "10.3" in ask("Total order value where region is North")
    assert "1 matching" in ask(
        "Count rows where order value above 10.2 on sheet Orders"
    )
    assert "1 matching" in ask(
        "Count rows where order value is missing on sheet Orders"
    )
    assert "No rows" in ask("Count rows where region is West")
    assert "2" in ask("Count distinct notes")
    assert "10.1" in ask("Median order value on sheet Orders")
    assert "finite numeric" in ask("Total notes")
    assert "Reason" in ask("List columns in sheet Returns")


def test_file_changed_and_clear(chat):
    ask, src = chat
    src.write_bytes(b"new")
    assert "changed" in ask("Count rows")
    assert tq._active is None


def test_expire(chat, monkeypatch):
    ask, _ = chat
    monkeypatch.setattr(tq, "monotonic", lambda: tq._active.until + 1)
    assert "normal conversation" in ask("Count rows")
    assert tq._active is None


def test_busy_and_forget(chat):
    ask, _ = chat
    lock = Lock()
    with lock:
        assert "Finish" in tq.answer("Count rows", lambda: None, lock)
    assert "unchanged" in ask("Forget this spreadsheet")
    assert tq._active is None


def test_one_recipient_and_private_queries(chat, monkeypatch):
    ask, src = chat
    owners = {
        key: {"name": "Test browser", "created": 1} for key in ["a" * 64, "b" * 64]
    }
    monkeypatch.setattr(tq, "device_list", lambda: owners)

    def phone(text, id="a"):
        return tq.phone_answer(id * 64, text, lambda: None, Lock())

    assert phone("List columns")[0] == 403
    assert "choose" in ask("Share table with device 1")
    assert "Choose one" in ask("Share table with phone")
    assert "enabled" in ask("Share table with device one")
    assert phone("List columns", "b")[0] == 403
    assert phone("List columns")[1]["choices"] == ["Orders", "Returns"]
    assert "10.3" in phone("Total order value where region is North")[1]["reply"]
    assert "Ask for a total" in phone("Open Chrome")[1]["reply"]
    assert "Ask for a total" in phone("Share table with phone")[1]["reply"]
    assert "Choose one" in ask("Share table with phone")
    ask("Share table with device 2")
    assert phone("List columns")[0] == 403
    assert phone("Count rows", "b")[0] == 200
    owners.pop("b" * 64)
    assert phone("List columns", "b")[0] == 403
    ask("Share table with phone")
    ask("Share table with device 1")
    src.write_bytes(b"changed")
    assert phone("List columns")[0] == 403
    assert tq.controls() is None


def test_phone_release_mid_calculation(chat, monkeypatch):
    ask, _ = chat
    monkeypatch.setattr(
        tq, "device_list", lambda: {"a" * 64: {"name": "Test", "created": 0}}
    )
    ask("Share table with phone")
    ask("Share table with device 1")

    def release():
        tq.forget()

    status, data = tq.phone_answer("a" * 64, "List columns", release, Lock())
    assert status == 403 and "choices" not in data and "reply" not in data

def test_operational_workbook(tmp_path,monkeypatch):
    from datetime import date,timedelta
    from hashlib import sha256
    today=date.today()
    path=tmp_path/"operations.xlsx"
    book=Workbook()
    sheet=book.active
    sheet.title="Billing"
    sheet.append(["Invoice Number","Due Date","Payment Status"])
    sheet.append(["INV-013",today-timedelta(days=9),"Unpaid"])
    sheet.append(["INV-013",today-timedelta(days=3),"Paid"])
    sheet.append(["INV-111",today,"Pending"])
    sheet.append(["INV-018","unclear","Pending"])
    sheet.append([None,None,None])
    sheet=book.create_sheet("Logistics")
    sheet.append(["Order ID","Expected Delivery Date","Status"])
    for name,days,status in [("A103",2,"In transit"),("A104",4,"Delivered"),("A105",0,"Open"),
                             ("A106",12,"Shipped"),("A107",-1,"Pending"),("A108",3,"Cancelled")]:
        sheet.append([name,today-timedelta(days=days),status])
    sheet=book.create_sheet("Warehouse")
    sheet.append(["SKU","Stock","Reorder Level"])
    for row in [("Cable",3,10),("Charger",6,6),("Adapter",12,10),("Hub","unknown",3),("Dock",0,9)]:
        sheet.append(row)
    book.save(path)
    initial=sha256(path.read_bytes()).digest()
    monkeypatch.setattr(live_projects,"ROOT",tmp_path)
    monkeypatch.setattr(live_skills,"DB",tmp_path/"store.db")
    monkeypatch.setattr(tq,"_active",None)
    monkeypatch.setattr(presence,"DATA",tmp_path/"local")
    monkeypatch.setattr(live_workbench,"picker",lambda mode:path)
    monkeypatch.setattr(presence,"answer",lambda *a,**kw:pytest.fail("No data to model"))
    turn=presence.routes().routes[0].endpoint
    def ask(text):
        result=turn(presence.Conversation(text=text))
        print(text,result["reply"][:250])
        return result["reply"]
    assert "3 worksheets" in ask("Analyze this Excel file and create a report")
    dup=ask("Find duplicate invoice numbers")
    assert "INV-013" in dup and "2 occurrences" in dup and "INV-111" not in dup
    billing=ask("Which invoices are overdue?")
    assert "INV-013" in billing and "9 days overdue" in billing and "INV-111" not in billing
    late=ask("Which deliveries are overdue?")
    assert "2 overdue" in late and late.index("A106")<late.index("A103")
    assert all(x not in late for x in ["A104","A105","A107","A108"])
    stock=ask("Which products need restocking?")
    assert stock.index("Dock")<stock.index("Cable") and "short by 7" in stock and "1 row skipped" in stock
    assert "Charger" not in stock and "Adapter" not in stock
    assert sha256(path.read_bytes()).digest()==initial
