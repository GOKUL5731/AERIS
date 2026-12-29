"""Editable Office output from an already completed browser comparison."""
from datetime import datetime
from io import BytesIO
import re
import textwrap
from urllib.parse import urlsplit
from uuid import uuid4

from backend import desktop_research,live_files


def release_table(report):
    if not report.items or not all(isinstance(item,desktop_research.Release) for item in report.items):
        return []
    rows=[]
    for index,item in enumerate(report.items,1):
        tag,_,date,*_=item.excerpt.split()
        rows.append([f"[{index}] {item.title}",tag,date.rstrip("."),item.license_id,
                     "Unknown" if item.stars is None else f"{item.stars:,}"])
    return [["Project","Release","Published","SPDX","Stars"],*sorted(rows,key=lambda row:row[2],reverse=True)]


def narrative(report):
    for part in report.summary.split("\n\n"):
        if part.startswith(("Stable releases from the selected projects,","Repository comparison ·")):
            continue
        yield part


def word(report):
    from aeris_office import word as write
    from docx import Document
    stream=BytesIO()
    heading="Page summary" if len(report.items)==1 else "Comparison"
    write("# "+report.topic+"\n"+report.retrieved+"\n## "+heading,stream)
    doc=Document(stream)
    doc.sections[0].header.paragraphs[0].runs[0].text="AERIS    /    RESEARCH"
    doc.core_properties.title=report.topic
    rows=release_table(report)
    if rows:
        from docx.shared import Pt,Inches
        table=doc.add_table(rows=0,cols=5)
        table.style="Light Shading Accent 1"
        table.autofit=False
        for col,width in zip(table.columns,[1.54,1.25,1.18,1.43,1.10]):
            col.width=Inches(width)
        for row in rows:
            for cell,value in zip(table.add_row().cells,row):
                run=cell.paragraphs[0].add_run(value)
                run.font.size=Pt(10)
        doc.add_paragraph("Publication dates in UTC. Stars reflect GitHub interest. SPDX identifies the reported license.",style="Caption")
        for i,item in enumerate(report.items,1):
            if item.description:
                p=doc.add_paragraph()
                p.add_run(f"{item.title} [{i}]  ").bold=True
                p.add_run(item.description)
    for part in narrative(report) if rows else report.summary.split("\n\n"):
        doc.add_paragraph(part)
    doc.add_heading("Coverage limits",2)
    for line in report.issues:
        doc.add_paragraph(line,style="List Bullet")
    for i,item in enumerate(report.items,1):
        heading=doc.add_heading(f"[{i}] {item.title}",2)
        if i==1:
            heading.paragraph_format.page_break_before=True
        doc.add_paragraph(item.origin,style="Caption").paragraph_format.keep_with_next=True
        doc.add_paragraph(item.excerpt).paragraph_format.keep_with_next=True
        doc.add_paragraph(item.url)
    out=BytesIO()
    doc.save(out)
    return out.getvalue()


def deck(report):
    from pptx import Presentation
    from pptx.util import Inches,Pt
    from pptx.dml.color import RGBColor
    from pptx.enum.text import MSO_AUTO_SIZE
    from aeris_office import NAVY
    doc=Presentation()
    doc.slide_width,doc.slide_height=Inches(13.333),Inches(7.5)
    doc.core_properties.author="Aeris"
    doc.core_properties.title=report.topic

    def page(label,title,body,footer,notes):
        slide=doc.slides.add_slide(doc.slide_layouts[6])
        bg=slide.background.fill
        bg.solid()
        bg.fore_color.rgb=RGBColor.from_string(NAVY)
        def text(content,y,height,size,color,bold=False):
            frame=slide.shapes.add_textbox(Inches(.85),Inches(y),Inches(11.6),Inches(height)).text_frame
            frame.word_wrap=True
            frame.auto_size=MSO_AUTO_SIZE.NONE
            frame.text=content
            for p in frame.paragraphs:
                p.space_after=Pt(3)
                p.font.name="Calibri"
                p.font.size=Pt(size)
                p.font.bold=bold
                p.font.color.rgb=RGBColor.from_string(color)
        text(f"AERIS    /    {label}                                     {len(doc.slides):02}",.42,.48,14,"FFAC76",True)
        text(title,1.15,1.55,30 if len(title)<68 else 23,"FFFFFF",True)
        text(body,2.88,3.22,21 if len(body)<230 else 18,"EBF1F6")
        text(footer,6.45,.65,14,"FFA970")
        slide.notes_slide.notes_text_frame.text=notes
        return slide

    coverage="One source reviewed" if len(report.items)==1 else f"{len(report.items)} sources compared"
    page("RESEARCH",report.topic,coverage+"\n\n"+report.retrieved,
         "Full excerpts and addresses are in the source slide notes.",report.topic)
    rows=release_table(report)
    if rows:
        slide=page("COMPARISON","Stable releases by publication date","",
                   "Dates in UTC. Stars reflect GitHub interest. SPDX identifies the reported license.",report.summary)
        table=slide.shapes.add_table(len(rows),5,Inches(.85),Inches(2.22),Inches(11.6),Inches(3.82)).table
        for col,width in zip(table.columns,[2.9,2.1,2.3,2.4,1.9]):
            col.width=Inches(width)
        for r,row in enumerate(rows):
            for c,value in enumerate(row):
                cell=table.cell(r,c)
                cell.fill.solid()
                cell.fill.fore_color.rgb=RGBColor.from_string("AE431F" if not r else "233649" if r%2 else "2D4359")
                cell.text=value
                cell.margin_top=Inches(.09)
                p=cell.text_frame.paragraphs[0]
                p.font.name="Calibri"
                p.font.size=Pt(16 if len(value)<=17 else 13)
                p.font.bold=not r or not c
                p.font.color.rgb=RGBColor.from_string("FFFFFF")
        for part in narrative(report):
            if part.startswith("Changes since"):
                lines=[s.partition(" · earlier release ")[0] for s in part.splitlines()]
                page("HISTORY",lines[0],"\n".join(lines[1:]),"Earlier release links are in the slide notes.",part)
    else:
        single=len(report.items)==1
        sections=report.summary.split("\n\n") if single else [" ".join(report.summary.split())]
        for section in sections:
            for part in textwrap.wrap(section,width=375 if single else 305):
                page("SUMMARY" if single else "COMPARISON","What the page says" if single else "What the sources say",part,
                     "See the source slide for the original page." if single else
                     "Interpretation requires review. Numbers refer to the source slides.",report.summary)
    for i,item in enumerate(report.items,1):
        excerpt=textwrap.shorten(item.description if rows and item.description else item.excerpt,width=284,placeholder="…")
        page(f"SOURCE  {i}",f"[{i}] "+textwrap.shorten(item.title,width=95,placeholder="…"),
             excerpt if excerpt!="…" else item.excerpt[:265]+"…",
             textwrap.shorten(item.origin+"  /  "+urlsplit(item.url).hostname,width=88,placeholder="…"),
             item.title+"\n"+item.url+"\n\n"+item.excerpt)
    limits="\n".join(report.issues)
    if rows:
        limits="GitHub stable releases only. Publication dates and stars do not establish performance or suitability.\n"+limits
    for part in textwrap.wrap(limits or "Only the listed sources were compared.",width=300):
        page("METHOD","Coverage limits",part,report.retrieved,limits)
    out=BytesIO()
    doc.save(out)
    return out.getvalue()


def verified(data,fmt,report):
    expected=release_table(report)
    if fmt=="docx":
        from docx import Document
        doc=Document(BytesIO(data))
        contents="\n".join(p.text for p in doc.paragraphs)
        tables=doc.tables
    else:
        from pptx import Presentation
        slides=Presentation(BytesIO(data)).slides
        if len(slides)<len(report.items)+3:
            return False
        contents="\n".join(s.notes_slide.notes_text_frame.text for s in slides)
        tables=[shape.table for slide in slides for shape in slide.shapes if shape.has_table]
    if expected and (len(tables)!=1 or [[cell.text for cell in row.cells] for row in tables[0].rows]!=expected):
        return False
    parts=narrative(report) if expected and fmt=="docx" else report.summary.split("\n\n")
    return (report.topic in contents and all(p in contents for p in parts) and
            all(i.url in contents and i.excerpt in contents for i in report.items))


class DestinationUnavailable(str):
    """The file was never opened. Retrying cannot duplicate a saved document."""


class SavedExport(str):
    """A verified file with optional local PDF preview metadata."""


class RecoveredExport(SavedExport):
    """Verified in the alternate location after Desktop creation failed."""


def export(report,fmt,stop,signal,*,destination="desktop"):
    from zipfile import BadZipFile
    from backend import office_export
    from backend.office_export import exports_folder
    if fmt not in {"docx","pptx","pdf"}:
        return False,"Choose Word, PDF or PowerPoint."
    count=str(len(report.items))
    try:
        stop()
        signal("document",count)
        source_fmt="docx" if fmt=="pdf" else fmt
        data=(word if source_fmt=="docx" else deck)(report)
        if not verified(data,source_fmt,report):
            return False,"The document did not contain all the source evidence. Nothing saved."
        if fmt=="pdf":
            stop()
            data,details=office_export.render_pdf(data,"docx",stop,signal)
    except office_export.ExportError as error:
        return False,f"PDF conversion failed. {error}"
    except (ValueError,OSError,ImportError,BadZipFile,KeyError):
        return False,"I couldn't build and verify the Office document. Nothing saved."
    import pywintypes
    stem=re.sub(r"[^\w -]","",report.topic)[:52].strip()
    locations=("desktop","exports") if destination=="auto" else (destination,)
    for location in locations:
        stop()
        try:
            folder=desktop_research.target_dir() if location=="desktop" else exports_folder()
            live_files.folder(folder)
            path=folder/f"Aeris {stem} {datetime.now():%Y-%m-%d} {uuid4().hex[:8]}.{fmt}"
            signal("saving",count)
            stop()
            stream=path.open("xb")
        except (OSError,ValueError,pywintypes.error):
            continue
        # Once creation succeeds, never retry an uncertain write in another folder.
        try:
            with stream:
                if stream.write(data)!=len(data):
                    raise OSError("Short write")
            signal("verification",count)
            if live_files.regular(path)[2]!=len(data) or path.read_bytes()!=data:
                raise OSError("Readback mismatch")
        except (OSError,ValueError):
            return False,f"I couldn't verify the saved file. Check {path} before retrying."
        saved=SavedExport(f"Saved and verified {path}")
        if location=="exports" and destination=="auto":
            saved=RecoveredExport(f"The Desktop was unavailable. Saved and verified {path}")
        if fmt=="pdf":
            saved.pdf_token=office_export.register_pdf(path,data,details)
            saved.pdf_previews=details["previews"]
        return True,saved
    label={"desktop":"the Desktop","exports":"Aeris Exports","auto":"the Desktop or Aeris Exports"}[destination]
    return False,DestinationUnavailable(f"I couldn't create a file in {label}.")
