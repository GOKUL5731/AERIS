"""Recover only the exact output prepared for an automation event."""
import hashlib
import os
import re
import stat
import uuid

KEY = "rule=? AND version=? AND entry=?"


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS pdf_sources(
        rule TEXT, version TEXT, entry TEXT, digest TEXT NOT NULL,
        PRIMARY KEY(rule,version,entry))""")
    db.execute("""CREATE TABLE IF NOT EXISTS watch_reports(
        rule TEXT, version TEXT, entry TEXT, name TEXT, digest TEXT, size INTEGER,
        PRIMARY KEY(rule,version,entry))""")
    db.execute("""CREATE TABLE IF NOT EXISTS watch_retries(
        rule TEXT, version TEXT, entry TEXT, attempts INTEGER, due REAL,
        PRIMARY KEY(rule,version,entry))""")


def receipt(db, identity):
    return db.execute("SELECT name,digest,size FROM watch_reports WHERE "+KEY, identity).fetchone()


def prepare(db, identity, folder, data):
    rule = identity[0]
    suffix = ".html" if rule == "tables" else ".txt"
    name = rule + "-" + uuid.uuid4().hex + suffix
    folder.mkdir(parents=True,exist_ok=True)
    staged = folder / ("."+name+".tmp")
    digest = hashlib.sha256(data).hexdigest()
    stream = staged.open("xb")
    try:
        with stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        db.execute("INSERT INTO watch_reports VALUES(?,?,?,?,?,?)", (*identity,name,digest,len(data)))
        db.commit()
    except Exception:
        staged.unlink(missing_ok=True)
        raise
    return name,digest,len(data)


class ChangedOutput(ValueError):
    pass


def verified(path, digest, size):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size != size
            or getattr(info,"st_file_attributes",0) & 1024):
        raise ChangedOutput()
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(65536), b""):
            result.update(chunk)
    if result.hexdigest() != digest:
        raise ChangedOutput()
    return True


def paths(folder, saved):
    name = saved[0]
    if not re.fullmatch(r"(?:pdf|word|powerpoint|daily|weekly|tables)-[0-9a-f]{32}\.(?:txt|html)",name):
        raise ChangedOutput()
    return folder/name,folder/("."+name+".tmp")


def publish(folder, saved, stop):
    target,staged = paths(folder,saved)
    stop()
    if verified(target,*saved[1:]):
        return target
    if not verified(staged,*saved[1:]):
        raise ChangedOutput()
    stop()
    # Windows rename refuses replacement. Keep that guarantee on POSIX too.
    if os.name == "nt":
        staged.rename(target)
    else:
        os.link(staged,target)
        staged.unlink()
    if not verified(target,*saved[1:]):
        raise ChangedOutput()
    return target


def discard(folder, saved):
    _, staged = paths(folder,saved)
    if verified(staged,*saved[1:]):
        staged.unlink()


def retry_delay(db, identity, now):
    previous = db.execute("SELECT attempts FROM watch_retries WHERE "+KEY,identity).fetchone()
    attempts = previous[0] if previous else 0
    delays = (15,60,300)
    if attempts >= len(delays):
        return None
    delay = delays[attempts]
    db.execute("INSERT OR REPLACE INTO watch_retries VALUES(?,?,?,?,?)",(*identity,attempts+1,now+delay))
    return delay


def public_issue(status,details):
    """Never forward event details, file paths or provider exceptions to the panel."""
    if status=="interrupted":
        return "Check Reports for an existing copy before retrying."
    if status not in ("pending","failed","cancelled"):
        return ""
    for prefix,hint in (
        ("File access was denied.","Close apps using the file and check folder access."),
        ("The source or report folder","Check that Downloads and Reports are available."),
        ("The saved or staged report","Check Reports for a changed or missing file."),
        ("The document reader timed out.","Try a smaller document or retry when the PC is idle."),
        ("There is no space","Free some disk space before retrying."),
        ("The document exceeds","Choose a document up to 30 MiB."),
        ("I found no readable text.","Try a searchable PDF."),
        ("The PDF reader failed.","Check for a locked or damaged PDF."),
        ("The table could not","Check the spreadsheet format and column headers."),
        ("No readable document text.","This reader needs selectable document text."),
        ("I couldn't read the document.","Check for encryption, damage or unsupported content."),
        ("Paused before completion","Paused work will resume when the watcher runs again."),
        ("Document contents changed.","Wait for the document to finish syncing."),
        ("Source changed or removed.","The original download changed or moved."),
        ("Schedule elapsed","The scheduled time passed."),
    ):
        if details and details.startswith(prefix):
            return hint
    return "Check the input and retry." if status=="failed" else ""


def explain(error,rule):
    import subprocess
    if isinstance(error,ChangedOutput):
        return "The saved or staged report changed or is missing. Check Reports before retrying."
    if isinstance(error,PermissionError):
        return "File access was denied. Close any file lock and check folder permissions."
    if isinstance(error,FileNotFoundError):
        return "The source or report folder is unavailable."
    if isinstance(error,subprocess.TimeoutExpired):
        return "The document reader timed out."
    if isinstance(error,OSError):
        if error.errno == 28:
            return "There is no space left for the report."
        return "A local file could not be read or saved."
    if str(error)=="Document is larger than 30 MiB":
        return "The document exceeds the 30 MiB limit."
    if rule == "pdf":
        if str(error) in {"No readable text","No extractable text"}:
            return "I found no readable text. Try a searchable PDF."
        return "The PDF reader failed. Check whether the PDF is damaged or locked."
    if rule == "tables":
        return "The table could not be analyzed. Check its format, headers and data rows."
    if rule in ("word","powerpoint"):
        if str(error)=="No readable text":
            return "No readable document text. Images and speaker notes are excluded."
        return "I couldn't read the document. Check for damage, encryption, linked content or unsupported formatting."
    return "The local system check did not finish."
