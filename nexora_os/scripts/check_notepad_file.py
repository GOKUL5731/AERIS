from pathlib import Path
import tempfile,uuid,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend import presence,desktop_research,notepad_file
folder=Path(tempfile.mkdtemp(prefix="aeris-notepad-"))
desktop_research.target_dir=lambda:folder
presence.DATA=folder
turn=next(r.endpoint for r in presence.routes().routes if r.path.endswith("/turn"))
name="Aeris-"+uuid.uuid4().hex[:12]+".txt"
text="வணக்கம்  Aeris 🌻\nSecond line."
request=presence.Conversation(text=f'Open Notepad and type "{text}" and save as {name} on my desktop')
if "--compose" in sys.argv:
    request=presence.Conversation(text=f"Draft a checklist for a science exhibition in Notepad and save it as {name} on my desktop")
result=turn(request)
print(ascii(result["reply"]),flush=True)
if "--compose" in sys.argv:
    text=(folder/name).read_text("utf8")
    assert 2<=len(text.splitlines())<=8 and all(line.startswith("[ ] ") for line in text.splitlines())
assert (folder/name).read_text("utf8")==text
assert result["verified"] and result["window_ref"] and result["private"]
again=turn(request)
assert not again["verified"] and "already exists" in again["reply"]
assert (folder/name).read_text("utf8")==text
print("PASS installed Windows Notepad, verified window and overwrite protection",
      "with generated checklist" if "--compose" in sys.argv else "with multiline Unicode")

if "--export" in sys.argv:
    from docx import Document
    from pypdf import PdfReader
    from backend import live_workbench
    def no_picker(*args):
        raise AssertionError("Unexpected picker")
    live_workbench.picker=no_picker
    export=turn(presence.Conversation(text="Save it as Word and PDF on my desktop",window_ref=result["window_ref"]))
    print(ascii(export["reply"]),flush=True)
    assert export["verified"] and export["private"] and export["pdf_previews"] and export["pdf_token"]
    word,=folder.glob("*.docx")
    pdf,=folder.glob("*.pdf")
    assert "\n".join(p.text for p in Document(word).paragraphs)==text
    rendered="".join("".join(page.extract_text().split()) for page in PdfReader(pdf).pages)
    assert "".join(text.split()) in rendered if "--compose" in sys.argv else "Secondline." in rendered
    assert (folder/name).read_text("utf8")==text
    print("PASS installed Notepad to Word and PDF, content readback and preview")
