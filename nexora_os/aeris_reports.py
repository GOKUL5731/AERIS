"""One delivery operation for the paired relay. The phone supplies text, never a path."""

from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import tempfile
import threading
import time

if __package__:
    from .edge_runtime import EdgeJournal
else:
    from edge_runtime import EdgeJournal

_lock = threading.Lock()


def desktop_path():
    from win32com.shell import shell, shellcon

    return Path(shell.SHGetFolderPath(0, shellcon.CSIDL_DESKTOPDIRECTORY, None, 0))


def plain(path, directory=False):
    info = path.lstat()
    valid = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)
    return (
        valid
        and not getattr(info, "st_file_attributes", 0)
        & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def deliver(job, desktop, database, authorized, stop):
    owner, identity = job.get("owner"), job.get("id")
    text = job.get("text")
    fmt = job.get("format", "txt")
    if fmt not in ("txt", "docx", "xlsx", "pptx", "pdf"):
        return {"status": "invalid"}
    if not (
        isinstance(identity, str)
        and re.fullmatch(r"\d{13}-[a-f0-9]{32}", identity)
        and isinstance(owner, str)
        and re.fullmatch("[a-f0-9]{64}", owner)
        and isinstance(text, str)
        and text.strip()
        and "\0" not in text
    ):
        return {"status": "invalid"}
    data = text.encode("utf-8")
    digest = sha256(data).hexdigest()
    if digest != job.get("digest") or len(data) > 8000:
        return {"status": "invalid"}

    def guard():
        stop()
        if (
            not authorized(owner)
            or not -300000 <= time.time() * 1000 - int(identity[:13]) < 86400000
        ):
            raise PermissionError("Registration removed or expired")

    name = "Aeris-" + identity + "." + fmt
    source_bytes = len(data)
    dest = desktop / "Aeris Reports"
    target = dest / name
    task_id = "report_" + identity
    task = {
        "task_id": task_id,
        "actions": [{"owner": owner, "digest": digest, "file": name}],
    }
    guard()
    if not plain(desktop, True):
        return {"status": "blocked"}
    if fmt != "txt":
        if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", text):
            return {"status": "invalid"}
    with _lock, closing(EdgeJournal(database)) as journal:
        guard()
        try:
            previous = journal.begin(task)
        except ValueError:
            return {"status": "conflict"}
        checkpoint = journal.step(task_id, 0)
        if previous and not previous.get("ok"):
            return {"status": "conflict"}
        if not checkpoint:
            journal.start_step(task_id, 0)
        dest.mkdir(exist_ok=True)
        if not plain(dest, True):
            return {"status": "blocked"}
        # A renderer upgrade may change the bytes of an identical source.
        # Check the original receipt, including a crash after finish_step.
        if previous or (checkpoint and checkpoint["status"] == "SUCCESS"):
            if not os.path.lexists(target):
                return {"status": "changed"}
            receipt = previous or json.loads(checkpoint["result"])
            proof = receipt["verification"]
            size = proof.get("output_bytes") if fmt != "txt" else source_bytes
            expected = proof.get("output_digest") if fmt != "txt" else digest
            if (
                not plain(target)
                or target.stat().st_size != size
                or proof.get("verified") is not True
                or proof.get("file") != name
                or proof.get("digest") != digest
                or proof.get("bytes") != source_bytes
            ):
                return {"status": "conflict"}
            actual = sha256()
            with target.open("rb") as stream:
                for chunk in iter(lambda: stream.read(65536), b""):
                    actual.update(chunk)
            if actual.hexdigest() != expected:
                return {"status": "conflict"}
            guard()
            if not previous:
                journal.finish(task_id, receipt)
            return {"status": "saved", "verification": proof}
        if fmt != "txt":
            if __package__:
                from .aeris_office import render
            else:
                from aeris_office import render
            try:
                data = render(text, fmt)
            except Exception:
                return {"status": "unconfirmed"}
            guard()
        if not os.path.lexists(target):
            with tempfile.NamedTemporaryFile(
                dir=dest, delete=False, prefix=".aeris-", suffix=".tmp"
            ) as handle:
                tmp = Path(handle.name)
                try:
                    handle.write(data)
                    handle.flush()
                    os.fsync(handle.fileno())
                except BaseException:
                    handle.close()
                    tmp.unlink(missing_ok=True)
                    raise
            try:
                guard()
                if not plain(dest, True):
                    return {"status": "blocked"}
                try:
                    os.link(
                        tmp, target
                    )  # publish complete content only if this name is unused
                except FileExistsError:
                    pass
            finally:
                tmp.unlink(missing_ok=True)
        guard()
        if (
            not plain(target)
            or target.stat().st_size != len(data)
            or target.read_bytes() != data
        ):
            return {"status": "conflict"}
        proof = {
            "verified": True,
            "digest": digest,
            "file": name,
            "bytes": source_bytes,
        }
        if fmt != "txt":
            proof.update(output_bytes=len(data), output_digest=sha256(data).hexdigest())
        if not previous:
            result = {
                "task_id": task_id,
                "ok": True,
                "status": "SUCCESS",
                "verification": proof,
            }
            journal.finish_step(task_id, 0, result)
            journal.finish(task_id, result)
        return {"status": "saved", "verification": proof}


def handle(job):
    import aeris_devices
    from backend.presence import check_stop, HTTPException

    try:
        return deliver(
            job,
            desktop_path(),
            aeris_devices.STORE.with_name("reports.sqlite3"),
            lambda key: key in aeris_devices.registered(),
            check_stop,
        )
    except (PermissionError, HTTPException):
        return {"status": "blocked"}
    except (OSError, sqlite3.Error, ValueError, TypeError, UnicodeError):
        return {"status": "unconfirmed"}
