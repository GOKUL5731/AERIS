"""Create a standalone, tested records app using scoped local workers."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

from ..agents.registry import AgentRegistry, AgentSpec
from ..core.event_bus import EventBus

TEMPLATES = Path(__file__).with_name("records")
PROFILES = {
    "student": ("Student ID|Full name|Course|Year|Email", "Enrolled|On leave|Graduated"),
    "employee": ("Staff ID|Full name|Department|Role|Email", "Active|On leave|Former"),
    "book": ("Book ID|Title|Author|Genre|Shelf", "Available|On loan|Reserved"),
    "library": ("Book ID|Title|Author|Borrower|Due date", "Available|On loan|Reserved"),
    "inventory": ("SKU|Item name|Quantity|Location|Supplier", "In stock|Low stock|Out of stock"),
    "customer": ("Customer ID|Full name|Email|Phone|Company", "Active|Lead|Inactive"),
    "project": ("Project ID|Project name|Owner|Deadline|Notes", "Active|Planned|Done"),
    "task": ("Task ID|Title|Owner|Due date|Priority", "Open|In progress|Done"),
}
LAUNCH = """@echo off
setlocal
cd /d "%~dp0"
echo Keep this window open while using the app. Press Ctrl+C to stop.
where py >nul 2>nul
if errorlevel 1 (
  python -I -S -B app.py
) else (
  py -3 -I -S -B app.py
)
if errorlevel 1 pause
"""
SCHEMA = """CREATE TABLE IF NOT EXISTS records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    content TEXT NOT NULL,
    state TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS state_idx ON records(state);
"""


def design(goal):
    subject, _, requested = goal.lower().partition(" with ")
    if not re.fullmatch(r"[a-z][a-z0-9 -]{0,40}", subject):
        raise ValueError("Invalid subject")
    fields, states = PROFILES.get(
        subject, (subject.title() + " ID|Name|Category|Notes", "Active|Pending|Archived")
    )
    booking = subject.split()[-1] == "booking"
    if booking:
        fields = "Booking ID|Customer|Resource|Date|Start time|End time|Notes"
        states = "Confirmed|Pending|Cancelled"
    fields = fields.split("|")
    if requested:
        extras = [part.strip().title() for part in re.split(r",|\band\b", requested) if part.strip()]
        if not 1 <= len(extras) <= 6 or any(not re.fullmatch(r"[A-Za-z][\w -]{0,29}", x) for x in extras):
            raise ValueError("Use one to six simple field names")
        if not booking:
            fields = fields[:2]
        for field in extras:
            if field.casefold() not in {f.casefold() for f in fields} | {"id", "name", "status"}:
                fields.append(field)
    if booking:
        if len(fields)>12:
            raise ValueError("Use at most five extra booking fields")
        return {"kind":"booking", "title":subject.title()+"s", "fields":fields, "states":states.split("|")}
    return {"title": subject.title() + " directory", "fields": fields, "states": states.split("|")}


def template(name):
    return (TEMPLATES / name).read_text(encoding="utf-8-sig")


def verify(folder, stop):
    stop()
    checks = subprocess.run(
        [sys.executable, "-I", "-S", "-B", "verify.py"],
        cwd=folder,
        capture_output=True,
        timeout=40,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    stop()
    if checks.returncode:
        raise OSError("Project verification failed. " + checks.stderr.decode(errors="replace")[-250:])
    evidence = json.loads(checks.stdout)
    if not evidence.get("ok") or not {"restart", "persistence", "session", "delete"} <= set(
        evidence["verified"]
    ):
        raise ValueError("Missing verification evidence")
    return evidence["verified"]


def build_application(root, goal, stop, *, receipt=None, revision=None):
    stop()
    root.mkdir(exist_ok=True, parents=True)
    registry = AgentRegistry(EventBus(history_limit=0))
    runs = []
    with tempfile.TemporaryDirectory(dir=root, prefix=".building-") as staging:
        folder = Path(staging) / "project"
        folder.mkdir()
        assets = {}

        def save(name, text):
            stop()
            data = text.encode("utf8")
            target = folder / name
            with target.open("xb") as f:
                f.write(data)
            if target.read_bytes() != data:
                raise OSError("Readback failed for " + name)
            assets[name] = hashlib.sha256(data).hexdigest()

        def delegate(role, objective, tool, worker):
            stop()

            def run(payload):
                result = worker(payload)
                return {"ok": True, "action": tool, "evidence": result}

            spec = AgentSpec(
                role,
                objective,
                [tool],
                [tool],
                [],
                permissions=["project." + tool],
                model="local",
                testing_requirements=["artifact readback", "isolated verification"],
            )
            created = registry.create_agent(spec, worker=run)
            outcome = registry.run_agent(created["agent_id"], {"dependencies": [r["role"] for r in runs]})
            if not outcome["ok"]:
                raise OSError("Worker failed")
            runs.append({"role": role, **outcome})
            return outcome["evidence"]

        def architect(_):
            spec = revision.spec if revision else design(goal)
            save("project.json", json.dumps(spec, indent=2))
            return spec

        def database(_):
            save("schema.sql", SCHEMA)
            return ["schema.sql"]

        def backend(_):
            service = Path(__file__).with_name("records_service.py").read_text(encoding="utf8")
            save("app.py", template("app.py.in").replace("# INSERT SERVICE", service))
            save("Start.cmd", LAUNCH.replace("\n", "\r\n"))
            return ["app.py", "Start.cmd"]

        def frontend(_):
            for name in ("index.html", "main.js", "style.css"):
                save(name, template(name))
            return ["index.html", "main.js", "style.css"]

        def review(_):
            # Auth, origin rejection and private routes are checked live by verify.py.
            script = (folder / "main.js").read_text(encoding="utf8")
            if any(token in script for token in (".innerHTML", "eval(", "document.write(", "new Function(")):
                raise ValueError("Unsafe rendering")
            for key, value in assets.items():
                file = folder / key
                if file.is_symlink() or hashlib.sha256(file.read_bytes()).hexdigest() != value:
                    raise ValueError("Asset changed")
            compile((folder / "app.py").read_bytes(), "app.py", "exec")
            return ["asset integrity", "syntax", "safe text rendering"]

        def testing(_):
            from .records_ui import check_ui
            helper = Path(__file__).with_name("records_server.py").read_text(encoding="utf8")
            save("verify.py", template("verify.py.in").replace("# INSERT SERVER HELPER", helper))
            return verify(folder, stop) + check_ui(folder, stop)

        spec = delegate("Architecture", "Define directory fields and lifecycle", "design", architect)
        delegate("Database", "Create the indexed SQLite schema", "schema", database)
        delegate("Backend", "Build loopback HTTP handlers and launcher", "api", backend)
        delegate("Frontend", "Create searchable directory and editing controls", "interface", frontend)
        delegate("Review", "Check sources before running the app", "review", review)
        checks = delegate("Verification", "Exercise both server lifetimes", "test", testing)
        if revision:
            from .records_revision import migrate
            delegate("Migration", "Verify a separate copy of saved records", "copy_records",
                     lambda _:migrate(revision, folder, SCHEMA, stop))
        save(
            "README.md",
            f"""# {spec["title"]}

Double-click Start.cmd on Windows or run python -I -S -B app.py using Python 3.10 or later.
Use the private local link printed by the launcher. Keep it private and leave the terminal open.
Stop with Ctrl+C. Each restart issues a new session key.

Fields include {", ".join(spec["fields"])}. The first {"six" if spec.get("kind") == "booking" else "two"} are required.
{"Use local time within one day. Pending and confirmed bookings reserve the resource. Cancel to release a slot." if spec.get("kind") == "booking" else ""} The first is unique.
Statuses include {", ".join(spec["states"])}. Search and filter records, edit entries, or export a JSON copy.
Data lives in records.sqlite3 beside the app. Both database and exports are unencrypted.
This is a local single-user app. Restrict access to this folder and keep backups.

Run python -I -S -B verify.py to repeat the integration checks against disposable data.
""",
        )
        save("build.json", json.dumps({"request": goal, "workers": runs, "sha256": dict(assets)}, indent=2))
        stop()
        name = re.sub("[^a-z0-9]+", "-", goal.partition(" with ")[0].lower()).strip("-")
        final = root / (name + "-" + uuid.uuid4().hex[:10])
        folder.rename(final)
        if receipt is not None:
            receipt.update(assets)
    return final, len(checks)
