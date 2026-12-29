"""Local Excel planning and immutable revisions of files created in this session."""
from dataclasses import dataclass, replace
from datetime import datetime
from io import BytesIO
from pathlib import Path
import hashlib
import json
import os
import re
import uuid

from fastapi import HTTPException
from backend import live_files, live_projects, live_workbench, office_export, workbook_history


@dataclass(frozen=True)
class Layout:
    title: str
    columns: tuple
    rows: tuple = ()
    calculation: tuple = ()


@dataclass(frozen=True)
class Receipt:
    path: Path
    digest: bytes
    layout: Layout | None
    group: str


_receipts = {}
LABEL = r"[^\W_][\w -]{0,34}"
FORMAT = r"(?:excel(?: (?:sheet|file|workbook|spreadsheet))?|spreadsheet|workbook|xlsx(?: file)?)"


def cache(record):
    ref = uuid.uuid4().hex
    _receipts[ref] = record
    while len(_receipts)>32:
        del _receipts[next(iter(_receipts))]
    return ref


def has_rows(ref):
    record=_receipts.get(ref)
    return bool(record and record.layout and record.layout.rows)


def remember(path, digest, layout=None, group=None):
    record=Receipt(path,digest,layout,group or path.stem[-10:])
    return cache(record),workbook_history.remember(record)


def current(ref):
    record = _receipts.get(ref)
    if not record:
        raise ValueError("Say List my workbooks to resume a saved workbook.")
    verified_bytes(record)
    return record


def verified_bytes(record):
    path = record.path
    live_files.folder(path.parent)
    if (path.parent != live_projects.ROOT/"Exports" or not path.is_file() or live_workbench.reparse(path)
            or path.stat().st_nlink != 1 or path.stat().st_size > 4*1024**2):
        raise ValueError("The original workbook is missing or unavailable. No other version was selected.")
    data=path.read_bytes()
    if hashlib.sha256(data).digest() != record.digest:
        raise ValueError("The workbook changed outside Aeris. I left your edits intact and stopped.")
    return data


def parse(text, ref):
    text = re.sub(r"^(?:(?:can|could|would) you )?(?:please )?", "", " ".join(text.split()).rstrip(".!?"), flags=re.I)
    from backend import workbook_brief
    if brief:=workbook_brief.parse(text,ref):
        return brief
    history=workbook_history.parse(text)
    if history:
        return history
    if ref and re.fullmatch(r"(?:list|show)(?: me)? (?:this |my |the )?workbook versions",text,re.I):
        return ("versions",)
    if ref:
        if re.fullmatch(r"(?:open|show) (?:it|(?:this|that|the) (?:workbook|spreadsheet|excel file))(?: in excel)?", text, re.I):
            return ("open",)
        for action, pattern in (
            ("row", r"(?:add|insert|append) (?:a |another |one )?(?:new )?row(?: with|:)? (.+)"),
            ("edit", rf"(?:change|set|update) (?:the )?({LABEL}?) (?:in|on|for) (entry|row) (last|[1-9]\d{{0,3}}) to (.+)"),
            ("rename", rf"rename (?:the )?(?:column )?({LABEL}?) (?:column )?to ({LABEL})"),
            ("formula", rf"add (?:a )?({LABEL}?) column (?:that )?(?:multiplying|multiplies|equal to) ({LABEL}?) (?:by|times|and) ({LABEL})"),
            ("columns", r"add (?:a |an )?(?:new )?columns?(?: called| named| for|:)? (.+)"),
            ("columns", rf"add (?:a |an )?({LABEL}) column"),
        ):
            match = re.fullmatch(pattern, text, re.I)
            if match:
                return (action,*match.groups())
        from backend import workbook_fields
        if named:=workbook_fields.parse(text):
            return named
    if not re.search(r"\b"+FORMAT+r"\b",text,re.I):
        return
    match = re.fullmatch(r"(?:make|prepare|build|create|generate|set up|i need|i want)(?: me)? (?:an? |my )?(.+)",text,re.I)
    if not match or re.search(r"\b(?:not|without|except|from|using|then|existing|upload|send|import|convert|export|website|pdf|macro|password)\b",text,re.I):
        return
    parts = re.split(r" (?:with|including) (?:columns?(?: for| named| called)?[: ]+)?",match[1],maxsplit=1,flags=re.I)
    topic = re.fullmatch(rf"(?:{FORMAT} (?:to (?:track|manage|record) |for (?:tracking )?)?(.+)|(.+?) (?:in |as an? )?{FORMAT})",parts[0],re.I)
    if len(parts)>1 and re.fullmatch(FORMAT,parts[0],re.I):
        return ("create","Register",parts[1])
    if not topic or re.search(r"\b(?:and (?:send|share|open|delete|email|post|save|print)|instead|don't)\b",text,re.I):
        return
    title = re.sub(r"^(?:my |an? )?", "", topic[1] or topic[2],flags=re.I)
    if not re.fullmatch(r"[^\W_][\w -]{1,69}",title):
        return
    return ("create",title[:1].upper()+title[1:],parts[1] if len(parts)>1 else "")


def validate(names):
    if (not 2<=len(names)<=16 or len(set(n.casefold() for n in names))!=len(names)
            or any(not re.fullmatch(LABEL,n) for n in names)):
        raise ValueError("Use 2 to 16 different column names, each up to 35 letters, spaces, digits or hyphens.")
    return tuple(names)


def labels(raw):
    return tuple(s.strip() for s in re.split(r",\s*(?:and )?|\s+and\s+",raw,flags=re.I))


def design(title):
    from backend.presence import Conversation, answer
    schema={"type":"object","properties":{"columns":{"type":"array","minItems":3,"maxItems":8,
            "items":{"type":"string"}}},"required":["columns"],"additionalProperties":False}
    prompt=("Design a practical blank Excel register for the user's subject. Return 4 to 7 short, distinct "
            "column headers. Include identifiers, dates and useful fields appropriate for the subject. "
            "No data, formulas, descriptions or numbering. Use letters, digits and spaces.")
    try:
        result=json.loads(answer(Conversation(text=title),control_plan=(prompt,schema)))
        fields=result["columns"]
        if isinstance(fields,list) and all(isinstance(n,str) for n in fields):
            return validate(tuple(n.strip() for n in fields))
    except HTTPException as exc:
        if exc.status_code not in (429,503):
            raise
    except (ValueError,KeyError,TypeError):
        pass
    raise ValueError("Which columns do you want? Try Create an equipment spreadsheet with Item, Quantity and Price.")


def value(cell):
    raw=cell.strip()
    if not raw or len(raw)>120 or not raw.isprintable():
        raise ValueError("Each entry needs 1 to 120 printable characters.")
    if re.fullmatch(r"-?(?:0|[1-9]\d{0,11})(?:\.\d{1,2})?",raw):
        return float(raw)
    if re.fullmatch(r"\d{4}-\d\d-\d\d",raw):
        try:
            return datetime.strptime(raw,"%Y-%m-%d")
        except ValueError:
            raise ValueError("Use a valid calendar date in YYYY-MM-DD format.") from None
    return raw


def revise(layout, change):
    fields=layout.columns
    if change[0]=="columns":
        extra=labels(change[1])
        return replace(layout,columns=validate(fields+extra+layout.calculation[:1])[:len(fields)+len(extra)],
                       rows=tuple(row+(None,)*len(extra) for row in layout.rows))
    if change[0] in ("edit","rename"):
        lookup={n.casefold():i for i,n in enumerate(fields)}
        col=lookup.get(change[1].casefold())
        if col is None:
            raise ValueError("Choose an input column from "+", ".join(fields)+".")
        if change[0]=="rename":
            names=fields[:col]+(change[2],)+fields[col+1:]
            validate(names+layout.calculation[:1])
            return replace(layout,columns=names)
        _,_,unit,index,raw=change
        idx=len(layout.rows)-1 if index.lower()=="last" else int(index)-(5 if unit.lower()=="row" else 1)
        if not 0<=idx<len(layout.rows):
            raise ValueError("Choose a saved entry. Entry 1 is Excel row 5.")
        row=layout.rows[idx]
        updated=row[:col]+(value(raw),)+row[col+1:]
        layout=replace(layout,rows=layout.rows[:idx]+(updated,)+layout.rows[idx+1:])
    elif change[0]=="formula":
        lookup={n.casefold():i for i,n in enumerate(fields)}
        name,a,b=change[1:]
        if layout.calculation or not {a.casefold(),b.casefold()}<=lookup.keys():
            raise ValueError("Choose two existing fields for one calculated column. Use their exact headers.")
        validate(fields+(name,))
        layout=replace(layout,calculation=(name,lookup[a.casefold()],lookup[b.casefold()]))
    else:
        cells=tuple(value(c) for c in change[1].split(","))
        if len(cells)!=len(fields):
            raise ValueError("Enter one comma-separated value for each column in order. "+", ".join(fields))
        if len(layout.rows)>=1000:
            raise ValueError("This register has reached 1,000 entries.")
        layout=replace(layout,rows=layout.rows+(cells,))
    if layout.calculation:
        _,a,b=layout.calculation
        if any(any(row[i] is not None and not isinstance(row[i],float) for i in (a,b)) for row in layout.rows):
            raise ValueError("Both inputs for the calculated column need to be numbers.")
    return layout


def publish(layout, stop):
    import xlsxwriter
    import openpyxl
    from xlsxwriter.utility import xl_col_to_name
    stream=BytesIO()
    headers=layout.columns+layout.calculation[:1]
    last=len(headers)-1
    with xlsxwriter.Workbook(stream, {"in_memory":True,"strings_to_formulas":False,"strings_to_urls":False}) as book:
        sheet=book.add_worksheet("Register")
        sheet.hide_gridlines(2)
        sheet.freeze_panes(4,1)
        sheet.set_tab_color("#15736C")
        sheet.set_default_row(22)
        sheet.set_landscape()
        sheet.fit_to_pages(1,0)
        sheet.repeat_rows(0,3)
        heading=book.add_format({"font_size":17,"bold":True,"bg_color":"#152C40","font_color":"white",
                                 "indent":1,"valign":"vcenter","text_wrap":True})
        date_style=book.add_format({"num_format":"dd mmm yyyy"})
        computed=book.add_format({"num_format":"#,##0.00","bg_color":"#DAF1EB","font_color":"#07564A"})
        sheet.set_row(0,55 if len(headers)<4 else 38)
        sheet.merge_range(0,0,0,last,layout.title,heading)
        for i,name in enumerate(headers):
            width=max(19,len(name)+6,*(len(str(r[i]))+3 for r in layout.rows if i<len(r)))
            sheet.set_column(i,i,min(45,width))
        sheet.add_table(3,0,1003,last,{"style":"Table Style Medium 4","name":"Entries",
                                      "columns":[{"header":h} for h in headers]})
        for i,row in enumerate(layout.rows,4):
            for j,cell in enumerate(row):
                if isinstance(cell,datetime):
                    sheet.write_datetime(i,j,cell,date_style)
                elif isinstance(cell,str):
                    sheet.write_string(i,j,cell)
                elif cell is not None:
                    sheet.write_number(i,j,cell)
        if layout.calculation:
            name,a,b=layout.calculation
            for i in range(4,1004):
                left,right=(xl_col_to_name(c)+str(i+1) for c in (a,b))
                row=layout.rows[i-4] if i-4<len(layout.rows) else None
                cached=row[a]*row[b] if row and row[a] is not None and row[b] is not None else ""
                sheet.write_formula(i,last,f'=IF(COUNT({left},{right})=2,{left}*{right},"")',computed,cached)
        sheet.print_area(0,0,max(4,len(layout.rows)+3),last)
    data=stream.getvalue()
    stop()
    book=openpyxl.load_workbook(BytesIO(data),read_only=True)
    try:
        sheet=book["Register"]
        actual=sheet.iter_rows(min_row=4,max_row=4+max(1,len(layout.rows)),values_only=True)
        if next(actual)!=headers or any(tuple(record[:len(layout.columns)])!=expected
                                        for record,expected in zip(actual,layout.rows)):
            raise ValueError("The workbook didn't match the requested data. Nothing saved.")
        if layout.calculation and sheet.cell(1004,last+1).data_type!="f":
            raise ValueError("The calculated field was not saved. Nothing published.")
    finally:
        book.close()
    target=office_export.exports_folder()
    path=target/f"Register-{uuid.uuid4().hex[:10]}.xlsx"
    stop()
    with path.open("xb") as output:
        output.write(data)
    if data!=path.read_bytes():
        raise ValueError("I couldn't verify the saved workbook. Check your Exports folder.")
    return path,hashlib.sha256(data).digest()


def run(action, ref, stop, signal):
    stop()
    if action[0]=="brief":
        from backend import workbook_brief
        return workbook_brief.run(action,ref,stop,signal)
    if action[0]=="select":
        action=workbook_history.select(*action[1:])
        if isinstance(action,dict):
            return action
    if action[0]=="forget":
        workbook_history.store([])
        workbook_history.pending.clear()
        _receipts.clear()
        return dict(verified=True,workbook_ref="",reply="Cleared workbook history. Your Excel files are still in Exports.")
    if action[0]=="versions":
        record=_receipts.get(ref)
        items=[item for item in reversed(workbook_history.read()) if record and item["group"]==record.group]
        if not items:
            raise ValueError("No saved versions for this workbook.")
        return workbook_history.choices(items,"Which version should I resume? Newest first.",True)
    if action[0] in ("history","resume"):
        found=workbook_history.resolve(action)
        if "choices" in found:
            return found
        record=workbook_history.restore(found,stop)
        detail="Use Excel to edit the spending workbook."
        if record.layout:
            detail=", ".join(record.layout.columns+record.layout.calculation[:1])
        return dict(verified=True,workbook_ref=cache(record),spoken_summary="Resumed "+found["title"]+".",
                    reply="Resumed "+workbook_history.label(found)+"\n"+detail+"\n"+str(record.path))
    if action[0]=="create":
        _,title,raw=action
        layout=Layout(title,validate(labels(raw)) if raw else design(title))
    else:
        record=current(ref)
        if action[0]=="open":
            stop()
            os.startfile(str(record.path))
            return dict(dispatched=True,verified=False,workbook_ref=ref,
                        reply="Asked Windows to open the verified workbook.")
        if not record.layout:
            raise ValueError("Use Excel to edit this spending workbook. Its categories and formulas are linked.")
        if action[0]=="auto_total":
            from backend import workbook_fields
            name,a,b=workbook_fields.total(record.layout)
            if record.layout.calculation:
                return dict(verified=True,workbook_ref=ref,reply=workbook_fields.summary(record.layout))
            action=("formula",name,record.layout.columns[a],record.layout.columns[b])
        if action[0]=="named":
            raise ValueError("A named entry requires a workbook conversation.")
        layout=revise(record.layout,action)
    total=""
    if layout.calculation and layout.rows and all(row[layout.calculation[1]] is not None and row[layout.calculation[2]] is not None for row in layout.rows):
        from backend import workbook_fields
        total=workbook_fields.summary(layout)
    signal("document")
    path,digest=publish(layout,stop)
    token,indexed=remember(path,digest,layout,None if action[0]=="create" else record.group)
    summary=("Created a verified workbook" if action[0]=="create" else "Saved a verified new copy")+f" for {layout.title}."
    if not indexed:
        summary+=" History is unavailable. This copy can only be resumed in this session."
    fields=", ".join(layout.columns)
    if layout.calculation:
        name,a,b=layout.calculation
        fields+=f". {name} = {layout.columns[a]} × {layout.columns[b]}"
    count=len(layout.rows)
    context=f"{count} entries. To add one, say Add row followed by comma-separated values."
    if count:
        idx=count-1
        if action[0]=="edit" and action[3].lower()!="last":
            idx=int(action[3])-(5 if action[2].lower()=="row" else 1)
        row=layout.rows[idx]
        values=[str(v.date()) if isinstance(v,datetime) else str(v) if v is not None else "—" for v in row]
        if layout.calculation and row[a] is not None and row[b] is not None:
            values.append(f"{row[a]*row[b]:,.2f}")
        context=f"Entry {idx+1} of {count} (Excel row {idx+5}) · "+" | ".join(values)
    return dict(verified=True,workbook_ref=token,spoken_summary=summary+" "+total,
                reply="\n".join(v for v in (summary,fields,context,total,str(path)) if v))

