"""Reversible, approved Windows moves within Downloads. No recursive traversal."""

from contextlib import closing
from pathlib import Path
import os
import sqlite3
import time
import uuid

from backend import live_skills
from backend.live_watch import DOWNLOADS
from backend.live_workbench import reparse

GROUPS = {
    "Pictures": "png jpg jpeg webp bmp gif heic".split(),
    "Video": "mp4 mov webm avi mkv".split(),
    "Audio": "mp3 wav ogg m4a flac".split(),
    "Papers": "pdf doc docx ppt pptx txt md".split(),
    "Tables": "csv tsv xlsx xls".split(),
    "Archives": "zip 7z rar tar gz".split(),
}


def category(name):
    return next((group for group, exts in GROUPS.items() if Path(name).suffix.lower()[1:] in exts), None)


def identity(path):
    st = path.lstat()
    return f"{st.st_dev}/{st.st_ino}/{st.st_size}/{st.st_mtime_ns}"


def eligible(path):
    if not path.is_file() or reparse(path):
        return False
    st = path.stat()
    return st.st_mtime < time.time() - 120 and not getattr(st, "st_file_attributes", 0) & 6


def paths(folder, name, undo):
    if (
        not name
        or Path(name).name != name
        or ":" in name
        or name.startswith((".", "~"))
        or name.endswith((" ", "."))
        or not name.isprintable()
        or len(name) > 100
        or not category(name)
    ):
        return None
    original = folder / name
    organized = folder / ("Aeris " + category(name)) / name
    src, dst = (organized, original) if undo else (original, organized)
    parent = organized.parent
    if os.path.lexists(parent) and (reparse(parent) or not parent.is_dir()):
        return None
    if not eligible(src) or os.path.lexists(dst):
        return None
    return src, dst


def organize(kind, stop, confirm, folder=None):
    folder = folder or DOWNLOADS
    if not folder.is_dir() or reparse(folder):
        raise ValueError("Use a standard Downloads folder.")
    undo = kind == "undo_sort"
    live_skills.DB.parent.mkdir(exist_ok=True)
    with closing(sqlite3.connect(live_skills.DB)) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS file_moves (
         id INTEGER PRIMARY KEY, batch TEXT, filename TEXT, identity TEXT, undone INTEGER DEFAULT 0)""")
        batch = uuid.uuid4().hex
        if undo:
            todo = db.execute("""SELECT id,filename,identity FROM file_moves WHERE undone=0
            AND batch=(SELECT batch FROM file_moves WHERE undone=0 ORDER BY id DESC LIMIT 1)
            ORDER BY id DESC LIMIT 10""")
        else:
            todo = ((None, path.name, None) for path in folder.iterdir())
        plan = []
        for row, name, old in todo:
            stop()
            pair = paths(folder, name, undo)
            if pair:
                src, dst = pair
                key = identity(src)
                if old and old != key:
                    continue
                plan.append((row, name, src, dst, key))
            if len(plan) == 10:
                break
        if not plan:
            return "No eligible moves. New, changed, conflicting and unsupported files are left alone."
        preview = "\n".join(
            f"{src.relative_to(folder)} → {dst.relative_to(folder)}" for _, _, src, dst, _ in plan
        )
        if kind == "preview_sort":
            return "Downloads preview. Nothing moved.\n" + preview
        if not confirm("the local dashboard", f"Move these {len(plan)} files in Downloads?\n" + preview):
            return None
        moved = 0
        for row, name, src, dst, key in plan:
            stop()
            if paths(folder, name, undo) != (src, dst) or identity(src) != key:
                continue
            dst.parent.mkdir(exist_ok=True)
            if paths(folder, name, undo) != (src, dst):
                continue
            if os.name != "nt":
                raise OSError("Moves require Windows non-replacing rename.")
            try:
                if not undo:
                    with db:
                        record = db.execute(
                            "INSERT INTO file_moves(batch,filename,identity) VALUES(?,?,?)",
                            (batch, name, key),
                        )
                src.rename(dst)
            except OSError:
                if not undo:
                    with db:
                        db.execute("UPDATE file_moves SET undone=1 WHERE id=?", (record.lastrowid,))
                continue
            if identity(dst) != key:
                raise OSError("File changed during move.")
            if undo:
                with db:
                    db.execute("UPDATE file_moves SET undone=1 WHERE id=?", (row,))
            moved += 1
        return f"Verified {moved} of {len(plan)} moves. " + (
            "Existing files were preserved."
            if undo
            else "Say Undo Downloads organization to restore unchanged files."
        )
