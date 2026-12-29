"""Verified table results from this Windows session. No user-supplied open paths."""

from hashlib import sha256
from pathlib import Path
import os
from uuid import uuid4

_recent = {}
_formats = {"workbook": ("clean", ".xlsx"), "report": ("data", ".html")}


def forget(kind):
    _recent.pop(kind, None)


def publish(kind, content, stop, destination=None):
    from backend.live_projects import ROOT
    from backend.live_workbench import reparse
    from backend.live_data import TableError

    stop()
    folder = Path(destination) if destination else ROOT / "Reports"
    folder.mkdir(parents=True, exist_ok=True)
    if reparse(folder):
        raise TableError("Choose a reports folder without a redirect.")
    prefix, suffix = _formats[kind]
    path = folder / f"{prefix}-{uuid4().hex[:12]}{suffix}"
    stop()
    with path.open("xb") as stream:
        stream.write(content)
    if path.read_bytes() != content:
        raise OSError("Saved file verification failed.")
    if destination is None:
        _recent[kind] = (path, len(content), sha256(content).digest())
    return path


def open_recent(kind, stop):
    from backend.live_projects import ROOT
    from backend.live_workbench import reparse

    item = _recent.get(kind)
    if item is None:
        return f"No verified {kind} yet in this Windows session."
    path, size, digest = item
    stop()
    try:
        trusted = (
            path.parent == ROOT / "Reports"
            and not reparse(path.parent)
            and not reparse(path)
            and path.is_file()
            and path.stat().st_size == size
            and sha256(path.read_bytes()).digest() == digest
        )
    except OSError:
        trusted = False
    if not trusted:
        forget(kind)
        return f"The {kind} changed or is unavailable. Nothing opened."
    stop()
    os.startfile(str(path))
    return f"Asked Windows to open the verified {kind}."
