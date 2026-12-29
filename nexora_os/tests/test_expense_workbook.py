from pathlib import Path
import pytest
import openpyxl
from backend import expense_workbook as tracker, live_projects, presence


@pytest.mark.parametrize("text", [
    "Make a monthly expense tracker in Excel",
    "Could you create an Excel sheet to track my spending?",
    "I need a budget spreadsheet",
    "Prepare a workbook for my household expenses",
])
def test_tracker(text):
    assert tracker.parse(text)==tracker.DEFAULTS


@pytest.mark.parametrize("text", [
    "Do not create a monthly expense tracker in Excel",
    "Create a student tracker", "Open something for spending",
    "Make an Excel sheet from my bank statement", "How do I create a budget spreadsheet?",
])
def test_other_requests(text):
    assert tracker.parse(text) is None


@pytest.mark.parametrize("names", ["Rent, rent", "=TODAY(), Food", "Food and email it", "Rent 500, food 45"])
def test_unsupported_details(names):
    with pytest.raises(ValueError):
        tracker.parse("Make a monthly budget spreadsheet with "+names)


def test_session(tmp_path,monkeypatch):
    monkeypatch.setattr(live_projects,"ROOT",tmp_path/"Projects")
    monkeypatch.setattr(presence,"DATA",tmp_path)
    turn=presence.routes().routes[0].endpoint
    text="Make a monthly expense tracker in Excel with rent, food and travel"
    assert turn(presence.Conversation(text=text,conversation_only=True))["suggestion"]==text
    assert not live_projects.ROOT.exists()
    def make():
        result=turn(presence.Conversation(text=text))
        assert result["verified"] and result["private"]
        return Path(result["reply"].splitlines()[-1])
    path=make()
    data=path.read_bytes()
    assert make()!=path and path.read_bytes()==data
    book=openpyxl.load_workbook(path)
    assert book["Monthly"]["A7"].value=="Rent"
    assert book["Monthly"]["A9"].value=="Travel"
    assert book["Expenses"]["A6"].value is None
    assert book["Expenses"].auto_filter.ref=="A5:D1005"
    book.close()
