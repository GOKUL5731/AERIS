import pytest
from fastapi import HTTPException
from backend import presence,desktop_research,notepad_file


@pytest.fixture
def ask(monkeypatch,tmp_path):
    monkeypatch.setattr(presence,"launch",lambda *a:pytest.fail("Unexpected Windows launch in file tests"))
    monkeypatch.setattr(presence,"DATA",tmp_path/"data")
    monkeypatch.setattr(desktop_research,"target_dir",lambda:tmp_path)
    monkeypatch.setattr(notepad_file,"show",lambda *_:pytest.fail("unexpected editor launch"))
    def request(text,remote=False,**kwargs):
        turn=next(r.endpoint for r in presence.routes(remote=remote,registered=remote).routes if r.path.endswith("/turn"))
        return turn(presence.Conversation(text=text,**kwargs))
    return request


@pytest.mark.parametrize("name",["../other.txt","C:\\notes.txt","example.png","CON.txt","NUL.txt",
                                 "test.txt:secret.txt",".hidden.txt","notes*1.txt","-option.txt"])
def test_invalid_names(ask,name,tmp_path):
    response=ask(f'Open Notepad and write "Hello" and save it as {name} on my Desktop')
    assert not response["verified"] and not list(tmp_path.glob("*.txt"))


def test_existing_and_private(ask,tmp_path):
    file=tmp_path/"Budget.txt"
    file.write_bytes(b"original")
    command='Create a text file named Budget.txt on my desktop containing "Private data"'
    result=ask(command)
    assert result["private"] and not result["verified"] and "Private data" not in str(result)
    assert "already exists" in result["reply"] and file.read_bytes()==b"original"
    for args in (dict(remote=True),dict(document="untrusted"),dict(choice="chrome")):
        with pytest.raises(HTTPException) as exc:
            ask(command,**args)
        assert exc.value.status_code==403


def test_launch_failure_preserves_verified_file(ask,tmp_path,monkeypatch):
    def fail_open(path,text,stop):
        raise OSError()
    monkeypatch.setattr(notepad_file,"show",fail_open)
    response=ask('Open Notepad then type "Team  lunch\nவணக்கம் 🌻" and save as "Meeting notes" to my desktop.')
    assert not response["verified"] and "Saved and verified" in response["reply"]
    assert (tmp_path/"Meeting notes.txt").read_bytes()=="Team  lunch\r\nவணக்கம் 🌻".encode()


def test_file_changed_during_launch(ask,tmp_path,monkeypatch):
    def modify(path,text,stop):
        path.write_text("other")
        return object()
    monkeypatch.setattr(notepad_file,"show",modify)
    response=ask('Open Notepad and write "Test" and save as Test.txt on my Desktop')
    assert not response["verified"] and "changed" in response["reply"]
    assert (tmp_path/"Test.txt").read_text()=="other"

@pytest.mark.parametrize("command",[
    "Draft a message with my password in Notepad",
    "Compose a letter to my friend and send it in Notepad",
    "Open Notepad and write a message with my API key",
])
def test_restricted_writing_brief(ask,monkeypatch,command):
    monkeypatch.setattr(presence,"answer",lambda *a,**kw:pytest.fail("No generation expected"))
    monkeypatch.setattr(presence,"launch",lambda *a:pytest.fail("No editor expected"))
    assert not ask(command)["verified"]


@pytest.mark.parametrize("raw",['{"draft":"I am late due to a conflict."}','{"draft":"New time 12:30."}',
                                '{"draft":"password 1234"}','not json','{"draft":123}'])
def test_invented_or_invalid_details(ask,monkeypatch,raw):
    monkeypatch.setattr(presence,"answer",lambda *a,**kw:raw)
    monkeypatch.setattr(presence,"launch",lambda *a:pytest.fail("No editor expected"))
    result=ask("Draft a message to the team about Friday in Notepad")
    assert result["private"] and not result["verified"] and "1234" not in str(result)


def test_draft_origin(ask,monkeypatch):
    monkeypatch.setattr(presence,"answer",lambda *a,**kw:pytest.fail("No generation expected"))
    command="Draft a thank you note for the volunteers in Notepad"
    assert not ask(command,conversation_only=True)["verified"]
    with pytest.raises(HTTPException) as error:
        ask(command,remote=True)
    assert error.value.status_code==403

@pytest.mark.parametrize("name",["Existing.txt","../bad.txt","CON","checklist.pdf","problem:stream.txt"])
def test_named_composition_checks_before_generation(ask,monkeypatch,tmp_path,name):
    (tmp_path/"Existing.txt").write_text("original")
    monkeypatch.setattr(presence,"answer",lambda *a,**kw:pytest.fail("unexpected generation"))
    result=ask(f"Open Notepad and write a checklist for the workshop then save it as {name} to my Desktop")
    assert not result["verified"] and result["private"]
    assert (tmp_path/"Existing.txt").read_text()=="original"


def test_composition_save_race(ask,monkeypatch,tmp_path):
    def generate(body,**options):
        assert "workshop" in body.text and "Agenda.txt" not in body.text
        (tmp_path/"Agenda.txt").write_text("new file")
        return '{"items":["Test projector","Set up chairs"]}'
    monkeypatch.setattr(presence,"answer",generate)
    result=ask("Draft a checklist for the workshop in Notepad and save it as Agenda.txt on my Desktop")
    assert "already exists" in result["reply"] and not result["verified"]
    assert (tmp_path/"Agenda.txt").read_text()=="new file"

@pytest.mark.parametrize("text",["# Literal heading\n- Not a bullet\n\nவணக்கம் 🌻","  Keep   spaces\nend\n"])
def test_verbatim_docx(text):
    from backend.draft_export import word_data
    from docx import Document
    from io import BytesIO
    doc=Document(BytesIO(word_data(text)))
    assert "\n".join(p.text for p in doc.paragraphs)==text


def test_draft_changed_during_office_export(ask,monkeypatch,tmp_path):
    from backend import office_export
    from types import SimpleNamespace
    window=SimpleNamespace(current=lambda:True,target=SimpleNamespace(hwnd=1))
    monkeypatch.setattr(notepad_file,"previous_text",lambda *a:(window,"Verified text"))
    monkeypatch.setattr(office_export,"render_pdf",lambda *a:(b"data",{}))
    monkeypatch.setattr(notepad_file,"editor_matches",lambda *a:False)
    result=ask("Save it as Word and PDF on my desktop",window_ref="a"*32)
    assert not result["verified"] and "changed" in result["reply"]
    assert not list(tmp_path.glob("*.docx")) and not list(tmp_path.glob("*.pdf"))


def test_expired_export_is_local_and_never_picks(ask,monkeypatch):
    from backend import live_workbench
    monkeypatch.setattr(live_workbench,"picker",lambda *_:pytest.fail("unexpected picker"))
    command="Turn that draft into a PDF"
    key="a"*32
    for args in (dict(remote=True),dict(document="attachment")):
        with pytest.raises(HTTPException) as err:
            ask(command,window_ref=key,**args)
        assert err.value.status_code==403
    response=ask(command,window_ref=key)
    assert response["private"] and not response["verified"] and "Nothing saved" in response["reply"]


@pytest.mark.parametrize("command",["I need a checklist for tomorrow in Word",
    "Please make me a Word checklist for tomorrow","Write a checklist for tomorrow and save it as DOCX"])
def test_direct_writing(ask,monkeypatch,tmp_path,command):
    from docx import Document
    from backend import live_keyboard
    calls=[]
    def generate(body,**kwargs):
        calls.append(body.text)
        return '{"items":["Charge phone","Pack bag"]}'
    monkeypatch.setattr(presence,"answer",generate)
    monkeypatch.setattr(live_keyboard,"draft",lambda *a,**kw:pytest.fail("unexpected editor"))
    result=ask(command+" on my desktop")
    assert result["verified"] and result["private"],result
    assert len(calls)==1 and calls[0].endswith("checklist for tomorrow")
    path,=tmp_path.glob("*.docx")
    assert [p.text for p in Document(path).paragraphs]==["[ ] Charge phone","[ ] Pack bag"]


def test_partial_writing(ask,monkeypatch,tmp_path):
    from backend import office_export
    def fail(*a):
        raise office_export.ExportError("Word unavailable")
    monkeypatch.setattr(office_export,"render_pdf",fail)
    monkeypatch.setattr(presence,"answer",lambda *a,**kw:'{"draft":"Please approve my leave."}')
    result=ask("Write a polite email asking for leave on Friday and save it as Word and PDF on my Desktop")
    path,=tmp_path.glob("*.docx")
    assert not result["verified"] and str(path) in result["reply"] and "Word unavailable" in result["reply"]
    assert not list(tmp_path.glob("*.pdf"))


def test_writing_boundaries(ask,monkeypatch):
    from backend.draft_export import writing_request
    monkeypatch.setattr(presence,"answer",lambda *a,**kw:pytest.fail("unexpected generation"))
    command="Make me a Word and PDF checklist for packing"
    for args in (dict(remote=True),dict(document="untrusted"),dict(choice="chrome")):
        with pytest.raises(HTTPException) as error:
            ask(command,**args)
        assert error.value.status_code==403
    assert not ask(command,conversation_only=True)["verified"]
    assert not ask("Write a note for class and send it as PDF")["verified"]
    for s in ("How do I write a note in Word","Don't write a note in Word","Create a checklist from this page in Word"):
        assert not writing_request(s)


@pytest.mark.skipif(__import__("os").getenv("AERIS_DRAFT_TEST")!="1",reason="requires local AI and Word")
def test_direct_writing_live(ask,monkeypatch,tmp_path):
    from backend import live_projects,live_workbench
    from docx import Document
    from pypdf import PdfReader
    monkeypatch.setattr(live_projects,"ROOT",tmp_path/"Aeris")
    def unexpected(*a):
        pytest.fail("unexpected picker or editor")
    monkeypatch.setattr(live_workbench,"picker",unexpected)
    monkeypatch.setattr(presence,"launch",unexpected)
    result=ask("Create a checklist for a science exhibition and save it as Word and PDF on my desktop")
    assert result["verified"] and result["pdf_previews"] and result["pdf_token"],result["reply"]
    doc,=tmp_path.glob("*.docx")
    pdf,=tmp_path.glob("*.pdf")
    lines=[p.text for p in Document(doc).paragraphs]
    print(lines)
    assert len(lines)>1 and all(line.startswith("[ ] ") for line in lines)
    rendered="".join("".join(p.extract_text().split()) for p in PdfReader(pdf).pages)
    assert "".join("".join(lines).split()) in rendered
