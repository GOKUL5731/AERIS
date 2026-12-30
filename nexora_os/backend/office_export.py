"""Local Office conversions from the picker or a verified Downloads selection."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import uuid

from backend import live_files, live_projects, live_workbench

TYPES = {"docx":"Word","pptx":"PowerPoint","xlsx":"Excel"}
LIMIT = 32 * 1024**2
_exports = {}


class ExportError(ValueError):
    pass


def parse(text):
    text = " ".join(text.lower().split()).rstrip(".!?")
    if re.fullmatch(r"open (?:my |the )?(?:last |latest )?(?:exported|converted) pdf(?: #[0-9a-f]{32})?",text):
        return "open"
    match = re.fullmatch(
        r"(?:(?:convert|export|save|turn) )?(?:(?:my|the|this|an?|selected) )?"
        r"(word|docx|excel|xlsx|spreadsheet|workbook|powerpoint|pptx?|slides|presentation|office|document|file)"
        r"(?: document| file| presentation| slides| workbook| sheet)? (?:to|as|into) (?:a )?pdf(?: file)?",text)
    if match:
        value = match[1]
        if value in ("docx","word"):
            return "docx"
        if value in ("excel","xlsx","spreadsheet","workbook"):
            return "xlsx"
        if value in ("powerpoint","ppt","pptx","slides","presentation"):
            return "pptx"
        return "office"


def open_export(command,stop):
    stop()
    token = command.split("#",1)[1].lower().rstrip(" .!?") if "#" in command else next(reversed(_exports),None)
    if token not in _exports:
        raise ExportError("No matching PDF export from this Windows session.")
    path,size,digest = _exports[token]
    try:
        live_files.folder(path.parent)
        from backend import desktop_research
        valid = ((path.parent==live_projects.ROOT/"Exports" or path.parent==desktop_research.target_dir())
                 and not live_workbench.reparse(path)
                 and path.is_file() and path.stat().st_nlink==1 and path.stat().st_size==size
                 and hashlib.sha256(path.read_bytes()).hexdigest()==digest)
    except (live_files.FileIssue,OSError):
        valid = False
    if not valid:
        _exports.pop(token,None)
        raise ExportError("The PDF changed or is unavailable. Nothing opened.")
    stop()
    os.startfile(str(path))
    return "Asked Windows to open the verified PDF."


def original(path):
    live_files.folder(path.parent)
    if (live_workbench.reparse(path) or not path.is_file() or path.stat().st_nlink!=1
            or not path.name.isprintable() or path.stat().st_size>LIMIT):
        raise ExportError("Choose a local, unlinked Office file up to 32 MB.")
    # Do not strip Windows download protection when staging a private copy.
    try:
        with open(str(path)+":Zone.Identifier","rb"):
            raise ExportError("This file has Windows origin protection. Use Office's protected view to review it first.")
    except FileNotFoundError:
        pass
    with path.open("rb") as stream:
        data = stream.read(LIMIT+1)
    if not data or len(data)>LIMIT:
        raise ExportError("Choose a nonempty Office file up to 32 MB.")
    return data


def convert(mode,stop,signal):
    path = live_workbench.picker(mode)
    if not path:
        raise ExportError("Selection cancelled. No PDF saved.")
    return convert_path(path,mode,stop,signal)


def convert_path(path,mode,stop,signal,*,desktop=False,digest="",check_source=None):
    from backend import desktop_research
    ext = path.suffix.lower().lstrip(".")
    if ext not in TYPES or mode not in ("office",ext):
        raise ExportError("Choose a matching DOCX, PPTX or XLSX file.")
    stop()
    signal("document")
    data = original(path)
    if digest and hashlib.sha256(data).hexdigest()!=digest:
        raise ExportError("The document changed. Ask for a fresh summary.")
    if check_source:
        check_source()
    pdf,result=render_pdf(data,ext,stop,signal)
    if original(path)!=data:
        raise ExportError("A file changed during conversion. Retry with a stable copy.")
    if check_source:
        check_source()
    stem = re.sub(r"[^\w -]","_",path.stem)[:60].strip() or "Document"
    target=desktop_research.target_dir() if desktop else exports_folder()
    live_files.folder(target)
    saved,token=publish_pdf(target,stem,pdf,result,stop)
    count = result["pages"]
    text = f"Exported {path.name} with {TYPES[ext]}. Verified {count} PDF page{'s' if count!=1 else ''}. Your original is unchanged."
    if result.get("note"):
        text += "\n"+result["note"]
    return text+"\n"+str(saved),result["previews"],token


def render_pdf(data,ext,stop,signal):
    with tempfile.TemporaryDirectory(prefix="AerisPDF-") as tmp:
        folder = Path(tmp)
        source = folder/("source."+ext)
        source.write_bytes(data)
        worker = Path(__file__).with_name("office_worker.py")
        with subprocess.Popen([sys.executable,"-I",str(worker),str(source)],cwd=folder,
                              creationflags=subprocess.CREATE_NO_WINDOW,stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL) as proc:
            deadline = time.monotonic()+90
            try:
                while proc.poll() is None:
                    stop()
                    if time.monotonic()>deadline:
                        raise ExportError("Office did not finish within 90 seconds. Check for a dialog and retry.")
                    time.sleep(.1)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
        if proc.returncode:
            raise ExportError("The PDF worker stopped before verification. No PDF was published.")
        result = json.loads((folder/"result.json").read_text("utf8"))
        if "error" in result:
            raise ExportError(result["error"])
        signal("verification")
        stop()
        pdf = (folder/"output.pdf").read_bytes()
        if hashlib.sha256(pdf).hexdigest()!=result["digest"]:
            raise ExportError("A file changed during conversion. Retry with a stable copy.")
        return pdf,result


def exports_folder():
    root = live_projects.ROOT
    live_files.folder(root.parent)
    root.mkdir(exist_ok=True)
    live_files.folder(root)
    target = root/"Exports"
    target.mkdir(exist_ok=True)
    live_files.folder(target)
    return target


def verify_copy(path,data,identity):
    failure=ExportError(f"I couldn't verify {path}. Check the file before using it.")
    info=live_files.regular(path)
    if info[2]!=len(data):
        raise failure
    with path.open("rb") as stream:
        opened=os.fstat(stream.fileno())
        if (not os.path.samestat(opened,identity) or opened.st_nlink!=1
                or stream.read(len(data)+1)!=data):
            raise failure
    if live_files.regular(path)!=info:
        raise failure


def save_copy(saved,data,stop):
    """Only expose the final filename after a complete, checked write."""
    stop()
    parent=live_files.folder(saved.parent)
    live_files.component(saved.name)
    stage=saved.with_name(f"Aeris-stage-{uuid.uuid4().hex}.tmp")
    identity=None
    try:
        with stage.open("xb") as output:
            identity=os.fstat(output.fileno())
            if output.write(data)!=len(data):
                raise ExportError("Incomplete write. No copy published.")
        stop()
        if (live_files.folder(saved.parent)!=parent or not os.path.samestat(identity,stage.lstat())
                or stage.lstat().st_nlink!=1 or stage.read_bytes()!=data):
            raise ExportError("The staged copy changed. No copy published.")
        live_files.publish(stage,saved)
        published=identity
        identity=None
    finally:
        if identity is not None:
            try:
                if live_files.folder(saved.parent)==parent and os.path.samestat(identity,stage.lstat()):
                    stage.unlink()
            except FileNotFoundError:
                pass
    verify_copy(saved,data,published)
    return published


def publish_pdf(target,stem,pdf,result,stop):
    saved = target/f"{stem}-{uuid.uuid4().hex[:10]}.pdf"
    if hashlib.sha256(pdf).hexdigest()!=result.get("digest"):
        raise ExportError("The PDF changed before saving. No PDF published.")
    save_copy(saved,pdf,stop)
    return saved,register_pdf(saved,pdf,result)


def register_pdf(saved,pdf,result):
    """Register an already read-back PDF for the Windows chat's open button."""
    if hashlib.sha256(pdf).hexdigest()!=result["digest"]:
        raise ExportError("The PDF no longer matches the verified conversion.")
    token = uuid.uuid4().hex
    if len(_exports)>=12:
        _exports.pop(next(iter(_exports)))
    _exports[token] = (saved,len(pdf),result["digest"])
    return token
