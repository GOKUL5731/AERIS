"""Windows-local memory for verified workflow label corrections."""

from contextlib import closing
from dataclasses import dataclass
import hashlib
import json
import os
import re
import sqlite3
import time

import psutil

TTL = 30 * 86400
DESCRIPTION = "Aeris verified control correction"
MANAGE = re.compile(
    r"(show|list|forget|clear) (?:my |all )?(?:learned |saved )?(?:button|control) corrections[.!?]*"
)


@dataclass(frozen=True)
class Match:
    window: object
    offset: int
    label: str


def location():
    from backend import desktop_recovery

    return desktop_recovery.location().with_name("control-corrections.sqlite3")


def identity(parts, index, offset, window):
    from backend.live_routines import replay_command
    from backend.app_work import parse

    command = replay_command(parts)
    if not command or len(command) > 850 or re.search(r"@|https?://|\d{5}", command):
        return
    step = parse(parts[index])[1][offset]
    if step["verb"] not in ("click", "press") or not step["expected"]:
        return
    proc = psutil.Process(window.target.pid)
    if proc.create_time() != window.born:
        return
    path = os.path.normcase(proc.exe())
    if not path:
        return
    scope = json.dumps([command.casefold(), index, offset, window.target.exe, path])
    return hashlib.sha256(scope.encode()).hexdigest(), step


def remember(parts, index, offset, window, label):
    """Only called after the selected replacement has produced the expected effect."""
    try:
        import win32crypt
        import pywintypes
        from backend.live_routines import replay_command

        if not replay_command(parts, ((index, offset, label),)):
            return
        scoped = identity(parts, index, offset, window)
        if not scoped:
            return
        key, step = scoped
        if label.casefold() == step["label"].casefold():
            return
        now = time.time()
        data = dict(
            key=key,
            app=window.target.exe,
            original=step["label"],
            label=label,
            verified=now,
        )
        try:
            blob = win32crypt.CryptProtectData(
                json.dumps(data).encode(), DESCRIPTION, None, None, None, 1
            )
        except pywintypes.error:
            # A vault failure must not invalidate or repeat a completed action.
            return
        path = location()
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path, timeout=0.25)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS corrections(id TEXT PRIMARY KEY,stamp REAL,body BLOB)"
            )
            db.execute("DELETE FROM corrections WHERE stamp<=?", (now - TTL,))
            db.execute(
                "INSERT OR REPLACE INTO corrections VALUES(?,?,?)", (key, now, blob)
            )
            db.execute(
                "DELETE FROM corrections WHERE rowid NOT IN (SELECT rowid FROM corrections ORDER BY stamp DESC LIMIT 100)"
            )
    except (ImportError, OSError, ValueError, sqlite3.Error, psutil.Error):
        return


def unpack(row):
    import win32crypt

    key, stamp, body = row
    if not 0 <= time.time() - stamp < TTL:
        return
    try:
        name, plain = win32crypt.CryptUnprotectData(body, None, None, None, 1)
        data = json.loads(plain)
        if name == DESCRIPTION and data["key"] == key and data["verified"] == stamp:
            return data
    except Exception:
        return


def recall(parts, index, offset, window):
    path = location()
    if not path.is_file():
        return
    try:
        scoped = identity(parts, index, offset, window)
        if not scoped:
            return
        with closing(sqlite3.connect(path, timeout=0.25)) as db:
            row = db.execute(
                "SELECT * FROM corrections WHERE id=?", (scoped[0],)
            ).fetchone()
        data = row and unpack(row)
        if data:
            from backend.live_routines import replay_command

            if replay_command(parts, ((index, offset, data["label"]),)):
                return data["label"]
    except (ImportError, OSError, ValueError, sqlite3.Error, psutil.Error):
        return


def manage(action):
    path = location()
    if not path.is_file():
        return "No saved control corrections."
    with closing(sqlite3.connect(path, timeout=0.5)) as db, db:
        if action in ("forget", "clear"):
            count = db.execute("DELETE FROM corrections").rowcount
            return f"Cleared {count} saved control corrections."
        db.execute("DELETE FROM corrections WHERE stamp<=?", (time.time() - TTL,))
        rows = db.execute(
            "SELECT * FROM corrections ORDER BY stamp DESC LIMIT 100"
        ).fetchall()
    lines = [
        f"{d['app']} · {d['original']} → {d['label']}"
        for row in rows
        if (d := unpack(row))
    ]
    return "\n".join(lines) or "No saved control corrections."
