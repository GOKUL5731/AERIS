"""Windows-only scheduled readings. Store seven local reports per briefing."""

import asyncio
from contextlib import closing, contextmanager
import json
import logging
import re
import sqlite3
import time
import uuid

from backend import live_graphs, live_watch
from backend.routine_schedule import DAYS, slot_for


@contextmanager
def database(directory):
    with closing(sqlite3.connect(directory / "windows_graphs.db")) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE IF NOT EXISTS briefing_timers (
           name TEXT PRIMARY KEY, token TEXT, spec TEXT, rule TEXT, created REAL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS briefing_reports (
           name TEXT, slot TEXT, token TEXT, started REAL, result TEXT, PRIMARY KEY(name,slot))""")
        yield db


def eligible(spec):
    if not spec.get("enabled", True):
        return False
    nodes = spec["graph"]["nodes"]
    sources = [
        n["type"]
        for n in nodes
        if n["type"] in live_graphs.SOURCES and n["id"] == n["type"]
    ]
    summaries = [n for n in nodes if n["id"] == "summary" and n["type"] == "llm"]
    if not sources or len(summaries) != 1 or len(nodes) != len(sources) + 1:
        return False
    edges = spec["graph"].get("edges", [])
    return len(edges) == len(sources) and all(
        any(e.get("source") == s and e.get("target") == "summary" for e in edges)
        for s in sources
    )


def configure(directory, name, rule, now=None):
    with database(directory) as db:
        db.execute("BEGIN IMMEDIATE")
        if rule is None:
            db.execute("DELETE FROM briefing_timers WHERE name=?", (name,))
            return
        if not isinstance(rule, str) or not re.fullmatch(
            r"(?:daily|weekdays|every (?:"
            + "|".join(DAYS)
            + r")) at (?:[01]\d|2[0-3]):[0-5]\d",
            rule,
        ):
            raise ValueError("Choose a valid day and local time.")
        row = db.execute(
            "SELECT body FROM aeris_workflow_specs WHERE name=?", (name,)
        ).fetchone()
        if not row or not eligible(json.loads(row[0])):
            raise ValueError("Only saved local briefings can be scheduled.")
        db.execute(
            "INSERT OR REPLACE INTO briefing_timers VALUES(?,?,?,?,?)",
            (name, uuid.uuid4().hex, row[0], rule, time.time() if now is None else now),
        )


def listing(directory):
    with database(directory) as db:
        timers = {
            r["name"]: r["rule"]
            for r in db.execute("""SELECT t.name,t.rule FROM briefing_timers t
          JOIN aeris_workflow_specs s ON t.name=s.name AND t.spec=s.body""")
        }
        latest = {
            r["name"]: dict(r)
            for r in db.execute("""SELECT name,slot,started,result IS NULL AS running
           FROM briefing_reports WHERE (name,slot) IN (SELECT name,max(slot) FROM briefing_reports GROUP BY name)""")
        }
        return timers, latest


def reports(directory, name):
    with database(directory) as db:
        return [
            {
                "date": row["slot"],
                "started": row["started"],
                "result": json.loads(row["result"]) if row["result"] else None,
            }
            for row in db.execute(
                "SELECT * FROM briefing_reports WHERE name=? ORDER BY slot DESC LIMIT 7",
                (name,),
            )
        ]


def claim(directory, now):
    with database(directory) as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "UPDATE briefing_reports SET result=? WHERE result IS NULL AND started<?",
            (
                json.dumps(
                    {
                        "ok": False,
                        "completed": [],
                        "outputs": {},
                        "error": "Interrupted before completion. Run manually to retry.",
                    }
                ),
                now - 600,
            ),
        )
        for row in db.execute("SELECT * FROM briefing_timers ORDER BY created"):
            slot = slot_for(db, row["token"], row["rule"], row["created"], None, now)
            if not slot:
                continue
            saved = db.execute(
                "SELECT body FROM aeris_workflow_specs WHERE name=?", (row["name"],)
            ).fetchone()
            if not saved or saved[0] != row["spec"]:
                db.execute("DELETE FROM briefing_timers WHERE token=?", (row["token"],))
                continue
            if db.execute(
                "INSERT OR IGNORE INTO briefing_reports VALUES(?,?,?,?,NULL)",
                (row["name"], slot, row["token"], now),
            ).rowcount:
                db.execute(
                    """DELETE FROM briefing_reports WHERE name=? AND slot NOT IN
                     (SELECT slot FROM briefing_reports WHERE name=? ORDER BY slot DESC LIMIT 7)""",
                    (row["name"], row["name"]),
                )
                return row, slot


async def tick(directory, bus, stop, now=None):
    stop()
    if not (directory / "windows_graphs.db").exists():
        return
    item = claim(directory, time.time() if now is None else now)
    if not item:
        return
    row, slot = item
    name = row["name"]

    def guard():
        stop()
        with database(directory) as db:
            if not db.execute(
                """SELECT 1 FROM briefing_timers t JOIN aeris_workflow_specs s
               ON t.name=s.name AND t.spec=s.body WHERE t.token=?""",
                (row["token"],),
            ).fetchone():
                raise InterruptedError("Schedule changed")
        return False

    try:
        engine = live_graphs.engine(directory, bus, guard)
        if engine.get(name) != json.loads(row["spec"]):
            raise InterruptedError()
        result = await engine.run(name)
        guard()
    except Exception:
        result = {
            "ok": False,
            "completed": [],
            "outputs": {},
            "error": "Scheduled briefing interrupted. Run manually to retry.",
        }
    with database(directory) as db:
        changed = db.execute(
            "UPDATE briefing_reports SET result=? WHERE name=? AND slot=? AND token=? AND result IS NULL",
            (json.dumps(result), name, slot, row["token"]),
        ).rowcount
    if changed:
        guard()
        return (
            "Scheduled briefing ready in Workflows."
            if result["ok"]
            else "Briefing incomplete. Check Workflows for details."
        )


def run(monitor, check_stop, interval=15):
    from backend import server

    def stop():
        check_stop()
        if monitor.quit.is_set() or not live_watch.enabled():
            raise InterruptedError()

    while not monitor.quit.wait(interval):
        try:
            message = asyncio.run(tick(server.DATA_DIR, server.bus, stop))
            if message:
                monitor.messages.put(message)
        except (InterruptedError, server.HTTPException):
            continue
        except Exception:
            logging.getLogger(__name__).exception("Briefing scheduler error")
