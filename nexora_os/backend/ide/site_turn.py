"""Short-lived topic clarification for a local, unpublished page."""

import re
from threading import Lock
from time import monotonic
from uuid import uuid4

_pending = {}
_multipage = set()
_layout = {}
_lock = Lock()


def ask(multipage=False,project=None):
    token = "site-" + uuid4().hex
    now = monotonic()
    with _lock:
        for key, deadline in list(_pending.items()):
            if deadline <= now or len(_pending) >= 16:
                del _pending[key]
                _multipage.discard(key)
                _layout.pop(key,None)
        if multipage:
            _multipage.add(token)
        if project:
            _layout[token]=project
        _pending[token] = now + 180
    if project and project.value:
        return {"kind":"chat","choice":token,"reply":f"Which {project.page_count} pages should I build for {project.value}? Include Home and separate each name with a comma."}
    if project and project.page_count:
        return {"kind":"chat","choice":token,"reply":f"What should your {project.page_count}-page website be about?"}
    return {
        "kind": "chat",
        "choice": token,
        "reply": "What should the website be about? Give me a name or a short description. I’ll build and test a local "+("three-page" if multipage else "one-page")+" draft.",
    }


def subject(token, text, as_step=False):
    with _lock:
        project=_layout.pop(token,None)
        multi=token in _multipage
        _multipage.discard(token)
        if _pending.pop(token, 0) <= monotonic():
            return None, "That website request expired. Ask me to build the page again."
    value = text.strip().rstrip(".!?")
    if value.casefold() in {
        "no",
        "stop",
        "cancel",
        "never mind",
        "nevermind",
        "vendam",
        "skip",
    }:
        return None, "Cancelled. I didn’t create any files."
    value = re.sub(
        r"^(?:it(?:'s| is) (?:for|about)|(?:make|build|create) (?:it|one) for|for|about|called|named) +",
        "",
        value,
        flags=re.I,
    )
    if (
        not value
        or len(value) > 200
        or not value.isprintable()
        or re.search(
            r"\b(?:then|publish|deploy|send|delete|password|secret|api key)\b",
            value,
            re.I,
        )
        or re.match(
            r"^(?:open|launch|run|stop|cancel|close|forget|don’t|don't)\b", value, re.I
        )
    ):
        return (
            None,
            "I stopped the website request. Try “Build a website for my pottery studio” or give me a new task.",
        )
    if as_step:
        from backend.live_skills import Step
        from backend.ide.site_plan import labels,plan
        from dataclasses import replace
        if project and project.value:
            try:
                return replace(project,pages=labels(value)),None
            except ValueError as exc:
                return None,str(exc)
        if project and project.page_count:
            try:
                return plan(f"Build a {project.page_count}-page website for {value}"),None
            except ValueError as exc:
                return None,str(exc)
        try:
            named=plan("Build a website for "+value)
        except ValueError as exc:
            return None,str(exc)
        return named or Step("site",value,multipage=multi),None
    return value, None


def remember(file, report, parent=None):
    import json
    import sqlite3
    from contextlib import closing
    from backend import live_skills

    with closing(sqlite3.connect(live_skills.DB, timeout=2)) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS verified_site (id INTEGER PRIMARY KEY, folder TEXT, evidence TEXT)"
        )
        if parent:
            db.execute("BEGIN IMMEDIATE")
            old=db.execute("SELECT folder,evidence FROM verified_site WHERE id=1").fetchone()
            if not old or json.loads(old[1])["sha256"]!=parent:
                raise OSError("Active site changed")
            db.execute("CREATE TABLE IF NOT EXISTS site_parents (child TEXT PRIMARY KEY,folder TEXT,evidence TEXT)")
            db.execute("INSERT INTO site_parents VALUES(?,?,?)",(file.parent.name,*old))
            live_skills.notebook_in(db,live_skills.Step("note","Verified project \u2022 Revised website\n"+str(file)))
        db.execute(
            "INSERT OR REPLACE INTO verified_site VALUES (1,?,?)",
            (file.parent.name, json.dumps(report)),
        )


def recall(stop,previous=False):
    """Reopen only the exact document verified by Aeris, without trusting its sidecar."""
    from contextlib import closing
    import json
    import sqlite3
    import stat
    from backend import live_skills, live_projects

    missing = "I do not have a verified website to reopen yet."
    if not live_skills.DB.exists():
        return missing
    try:
        stop()
        with closing(sqlite3.connect(live_skills.DB, timeout=2)) as db:
            if not db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='verified_site'"
            ).fetchone():
                return missing
            row = db.execute(
                "SELECT folder,evidence FROM verified_site WHERE id=1"
            ).fetchone()
            if previous and row:
                if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='site_parents'").fetchone():
                    return "No earlier revision is available for this website."
                active=row
                row=db.execute("SELECT folder,evidence FROM site_parents WHERE child=?",(active[0],)).fetchone()
                if not row:
                    return "No earlier revision is available for this website."
            revision = bool(row and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='site_parents'").fetchone()
                            and db.execute("SELECT 1 FROM site_parents WHERE child=?", (row[0],)).fetchone())
        if not row or not re.fullmatch(r"(?:site|website)-[a-z0-9_]{8}", row[0]):
            return missing
        root = live_projects.ROOT
        file = root / row[0] / "index.html"
        for location in (root, file.parent, file):
            info = location.lstat()
            if (
                location.is_symlink()
                or getattr(info, "st_file_attributes", 0)
                & stat.FILE_ATTRIBUTE_REPARSE_POINT
            ):
                return "The website location changed. I left it closed."
        if not stat.S_ISREG(info.st_mode) or info.st_size > 2_000_000:
            return "The website file changed. I left it closed."
        stop()
        message="Restored the previous verified preview. Both copies are still on disk." if previous else "This matches the last website I tested."
        page=live_projects.VerifiedPage(
            message+"\n"+str(file),
            file.read_bytes(),
            json.loads(row[1]), folder=file.parent,
        )
        if revision:
            page.preview["revision"]=True
        if previous:
            stop()
            with closing(sqlite3.connect(live_skills.DB,timeout=2)) as db,db:
                if not db.execute("UPDATE verified_site SET folder=?,evidence=? WHERE id=1 AND folder=? AND evidence=?",(*row,*active)).rowcount:
                    return "The active website changed. Reopen it before undoing."
        return page
    except sqlite3.Error:
        return "The project history is unavailable."
    except (OSError, ValueError, KeyError, TypeError):
        return "The website changed or moved after testing. I left it closed."
