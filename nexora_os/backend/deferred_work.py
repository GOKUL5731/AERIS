"""Explicitly deferred local workflows. Only a freshly chosen window can run one."""

import json
import re
import sqlite3
import time
from contextlib import closing, contextmanager
from uuid import uuid4

from backend import desktop_recovery as journal

KEEP = 7 * 86400
LABEL = "Aeris deferred app workflow"
SAVE = re.compile(
    r"(?:save|keep|pause|park) (?:this |my |the )?(?:desktop |app )?(?:task|workflow) for later[.!?]*"
)
LIST = re.compile(
    r"(?:show|list|show me|what are) (?:my |the )?saved desktop (?:workflows|tasks)[.!?]*"
)
PICK = re.compile(
    r"(resume|continue|discard|cancel|forget) (?:my |the )?saved desktop (?:workflow|task)(?: #?([0-9]{6}))?[.!?]*"
)


def message(text, *, verified=False):
    return dict(
        kind="system",
        reply=text,
        private=True,
        input_kind="saved_task",
        verified=verified,
    )


@contextmanager
def storage():
    with closing(sqlite3.connect(journal.location(), timeout=1)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "CREATE TABLE IF NOT EXISTS deferred(id TEXT PRIMARY KEY,expires REAL,body BLOB)"
        )
        db.execute("DELETE FROM deferred WHERE expires<=?", (time.time(),))
        yield db


def defer(token, stop):
    from backend import app_continuation as flow, live_routines
    import win32crypt

    with flow._lock:
        state = flow._pending.get(token)
        if (
            not state
            or token not in flow._persisted
            or state.question.effect
            or state.saved_id
        ):
            return None
        stop()
        command = live_routines.replay_command(
            state.parts,
            state.corrections,
            start=state.index,
            offset=state.question.offset,
        )
        if not command:
            return None
        with storage() as db:
            row = db.execute(
                "SELECT id,body FROM choices WHERE id=? AND expires>?",
                (journal.key(token), time.time()),
            ).fetchone()
            if not row or not journal.restore(row):
                return None
            if db.execute("SELECT count(*) FROM deferred").fetchone()[0] >= 12:
                return None
            numbers = {
                flow.task_number(key)
                for (key,) in db.execute("SELECT id FROM deferred")
            }
            identifier = uuid4().hex
            while flow.task_number(identifier) in numbers:
                identifier = uuid4().hex
            now = time.time()
            data = dict(
                id=identifier, created=now, command=command, guard=journal.guard_stamp()
            )
            sealed = win32crypt.CryptProtectData(
                json.dumps(data).encode(), LABEL, None, None, None, 1
            )
            stop()
            if state.deadline <= time.monotonic():
                return None
            db.execute(
                "INSERT INTO deferred VALUES(?,?,?)", (identifier, now + KEEP, sealed)
            )
            db.execute("DELETE FROM choices WHERE id=?", (row[0],))
        flow._persisted.remove(token)
        flow._discard(token)
        number = flow.task_number(identifier)
        return message(
            f"Saved the remaining steps on this PC for seven days. Say “Resume saved desktop task {number}”. "
            "You’ll choose a current window before anything runs.",
            verified=True,
        )


def read(row):
    import win32crypt
    from backend import app_work, live_routines

    identifier, expires, blob = row
    description, plain = win32crypt.CryptUnprotectData(blob, None, None, None, 1)
    data = json.loads(plain)
    if (
        description != LABEL
        or data["id"] != identifier
        or data["guard"] != journal.guard_stamp()
        or not data["created"] <= time.time() < expires
        or expires != data["created"] + KEEP
    ):
        return
    command = data["command"]
    parts = tuple(app_work.NEXT_APP.split(command))
    if live_routines.replay_command(parts) == command and app_work.workflow(command):
        return parts


def claim(state):
    """Concurrent reviews are harmless. Only one can consume the remaining plan."""
    try:
        with storage() as db:
            row = db.execute(
                "SELECT * FROM deferred WHERE id=?", (state.saved_id,)
            ).fetchone()
            if row and read(row) == state.parts:
                return (
                    db.execute(
                        "DELETE FROM deferred WHERE id=?", (state.saved_id,)
                    ).rowcount
                    == 1
                )
    except Exception:
        return False
    return False


def available():
    """The dashboard polls for presence only. Never decrypt plans on a timer."""
    path = journal.location()
    if not path.is_file():
        return False
    try:
        with closing(sqlite3.connect(path, timeout=0.25)) as db, db:
            if not db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='deferred'"
            ).fetchone():
                return False
            now = time.time()
            if db.execute(
                "SELECT 1 FROM deferred WHERE expires<=? LIMIT 1", (now,)
            ).fetchone():
                db.execute("DELETE FROM deferred WHERE expires<=?", (now,))
            return bool(
                db.execute(
                    "SELECT 1 FROM deferred WHERE expires>? LIMIT 1", (now,)
                ).fetchone()
            )
    except sqlite3.Error:
        return False


def review(match, stop):
    from backend import app_continuation as flow, app_work

    stop()
    empty = message("No matching saved desktop task. Nothing ran.")
    if not journal.location().is_file():
        return empty
    with storage() as db:
        rows = db.execute(
            "SELECT * FROM deferred ORDER BY rowid DESC LIMIT 12"
        ).fetchall()
        if match and match[2]:
            rows = [row for row in rows if flow.task_number(row[0]) == match[2]]
        if not rows:
            return empty
        if match and len(rows) == 1 and match[1] in {"cancel", "forget", "discard"}:
            stop()
            db.execute("DELETE FROM deferred WHERE id=?", (rows[0][0],))
            return message(
                "Removed the saved task. Earlier changes are still in place.",
                verified=True,
            )
        items = []
        for row in rows:
            try:
                parts = read(row)
            except Exception:
                parts = None
            if parts:
                items.append((row[0], parts, row[1]))
    stop()
    if not items:
        return empty
    if not match or len(rows) != 1:
        lines = []
        tasks = []
        for identifier, parts, expires in items:
            apps = [app_work.parse(part) for part in parts]
            tasks.append(
                dict(
                    number=flow.task_number(identifier),
                    app=apps[0][0],
                    steps=sum(len(a[1]) for a in apps),
                    parts=parts,
                    expires=expires,
                )
            )
            lines.append(
                f"Task {flow.task_number(identifier)} · {apps[0][0]} · {sum(len(a[1]) for a in apps)} steps left"
            )
        result = message(
            "\n".join(lines)
            + "\nSay resume or forget saved desktop task followed by its number.",
            verified=None,
        )
        result["spoken_summary"] = (
            "Choose a saved desktop task by number. Nothing has run."
        )
        result["saved_tasks"] = tasks
        return result
    identifier, parts, _ = items[0]
    app = app_work.parse(parts[0])[0]
    if reason := app_work.control_restriction(app.lower()):
        return message(reason)
    targets = app_work.find_windows(app.lower())
    if any(t.exe in app_work.EXCLUDED for t in targets):
        return message("This application requires manual control.")
    if not 1 <= len(targets) <= 10:
        return message(
            f"Open the intended {app} window and close extra copies, then resume the saved task again."
        )
    windows = tuple(flow.Window.capture(t) for t in targets)
    if not all(w.current() for w in windows):
        return message("The windows changed. Ask to resume the saved task again.")
    stop()
    state = flow.Checkpoint(
        parts, 0, flow.Question(windows), time.monotonic() + 120, saved_id=identifier
    )
    return state.prompt()
