from pathlib import Path
import pytest
from docx import Document
from pptx import Presentation
from backend import live_projects,live_workbench,presence,workbook_brief as brief


@pytest.fixture
def source(tmp_path,monkeypatch):
    path=tmp_path/"source.csv"
    path.write_text("Part ID,Category,Amount,Notes\n101,A,10.25,\n102,B,3.00,OK\n102,B,3.00,OK\n")
    monkeypatch.setattr(live_projects,"ROOT",tmp_path/"Projects")
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(live_workbench,"picker",lambda mode:path)
    monkeypatch.setattr(presence,"answer",lambda *a,**k:pytest.fail("unexpected model request"))
    return path


def ask(text,**kw):
    return presence.routes().routes[0].endpoint(presence.Conversation(text=text,**kw))


def test_tables(source):
    before=source.read_bytes()
    out=ask("Analyze this CSV and create a Word report and PowerPoint presentation")
    assert out["verified"] and out["private"] and source.read_bytes()==before
    assert "10.25 of 16.25" in out["reply"] and "Notes (1)" in out["reply"]
    doc,deck=out["reply"].splitlines()[-2:]
    report=Document(doc)
    assert report.tables[0].rows[1].cells[2].text=="2 distinct"
    assert "16.25" in report.tables[0].rows[3].cells[2].text
    assert len(Presentation(deck).slides)==2


def test_changed(source,monkeypatch):
    original=brief.word
    def change(*args):
        data=original(*args)
        source.write_text("Column\nChanged\n")
        return data
    monkeypatch.setattr(brief,"word",change)
    result=ask("Create a Word report from this CSV")
    assert not result["verified"] and "changed" in result["reply"]
    assert not live_projects.ROOT.exists()


def test_missing_values(source):
    source.write_text("Category,Amount\nA,10\nB,\n")
    result=ask("Make slides from this table")
    assert result["verified"] and "Amount (1)" in result["reply"]
    assert len(Presentation(result["reply"].splitlines()[-1]).slides)==1


def test_empty_and_cancelled(source,monkeypatch):
    source.write_text("Category,Amount\n")
    assert not ask("Make slides from this CSV")["verified"]
    monkeypatch.setattr(live_workbench,"picker",lambda mode:None)
    assert "cancelled" in ask("Make slides from this CSV")["reply"]
    assert not live_projects.ROOT.exists()


def test_hidden_and_uncached(source,monkeypatch):
    import openpyxl
    book=openpyxl.Workbook()
    book.active.append(["ID","Quantity"])
    book.active.append(["X","=3*7"])
    hidden=book.create_sheet("Hidden")
    hidden.sheet_state="hidden"
    hidden.append(["Confidential"])
    hidden.append(["Never include"])
    path=source.with_suffix(".xlsx")
    book.save(path)
    monkeypatch.setattr(live_workbench,"picker",lambda mode:path)
    result=ask("Create a Word report from this workbook")
    assert result["verified"]
    contents="\n".join(p.text for p in Document(result["reply"].splitlines()[-1]).paragraphs)
    assert "no cached result" in contents and "hidden sheets excluded" in contents
    assert "Never include" not in contents


@pytest.mark.parametrize("text",["Analyze this Excel file and create a report","Create a report",
                                  "Make slides from this workbook and email them","Don't export this spreadsheet to Word"])
def test_no_interception(text):
    assert brief.parse(text,"") is None


def test_report_questions_and_explanations(source):
    source.write_text("Service,Invoice amount,Status\nTune,1050,Paid\nTire,1100,Paid\nChain,750,Pending\nTune,1050,Paid\nWheel,1600,Pending\nTire,1150,Paid\n")
    ask("Analyze this CSV and create a Word report and PowerPoint presentation")
    high=ask("Which service earned the most?")
    assert high["private"] and "Tire · 2,250" in high["reply"] and "Invoice amount" in high["reply"]
    why=ask("How did you get that?")
    assert "Source rows · 3, 7" in why["reply"] and "1100 + 1150 = 2,250" in why["reply"]
    assert "rows 3, 7" in why["spoken_summary"]
    assert "Chain · 750" in ask("And the least?")["reply"]
    assert "Tire · 1,125" in ask("What about the average?")["reply"]
    tied=ask("Which service had the most orders?")["reply"]
    assert "Tire · 2" in tied and "Tune · 2" in tied
    assert "Wheel · 1,600" in ask("Which service earned the most where status is pending?")["reply"]
    assert "Source rows · 6" in ask("Show the source rows")["reply"]
    source.write_text("Service,Invoice amount\nTune,1\n")
    assert "changed" in ask("How did you get that?")["reply"]


def test_ambiguous_amount_and_explicit_recovery(source):
    source.write_text("Region,Sales,Invoice amount\nSouth,10,100\nNorth,12,70\n")
    ask("Make slides from this CSV")
    reply=ask("Which region brought in the most?")["reply"]
    assert "Which amount" in reply and "sales" in reply and "invoice amount" in reply
    assert "South · 100" in ask("second one")["reply"]
    ask("Which region brought in the most?")
    assert "North · 12" in ask("Sales")["reply"]
    assert "South · 100" in ask("Which region has the highest total invoice amount?")["reply"]
    assert "couldn't match" in ask("Which region made the most profit?")["reply"]


def test_distinct_order_ids(source):
    source.write_text("Order ID,Region,Sales\nA,North,1\nA,North,2\nA,North,3\nB,East,2\nC,East,3\n")
    ask("Make slides from this CSV")
    result=ask("Which region had the most orders?")["reply"]
    assert "East · 2" in result and "North" not in result and "distinct" in result


def test_phone_explanations_are_opt_in_and_isolated(source,monkeypatch):
    from backend import table_questions as tq
    from threading import Lock
    monkeypatch.setattr(tq,"device_list",lambda:{"a"*64:{"name":"Fixture","created":1}})
    def phone(text):
        return tq.phone_answer("a"*64,text,lambda:None,Lock())
    ask("Make slides from this CSV")
    assert phone("List columns")[0]==403
    ask("Share table with phone")
    ask("Share table with device one")
    assert "A · 10.25" in phone("Which category generated the most amount?")[1]["reply"]
    ask("Total Amount")
    assert "Source rows · 2" in phone("Show your work")[1]["reply"]
    assert "Source rows · 2, 3, 4" in ask("Show your work")["reply"]
    ask("Make slides from this CSV")
    assert phone("Show your work")[0]==403
