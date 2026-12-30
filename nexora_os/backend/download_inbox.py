"""Local Downloads queries and verified exports. Never turn filenames into commands."""
from dataclasses import dataclass
from datetime import datetime, timedelta
import hashlib
import re
import stat
import secrets
import threading
import time
import subprocess

from backend import live_watch as watch
from backend.live_workbench import reparse

FORMATS = {"pdf":".pdf","word":".docx","docx":".docx","powerpoint":".pptx","pptx":".pptx"}
TEMP = {".tmp",".part",".crdownload",".download",".partial",".opdownload"}


@dataclass(frozen=True)
class Query:
    summary: bool = False
    extension: str = ""
    date: str = ""
    latest: bool = False


def parse(text):
    text = " ".join(text.lower().strip(" .?!").split())
    summary = re.fullmatch(
        r"(?:summari[sz]e|give me a summary of) (?:my |the )?(?:latest|last|most recent|newest) "
        r"(downloaded )?(pdf|word|docx|pptx|powerpoint)(?: file| document| presentation)?"
        r"( download| (?:that )?i downloaded| (?:in|from) (?:my |the )?downloads(?: folder)?)?", text)
    if summary and (summary[1] or summary[3]):
        return Query(True, FORMATS[summary[2]], latest=True)
    listing = re.fullmatch(
        r"(?:(?:show|list|check)(?: me)? (?:my |the )?(?:(recent|last|latest|new) )?"
        r"(?:(pdf|word|docx|pptx|powerpoint) )?downloads?|"
        r"what (?:did i download|have i downloaded|(?:is|was) new in (?:my )?downloads)|"
        r"what's new in (?:my )?downloads)(?: (?:from )?(today|yesterday|recently|this week))?",text)
    if listing:
        return Query(False, FORMATS.get(listing[2],""), listing[3] or "", listing[1] in ("last","latest") and "downloads" not in text)


def recent(query, stop, now):
    folder = watch.DOWNLOADS
    if not folder.is_dir() or reparse(folder):
        raise OSError("Downloads unavailable")
    today = now.date()
    for path in folder.iterdir():
        stop()
        if (path.name.startswith((".", "~")) or not path.name.isprintable()
                or path.suffix.lower() in TEMP or (query.extension and path.suffix.lower()!=query.extension)):
            continue
        try:
            info = path.lstat()
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink!=1
                    or getattr(info,"st_file_attributes",0) & (2|4|1024|4096)):
                continue
            created = datetime.fromtimestamp(getattr(info,"st_birthtime",info.st_ctime))
        except (OSError,ValueError,OverflowError):
            continue
        day = created.date()
        if query.date=="today" and day!=today:
            continue
        if query.date=="yesterday" and day!=today-timedelta(days=1):
            continue
        if query.date=="this week" and not today-timedelta(days=today.weekday())<=day<=today:
            continue
        yield created, path, info



@dataclass(frozen=True)
class Export:
    extension: str = ""
    number: int = 0
    desktop: bool = False
    summary_formats: str = ""


# Only local process memory holds the selection and its associated excerpts.
@dataclass(frozen=True)
class Selection:
    entries: tuple
    expires: float
    selected: int = 0
    digest: str = ""
    summary: str = ""
    pending: Export | None = None
    comparison: str | None = None


_sessions = {}
_lock = threading.Lock()


def remember(entries, selected=0, digest="", summary="", pending=None, *, comparison=None):
    token = secrets.token_hex(16)
    with _lock:
        now = time.monotonic()
        for key in list(_sessions):
            if _sessions[key].expires <= now:
                del _sessions[key]
        if len(_sessions) >= 64:
            del _sessions[next(iter(_sessions))]
        _sessions[token] = Selection(tuple(entries), now+600, selected, digest, summary,pending,comparison)
    return token


def identity(row):
    _, path, info = row
    return (path.name, info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def selection(token, *, check_expiry=True):
    with _lock:
        state = _sessions.get(token)
        if state and check_expiry and state.expires<=time.monotonic():
            _sessions.pop(token,None)
            return None
        return state


def follow(text):
    from backend.browser_choice import spoken_number
    text = " ".join(text.casefold().strip(" .?!").split())
    match = re.fullmatch(
        r"(?:summari[sz]e|give me a summary of) (?:the )?(?:(?:file|download|item|number) )?"
        r"(?:#)?(\S+)(?: one| file| download| item)?",text)
    if match:
        if match[1] in {"it","that","this"}:
            return 0,""
        number = spoken_number(match[1])
        if number is not None:
            return number if number else -1,""
    if re.fullmatch(r"(?:(?:show|read|open)(?: me)? )?(?:page|slide|paragraph) \d{1,6}",text):
        return 0,text
    explicit = re.fullmatch(r"(?:ask|search) (?:this |the )?(?:download|document|pdf|file)(?: for)?[,: ]+(.{2,400})",text)
    if explicit:
        return 0,explicit[1]
    if (re.match(r"^(?:what|when|how|who|which|where|does|is|are|did|list|find)\b",text)
            and re.search(r"\b(?:deadlines?|due|decisions?|meetings?|review|action items?|next steps?|risks?|findings?|results?|totals?|costs?|budget|this document|this file|this pdf|page \d+|slide \d+|paragraph \d+)\b",text)
            and not re.search(r"\b(?:my|screen|camera|weather|reminders?|calendar|today|tomorrow)\b",text)):
        return 0,text
    return None


def reply(text, verified=False, token=""):
    return dict(kind="system",private=True,silent=True,input_kind="downloads",reply=text,
                verified=verified,download_ref=token)


def summarize(row, entries, index, stop):
    _,path,info = row
    stop()
    if path.suffix.lower()==".pdf":
        result = watch.summarize(path,stop)
        digest = result.digest
    elif path.suffix.lower() in {".docx",".pptx"}:
        result,digest = watch.office_summary(path,stop)
    else:
        return reply("Choose a PDF, Word (.docx) or PowerPoint (.pptx) file from the list.",token=remember(entries))
    stop()
    if (reparse(watch.DOWNLOADS) or identity((None,path,path.lstat()))!=identity(row)
            or hashlib.sha256(watch.document_bytes(path)).hexdigest()!=digest):
        return reply("The document changed during analysis. Ask again for the current version.")
    stop()
    return reply(str(result),True,remember(entries,index,digest,str(result)))


def export_request(text, token):
    from backend.browser_choice import spoken_number
    from backend.draft_export import FORMAT
    text = " ".join(text.lower().strip(" .?!").split())
    has_selection = bool(token)
    if token:
        with _lock:
            selection = _sessions.get(token)
        if selection and selection.pending:
            choice = re.fullmatch(r"(?:the )?(?:(?:file|download|item|number) )?#?(\S+)(?: one| file| download| item)?",text)
            if choice and (number:=spoken_number(choice[1])) is not None:
                return Export(number=number or -1,desktop=selection.pending.desktop)
    match = re.fullmatch(
        r"(?:(?:can|could|would) you )?(?:please )?(?:now )?(?:convert|save|export|turn) (.+?) "
        r"(?:as|into|to) ("+FORMAT+r"(?: and "+FORMAT+r")?)( (?:on|to) (?:my |the )?desktop)?", text)
    if not match:
        return
    subject, formats, location = match.groups()
    if has_selection and re.fullmatch(r"(?:this |that |the |my )?(?:document |download |pdf )?summary",subject):
        return Export(desktop=bool(location),summary_formats=formats)
    if not re.fullmatch(r"(?:a )?pdf(?: file)?",formats):
        return
    latest = re.fullmatch(
        r"(?:my |the )?(?:latest|last|most recent|newest) (downloaded )?"
        r"(word|docx|excel|xlsx|powerpoint|pptx)(?: document| file| workbook| presentation)?"
        r"( (?:that )?i downloaded| (?:in|from) (?:my |the )?downloads(?: folder)?)?",subject)
    if latest and (latest[1] or latest[3]):
        return Export(FORMATS.get(latest[2],".xlsx"),desktop=bool(location))
    if not has_selection:
        return
    if re.fullmatch(r"(?:it|this|that|(?:the|this|that) (?:file|download|document|presentation|workbook|one))",subject):
        return Export(desktop=bool(location))
    item = re.fullmatch(r"(?:the )?(?:(?:file|download|item|number) )?#?(\S+)(?: one| file| download| item)?",subject)
    if item and (number:=spoken_number(item[1])) is not None:
        return Export(number=number or -1,desktop=bool(location))


def export(request, token, stop, signal):
    from backend import office_export, draft_export
    try:
        stop()
        if request.extension:
            rows = sorted(recent(Query(extension=request.extension),stop,datetime.now()),key=lambda r:r[0],reverse=True)
            if not rows:
                return reply("No matching Office file in Downloads.")
            if len(rows)>1 and rows[0][0]==rows[1][0]:
                return reply("Two files have the same download time. List your downloads and choose a number.")
            token = remember([identity(rows[0])],1)
        with _lock:
            state = _sessions.get(token)
            if not state or state.expires<=time.monotonic():
                _sessions.pop(token,None)
                return reply("This Downloads selection expired. Ask for your recent downloads again.")
        if request.summary_formats and not state.summary:
            return reply("Summarize a download first so I know which summary to save.",token=token)
        index = request.number or state.selected or (1 if len(state.entries)==1 else 0)
        if not state.entries:
            return reply("List your downloads to choose a file, or save the comparison as Word or PDF.",token=token)
        if not 1<=index<=len(state.entries):
            pending=remember(state.entries,state.selected,state.digest,state.summary,request)
            return reply(f"Which file should I convert to PDF? Choose a number from 1 to {len(state.entries)}.\n"+
                         "\n".join(f"{i}. {entry[0]}" for i,entry in enumerate(state.entries,1)),token=pending)
        expected = state.entries[index-1]
        row = next((item for item in recent(Query(),stop,datetime.now()) if identity(item)==expected),None)
        if not row:
            return reply("That download has changed or moved. Ask for a fresh list.")
        path = row[1]
        def check_source():
            stop()
            if reparse(watch.DOWNLOADS) or identity((None,path,path.lstat()))!=expected:
                raise office_export.ExportError("The source changed. Ask for a fresh list.")
        if request.summary_formats:
            def check_summary():
                check_source()
                if hashlib.sha256(watch.document_bytes(path)).hexdigest()!=state.digest:
                    raise office_export.ExportError("The document changed. Ask for a fresh summary.")
                check_source()
            result = draft_export.publish(state.summary,request.summary_formats,request.desktop,
                                          stop,signal,title="Aeris summary",check_source=check_summary)
            return dict(result,download_ref=token)
        if path.suffix.lower()==".pdf":
            return reply("This file is already a PDF. You can ask me to save its summary separately.",token=token)
        text, previews, pdf_token = office_export.convert_path(
            path,"office",stop,signal,desktop=request.desktop,
            digest=state.digest if state.selected==index else "",check_source=check_source)
        if index!=state.selected:
            token=remember(state.entries,index)
        elif state.pending:
            token=remember(state.entries,index,state.digest,state.summary)
        return dict(reply(text,True,token),pdf_previews=previews,pdf_token=pdf_token)
    except office_export.ExportError as exc:
        return reply(str(exc),token=token)
    except (OSError,ValueError,KeyError,subprocess.SubprocessError):
        return reply("Couldn't verify the download or output. Check the destination before retrying.")


def continue_query(token, request, stop):
    from backend import pdf_questions
    with _lock:
        state = _sessions.get(token)
        if not state or state.expires<=time.monotonic():
            _sessions.pop(token,None)
            return reply("This Downloads list expired. Ask for your recent downloads again.")
    number,question = request
    index = number or state.selected or (1 if len(state.entries)==1 else 0)
    if not state.entries:
        return reply("List your downloads to choose a file, or ask about the comparison.",token=token)
    if not 1<=index<=len(state.entries):
        return reply(f"Choose a file number from 1 to {len(state.entries)}.",token=token)
    expected = state.entries[index-1]
    try:
        row = next((item for item in recent(Query(),stop,datetime.now()) if identity(item)==expected),None)
        if not row:
            return reply("That download has changed or moved. Ask for a fresh list.")
        if not question:
            return summarize(row,state.entries,index,stop)
        if not state.digest:
            return reply("Summarize the file first so I can check its contents before answering.",token=token)
        path = row[1]
        if hashlib.sha256(watch.document_bytes(path)).hexdigest()!=state.digest:
            return reply("The document changed. Ask for a fresh summary.")
        key = watch.entry_id(path)
        if path.suffix.lower()==".pdf":
            ok,text = pdf_questions.pdf_source(key,state.digest,question,stop)
        else:
            rule = "word" if path.suffix.lower()==".docx" else "powerpoint"
            ok,text = pdf_questions.office_source(rule,key,state.digest,question,stop)
        stop()
        return reply(text,ok,token)
    except (OSError,ValueError,subprocess.SubprocessError):
        return reply("I couldn't verify that download. Ask for a fresh list.")


def respond(query, stop):
    try:
        rows = sorted(recent(query,stop,datetime.now()),key=lambda r:(r[0],r[1].name),reverse=True)
        if not rows:
            return reply("No matching files in Downloads. I skipped temporary, hidden and linked files.",True)
        if not query.summary:
            visible = rows[:1 if query.latest else 12]
            lines = [f"Downloads · {len(visible)} of {len(rows)} matching files, by creation time"]
            for index,(created,path,info) in enumerate(visible,1):
                lines.append(f"{index}. {created:%d %b %H:%M} · {path.name} · {info.st_size:,} bytes")
            lines.append("Ask me to summarize a file by number, compare two files or convert an Office file to PDF.")
            return reply("\n".join(lines),True,remember(map(identity,visible)))
        created,path,info = rows[0]
        if len(rows)>1 and rows[1][0]==created:
            return reply("Multiple files share the latest creation time. Attach the one you want summarized.")
        return summarize(rows[0],(identity(rows[0]),),1,stop)
    except (OSError,ValueError,subprocess.SubprocessError):
        return reply("I couldn't check the current download. Let it finish and use a readable local file up to 30 MiB.")

