"""Windows-only launcher for verified local records projects."""
from contextlib import closing
import hashlib
import json
import os
import re
import secrets
import sqlite3
import stat
import threading
import time

from .records_service import create_server

_lock = threading.Lock()
_sessions = {}
_TIMEOUT = 12
_FILES = {"project.json", "schema.sql", "app.py", "index.html", "main.js",
          "style.css", "verify.py", "Start.cmd", "README.md", "build.json"}


def remember(folder, hashes):
    from backend import live_skills

    with closing(sqlite3.connect(live_skills.DB, timeout=2)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS verified_apps (folder TEXT UNIQUE, hashes TEXT)")
        db.execute("INSERT OR REPLACE INTO verified_apps VALUES (?,?)", (folder.name, json.dumps(hashes)))


def _plain(path, directory=False):
    info = path.lstat()
    expected = stat.S_ISDIR if directory else stat.S_ISREG
    if (not expected(info.st_mode) or getattr(info, "st_file_attributes", 0) & 1024
            or not directory and info.st_nlink != 1):
        raise ValueError("Unexpected link or file type")
    return info


def _database(folder):
    _plain(folder.parent, True)
    _plain(folder, True)
    for suffix in ("", "-wal", "-shm", "-journal"):
        try:
            _plain(folder / ("records.sqlite3" + suffix))
        except FileNotFoundError:
            pass
    return folder / "records.sqlite3"


def _lookup(subject):
    from backend import live_projects, live_skills

    if not live_skills.DB.exists():
        return None
    with closing(sqlite3.connect(live_skills.DB, timeout=2)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='verified_apps'").fetchone():
            return None
        for name, manifest in db.execute("SELECT folder, hashes FROM verified_apps ORDER BY rowid DESC"):
            match = re.fullmatch(r"([a-z0-9-]{1,41})-[0-9a-f]{10}", name)
            if match and (not subject or subject == match[1]):
                return live_projects.ROOT / name, json.loads(manifest)


def _snapshot(folder, hashes):
    if set(hashes) != _FILES:
        raise ValueError("Incomplete receipt")
    _database(folder)
    assets = {}
    for name in _FILES:
        path = folder / name
        if _plain(path).st_size > 2_000_000:
            raise ValueError("Unexpected size")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != hashes[name]:
            raise ValueError("Changed asset")
        assets[name] = data
    return assets


class Session:
    def __init__(self, folder, assets, stop):
        self.done = threading.Event()
        self.shown = threading.Event()
        self.challenge = None
        self.stop = stop
        self.folder = folder
        self.http = create_server(_database(folder), assets, self.guard, self.ready)
        self.http.timeout = 0.35
        self.thread = threading.Thread(target=self.run, name="Aeris records", daemon=True)
        self.thread.start()

    def guard(self):
        self.stop()
        if self.done.is_set():
            raise OSError("Session closed")
        _database(self.folder)

    def ready(self, token):
        if token and token == self.challenge:
            self.shown.set()

    def run(self):
        try:
            with self.http:
                while not self.done.is_set():
                    self.guard()
                    self.http.handle_request()
        except (OSError, ValueError, sqlite3.Error):
            self.done.set()
        except Exception as error:
            from fastapi import HTTPException
            self.done.set()
            if not isinstance(error, HTTPException):
                raise

    def close(self):
        self.done.set()
        self.thread.join(timeout=2)

    def show(self):
        self.guard()
        self.challenge = secrets.token_hex(16)
        self.shown.clear()
        try:
            os.startfile(self.http.origin + "/#" + self.http.ticket + "." + self.challenge)
            deadline = time.monotonic() + _TIMEOUT
            while not self.shown.wait(0.1):
                self.guard()
                if time.monotonic() >= deadline:
                    return False
            self.guard()
            return True
        finally:
            self.challenge = None


def manage(action, stop):
    verb, _, subject = action.partition(" ")
    subject = re.sub("[^a-z0-9]+", "-", subject).strip("-")
    with _lock:
        stop()
        for folder, session in list(_sessions.items()):
            if session.done.is_set():
                _sessions.pop(folder).close()
        if verb == "stop":
            matches = [f for f in _sessions if not subject or f.name.rsplit("-", 1)[0] == subject]
            if not matches:
                return False, "I have no matching records app running."
            _sessions.pop(matches[-1]).close()
            return True, "Stopped the local app server. Your records are still saved."
        try:
            result = _lookup(subject)
            if not result:
                return False, "I couldn't find a matching verified app. Try “Build and open a book tracker”."
            folder, hashes = result
            assets = _snapshot(folder, hashes)
        except (OSError, ValueError, TypeError, sqlite3.Error):
            return False, "The project changed or I couldn't verify it. I didn't launch it."
        session = _sessions.get(folder)
        new = session is None
        if new and len(_sessions) >= 5:
            return False, "Five apps are running. Say “Stop my last app” to free a slot."
        success = False
        try:
            if new:
                session = Session(folder, assets, stop)
            success = session.show()
            if success:
                _sessions.pop(folder, None)
                _sessions[folder] = session
                return True, f"Opened {session.http.spec['title']} and verified the records view in your browser."
        except (OSError, sqlite3.Error):
            pass
        finally:
            if new and session and not success:
                session.close()
        return False, "I couldn't verify the records view. Try opening the app again."
