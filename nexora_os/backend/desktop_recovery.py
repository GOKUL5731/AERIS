"""Short-lived local Windows receipts for pending, verifiable desktop choices."""
from contextlib import closing
from contextvars import ContextVar
from dataclasses import replace
from functools import wraps
from uuid import uuid4
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import time

import psutil


def location():
    from backend import presence
    root = presence.DATA
    if root == presence.ROOT / "data" and os.environ.get("AERIS_DATA_ROOT"):
        root = Path(os.environ["AERIS_DATA_ROOT"])
    return root / "desktop-recovery.sqlite3"


def guard_stamp():
    from backend import presence
    try:
        return (presence.DATA / "emergency_stop.json").stat().st_mtime_ns
    except FileNotFoundError:
        return 0


def key(token):
    return hashlib.sha256(token.encode()).hexdigest()


def eligible(state):
    from backend import app_work, app_controls, live_routines
    q = state.question
    if q.spatial_stamp or q.profiles or not 1 <= len(q.windows) <= 10 or q.effect not in ("","accessible","visual"):
        return False
    if any(w.target.exe in app_controls.EXCLUDED or len(w.title)>400 for w in q.windows):
        return False
    if any(app_work.SENSITIVE.search(label) or re.search(r"@|https?://|\d{5}",label) for label in q.labels):
        return False
    if q.single_action:
        if not q.effect or len(state.parts)!=1:
            return False
        parsed = app_controls.parse_control(state.parts[0])
        if not parsed:
            return False
        verb,label,app,expected = parsed
        if q.single_action != (verb,label,expected):
            return False
        part = f"Use {app} to {verb} {label}" + (f" and verify {expected} appears" if expected else "")
        return bool(live_routines.replay_command((part,)))
    if not live_routines.replay_command(state.parts,state.corrections):
        return False
    if not app_work.workflow(" then ".join(state.parts)):
        return False
    return (0 <= state.index < len(state.parts) and
            0 <= q.offset < len(app_work.parse(state.parts[state.index])[1]))


_flight = ContextVar("desktop_flight",default=None)


def journal(function):
    """Keep one recoverable position until the whole request returns normally."""
    @wraps(function)
    def invoke(*args,**kwargs):
        if _flight.get() is not None:
            return function(*args,**kwargs)
        slot = {"token":uuid4().hex, "used":False}
        handle = _flight.set(slot)
        try:
            return function(*args,**kwargs)
        finally:
            _flight.reset(handle)
            if slot["used"]:
                try:
                    consume(key(slot["token"]))
                except sqlite3.Error:
                    # Expiry and window validation still apply to a leftover row.
                    pass
    return invoke


def dispatch_record(state, visual):
    """Prepare opaque bytes. Only the worker can mark a step ready for verification."""
    slot = _flight.get()
    if not slot or not state:
        return
    method = "visual" if visual else "accessible"
    state = replace(state,deadline=time.monotonic()+120,
                    question=replace(state.question,effect=method))
    result = encode(slot["token"],state)
    if result:
        identifier,expiry,body = result
        path = location()
        path.parent.mkdir(exist_ok=True,parents=True)
        with closing(sqlite3.connect(path,timeout=1)) as db,db:
            db.execute("CREATE TABLE IF NOT EXISTS choices(id TEXT PRIMARY KEY,expires REAL,body BLOB)")
        slot["used"] = True
        return dict(path=str(path),id=identifier,expires=expiry,body=body.hex(),
                    owner=os.getpid(),born=psutil.Process().create_time())


def encode(token,state):
    if os.name != "nt" or not eligible(state):
        return False
    import win32crypt
    from backend import presence

    remaining = state.deadline - time.monotonic()
    if not 0 < remaining <= 120:
        return False
    q = state.question
    expiry = time.time()+remaining
    payload = dict(version=1,key=key(token),expires=expiry,deadline=state.deadline,
                   boot=psutil.boot_time(),guard=guard_stamp(),parts=state.parts,
                   index=state.index,corrections=state.corrections,labels=q.labels,
                   effect=q.effect,action=q.single_action,offset=q.offset,
                   windows=[(w.target.hwnd,w.target.pid,w.target.exe,w.born,w.title) for w in q.windows])
    sealed = win32crypt.CryptProtectData(json.dumps(payload).encode(),"Aeris desktop choice",None,None,None,1)
    return payload["key"],expiry,sealed


def save(token,state):
    from backend import presence
    row = encode(token,state)
    if not row:
        return False
    path = location()
    path.parent.mkdir(exist_ok=True,parents=True)
    with closing(sqlite3.connect(path,timeout=1)) as db,db:
        db.execute("CREATE TABLE IF NOT EXISTS choices(id TEXT PRIMARY KEY,expires REAL,body BLOB)")
        db.execute("DELETE FROM choices WHERE expires<=?",(time.time(),))
        presence.check_stop()
        slot = _flight.get()
        if slot:
            db.execute("DELETE FROM choices WHERE id=?",(key(slot["token"]),))
        db.execute("INSERT INTO choices VALUES(?,?,?)",row)
        db.execute("DELETE FROM choices WHERE rowid NOT IN (SELECT rowid FROM choices ORDER BY rowid DESC LIMIT 12)")
    return True


def inspect_pending():
    """Read a bounded snapshot without consuming, renewing or reissuing choices."""
    path = location()
    if not path.is_file():
        return []
    with closing(sqlite3.connect(path,timeout=.25)) as db:
        rows = db.execute("SELECT id,body FROM choices WHERE expires>? ORDER BY rowid DESC LIMIT 12",
                          (time.time(),)).fetchall()
    valid = []
    for row in rows:
        try:
            state = restore(row)
            if state:
                valid.append((row[0],state))
        except Exception:
            # A broken receipt or closed process cannot stand in for a different task.
            continue
    return valid


def consume(identifier=None):
    path = location()
    if not path.is_file():
        return
    with closing(sqlite3.connect(path,timeout=1)) as db,db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM choices WHERE expires<=?",(time.time(),))
        row = db.execute("SELECT id,body FROM choices WHERE ? IS NULL OR id=? ORDER BY rowid DESC LIMIT 1",
                         (identifier,identifier)).fetchone()
        if row:
            db.execute("DELETE FROM choices WHERE id=?",(row[0],))
            return row


def cleanup(all_choices=False):
    path = location()
    if not path.is_file():
        return
    with closing(sqlite3.connect(path,timeout=1)) as db,db:
        db.execute("DELETE FROM choices WHERE ? OR expires<=?",(all_choices,time.time()))
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='deferred'").fetchone():
            db.execute("DELETE FROM deferred WHERE ? OR expires<=?",(all_choices,time.time()))


def available():
    """Expose only a boolean to the local dashboard. Remove expired crash remnants."""
    path = location()
    if not path.is_file():
        return False
    try:
        with closing(sqlite3.connect(path,timeout=.25)) as db,db:
            now = time.time()
            if db.execute("SELECT 1 FROM choices WHERE expires<=? LIMIT 1",(now,)).fetchone():
                db.execute("DELETE FROM choices WHERE expires<=?",(now,))
            return bool(db.execute("SELECT 1 FROM choices WHERE expires>? LIMIT 1",(now,)).fetchone())
    except sqlite3.Error:
        return False


def restore(row):
    from backend.app_continuation import Checkpoint, Question, Window
    from backend.desktop_context import Target
    import win32crypt

    description,raw = win32crypt.CryptUnprotectData(row[1],None,None,None,1)
    data = json.loads(raw)
    remaining = min(data["expires"]-time.time(), data["deadline"]-time.monotonic())
    if (description!="Aeris desktop choice" or data["version"]!=1 or data["key"]!=row[0]
            or abs(data["boot"]-psutil.boot_time())>2 or data["guard"]!=guard_stamp()
            or not 0 < remaining <= 120):
        return
    windows = tuple(Window(Target(hwnd,pid,exe),born,title) for hwnd,pid,exe,born,title in data["windows"])
    question = Question(windows,tuple(data["labels"]),data["offset"],effect=data["effect"],
                        single_action=tuple(data["action"]))
    state = Checkpoint(tuple(data["parts"]),data["index"],question,time.monotonic()+remaining,
                       tuple(tuple(item) for item in data["corrections"]))
    if eligible(state) and all(window.current() for window in windows):
        return state
