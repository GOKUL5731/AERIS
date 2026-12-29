"""Isolated Office rendering and PDF readback for the desktop dashboard."""
import base64
import hashlib
import json
from pathlib import Path
import re
import sys
from zipfile import ZipFile

from defusedxml import ElementTree


class Refused(ValueError):
    pass


def inspect_package(source):
    main = {".docx":"word/document.xml",".pptx":"ppt/presentation.xml",".xlsx":"xl/workbook.xml"}[source.suffix]
    unsafe = "This document contains active or linked content. Export a static copy without macros, embedded files or linked data."
    with ZipFile(source) as package:
        files = package.infolist()
        if (len(files)>3000 or sum(x.file_size for x in files)>96*1024**2
                or len({x.filename.lower() for x in files})!=len(files)):
            raise Refused("This Office file is too large or has conflicting entries.")
        package.getinfo(main)
        for item in files:
            name = item.filename.lower()
            if (item.flag_bits & 1 or name.startswith("/") or ".." in name.split("/") or "\\" in name
                    or any(s in name for s in ("vbaproject","activex","embeddings/","externallinks/",
                                             "connections.xml","querytables/","macrosheets/","customui/"))):
                raise Refused(unsafe)
            if not name.endswith((".xml",".rels")):
                continue
            tree = ElementTree.fromstring(package.read(item),forbid_dtd=True)
            for node in tree.iter():
                tag = node.tag.rsplit("}",1)[-1]
                if tag=="Relationship" and node.get("TargetMode","").lower()=="external":
                    if not (node.get("Type","").endswith("/hyperlink") and
                            node.get("Target","").lower().startswith(("https://","http://","mailto:"))):
                        raise Refused(unsafe)
                if "macroenabled" in node.get("ContentType","").lower() or tag in ("altChunk","object","oleObject"):
                    raise Refused(unsafe)
                if tag in ("instrText","fldSimple"):
                    field = "".join(node.itertext())+" ".join(node.attrib.values())
                    if not re.fullmatch(r"\s*(?:PAGE|NUMPAGES|TOC|HYPERLINK|PAGEREF|REF|DATE|TIME)\b.*",field,re.I):
                        raise Refused(unsafe)
                if tag in ("f","definedName","formula") and re.search(
                        r"\||(?:WEBSERVICE|RTD|CALL|EXEC|REGISTER|IMAGE|STOCKHISTORY|PY)\s*\(",node.text or "",re.I):
                    raise Refused(unsafe)


def workbook_tables(stream):
    """Read visible literal cells only. Preserve worksheet row numbers across gaps."""
    from openpyxl import load_workbook
    book=load_workbook(stream,read_only=True,data_only=False,keep_links=False)
    tables=[]
    used=0
    try:
        for sheet in book.worksheets:
            if sheet.sheet_state!="visible":
                continue
            tree=ElementTree.fromstring(book._archive.read(sheet._worksheet_path),forbid_dtd=True)
            hidden_rows=set()
            hidden_cols=set()
            for node in tree.iter():
                tag=node.tag.rsplit("}",1)[-1]
                if tag=="sheetFormatPr" and node.get("zeroHeight","0").lower() in ("1","true"):
                    raise Refused("Use a workbook with visible rows")
                if tag=="row":
                    n=int(node.get("r",0))
                    if not 1<=n<=10001:
                        raise Refused("Too many rows")
                    if node.get("hidden","0").lower() in ("1","true") or float(node.get("ht",1))==0:
                        hidden_rows.add(n)
                if tag=="col" and (node.get("hidden","0").lower() in ("1","true") or float(node.get("width",1))==0):
                    hidden_cols.update(range(max(1,int(node.get("min"))),min(64,int(node.get("max")))+1))
            if sheet.max_column is None or sheet.max_column>64 or sheet.max_row>10001:
                raise Refused("Unsupported dimensions")
            rows=[]
            for number,row in enumerate(sheet.iter_rows(max_col=sheet.max_column,max_row=sheet.max_row),1):
                if number in hidden_rows:
                    continue
                values=[]
                for col,cell in enumerate(row,1):
                    if col in hidden_cols:
                        continue
                    if cell.data_type in ("f","e"):
                        raise Refused("Use a values-only copy")
                    value="" if cell.value is None else " ".join(str(cell.value).split())
                    used+=len(value)
                    if used>120000 or len(value)>850:
                        raise Refused("Too much text")
                    values.append(value)
                if any(values):
                    rows.append([number,values])
            if rows:
                tables.append(dict(name=sheet.title,rows=rows))
        return tables
    finally:
        book.close()


def summary_text(raw,kind,*,library=False):
    """Read only package text. Do not start Office, render objects or resolve links."""
    from io import BytesIO
    if (kind not in (".docx",".pptx") and not (library and kind==".xlsx")) or len(raw)>30*1024**2:
        raise Refused("Unsupported document")
    stream=BytesIO(raw)
    stream.suffix=kind
    inspect_package(stream)
    stream.seek(0)
    if kind==".xlsx":
        return workbook_tables(stream)
    if kind==".docx":
        from docx import Document
        from docx.oxml.ns import qn
        body=Document(stream).element.body
        def paragraphs():
            for p in body.iter(qn("w:p")):
                if any(a.tag in (qn("w:del"),qn("w:moveFrom")) for a in p.iterancestors()):
                    continue
                pieces=[]
                for n in p.iter(qn("w:t"),qn("w:br"),qn("w:tab"),qn("w:cr")):
                    if next(n.iterancestors(qn("w:p")),None) is not p:
                        continue
                    if any(a.tag in (qn("w:del"),qn("w:moveFrom")) for a in n.iterancestors()):
                        continue
                    pieces.append((n.text or "") if n.tag==qn("w:t") else " ")
                yield "".join(pieces)
        parts=paragraphs()
    else:
        from pptx import Presentation
        from pptx.oxml.ns import qn
        deck=Presentation(stream)
        def slides():
            for slide in deck.slides:
                if slide.element.get("show","1").lower() in ("0","false","off"):
                    yield ""
                    continue
                yield " ".join("".join((n.text or "") if n.tag==qn("a:t") else " "
                                       for n in p.iter(qn("a:t"),qn("a:br")))
                               for p in slide.element.iter(qn("a:p")))
        parts=slides()
    lines=[]
    used=0
    for index,part in enumerate(parts,1):
        text=" ".join(part.split())
        if library:
            used+=len(text)
            if index>10000 or used>120000:
                raise Refused("Too much document text")
            lines.append(text)
            continue
        if not text:
            continue
        used+=len(text)
        if len(lines)>=2500 or used>500000:
            raise Refused("Too much document text")
        lines.append(f"[Page {index}] {text}")
    if library:
        return lines
    return {"text":"\n".join(lines),"count":len(lines)}


def export(source,output):
    from win32com.client import DispatchEx
    kind = source.suffix
    app = DispatchEx({".docx":"Word",".pptx":"PowerPoint",".xlsx":"Excel"}[kind]+".Application")
    doc = None
    expected = None
    note = ""
    try:
        if kind==".pptx":
            # PowerPoint can reuse a running session. Never quit it or change its settings.
            doc = app.Presentations.Open(str(source),True,False,False)
            expected = sum(1 for slide in doc.Slides if not slide.SlideShowTransition.Hidden)
            if expected!=doc.Slides.Count:
                note = "Hidden slides were excluded."
            doc.SaveAs(str(output),32)
        else:
            app.AutomationSecurity = 3
            app.DisplayAlerts = 0
            if kind==".docx":
                doc = app.Documents.Open(str(source),ReadOnly=True,AddToRecentFiles=False,Visible=False,
                                         ConfirmConversions=False)
                doc.Repaginate()
                expected = doc.ComputeStatistics(2)
                doc.ExportAsFixedFormat(str(output),17,IncludeDocProps=False)
            else:
                app.EnableEvents = False
                doc = app.Workbooks.Open(str(source),UpdateLinks=0,ReadOnly=True,AddToMru=False,
                                         IgnoreReadOnlyRecommended=True)
                doc.ExportAsFixedFormat(0,str(output),0,False,False)
                note = "Used Excel's visible sheets, print areas and page settings."
    finally:
        try:
            if doc is not None:
                if kind==".pptx":
                    doc.Close()
                else:
                    doc.Close(False)
        finally:
            if kind!=".pptx":
                app.Quit()
    return expected,note


def verify(output,expected):
    from PySide6.QtCore import QBuffer,QCoreApplication,QIODevice,QSizeF,Qt
    from PySide6.QtPdf import QPdfDocument
    from PySide6.QtGui import QImage,QPainter
    app = QCoreApplication.instance() or QCoreApplication([])
    document = QPdfDocument(None)
    if not output.is_file() or output.stat().st_size > 96*1024**2:
        raise Refused("The export is missing or over 96 MB.")
    document.load(str(output))
    count = document.pageCount()
    if document.status()!=QPdfDocument.Status.Ready or not 1<=count<=300 or (expected is not None and count!=expected):
        raise Refused("Couldn't verify the PDF page count. Choose a document with up to 300 printable pages.")
    previews = []
    for i in range(count):
        size = document.pagePointSize(i)
        if size.width()<=0 or size.height()<=0:
            raise Refused("A page has no printable area.")
        preview = i in (0,count-1)
        limit = 1024 if preview else 220
        image = document.render(i,size.scaled(QSizeF(limit,limit),Qt.AspectRatioMode.KeepAspectRatio).toSize())
        if image.isNull():
            raise Refused("A PDF page failed its rendering check.")
        if preview:
            # Qt PDF leaves unpainted paper transparent. JPEG discards alpha.
            paper = QImage(image.size(),QImage.Format.Format_RGB32)
            paper.fill(Qt.GlobalColor.white)
            painter = QPainter(paper)
            painter.drawImage(0,0,image)
            painter.end()
            buf = QBuffer()
            buf.open(QIODevice.OpenModeFlag.WriteOnly)
            if not paper.save(buf,"JPEG",88):
                raise Refused("Couldn't make the page preview.")
            previews.append(dict(page=i+1,image=base64.b64encode(bytes(buf.data())).decode()))
    document.close()
    return dict(pages=count,previews=previews,digest=hashlib.sha256(output.read_bytes()).hexdigest())


def main(source):
    try:
        inspect_package(source)
    except Refused:
        raise
    except Exception:
        raise Refused("Choose a valid, unencrypted DOCX, PPTX or XLSX document.")
    output = source.with_name("output.pdf")
    expected,note = export(source,output)
    return dict(verify(output,expected),note=note)


if __name__=="__main__":
    if sys.argv[1] in ("--summary","--library"):
        try:
            print(json.dumps(summary_text(sys.stdin.buffer.read(30*1024**2+1),sys.argv[2],
                                          library=sys.argv[1]=="--library")))
        except Exception:
            sys.exit(2)
        sys.exit(0)
    source = Path(sys.argv[1])
    try:
        result = main(source)
    except Refused as exc:
        result = {"error":str(exc)}
    except Exception:
        result = {"error":"Office couldn't export or verify this document. Check that the matching desktop app is installed and activated."}
    source.with_name("result.json").write_text(json.dumps(result),encoding="utf8")
