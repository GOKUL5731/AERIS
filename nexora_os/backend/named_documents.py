"""Search local document names. Only server-side selections can reach Windows."""
from collections import deque
from hashlib import sha256
from pathlib import Path
import os
import re
import secrets
import stat
import time

from backend import live_files
from backend.browser_choice import spoken_number


TABLES = {"xlsx", "csv", "tsv", "json", "xml"}
TEXT = {"txt", "md", "srt", "vtt"}
DOCUMENTS = {"pdf", "docx", "pptx"} | TEXT
FORMATS = DOCUMENTS | TABLES | {"png", "jpg", "jpeg", "webp"}
EXTENSIONS = "|".join(sorted(FORMATS))
SUMMARY_HINT = "Choose a PDF, DOCX, PPTX, TXT, Markdown or subtitle file to summarize."
REPORT_HINT = "Choose an XLSX, CSV, TSV, JSON or flat XML file to analyze."
ALIASES = {"word": "docx", "excel": "xlsx", "workbook": "xlsx", "powerpoint": "pptx", "text": "txt"}
LABELS = {"open": "Open", "find": "Open", "summary": "Summarize", "report": "Analyze"}
REPORT = r"(?:create|generate|make|write|save) (?:a |the )?(?:data )?report"
SKIP = {"node_modules", "venv", "__pycache__", "site-packages"}
MAX_ENTRIES = 30000
_choices = {}
_repairs = {}
_sources = {}
_voice_context = None


def roots():
    from win32com.shell import shell, shellcon
    import pywintypes
    paths = []
    for name in ("Desktop", "Documents", "Downloads"):
        try:
            key = getattr(shellcon, "FOLDERID_" + name)
            paths.append(Path(shell.SHGetKnownFolderPath(key, 0, None)))
        except (pywintypes.com_error, AttributeError, OSError):
            paths.append(Path.home() / name)
    return list(dict.fromkeys(paths))


def words(value):
    return re.findall(r"[^\W_]+", re.sub(r"time[\s_-]+table", "timetable", value.casefold()))


def parse(command):
    from backend.dated_documents import normalize
    text = normalize(command)
    topics=None
    if text.startswith(("extract ","identify ","list ","pull out ","find ","use ")):
        from backend.agents.document_team import parse as parse_review
        review=parse_review(text)
        if review:
            topics,target=review
            if target in {"this document","this file","it","this pdf","this transcript"}:
                return
            text="summarize "+target
    task = re.fullmatch(r"(?:find|locate) (.+?) (?:and then|and|then) "
                        r"(summari[sz]e (?:it|that)|analy[sz]e (?:it|that)(?: and "+REPORT+r")?|"+REPORT+r"(?: from it)?)", text)
    if task:
        text = ("summarize " if task[2].startswith("summar") else "analyze ") + task[1]
    request = re.fullmatch(r"(open|bring up|find|locate|summari[sz]e|analy[sz]e|"+REPORT+r" (?:for|from|on)) (?:my |the )?(.{1,120})", text)
    if not request:
        return
    verb, target = request.groups()
    # A verified session export takes precedence over a disk search for
    # a similarly named file. Explicit "file named ..." still searches.
    if verb == "open":
        from backend.live_workbench import parse as workbench_request
        if workbench_request(text) in {"open_clean_table", "open_data_report"}:
            return
    action = ("open" if verb in ("open", "bring up") else "find" if verb in ("find","locate")
              else "summary" if verb.startswith("summar") else "report")
    if action == "report":
        target = re.sub(r" and "+REPORT+r"$", "", target)
    if re.search(r'[\\/:<>|*?]|\.\.|\b(?:and then|then|unless|without|instead of|online|website|portal)\b', target):
        return
    named = re.fullmatch(r"(?:(word|excel|powerpoint|text|spreadsheet|workbook|presentation|"+EXTENSIONS+r")(?: file| document| workbook)?|file|document) (?:called|named) (.+)", target)
    if named:
        ext, target = named.groups()
        ext = {"spreadsheet": "xlsx", "presentation": "pptx"}.get(ext, ext)
        if not ext and target.rpartition(".")[2] in FORMATS and "." in target:
            target, _, ext = target.rpartition(".")
    else:
        suffix = re.fullmatch(r"(.+)[. ]("+EXTENSIONS+r"|workbook|spreadsheet|text file|text document|word document|powerpoint presentation|excel file)(?: file| document)?", target)
        if suffix:
            target, ext = suffix.groups()
            ext = {"spreadsheet":"xlsx","text file":"txt","text document":"txt","word document":"docx","powerpoint presentation":"pptx","excel file":"xlsx"}.get(ext, ext)
        elif re.fullmatch(r"(?:(?:[\w-]+ ){0,6})(?:timetable|time table|class schedule|exam schedule|syllabus|marksheet|hall ticket|admit card|resume|résumé)", target):
            ext = ""
        elif topics and re.fullmatch(r"[\w][\w .-]{0,90}",target) and not re.search(
                r"\b(?:and|or|send|share|delete|upload|calendar|inbox|e-?mails?|gmail|outlook|"
                r"messages?|whatsapp|telegram|chats?|browser|web|google drive|onedrive)\b",target):
            ext = ""
        else:
            return
    tokens = words(target)
    if not named and (target in ("excel","word","powerpoint","a","an") or
                      (action=="report" and ALIASES.get(ext,ext) not in TABLES and ext)):
        return
    if tokens and not set(tokens).intersection({"latest", "recent", "last", "newest", "this", "that", "selected",
                                              "saved","learned","library","downloaded","attached","previous","same"}):
        return topics or action, tokens, ALIASES.get(ext, ext or "")


def choice(text, token=""):
    text = text.casefold().strip(" .?!")
    if text in {"cancel", "cancel file search"}:
        return -1, None
    verb = re.match(r"^(open|summari[sz]e|analy[sz]e|"+REPORT+r" (?:from|for|on)) ", text)
    override = None
    if verb:
        text = text[verb.end():]
        override = "open" if verb[1]=="open" else "summary" if verb[1].startswith("summar") else "report"
        if text in ("it","that","that file","this file"):
            return 0, override
    index = spoken_number(re.sub(r"^(?:use )?(?:the )?(?:file |result )?(?:number )?", "", text))
    if index is not None:
        return index, override
    if token in _choices:
        _, items, pending = _choices[token]
        if pending=="summary":
            label = re.sub(r"^(?:use |choose |select )?(?:the )?", "", text)
            labels = [i for i,(path,_,_) in enumerate(items,1)
                      if label in {path.name.casefold(),path.stem.casefold()}]
            if labels:
                return (labels[0] if len(labels)==1 else len(items)+1),override


def identity(path):
    key = live_files.regular(path)
    info = path.lstat()
    if info.st_nlink != 1 or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_OFFLINE:
        raise live_files.FileIssue("Linked or offline document")
    return key


def search(tokens, extension, stop, *, window=None):
    queue = deque((root, root) for root in roots())
    if window and (window.source=="downloaded" or window.downloads_only):
        from backend.live_watch import DOWNLOADS
        queue = deque([(DOWNLOADS, DOWNLOADS)])
    stamps = {}
    matches = []
    remaining = MAX_ENTRIES
    complete = True
    while queue:
        root, folder = queue.popleft()
        stop()
        try:
            live_files.folder(folder)
            with os.scandir(folder) as entries:
                for entry in entries:
                    remaining -= 1
                    if remaining < 0:
                        return matches, False
                    if remaining % 64 == 0:
                        stop()
                    if entry.name.startswith((".", "~")):
                        continue
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            if entry.name.casefold() in SKIP:
                                continue
                            info = entry.stat(follow_symlinks=False)
                            if not getattr(info, "st_file_attributes", 0) & (2 | 4 | 1024 | 4096):
                                queue.append((root, Path(entry.path)))
                            continue
                        path = Path(entry.path)
                        ext = path.suffix[1:].casefold()
                        if ext not in (live_files.TYPES if window else FORMATS) or (extension and ext != extension):
                            continue
                        if window:
                            stamp = window.timestamp(entry.stat(follow_symlinks=False))
                            if stamp is None or path in stamps:
                                continue
                            stamps[path] = stamp
                        parts = words(path.stem)
                        if not set(tokens).issubset(parts):
                            continue
                        matches.append((path, identity(path), str(path.relative_to(root.parent))))
                    except (OSError, OverflowError, ValueError):
                        continue
        except FileNotFoundError:
            continue
        except (OSError, live_files.FileIssue):
            complete = False
    if window:
        matches.sort(key=lambda item: (-stamps[item[0]],item[2].casefold()))
        if getattr(window,"newest",False) and complete:
            # Only supported documents participate in "latest document".
            candidates=[item for item in matches if item[0].suffix[1:].lower() in DOCUMENTS]
            if candidates:
                cutoff=stamps[candidates[0][0]]-120
                matches=[item for item in candidates if stamps[item[0]]>=cutoff]
    return matches, complete


def reply(message, **fields):
    return dict(kind="system", input_kind="file_search", private=True, silent=True, reply=message, **fields)


def spoken(result):
    # Filenames can contain arbitrary instructions or personal information.
    if result.get("document_checks"):
        return ("The document checks are complete. See the cited passages in chat." if result.get("verified")
                else "I couldn't verify every document check. See the details in chat.")
    if result.get("source_answer"):
        return ("I found a matching passage. The citation is in chat." if result.get("verified")
                else "I couldn't verify that passage. Check the details in chat.")
    if result.get("file_search"):
        return result["reply"].splitlines()[0] + " Say Aeris and the number shown."
    if result["reply"].startswith("Sent "):
        return "I sent it to Windows, but couldn't confirm it opened."
    if result.get("verified"):
        if result.get("table"):
            return "I saved the data report. You can now ask about the table."
        if result.get("document_summary"):
            return "Your summary and source excerpts are ready in chat."
        return "The document is open."
    return result["reply"]


def matches_title(path, title):
    # Match whole names only, including the hidden-extension form used by Office.
    title = title.casefold().strip()
    return any(title == name or title.startswith((name + " - ", name + " – ", name + " — "))
               for name in (path.name.casefold(), path.stem.casefold()))


def confirm_window(path, started):
    import psutil
    import win32gui
    from backend.live_apps import windows

    for target in windows():
        try:
            if win32gui.IsIconic(target.hwnd) or not matches_title(path, win32gui.GetWindowText(target.hwnd)):
                continue
            process = psutil.Process(target.pid)
            # A title alone cannot distinguish documents with identical names.
            if process.create_time() >= started:
                try:
                    if any(Path(arg) == path for arg in process.cmdline()[1:]):
                        return target
                except (psutil.AccessDenied, OSError):
                    pass
            if any(Path(entry.path) == path for entry in process.open_files()):
                return target
        except (psutil.Error, OSError, win32gui.error, ValueError):
            continue


def open_document(path, stop):
    started = time.time()
    os.startfile(str(path), "open")
    # A cold Office launch can spend several seconds on its splash screen.
    deadline = time.monotonic() + (15 if path.suffix.lower() in {".xlsx",".pptx",".docx"} else 5)
    while time.monotonic() < deadline:
        stop()
        if confirm_window(path, started):
            return True
        time.sleep(.2)
    return False


def launch(item, stop):
    path, expected, label = item
    stop()
    try:
        if identity(path) != expected:
            return reply("That file changed. Search again before opening it.")
        confirmed = open_document(path, stop)
        if confirmed:
            if identity(path) != expected:
                return reply("The document changed while opening. I couldn't verify the original.", verified=False)
            return reply(f"Opened {label}.", verified=True)
    except (OSError, live_files.FileIssue):
        return reply("Windows couldn't open that document. Check the file and its default app.")
    return reply(f"Sent {label} to Windows. I couldn't confirm it opened.", verified=False)


def text_extract(path, stop):
    from backend import live_watch
    if path.stat().st_size > 512 * 1024:
        raise live_files.FileIssue("Choose a UTF-8 text file up to 512 KiB.")
    data = live_watch.document_bytes(path)
    lines = data.decode("utf-8-sig").splitlines()
    excerpts = []
    for i, line in enumerate(lines, 1):
        if i % 100 == 0:
            stop()
        line = line.strip()
        if not line or (path.suffix.lower() in {".srt",".vtt"} and
                        (line.isdecimal() or "-->" in line or line=="WEBVTT")):
            continue
        if len(line)>4000 or len(excerpts)>=10000 or "\0" in line:
            raise live_files.FileIssue("Choose a shorter plain text document with line breaks.")
        excerpts.append(f"[Page {i}] {line}")
    return {"text":"\n".join(excerpts), "digest":sha256(data).hexdigest()}


def text_summary(path, stop):
    from backend import live_watch
    doc = text_extract(path,stop)
    summary = live_watch.selected_excerpts(doc, stop)
    summary = re.sub(r"(?m)^- \[Page (\d+)\]", r"- [Line \1]", summary)
    return f"Source file  {path.name}\n{summary}", doc["digest"]


def remember_source(item, digest, continuation=None):
    # Keep only local file identity and a content hash. Never send paths as control data.
    now = time.monotonic()
    for ref, (expiry, *_) in list(_sources.items()):
        if expiry <= now:
            _sources.pop(ref, None)
    if len(_sources) >= 32:
        _sources.pop(next(iter(_sources)))
    ref = secrets.token_hex(16)
    _sources[ref] = (now + 900, item, digest, continuation)
    return ref


def voice_query(command):
    # Whisper sometimes attaches a past-tense ending after the wake name.
    # Limit the correction to a read-only summary of a recognized document.
    fixed = re.sub(r"^summari[sz]ed (?=(?:my|the) )", "summarize ", command, flags=re.I)
    if fixed != command:
        parsed = parse(fixed)
        if parsed and parsed[0] == "summary" and parsed[2] in DOCUMENTS:
            return parsed


def voice_result(result):
    global _voice_context
    ref = result.get("named_source_ref")
    selection = result.get("file_search")
    if selection and selection["label"] in {"Summarize","Review"}:
        ref = selection["ref"]
    _voice_context = (ref, time.monotonic()+30) if ref else None
    if "spoken_summary" not in result:
        result["spoken_summary"] = spoken(result)


def voice_continuation(body, question, number, query):
    context = _voice_context
    if not context or time.monotonic() >= context[1] or query:
        return False
    ref = context[0]
    if question:
        return ref==body.named_source_ref and ref in _sources
    if number and number[1] in (None, "summary") and ref==body.file_search_ref:
        pending = _choices.get(ref)
        return bool(pending and (pending[2]=="summary" or isinstance(pending[2],tuple)))
    return False


def read_aloud(command):
    match = re.fullmatch(r"(read (?:me )?(?:page|line|paragraph|slide) (?:number )?\w+(?:[ -]\w+)?) (?:aloud|out loud)",
                         " ".join(command.strip(" .?!").split()),re.I)
    return follow(match[1]) if match else None


def follow(command):
    from backend.agents.document_team import parse as parse_review, follow_topics
    review=parse_review(command)
    if review and review[1] in {"this document","this file","it","this pdf","this transcript"}:
        return review[0]
    text = " ".join(command.strip(" .?!").split())
    if text.casefold() in {"show more matches", "show more passages", "next matches", "show more excerpts"}:
        return "more_matches"
    topics = follow_topics(text)
    if topics:
        return topics
    spoken_location = re.fullmatch(r"((?:(?:show|open|read)(?: me)? )?(?:page|line|paragraph|slide) )(?:number )?(\w+(?:[ -]\w+)?)",text,re.I)
    if spoken_location:
        from backend.calculator_action import spoken_numbers
        index = spoken_number(spoken_numbers(spoken_location[2].casefold()))
        if index is not None:
            text = spoken_location[1] + str(index)
    if re.fullmatch(r"(?:deadline|due date) (?:eppo|eppothu|eppodhu|enna)",text,re.I):
        return "When is the deadline?"
    if re.fullmatch(r"(?:காலக்கெடு|கடைசி தேதி) எப்போது", text):
        return "காலக்கெடு கடைசி தேதி"
    if text.casefold() in {"close source", "close this document", "stop asking about this document"}:
        return "close"
    explicit = re.fullmatch(r"(?:(?:in|from|according to) (?:this|that|the same) "
                            r"(?:document|file|pdf|presentation|transcript)|(?:ask|search) "
                            r"(?:this|the) (?:file|document|pdf)(?: for)?)[,: ]+(.{1,400})", text, re.I)
    if explicit:
        return follow_topics(explicit[1]) or explicit[1]
    if re.fullmatch(r"(?:(?:show|open|read)(?: me)? )?(?:slide|paragraph|page|line) \d{1,6}",text,re.I):
        return text
    if (len(text)<=400 and re.match(r"^(?:what|when|where|which|who|how|does|is|are|did|list)\b",text,re.I)
            and re.search(r"\b(?:deadlines?|due|decisions?|meetings?|workshops?|reviews?|action items?|next steps?|fees?|venue|price|"
                          r"risks?|findings?|results?|totals?|costs?|budget|this document|this file|this pdf|"
                          r"(?:page|slide|paragraph|line) \d+)\b", text,re.I)
            and not re.search(r"\b(?:my|screen|camera|weather|reminders?|calendar|today|tomorrow)\b",text,re.I)):
        return text


def source_answer(ref, question, stop, *, aloud=False):
    from backend import live_watch, pdf_questions
    record = _sources.get(ref)
    if question == "close":
        _sources.pop(ref,None)
        return reply("Document context closed.")
    if not record or time.monotonic() >= record[0]:
        _sources.pop(ref,None)
        return reply("That document reference expired. Summarize the file again.",source_answer=True)
    _, (path, expected, _), digest, continuation = record
    if question == "more_matches":
        if not continuation:
            return reply("There are no more matches in this review.",named_source_ref=ref)
        topics, offset = continuation
        return run_action(record[1], topics, stop, required_digest=digest, offset=offset)
    if isinstance(question,tuple):
        return run_action(record[1], question, stop, required_digest=digest)
    stop()
    try:
        if identity(path)!=expected:
            raise ValueError("File changed")
        entry=live_watch.entry_id(path)
        ext=path.suffix.lower()
        if ext==".pdf":
            ok, result=pdf_questions.pdf_source(entry,digest,question,stop,path=path)
        else:
            rule={".docx":"word",".pptx":"powerpoint"}.get(ext,"text")
            ok, result=pdf_questions.office_source(rule,entry,digest,question,stop,path=path)
        stop()
        if identity(path)!=expected or sha256(live_watch.document_bytes(path)).hexdigest()!=digest:
            raise ValueError("File changed")
    except (OSError, ValueError):
        _sources.pop(ref,None)
        return reply("The original file changed or is unavailable. Summarize it again before asking about it.",
                     source_answer=True,verified=False)
    response=reply(result, verified=ok, source_answer=True, named_source_ref=ref)
    if aloud and ok:
        # Read only the verified excerpt, never the filename or other source metadata.
        excerpt = re.match(r"^[^\n]*\n\[(?:Page|Line|Paragraph|Slide) \d+\] ([^\n]+)",result)
        if excerpt:
            passage=excerpt[1]
            if len(passage)>500:
                passage=passage[:500].rsplit(" ",1)[0]+"… The rest is in chat."
            response["spoken_summary"]=passage
    return response


def run_action(item, action, stop, *, required_digest=None, offset=0):
    if action in ("find", "open"):
        return launch(item, stop)
    from backend import live_watch, live_data, table_questions, table_results
    path, expected, label = item
    ext = path.suffix.lower()[1:]
    stop()
    try:
        if action == "report":
            if ext not in TABLES:
                return reply(REPORT_HINT)
        elif ext not in DOCUMENTS:
            return reply(SUMMARY_HINT)
        if identity(path) != expected:
            return reply("The file changed. Search again for the current version.")
        if isinstance(action,tuple):
            from backend.agents.document_team import review, PAGE_SIZE
            if ext=="pdf":
                doc=live_watch.extract(path,digest=required_digest)
                location="Page"
            elif ext in TEXT:
                doc=text_extract(path,stop)
                location="Line"
            else:
                doc=live_watch.office_extract(path,required_digest)
                location="Paragraph" if ext=="docx" else "Slide"
            digest=doc["digest"]
            if required_digest and digest!=required_digest:
                return reply("The source changed. Review the current file again.",verified=False)
            sections,checks=review(doc,action,location,stop,offset)
            if identity(path)!=expected or sha256(live_watch.document_bytes(path)).hexdigest()!=digest:
                return reply("The document changed during review. I discarded the results.",verified=False)
            stop()
            passed=sum(check["verified"] for check in checks)
            remaining=tuple(c["topic"] for c in checks if c["verified"] and c["count"]>offset+PAGE_SIZE)
            continuation=(remaining,offset+PAGE_SIZE) if remaining else None
            if remaining:
                sections+='\n\nSay “Show more matches” to continue.'
            return reply(f"{label}\n{passed}/{len(checks)} checks verified · matching excerpts\n\n{sections}",
                         verified=passed==len(checks),document_checks=checks,
                         more_matches=bool(remaining),named_source_ref=remember_source(item,digest,continuation))
        if action == "report":
            digest = table_questions.signature(path)
            headline, content = live_data.render_report(path, stop)
            stop()
            if identity(path) != expected or table_questions.signature(path) != digest:
                return reply("The table changed during analysis. No report saved.")
            location = table_results.publish("report", content, stop)
            table_questions.bind(path, digest)
            return reply(f"{label}\n{headline}\nVerified report saved in {location}\n"
                         "The local HTML file is unencrypted. Ask about the table or say “Open last data report”.",
                         verified=True, table=table_questions.controls())
        if ext == "pdf":
            summary = live_watch.summarize(path, stop)
            digest = summary.digest
        elif ext in TEXT:
            summary, digest = text_summary(path,stop)
        else:
            summary, digest = live_watch.office_summary(path, stop)
        stop()
        if identity(path) != expected or sha256(live_watch.document_bytes(path)).hexdigest() != digest:
            return reply("The document changed while I was reading it. Search again.")
        return reply(str(summary), verified=True, document_summary=True, named_source_ref=remember_source(item,digest))
    except (live_data.TableError, live_files.FileIssue) as exc:
        return reply(str(exc))
    except Exception as error:
        from fastapi import HTTPException
        if isinstance(error, HTTPException):
            raise
        # Workbook, XML and ZIP readers use different exception types. Never
        # include parser messages containing private document contents in chat.
        return reply("I couldn't verify the file. Check that it is readable and hasn't changed.")


def handle(query, token, number, stop, *, repair=None):
    from backend import route_repair
    if not query and token in _repairs:
        repair = _repairs[token]
    result = _handle(query, token, number, stop)
    for key in list(_repairs):
        if key not in _choices:
            _repairs.pop(key,None)
    if repair and result.get("file_search"):
        _repairs[result["file_search"]["ref"]] = repair
    elif repair:
        route_repair.record(repair,result)
    return result


def _handle(query, token, number, stop):
    now = time.monotonic()
    for key, (expiry, _, _) in list(_choices.items()):
        if expiry <= now:
            _choices.pop(key, None)
    action = query[0] if query else (number[1] or (_choices[token][2] if token in _choices else None))
    if action == "report" and (query or number[0] != -1):
        from backend import table_questions, table_results
        table_questions.forget()
        table_results.forget("report")
        result = resolve(query, token, number, stop)
        result.setdefault("table", None)
        return result
    return resolve(query, token, number, stop)


def resolve(query, token, number, stop):
    if query:
        action, tokens, extension = query[:3]
        window = query[3] if len(query)>3 else None
        if window:
            matches, complete = search(tokens, extension, stop, window=window)
        else:
            matches, complete = search(tokens, extension, stop)
        if action in {"summary","report"} or isinstance(action,tuple):
            formats = TABLES if action=="report" else DOCUMENTS
            matches = [item for item in matches if item[0].suffix.lower()[1:] in formats]
        if not matches:
            if (action == "summary" or isinstance(action,tuple)) and extension and extension not in DOCUMENTS:
                return reply(SUMMARY_HINT)
            if action == "report" and extension and extension not in TABLES:
                return reply(REPORT_HINT)
            if window:
                scope = "Downloads" if window.source=="downloaded" or window.downloads_only else "Desktop, Documents and Downloads"
                return reply(f"No matching {extension.upper() or 'file'} {window.source} {window.label} in {scope}."
                             + ("" if complete else " I couldn't check every folder.")
                             + " Try another date or attach the file.")
            return reply(("No matching document found in Desktop, Documents or Downloads." if complete
                          else "I couldn't check every folder and found no match in the files checked.")
                         + " Try a shorter filename.")
        if action != "find" and complete and len(matches) == 1:
            return run_action(matches[0], action, stop)
        if not window:
            matches.sort(key=lambda item: (len(words(item[0].stem)), item[2].casefold()))
        if len(_choices) >= 32:
            _choices.pop(next(iter(_choices)))
        token = secrets.token_hex(16)
        _choices[token] = time.monotonic() + 300, matches[:10], action
        message = ("I found one document." if len(matches)==1 else f"I found {len(matches)} documents.") + f" Choose a number to {LABELS.get(action,'Review').lower()}."
        if window:
            noun = extension.upper() or "file"
            message = (f"I found {len(matches)} {noun}{'s' if len(matches)!=1 else ''} {window.source} {window.label}. "
                       f"Choose a number or filename to {LABELS.get(action,'review').lower()}.")
        if len(matches) > 10:
            message += " Showing the first ten. Use a longer name to narrow the results."
        if not complete:
            message += " I couldn't check all folders."
    elif token not in _choices:
        return reply("That list expired. Find the document again.")
    else:
        index, override = number
        expiry, items, pending = _choices[token]
        action = override or pending
        if index == -1:
            del _choices[token]
            return reply("File search closed.")
        if index == 0 and override and len(items)==1:
            index = 1
        if 1 <= index <= len(items):
            del _choices[token]
            return run_action(items[index-1], action, stop)
        _choices[token] = expiry, items, action
        message = f"Choose a number from the list to {LABELS.get(action,'Review').lower()}."
    labels = [item[2] for item in _choices[token][1]]
    return reply(message + "\n" + "\n".join(f"{n}. {label}" for n, label in enumerate(labels, 1)),
                 file_search={"ref": token, "count": len(labels), "label": LABELS.get(action,"Review")})
