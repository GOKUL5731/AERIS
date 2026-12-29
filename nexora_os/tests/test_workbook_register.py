from pathlib import Path
import openpyxl
import pytest
from backend import presence, live_projects, workbook_register as reg


@pytest.fixture
def say(tmp_path,monkeypatch):
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(live_projects,"ROOT",tmp_path/"Projects")
    monkeypatch.setattr(reg,"_receipts",{})
    turn=presence.routes().routes[0].endpoint
    def ask(text,ref="",**kwargs):
        return turn(presence.Conversation(text=text,workbook_ref=ref,**kwargs))
    return ask


def test_explicit(say,monkeypatch):
    monkeypatch.setattr(presence,"answer",lambda *a,**kw:pytest.fail("unnecessary AI call"))
    start=say("Create a spreadsheet with columns Part, Quantity and Cost")
    assert start["private"] and start["verified"]
    ref=start["workbook_ref"]
    bad=say("Add row: Pens, 30",ref)
    assert not bad["verified"] and bad["workbook_ref"]==ref
    row=say("Add row: =1+1, 10, 2.50",ref)
    formula=say("Add a Total column multiplying Quantity by Cost",row["workbook_ref"])
    rev=say("Add a Vendor column",formula["workbook_ref"])
    assert "25.00" in rev["reply"]
    edit=say("Change Quantity in row 5 to 4",rev["workbook_ref"])
    assert "10.00" in edit["reply"]
    before=reg.current(ref)
    assert not before.layout.rows
    book=openpyxl.load_workbook(reg.current(edit["workbook_ref"]).path)
    sheet=book["Register"]
    assert sheet["A5"].value=="=1+1" and sheet["A5"].data_type=="s"
    assert sheet["E5"].data_type=="f"
    book.close()


def test_stale(say,monkeypatch):
    ref=say("Create a library spreadsheet with ISBN, Title and Author")["workbook_ref"]
    path=reg.current(ref).path
    opened=[]
    monkeypatch.setattr(reg.os,"startfile",opened.append)
    assert say("Open this workbook",ref)["dispatched"]
    assert opened==[str(path)]
    path.write_bytes(b"manual change")
    for action in ("Add a column called Publisher","Open this workbook"):
        result=say(action,ref)
        assert not result["verified"] and "changed" in result["reply"]
    assert path.read_bytes()==b"manual change" and len(opened)==1


def test_generated_headers(say,monkeypatch):
    monkeypatch.setattr(presence,"answer",lambda *a,**kw:'{"columns":["Date","Location","Species"]}')
    result=say("Create a spreadsheet for tracking bird sightings")
    assert result["verified"] and "Species" in result["reply"]
    monkeypatch.setattr(presence,"answer",lambda *a,**kw:'{"columns":["Item","=1+1"]}')
    assert not say("Create a spreadsheet for library loans")["verified"]
    assert len(reg._receipts)==1


@pytest.mark.parametrize("text",["Add a column called Owner","Open this workbook","Create a budget website",
    "Convert a workbook to PDF","Do not create a spreadsheet for contacts","Create an Excel file from my data",
    "How do I make a spreadsheet?", "Create an Excel spreadsheet for repairs and send it"])
def test_no_action(text):
    assert reg.parse(text,"") is None


def test_voice(say):
    text="Create an equipment workbook with Tag, Name and Owner"
    assert say(text,conversation_only=True)["suggestion"]==text
    assert not live_projects.ROOT.exists()
    assert say(text,conversation_only=True,wake_detected=True)["verified"]


def test_restart_and_versions(say):
    from backend import workbook_history as history
    first=say("Create a library loans workbook with Book, Date, Quantity and Cost")
    row=say("Add row: Test volume, 2026-03-12, 2, 15.50",first["workbook_ref"])
    formula=say("Add a Total column multiplying Quantity by Cost",row["workbook_ref"])
    before=reg.current(formula["workbook_ref"])
    assert history.location().exists()
    assert b"Library loans" not in history.location().read_bytes()
    assert "Test volume" not in str(history.read())
    reg._receipts.clear()
    assert "Library loans" in say("List my workbooks")["reply"]
    resumed=say("Resume my library loans workbook")
    assert resumed["verified"],resumed
    ref=resumed["workbook_ref"]
    assert reg.current(ref)==before
    assert "46.50" in say("Change Quantity in entry 1 to 3",ref)["reply"]
    versions=say("Show workbook versions",ref)
    assert versions["reply"].count(".xlsx")==0
    assert len(history.read())==4
    old=say("Resume workbook #"+history.identifier(history.read()[0]))
    assert not reg.current(old["workbook_ref"]).layout.rows
    assert say("Forget my workbook history")["verified"]
    assert before.path.exists() and not history.read() and not reg._receipts


def test_ambiguous_and_stale(say):
    for i in range(2):
        latest=say("Create an equipment workbook with Tag and Owner")
    path=reg.current(latest["workbook_ref"]).path
    reg._receipts.clear()
    result=say("Resume my equipment workbook")
    assert not result["workbook_ref"] and "Which workbook" in result["reply"]
    path.write_bytes(b"external change")
    assert "changed" in say("Resume my latest workbook")["reply"]
    assert path.read_bytes()==b"external change"
    assert not reg._receipts


def test_corrupt_index_preserved(say):
    from backend import workbook_history
    workbook_history.location().write_bytes(b"broken index")
    result=say("Create a library workbook with ISBN and Title")
    assert result["verified"] and "History is unavailable" in result["reply"]
    assert workbook_history.location().read_bytes()==b"broken index"
    assert not say("Resume my last workbook")["verified"]


def test_spending_resume(say):
    original=say("Create a monthly expense tracker in Excel")
    reg._receipts.clear()
    result=say("Resume my last workbook")
    assert result["verified"] and original["reply"].splitlines()[-1]==result["reply"].splitlines()[-1]
    assert not say("Add a column called Vendor",result["workbook_ref"])["verified"]


def test_spoken_choice_is_bound_to_displayed_list(say):
    first=say("Create a music workbook with Song and Artist")
    second=say("Create a repairs workbook with Customer and Date")
    menu=say("Show my recent spreadsheets")
    assert len(menu["choices"])==2
    assert say("What time is it?",choice=menu["choice"])["aside"]
    say("Create an equipment workbook with Tag and Owner")
    result=say("rendu",choice=menu["choice"],conversation_only=True)
    assert reg.current(result["workbook_ref"])==reg.current(first["workbook_ref"])
    assert "expired" in say("two",choice=menu["choice"])["reply"]
    menu=say("List my workbooks")
    assert "Cancelled" in say("cancel",choice=menu["choice"])["reply"]
    assert reg.current(second["workbook_ref"]).path.exists()
