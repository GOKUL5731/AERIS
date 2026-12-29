"""Verify ranked decisions against real files via the chat entry point."""
from threading import Lock
import pytest
from backend import table_questions as tq,presence,live_projects,live_skills,live_workbench

REQUEST="Rank model by lowest price then highest rating where battery at least 8 and stock is yes"


@pytest.fixture
def ask(tmp_path,monkeypatch):
    path=tmp_path/"options.csv"
    path.write_text("Model,Price,Rating,Battery,Stock\nAir,420,4.2,9,yes\nPro,510,4.9,10,yes\nPlus,420,4.6,12,yes\nMini,320,4.8,5,yes\nMax,350,,11,yes\nGone,300,5,12,no\n",encoding="utf8")
    monkeypatch.setattr(live_projects,"ROOT",tmp_path)
    monkeypatch.setattr(live_skills,"DB",tmp_path/"local.db")
    monkeypatch.setattr(live_workbench,"picker",lambda mode:path)
    monkeypatch.setattr(presence,"DATA",tmp_path/"data")
    monkeypatch.setattr(presence,"answer",lambda *_:pytest.fail("Table query leaked into model"))
    turn=presence.routes().routes[0].endpoint
    def send(text):
        return turn(presence.Conversation(text=text))
    assert send("Analyze this CSV")["table"]
    yield send
    tq.forget()


def test_decision(ask):
    result=ask(REQUEST)
    assert result["private"] and result["input_kind"]=="table"
    assert "Best match · Plus" in result["spoken_summary"] and "higher Rating than Air" in result["reply"]
    assert "3 of 6 eligible" in result["reply"] and "1 incomplete" in result["reply"]
    assert "row 4" in result["reply"]
    assert "Battery is 5. Required >= 8" in ask("Why not Mini?")["reply"]
    assert "Missing or invalid Rating" in ask("Why not Max?")["reply"]
    assert "Plus has higher Rating" in ask("Why not Air?")["reply"]
    assert "Plus has lower Price" in ask("Why not Pro?")["reply"]
    assert "Already the best match" in ask("Why not Plus?")["reply"]
    assert "Found 0 matching rows" in ask("Why not Star?")["reply"]
    assert "Best match · Pro" in ask("Prioritize rating")["reply"]
    assert "Best match · Plus" in ask("What if price under 500")["reply"]
    assert "No eligible options" in ask("What if price under 400")["reply"]
    assert "Best match · Gone" in ask("Remove filters")["reply"]
    assert "2,320" in ask("Total price")["reply"]


def test_ties_and_precision(ask):
    assert "2 tied for first" in ask("Rank model by lowest price where stock is yes and battery at least 8 and price is 420")["reply"]
    msg=ask("Rank model by lowest price where price at least 420 and price at most 430")["reply"]
    assert "2 of 6 eligible" in msg
    assert "3 of 6 eligible" in ask("What if price at most 520")["reply"]
    assert "Tied for first" in ask("Why not Air?")["reply"]
    assert "No eligible options" in ask("What if price above 510")["reply"]


def test_pages_and_missing(ask):
    assert "more options" in ask("Compare model by highest battery")["reply"]
    assert "6. Mini" in ask("More options")["reply"]
    assert "No more" in ask("More options")["reply"]
    assert "numeric" in ask("Rank model by lowest price where battery above full")["reply"]
    assert "headings" in ask("Rank model by highest benchmark")["reply"]
    assert "Try" in ask("Rank model by price")["reply"]
    assert "Try" in ask("Compare options")["reply"]


def test_paired_isolation(ask,monkeypatch):
    owner="a"*64
    monkeypatch.setattr(tq,"device_list",lambda:{owner:{"name":"Test","created":1}})
    ask(REQUEST)
    ask("Share table with phone")
    assert "enabled" in ask("Share table with device one")["reply"]
    def phone(text):
        return tq.phone_answer(owner,text,lambda:None,Lock())
    assert "Best match · Plus" in phone(REQUEST)[1]["reply"]
    assert "Best match · Pro" in phone("Prioritize rating")[1]["reply"]
    assert "Best match · Plus" in ask("What if battery at least 9")["reply"]
    ask("Stop sharing table")
    assert phone(REQUEST)[0]==403
