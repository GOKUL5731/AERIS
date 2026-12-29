"""Retain one Windows-protected interaction per linked project, without screenshots."""
from contextlib import closing
from datetime import datetime
import secrets
import sqlite3

from .. import live_skills
from ..personal_memory import seal, unseal
from ..project_memory import project_key
from .python_sandbox import VerificationError


def read(db, folder, identity):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='react_checks'").fetchone():
        return None
    key = project_key(folder)
    row = db.execute("SELECT payload FROM react_checks WHERE project=?", (key,)).fetchone()
    if not row:
        return None
    data = unseal(row[0])
    if data["project"] != key or data["identity"] != identity:
        return None
    return data


def load(folder, binding, token=""):
    with closing(sqlite3.connect(live_skills.DB)) as db:
        data = read(db, folder, binding["identity"])
    if not data:
        raise VerificationError("This project has no saved React interaction. Preview the app and test an interaction first.")
    if token and token != data["token"]:
        raise VerificationError("This button belongs to a different or older test. Resume the intended project first.")
    return data


def save(folder, binding, step, files, views, stop):
    key = project_key(folder)
    data = dict(project=key,identity=binding["identity"],step=step,files=files,
                token=secrets.token_hex(16),time=datetime.now().astimezone().isoformat(timespec="seconds"),
                outcomes={str(view["width"]):not view["issues"] for view in views},
                issues={str(view["width"]):view["issues"] for view in views if view["issues"]})
    with closing(sqlite3.connect(live_skills.DB)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS react_checks(project TEXT PRIMARY KEY, payload BLOB NOT NULL)")
        db.execute("INSERT OR REPLACE INTO react_checks VALUES(?,?)",(key,seal(data)))
        if read(db,folder,binding["identity"])!=data:
            raise VerificationError("Could not verify saved interaction.")
        stop()
    return data["token"]


def forget(folder, binding, token, stop):
    with closing(sqlite3.connect(live_skills.DB)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        data = read(db,folder,binding["identity"])
        if not data or token and token != data["token"]:
            raise VerificationError("No matching interaction was removed.")
        db.execute("DELETE FROM react_checks WHERE project=?", (project_key(folder),))
        stop()


def summary(db, root, identity, current):
    import pywintypes
    from .js_inspection import EXTENSIONS
    try:
        data=read(db,root,identity)
        if not data:
            return "",None
        active={k:v for k,v in current.items() if k.endswith((*EXTENSIONS,".css"))}
        status=", ".join(f"{width} px "+("passed" if ok else "failed") for width,ok in data["outcomes"].items()) or "build failed before rendering"
        change="Source changed since then." if active!=data["files"] else "Preview sources unchanged."
        details = "\n".join(f"{width} px: {', '.join(issues)}" for width,issues in data.get("issues",{}).items())
        message = f"Last React interaction ({data['time']}) {status}. {change} Say Rerun my React test."
        return (message+"\n"+details if details else message),data["token"]
    except (pywintypes.error,TypeError,ValueError,KeyError,AttributeError):
        return "Saved React interaction unavailable. Run a new interaction to replace it.",None
