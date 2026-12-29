from contextlib import nullcontext
import pytest
from backend import app_purpose, live_apps, presence


@pytest.fixture
def catalog(monkeypatch, tmp_path):
    names = ["Excel", "Calculator", "PowerPoint", "Notepad", "Paint", "Visual Studio Code",
             "VLC media player", "Microsoft Clipchamp", "Word", "Photos"]
    monkeypatch.setattr(presence, "DATA", tmp_path)
    monkeypatch.setattr(live_apps, "catalog", lambda: nullcontext([(n, None) for n in names]))
    monkeypatch.setattr(presence, "answer", lambda *a, **kw: pytest.fail("unexpected model call"))
    monkeypatch.setattr(presence, "confirm", lambda *a, **kw: pytest.fail("unexpected prompt"))
    return names


@pytest.mark.parametrize("request_text,expected", [
    ("Open a spreadsheet app", "excel"),
    ("Open something to track monthly spending", "excel"),
    ("Bring up a tool for making slides", "powerpoint"),
    ("Open a place where I can jot down ideas", "notepad"),
    ("Open something to do basic sums", "calculator"),
    ("Open a tool to edit a movie", "microsoft clipchamp"),
    ("code editor open pannu", "vs code"),
    ("Could you open something to look at my pictures?", "photos"),
    ("Open a tool to sketch a tree", "paint"),
    ("Open a program to play music", "vlc"),
])
def test_dashboard(catalog, monkeypatch, request_text, expected):
    calls = []
    monkeypatch.setattr(presence, "perform", lambda steps, source: calls.extend(steps) or "test")
    turn = presence.routes().routes[0].endpoint
    turn(presence.Conversation(text=request_text))
    assert [(s.kind, s.value) for s in calls] == [("open" if expected in app_purpose.APPS else "installed", expected)]


def test_alternatives(catalog):
    catalog.remove("Excel")
    catalog.extend(["Excel Setup", "LibreOffice Calc"])
    assert app_purpose.resolve("Open a spreadsheet app").value == "libreoffice calc"
    catalog.append("LibreOffice Calc")
    assert "couldn't find" in app_purpose.resolve("Open a spreadsheet app")


@pytest.mark.parametrize("phrase", [
    "Do not open a video editor", "Open Chrome", "How can I open a text editor?",
    "Open a tool to draw and then send a file", "Open my student portal",
    "Open a program to run a command", "Open a tool to edit C:\\docs\\budget.xlsx",
])
def test_separate_commands(catalog, phrase):
    assert app_purpose.resolve(phrase) is None


def test_model_cannot_supply_a_program_or_arguments(catalog, monkeypatch):
    for answer in ['{"purpose":"cmd.exe"}', '{"purpose":"documents","args":"private"}',
                   '{"purpose":"none"}', 'not JSON']:
        monkeypatch.setattr(presence, "answer", lambda *a, **kw: answer)
        assert "What kind" in app_purpose.resolve("Open something to draft a formal letter")
    monkeypatch.setattr(presence, "answer", lambda *a, **kw: '{"purpose":"documents"}')
    assert app_purpose.resolve("Open something to draft a formal letter").value == "word"


def test_ambient_speech_is_a_suggestion(catalog, monkeypatch):
    monkeypatch.setattr(presence, "perform", lambda *a, **kw: pytest.fail("unexpected launch"))
    turn = presence.routes().routes[0].endpoint
    result = turn(presence.Conversation(text="Open a text editor", conversation_only=True))
    assert result["suggestion"] == "Open notepad"
