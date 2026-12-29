"""Produce native Office summaries from the same verified table snapshot."""
from dataclasses import dataclass
import csv
import zipfile
from decimal import Decimal, InvalidOperation, localcontext
from io import BytesIO
import re
import uuid

from backend import live_data, live_workbench, office_export, table_questions


def parse(text, ref):
    text=" ".join(text.casefold().split()).rstrip(".!?")
    text=re.sub(r"^(?:(?:can|could|would) you )?(?:please )?", "", text)
    source=r"(?:(?:this|my|the|that|a|an|another|selected) )?(?:excel(?: file| sheet| workbook)?|spreadsheet|workbook|csv(?: file)?|dataset|table)"
    if ref:
        source=rf"(?:{source}|it|this|these results|this data)"
    word=r"(?:an? )?(?:word(?: document| report)?|docx|report)"
    slides=r"(?:an? )?(?:powerpoint(?: deck| presentation| slides)?|presentation|pptx?|slides|slide deck)"
    formats=rf"(?:{word}(?: and {slides})?|{slides}(?: and {word})?)"
    create=r"(?:make|prepare|create|generate|build|export|give me|write)"
    for pattern in (
        rf"(?:analy[sz]e|summari[sz]e|review) ({source}) (?:and (?:then )?{create}|in|as|into) ({formats})",
        rf"(?:convert|turn|export) ({source}) (?:to|into|as) ({formats})",
        rf"{create} ({formats}) (?:from|for|on|using|based on|of) ({source})",
        rf"{create} ({formats})" if ref else r"(?!)",
    ):
        match=re.fullmatch(pattern,text)
        if not match:
            continue
        parts=match.groups()
        fmt=next(s for s in parts if re.fullmatch(formats,s))
        origin=next((s for s in parts if s!=fmt),"")
        if not ref and fmt in ("report","a report"):
            return  # Keep the existing HTML report and table Q&A.
        use_ref=bool(ref and not re.search(r"\b(?:another|selected|csv|dataset)\b",origin))
        return ("brief",use_ref,bool(re.search(r"\b(?:word|docx|report)\b",fmt)),
                bool(re.search(r"\b(?:powerpoint|pptx?|presentation|slides|deck)\b",fmt)))


@dataclass
class Profile:
    name: str
    count: int
    repeats: int
    fields: list
    warnings: list
    breakdown: tuple | None


def display(number):
    return f"{number:,.2f}" if number==0 or abs(number)>=Decimal(".01") and abs(number)<10**11 else f"{number:.4E}"


def clean(name):
    return " ".join("".join(c for c in name if c.isprintable()).split())[:60] or "Unnamed"


def profile(sheet,stop):
    fields=[]
    warnings=[]
    measures=[]
    groups=[]
    if sheet.formulas:
        warnings.append(f"{sheet.formulas} formula cells use saved results. {len(sheet.uncached)} have no cached result.")
    if sheet.errors:
        warnings.append(f"{len(sheet.errors)} Excel errors count as missing.")
    for i,name in enumerate(sheet.columns):
        stop()
        cells=[row[i] for row in sheet.rows if row[i]!=""]
        if (len(cells)==len(sheet.rows) and 2<=len(set(cells))<=6
                and re.search(r"\b(?:service|category|region|department|team|type|product|channel|status|branch|item)\b",name,re.I)
                and all(len(c)<=32 and c.isprintable() for c in cells)):
            groups.append((int("status" in name.lower()),i))
        stats=f"{len(set(cells)):,} distinct"
        if not cells:
            stats="No values"
        elif not re.search(r"\b(?:ids?|isbn|postal|zip|phone|code|sku|serial|year|account|reference)\b",name,re.I):
            try:
                numbers=[]
                for value in cells:
                    if not re.fullmatch(r"[-+]?(?:0|[1-9]\d{0,14})(?:\.\d{1,10})?",value):
                        raise InvalidOperation
                    numbers.append(Decimal(value))
                with localcontext() as ctx:
                    ctx.prec=40
                    total=sum(numbers)
                    stats=f"Sum {display(total)}   /   Mean {display(total/len(numbers))}"
                    if (len(numbers)==len(sheet.rows) and min(numbers)>=0 and total>0
                            and re.search(r"\b(?:amount|revenue|sales|total|quantity|units|cost|hours)\b",name,re.I)
                            and not re.search(r"\b(?:unit price|unit cost|average|rate|per|percent)\b",name,re.I)):
                        measures.append((int(not re.search(r"\b(?:amount|revenue|sales|total)\b",name,re.I)),i,numbers))
            except InvalidOperation:
                pass
        fields.append((clean(name),len(cells),stats))
    breakdown=None
    if groups and measures:
        _,g=min(groups)
        _,m,values=min(measures)
        by_group={}
        for row,v in zip(sheet.rows,values):
            by_group[row[g]]=by_group.get(row[g],0)+v
        if g!=m and len(set(k.casefold() for k in by_group))==len(by_group):
            pairs=sorted(by_group.items(),key=lambda x:-x[1])
            breakdown=(fields[m][0]+" by "+fields[g][0],pairs,sum(values))
    return Profile(clean(sheet.name),len(sheet.rows),len(sheet.rows)-len(set(sheet.rows)),fields,warnings,breakdown)


def collect(ref, stop):
    from backend import workbook_register
    if ref:
        record=workbook_register.current(ref)
        layout=record.layout
        if not layout or not layout.rows:
            raise ValueError("There are no saved entries to analyze. Add rows first or say Create a Word report from another workbook.")
        rows=[]
        for row in layout.rows:
            if layout.calculation:
                _,a,b=layout.calculation
                product=None if row[a] is None or row[b] is None else Decimal(str(row[a]))*Decimal(str(row[b]))
                row=row+(product,)
            rows.append(row)
        sheet=live_data.read_sheet([layout.columns+layout.calculation[:1],*rows],stop,layout.title)
        sheet.positions=[i+3 for i in sheet.positions]  # Register headings are on Excel row 4.
        return [profile(sheet,stop)],[],lambda:workbook_register.current(ref),(record.path,record.digest,sheet,ref)
    path=live_workbench.picker("table")
    if not path:
        raise ValueError("Selection cancelled. Nothing exported.")
    if path.suffix.casefold() not in (".xlsx",".csv",".tsv"):
        raise ValueError("Choose an XLSX, CSV or TSV table.")
    digest=table_questions.signature(path)
    def check():
        if table_questions.signature(path)!=digest:
            raise ValueError("The table changed during analysis. Select the current file and retry.")
    profiles=[]
    try:
        hidden,omitted=live_data.visit_tables(path,stop,lambda sheet:profiles.append(profile(sheet,stop)))
    except (csv.Error,zipfile.BadZipFile,UnicodeError,KeyError) as exc:
        raise ValueError("I couldn't read the table. Choose a valid XLSX or UTF-8 delimited file.") from exc
    check()
    if not profiles:
        raise ValueError("No usable visible tables. Choose a table with unique headers and data rows.")
    notes=[f"Skipped {clean(name)}. {reason}" for name,reason in omitted]
    if hidden:
        notes.append(f"{hidden} hidden sheets excluded.")
    return profiles,notes,check,(path,digest)


def headline(p):
    blanks=sum(p.count-n for _,n,_ in p.fields)
    return "   /   ".join(f"{n:,} {label}"+("" if n==1 else "s") for n,label in (
        (p.count,"row"),(len(p.fields),"field"),(blanks,"missing value"),(p.repeats,"repeated row")))


def insight(p):
    gaps=sorted(((p.count-n,k) for k,n,_ in p.fields if n<p.count),reverse=True)
    note="Every field has a value in each row."
    if gaps:
        note="Missing entries in "+", ".join(f"{k} ({n:,})" for n,k in gaps[:3])+"."
        if len(note)>100 or len(gaps)>3:
            note=f"{len(gaps)} fields have missing entries. Check the least complete fields first."
    return note+(" Check repeated rows before relying on totals." if p.repeats else "")


def finding(p):
    title,pairs,total=p.breakdown
    first,n=pairs[0]
    return f"{first} accounts for {display(n)} of {display(total)} ({n/total:.1%})."


def word(profiles,notes,stop):
    from docx import Document
    from docx.shared import Pt, RGBColor, Inches
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    doc=Document()
    doc.core_properties.author="Aeris"
    section=doc.sections[0]
    section.left_margin=section.right_margin=Inches(.75)
    section.top_margin=section.bottom_margin=Inches(.75)
    section.footer.paragraphs[0].text="AERIS    /    Workbook analysis"
    for idx,p in enumerate(profiles):
        stop()
        if idx:
            doc.add_page_break()
        doc.add_heading(p.name,0)
        doc.add_paragraph(headline(p)).runs[0].bold=True
        doc.add_paragraph(insight(p))
        table=doc.add_table(rows=0,cols=3)
        table.autofit=False
        for column,width in zip(table.columns,[2.0,1.1,3.9]):
            column.width=Inches(width)
        rows=[("Column","Filled","Saved values")]+[(k,f"{n/p.count:.1%}",v) for k,n,v in p.fields]
        for i,values in enumerate(rows):
            row=table.add_row()
            props=row._tr.get_or_add_trPr()
            props.append(OxmlElement("w:cantSplit"))
            if i==0:
                props.append(OxmlElement("w:tblHeader"))
            for cell,value in zip(row.cells,values):
                shade=OxmlElement("w:shd")
                shade.set(qn("w:fill"),"17344A" if not i else "E4F3F0" if i%2 else "F2F6F9")
                cell._tc.get_or_add_tcPr().append(shade)
                para=cell.paragraphs[0]
                para.paragraph_format.space_before=para.paragraph_format.space_after=Pt(5)
                run=para.add_run(value)
                run.font.size=Pt(10)
                run.bold=not i
                run.font.color.rgb=RGBColor.from_string("FFFFFF" if not i else "15394A")
        doc.add_paragraph("Sums and means use populated numeric cells, including repeated rows. Missing values are excluded.",style="Caption")
        if p.breakdown:
            title,pairs,total=p.breakdown
            doc.add_heading(title,2)
            doc.add_paragraph(finding(p))
            for label,v in pairs:
                line=doc.add_paragraph()
                line.paragraph_format.space_after=Pt(4)
                line.add_run(label+"    ").bold=True
                line.add_run(f"{display(v)}    ({v/total:.1%})")
        for line in p.warnings:
            doc.add_paragraph(line)
    for line in notes:
        doc.add_paragraph(line)
    stream=BytesIO()
    doc.save(stream)
    data=stream.getvalue()
    saved=Document(BytesIO(data))
    if len(saved.tables)!=len(profiles) or any(len(t.rows)!=len(p.fields)+1 or
            any(tuple(c.text for c in row.cells)!=(name,f"{n/p.count:.1%}",value)
                for row,(name,n,value) in zip(t.rows[1:],p.fields)) for t,p in zip(saved.tables,profiles)):
        raise ValueError("The saved Word tables did not match the analysis.")
    return data


def slides(profiles,notes,stop):
    from pptx import Presentation
    from pptx.util import Inches,Pt
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.dml.color import RGBColor
    deck=Presentation()
    deck.slide_width,deck.slide_height=Inches(13.333),Inches(7.5)
    deck.core_properties.author="Aeris"
    color=RGBColor.from_string
    expected=[]
    for p in profiles:
        for start in range(0,len(p.fields),6):
            stop()
            slide=deck.slides.add_slide(deck.slide_layouts[6])
            bg=slide.background.fill
            bg.solid()
            bg.fore_color.rgb=color("F5F8FA")
            def text(x,y,w,h,value,size,ink="183449",bold=False):
                frame=slide.shapes.add_textbox(Inches(x),Inches(y),Inches(w),Inches(h)).text_frame
                frame.word_wrap=True
                frame.margin_left=frame.margin_right=frame.margin_top=frame.margin_bottom=0
                run=frame.paragraphs[0].add_run()
                run.text=value
                run.font.name="Calibri"
                run.font.size=Pt(size)
                run.font.bold=bold
                run.font.color.rgb=color(ink)
                expected.append(value)
            def bar(x,y,w,ink):
                obj=slide.shapes.add_shape(MSO_SHAPE.RECTANGLE,Inches(x),Inches(y),Inches(w),Inches(.14))
                obj.fill.solid()
                obj.fill.fore_color.rgb=color(ink)
                obj.line.fill.background()
            text(.66,.32,11,.3,f"AERIS     /     WORKBOOK ANALYSIS                                     {len(deck.slides):02}",13,"15736C",True)
            text(.64,.77,12,.6,p.name,26 if len(p.name)<45 else 20,bold=True)
            text(.66,1.42,12,.36,headline(p),17)
            for x,title in [(.66,"FIELD"),(4.05,"COMPLETENESS"),(7.82,"SAVED VALUES")]:
                text(x,2.06,4,.26,title,12,"15736C",True)
            for i,(name,n,stats) in enumerate(p.fields[start:start+6]):
                y=2.55+i*.58
                text(.66,y,3.2,.52,name if len(name)<=29 else name[:28]+"…",14 if len(name)<21 else 12,bold=True)
                bar(4.05,y+.09,2.32,"D8E3E9")
                if n:
                    bar(4.05,y+.09,2.32*n/p.count,"15736C" if n==p.count else "CC673B")
                text(6.56,y,1.2,.38,f"{n/p.count:.1%}",14)
                text(7.82,y,4.95,.51,stats,14 if len(stats)<41 else 12)
            text(.66,6.16,12,.62,insight(p),15,bold=True)
            note="Metrics exclude blanks and include repeated rows."
            if p.warnings or notes:
                note+=" See slide notes for data limitations."
            text(.66,6.96,12,.3,note,12,"445E6D")
            slide.notes_slide.notes_text_frame.text="\n".join([p.name,*[f"{k} · {n} populated · {s}" for k,n,s in p.fields[start:start+6]],*p.warnings,*notes])
        if p.breakdown:
            title,pairs,total=p.breakdown
            slide=deck.slides.add_slide(deck.slide_layouts[6])
            bg=slide.background.fill
            bg.solid()
            bg.fore_color.rgb=color("F5F8FA")
            text(.66,.32,11,.3,f"AERIS     /     GROUP TOTALS                                     {len(deck.slides):02}",13,"15736C",True)
            text(.64,.77,12,.85,title,24 if len(title)<50 else 17,bold=True)
            text(.66,1.67,12,.6,finding(p),17)
            for i,(label,v) in enumerate(pairs):
                y=2.55+.62*i
                text(.66,y,3.3,.55,label,14 if len(label)<21 else 12,bold=True)
                bar(4.05,y+.09,5.05,"D8E3E9")
                if v:
                    bar(4.05,y+.09,5.05*float(v/pairs[0][1]),"15736C" if not i else "6395A6")
                text(9.44,y,3.45,.48,f"{display(v)}   ({v/total:.1%})",14)
            text(.66,6.84,12,.5,p.name+"   /   Totals include repeated rows.",12,"445E6D")
    stream=BytesIO()
    deck.save(stream)
    data=stream.getvalue()
    saved=Presentation(BytesIO(data))
    if [shape.text for s in saved.slides for shape in s.shapes if shape.has_text_frame and shape.text]!=expected:
        raise ValueError("The saved slides did not match the analysis.")
    return data


def run(action,ref,stop,signal):
    _,use_ref,want_word,want_slides=action
    stop()
    signal("document")
    table_questions.forget()
    profiles,notes,check,selection=collect(ref if use_ref else "",stop)
    if sum(len(p.fields) for p in profiles)>256:
        raise ValueError("Choose a smaller set of tables with up to 256 fields overall.")
    outputs={}
    if want_word:
        outputs["docx"]=word(profiles,notes,stop)
    if want_slides:
        outputs["pptx"]=slides(profiles,notes,stop)
    stop()
    check()
    signal("saving")
    folder=office_export.exports_folder()
    stem="Analysis-"+uuid.uuid4().hex[:10]
    paths=[]
    for ext,data in outputs.items():
        path=folder/(stem+"."+ext)
        try:
            with path.open("xb") as stream:
                stream.write(data)
            if path.read_bytes()!=data:
                raise OSError
        except OSError as exc:
            raise ValueError("Couldn't verify "+path.name+(". Already verified\n"+"\n".join(paths) if paths else ".")) from exc
        paths.append(str(path))
    summary="Verified "+" and ".join("a Word report" if f=="docx" else "a PowerPoint presentation" for f in outputs)+"."
    highlights=[p.name+" · "+headline(p)+"\n"+insight(p)+("\n"+p.breakdown[0]+". "+finding(p) if p.breakdown else "") for p in profiles[:3]]
    if len(profiles)>3:
        highlights.append(f"{len(profiles)-3} more tables in the export.")
    if notes or any(p.warnings for p in profiles):
        highlights.append("Check the data limitations in the report or slide notes.")
    table_questions.bind(*selection)
    return dict(verified=True,spoken_summary=summary+" "+insight(profiles[0]),workbook_ref=ref if use_ref else "",
                table=table_questions.controls(),
                reply="\n".join([summary,*highlights,"Ask about these figures for the next 30 minutes.",*paths]))

