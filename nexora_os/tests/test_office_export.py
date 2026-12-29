from pathlib import Path
from zipfile import ZipFile
import base64
import io
import os

import pytest
from fastapi import HTTPException
from backend import live_projects,live_workbench,office_export,presence
from backend.office_worker import inspect_package,Refused


def ask(text,remote=False,**opts):
    route=next(r for r in presence.routes(remote=remote).routes if r.path.endswith("/turn"))
    return route.endpoint(presence.Conversation(text=text,**opts))


@pytest.fixture
def local(tmp_path,monkeypatch):
    monkeypatch.setattr(live_projects,"ROOT",tmp_path/"saved")
    monkeypatch.setattr(presence,"DATA",tmp_path/"data")
    monkeypatch.setattr(live_workbench,"picker",lambda mode:tmp_path/("Example."+mode))
    return tmp_path


def sample(path):
    if path.suffix==".docx":
        from docx import Document
        doc=Document()
        doc.add_heading("Sales overview",0)
        doc.add_page_break()
        doc.add_paragraph("Verified orders")
        doc.save(path)
    elif path.suffix==".pptx":
        from pptx import Presentation
        deck=Presentation()
        for title in ["Sales overview","Verified orders"]:
            deck.slides.add_slide(deck.slide_layouts[0]).shapes.title.text=title
        deck.save(path)
    else:
        from openpyxl import Workbook
        book=Workbook()
        book.active.append(["Sales overview"])
        book.create_sheet("Orders").append(["Verified orders"])
        tab=book.create_sheet("Private")
        tab.append(["Internal data"])
        tab.sheet_state="hidden"
        book.save(path)


@pytest.mark.skipif(not os.environ.get("AERIS_OFFICE_TEST"),reason="requires installed desktop Office")
@pytest.mark.parametrize("message,ext",[("Kai, convert my Word document to PDF.","docx"),
                                        ("Export my PowerPoint to PDF","pptx"),
                                        ("Save my Excel workbook as PDF","xlsx")])
def test_native(local,message,ext):
    from pypdf import PdfReader
    from PIL import Image
    path=local/("Example."+ext)
    sample(path)
    before=path.read_bytes()
    result=ask(message)
    assert result["verified"] and result["private"],result["reply"]
    saved,=(live_projects.ROOT/"Exports").glob("*.pdf")
    assert str(saved) in result["reply"] and path.read_bytes()==before
    pages=PdfReader(str(saved)).pages
    assert len(pages)==2
    for i,phrase in enumerate(["Sales overview","Verified orders"]):
        text="".join(pages[i].extract_text().split())
        assert phrase.replace(" ","") in text and "Internaldata" not in text,text
        preview=result["pdf_previews"][i]
        assert preview["page"]==i+1
        image=Image.open(io.BytesIO(base64.b64decode(preview["image"])))
        assert image.convert("L").getextrema()[0]<170 and max(image.size)==1024
        assert min(image.getpixel((0,0)))>245
        assert sum(image.convert("L").histogram()[245:])>image.width*image.height*.75


def test_reject(local,monkeypatch):
    text="Convert my Word document to PDF"
    with pytest.raises(HTTPException) as err:
        ask(text,remote=True)
    assert err.value.status_code==403
    assert not ask(text,document="untrusted")["verified"]
    (local/"Example.docx").write_bytes(b"broken")
    assert "unencrypted" in ask(text)["reply"]
    monkeypatch.setattr(live_workbench,"picker",lambda _:None)
    assert "cancelled" in ask(text)["reply"]
    assert not live_projects.ROOT.exists()


@pytest.mark.parametrize("name,data",[("word/vbaProject.bin",""),
    ("word/_rels/document.xml.rels",'<Relationship TargetMode="External" Target="file:///a"/>'),
    ("word/f.xml","<instrText>DDEAUTO</instrText>")])
def test_unsafe(local,name,data):
    path=local/"bad.docx"
    with ZipFile(path,"w") as z:
        z.writestr("word/document.xml","<document/>")
        z.writestr(name,data)
    with pytest.raises(Refused):
        inspect_package(path)


def test_parse():
    assert office_export.parse("Convert this file to PDF")=="office"
    assert office_export.parse("Word to PDF")=="docx"
    assert not office_export.parse("convert my file to pdf and email it")
    assert not office_export.parse("summarize my PDF")


def test_open_verifies_file_again(local,monkeypatch):
    import hashlib
    saved=live_projects.ROOT/"Exports"/"example.pdf"
    saved.parent.mkdir(parents=True)
    saved.write_bytes(b"data")
    token="b"*32
    monkeypatch.setattr(office_export,"_exports",{token:(saved,4,hashlib.sha256(b"data").hexdigest())})
    opened=[]
    monkeypatch.setattr(os,"startfile",opened.append)
    assert ask("Open my last converted PDF")["dispatched"]
    assert not ask("Open exported PDF #"+("a"*32)).get("dispatched")
    saved.write_bytes(b"edit")
    assert "Nothing opened" in ask("Open exported PDF #"+token)["reply"]
    assert opened==[str(saved)]


def test_protected(local):
    file=local/"Example.docx"
    file.write_bytes(b"untrusted")
    Path(str(file)+":Zone.Identifier").write_text("[ZoneTransfer]\nZoneId=3")
    assert "protected view" in ask("Export Word to PDF")["reply"]
    assert not live_projects.ROOT.exists()
