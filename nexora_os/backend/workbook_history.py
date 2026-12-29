"""Windows-protected index of Aeris exports. Cell contents stay in the workbooks."""
from datetime import datetime
import os
from pathlib import Path
import re
import tempfile
import time
import uuid

from backend import live_files, live_projects, live_workbench
from backend.personal_memory import seal, unseal

pending={}


def choices(items,heading,verified=False):
    token="book-"+uuid.uuid4().hex
    while len(pending)>=16:
        pending.pop(next(iter(pending)))
    pending[token]=(time.monotonic()+120,items)
    labels=[label(item) for item in items]
    return dict(choice=token,choices=labels,verified=verified,workbook_ref="",
                spoken_summary=heading+" Say a number or cancel.",
                reply=heading+"\n"+"\n".join(labels))


def select(token,text):
    from backend.browser_choice import spoken_number
    snapshot=pending.pop(token,None)
    if not snapshot or snapshot[0]<time.monotonic():
        raise ValueError("That list expired. Say List my workbooks to refresh it.")
    words=text.casefold().strip().rstrip(".!?")
    if words in ("cancel","stop","never mind","nevermind"):
        return dict(verified=False,reply="Cancelled. No workbook was opened.")
    command=parse(words)
    if command and command[0] in ("resume","history"):
        return command
    number=spoken_number(re.sub(r"^(?:(?:choose|select|resume|use|pick) )?(?:the )?(?:(?:option|number|version) )?", "", words))
    if not number or number>len(snapshot[1]):
        return choices(snapshot[1],"Which workbook? Choose a listed number.")
    item=snapshot[1][number-1]
    if item not in read():
        raise ValueError("That version is no longer listed. Refresh your workbook history.")
    return ("resume",identifier(item))


def location():
    from backend.presence import DATA, ROOT
    base = Path(os.environ["LOCALAPPDATA"])/"Aeris" if DATA == ROOT/"data" else DATA
    return base/"workbook-history.dpapi"


def read():
    path=location()
    if not path.exists():
        return []
    try:
        live_files.folder(path.parent)
        if live_workbench.reparse(path) or path.stat().st_size>512000:
            raise ValueError()
        items=unseal(path.read_bytes())
        if not isinstance(items,list) or len(items)>64:
            raise ValueError()
        for item in items:
            if (not re.fullmatch(r"(?:Register|Monthly spending)-[0-9a-f]{10}\.xlsx",item["file"])
                    or not re.fullmatch(r"[a-f0-9]{64}",item["digest"])
                    or not re.fullmatch(r"[a-f0-9]{10}",item["group"])
                    or not isinstance(item["title"],str)):
                raise ValueError()
        return items
    except Exception as exc:
        raise ValueError("I couldn't read the saved workbook history. Your Excel files are unchanged.") from exc


def store(items):
    path=location()
    path.parent.mkdir(parents=True,exist_ok=True)
    live_files.folder(path.parent)
    tmp=None
    try:
        data=seal(items[-64:])
        with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as stream:
            tmp=Path(stream.name)
            stream.write(data)
        os.replace(tmp,path)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def remember(record):
    layout=record.layout
    item=dict(file=record.path.name,digest=record.digest.hex(),group=record.group,
              title=layout.title if layout else "Monthly spending",
              count=len(layout.rows) if layout else None,
              calculation=layout.calculation if layout else (),
              saved=datetime.now().strftime("%d %b %Y %H:%M"))
    try:
        store(read()+[item])
        return True
    except Exception:
        # An indexing error must not turn an already verified save into a retry.
        return False


def identifier(item):
    return item["file"][-15:-5]


def label(item):
    size="" if item["count"] is None else f" · {item['count']} entries"
    return f"{item['title']}{size} · {item['saved']} · #{identifier(item)}"


def parse(text):
    if re.fullmatch(r"(?:list|show)(?: me)? (?:my )?(?:saved |recent )?(?:workbooks|spreadsheets)",text,re.I):
        return ("history",)
    if re.fullmatch(r"(?:clear|forget) (?:my )?workbook history",text,re.I):
        return ("forget",)
    match=re.fullmatch(r"(?:resume|continue|pick up|go back to) (?:my |the )?"
                       r"(?:(.{1,70}) )?(?:excel (?:file|sheet)|workbook|spreadsheet)"
                       r"(?:(?: for | on )(.{1,70})| #([a-f0-9]{10}))?",text,re.I)
    if match and sum(bool(s) for s in match.groups())<=1:
        return ("resume",next((v for v in match.groups() if v),"latest").casefold())


def resolve(action):
    items=read()
    if not items:
        raise ValueError("No workbook history yet. Create a new workbook in Aeris to start one.")
    latest={}
    for item in reversed(items):
        latest.setdefault(item["group"],item)
    candidates=list(latest.values())
    if action[0]=="history":
        return choices(candidates,"Recent workbooks. Which one should I resume?",True)
    query=action[1]
    if query in ("latest","last","most recent"):
        return items[-1]
    if re.fullmatch("[a-f0-9]{10}",query):
        matches=[i for i in items if identifier(i)==query]
    else:
        words=set(re.findall(r"\w+",query))
        matches=[i for i in candidates if i["title"].casefold()==query]
        if not matches and words:
            matches=[i for i in candidates if words<=set(re.findall(r"\w+",i["title"].casefold()))]
    if not matches:
        raise ValueError("I couldn't match that workbook. Say List my workbooks to see saved titles.")
    if len(matches)>1:
        return choices(matches,"Which workbook should I resume?")
    return matches[0]


def restore(item,stop):
    import openpyxl
    from io import BytesIO
    from backend.workbook_register import Layout, Receipt, verified_bytes, validate
    path=live_projects.ROOT/"Exports"/item["file"]
    record=Receipt(path,bytes.fromhex(item["digest"]),None,item["group"])
    data=verified_bytes(record)
    if item["count"] is None:
        return record
    stop()
    book=openpyxl.load_workbook(BytesIO(data),read_only=True)
    try:
        sheet=book["Register"]
        calc=tuple(item["calculation"])
        rows=sheet.iter_rows(min_row=4,max_row=4+item["count"],values_only=True)
        headers=validate(next(rows))
        columns=headers[:-1] if calc else headers
        if (sheet["A1"].value!=item["title"] or calc and headers[-1]!=calc[0]):
            raise ValueError("The saved layout doesn't match its workbook.")
        entries=[]
        for row in rows:
            stop()
            entries.append(tuple(float(v) if isinstance(v,int) else v for v in row[:len(columns)]))
        if len(entries)!=item["count"]:
            raise ValueError("Could not recover every saved entry.")
        layout=Layout(item["title"],columns,tuple(entries),calc)
        return Receipt(path,record.digest,layout,record.group)
    finally:
        book.close()
