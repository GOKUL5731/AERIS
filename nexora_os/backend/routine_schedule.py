"""Owner-approved triggers for transactional, local Aeris routines."""
from datetime import datetime
import re
import sqlite3
import time
import uuid

import psutil
from fastapi import HTTPException

from backend import live_routines as routines, live_skills as skills, live_watch

ALLOWED = {"health", "briefing", "task", "note", "reminder", "recall",
           "list tasks", "list notes", "list reminders"}
APPS = {"notepad":"notepad.exe", "vlc":"vlc.exe", "vs code":"code.exe",
        "chrome":"chrome.exe", "edge":"msedge.exe", "paint":"mspaint.exe"}
DAYS = ["monday","tuesday","wednesday","thursday","friday","saturday","sunday"]
CADENCE = "daily|weekdays|every day|every weekday|" + "|".join("every "+day for day in DAYS)
TRIGGER = rf"(?:(?:{CADENCE}) at \d{{1,2}}(?::\d{{2}})?(?: ?[ap]m)?|at (?:windows )?startup|when(?:ever)? (?:i (?:open|start|launch) (?:{'|'.join(APPS)})|(?:{'|'.join(APPS)}) opens))"
HELP = "Try “Schedule routine morning check daily at 09:00”, “at startup” or “when VLC opens”."


def parse(text):
    text = " ".join(text.lower().split()).rstrip(".!?")
    text = re.sub(r"^(?:(?:hey )?(?:aeris|kai|mira|g)[, ]+)?(?:please )?", "", text)
    if text in {"list schedules", "show my schedules", "show scheduled routines", "list scheduled routines"}:
        return "list", "", ""
    for action, prefix in (("cancel",r"(?:unschedule routine|cancel schedule for(?: routine)?)"),
                           ("retry",r"retry scheduled routine"), ("history",r"show (?:run )?history for routine")):
        match = re.fullmatch(rf"{prefix} ({routines.NAME})",text)
        if match:
            return action, match[1], ""
    if not re.search(r"\broutine\b",text):
        return None
    front = re.fullmatch(rf"({TRIGGER}),? (?:run|start) (.+)",text)
    if front:
        text = f"run {front[2]} {front[1]}"
    named = re.fullmatch(rf"(?:run|schedule) (?:my |the )?({routines.NAME}?) routine ({TRIGGER})",text)
    if named:
        text = f"run routine {named[1]} {named[2]}"
    match = re.fullmatch(rf"(?:schedule|run) routine ({routines.NAME}?) ({TRIGGER})", text)
    if not match:
        if text.startswith("schedule routine "):
            raise ValueError(HELP)
        return None
    name, rule = match.groups()
    if rule.startswith("at "):
        return "schedule",name,"at Windows startup"
    if rule.startswith("when"):
        app = re.sub(r"^when(?:ever)? (?:i (?:open|start|launch) )?", "", rule).removesuffix(" opens")
        return "schedule",name,"when "+app+" opens"
    cadence, clock = rule.split(" at ")
    cadence = {"every day":"daily", "every weekday":"weekdays"}.get(cadence,cadence)
    if ":" not in clock:
        clock = re.sub(r"^\d+",r"\g<0>:00",clock)
    try:
        fmt = "%I:%M%p" if clock.endswith("m") else "%H:%M"
        at = datetime.strptime(clock.replace(" ",""),fmt).strftime("%H:%M")
    except ValueError:
        raise ValueError("Choose a valid local time, such as 08:30 or 6:15 pm.")
    return "schedule",name,cadence+" at "+at


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS routine_timers(
        name TEXT PRIMARY KEY, version TEXT UNIQUE, command TEXT NOT NULL, trigger TEXT NOT NULL,
        created REAL NOT NULL, marker TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS routine_runs(
        name TEXT, version TEXT, slot TEXT, stamp REAL, state TEXT, attempt INTEGER, result TEXT,
        PRIMARY KEY(version,slot))""")
    for event in ("UPDATE","DELETE"):
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS invalidate_timer_{event}
            AFTER {event} ON routines BEGIN
            DELETE FROM routine_timers WHERE name=OLD.name;
            DELETE FROM routine_runs WHERE name=OLD.name;
            END""")


def validate(command):
    plans = routines.validated(command)
    if plans[0].kind == "routine_branch":
        _, yes, no = routines.split_branch(command)
        plans = routines.validated(yes,allow_branch=False) + routines.validated(no,allow_branch=False)
    if any(step.kind not in ALLOWED for step in plans):
        raise ValueError("Background routines support system health, daily briefing, tasks, notes and reminders. Run interactive steps manually.")


def running_apps():
    return {(p.info.get("name") or "").lower() for p in psutil.process_iter(["name"])}


def marker(rule):
    if rule.startswith("when "):
        return "open" if APPS[rule[5:-6]] in running_apps() else "closed"
    if rule == "at Windows startup":
        return str(int(psutil.boot_time()))
    return ""


def summaries(db):
    initialize(db)
    result = {}
    for name,version,trigger in db.execute("SELECT name,version,trigger FROM routine_timers ORDER BY name"):
        events = db.execute("""SELECT stamp,state,attempt,result FROM routine_runs
             WHERE version=? ORDER BY stamp DESC LIMIT 5""",(version,))
        result[name] = dict(trigger=trigger, runs=[
            dict(time=datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M"),state=s,attempt=a,result=r)
            for t,s,a,r in events])
    return result


def configure(action, name, rule, stop, confirm, now=None):
    stop()
    with routines.database() as db:
        initialize(db)
        if action in ("list","history"):
            saved = summaries(db)
            if action=="list":
                return "\n".join(f"{key} · {v['trigger']}" for key,v in saved.items()) or "No scheduled routines."
            if name not in saved:
                return "No active schedule for that routine."
            return "\n\n".join(f"{r['time']} · {r['state']} · attempt {r['attempt']}\n{r['result']}"
                               for r in saved[name]["runs"]) or "No scheduled runs yet."
        if action=="cancel":
            removed = db.execute("DELETE FROM routine_timers WHERE name=?",(name,)).rowcount
            db.execute("DELETE FROM routine_runs WHERE name=?",(name,))
            return f"Cancelled the schedule for {name}. The routine is still saved." if removed else "No active schedule for that routine."
        if action=="retry":
            changed = db.execute("""UPDATE routine_runs SET state='retry',stamp=0,attempt=0
                WHERE rowid=(SELECT rowid FROM routine_runs WHERE name=? AND state='failed'
                ORDER BY stamp DESC LIMIT 1)""",(name,)).rowcount
            return "Retry queued." if changed else "No failed run to retry."
        row = db.execute("SELECT commands FROM routines WHERE name=?",(name,)).fetchone()
        if not row:
            raise ValueError("Save a routine with that name first.")
        command = row[0]
        validate(command)
        original = db.execute("SELECT version,trigger FROM routine_timers WHERE name=?",(name,)).fetchone()
        if original and original[1] == rule:
            return f"{name} is already scheduled {rule}."
        label = f"Run {name} {rule} on this PC while Aeris is running, without further prompts?\n{command}\nKeep the last five reports locally."
        if original:
            label += "\nReplace the previous schedule and clear its reports."
        if not confirm("the local dashboard",label):
            return "The schedule was not changed."
        stop()
        baseline = marker(rule)
        db.execute("BEGIN IMMEDIATE")
        if (db.execute("SELECT commands FROM routines WHERE name=?",(name,)).fetchone()!=row or
                db.execute("SELECT version,trigger FROM routine_timers WHERE name=?",(name,)).fetchone()!=original):
            raise ValueError("The routine or schedule changed during approval. Review it again.")
        db.execute("DELETE FROM routine_runs WHERE name=?",(name,))
        db.execute("INSERT OR REPLACE INTO routine_timers VALUES(?,?,?,?,?,?)",
                   (name,uuid.uuid4().hex,command,rule,time.time() if now is None else now,baseline))
        stop()
    suffix = "" if live_watch.enabled() else " Resume background automations for it to run."
    return f"Scheduled {name} {rule}." + suffix


def slot_for(db, version, rule, created, previous, now):
    if rule.startswith(("when ","at ")):
        current = marker(rule)
        if current == previous:
            return
        if rule.startswith("at ") and int(current) <= int(previous)+30:
            return
        db.execute("UPDATE routine_timers SET marker=? WHERE version=?",(current,version))
        if current != "closed":
            return str(now)
        return
    cadence, clock = rule.split(" at ")
    date = datetime.fromtimestamp(now)
    if cadence=="weekdays" and date.weekday()>=5:
        return
    if cadence.startswith("every ") and cadence[6:] != DAYS[date.weekday()]:
        return
    h,m = map(int,clock.split(":"))
    scheduled = date.replace(hour=h,minute=m,second=0,microsecond=0)
    if created < scheduled.timestamp() <= now:
        return date.date().isoformat()


def execute(db, command, stop):
    validate(command)
    lines = []
    if command.lower().startswith("if "):
        condition,yes,no = routines.split_branch(command)
        matched = routines.matches(condition)
        lines.append(f"{condition} · {'Yes' if matched else 'No'}")
        command = yes if matched else no
    for step in routines.validated(command,allow_branch=False):
        stop()
        if step.kind == "health":
            output = skills.health()
        elif step.kind == "briefing":
            output = "\n".join([skills.health(),"Tasks",skills.notebook_in(db,skills.Step("list tasks")),
                                "Reminders",skills.notebook_in(db,skills.Step("list reminders"))])
        elif step.kind in ALLOWED:
            output = skills.notebook_in(db,step)
        else:
            raise ValueError("Step no longer allowed.")
        lines.append(output[:2000])
    stop()
    return "\n".join(lines)


def tick(stop, now=None):
    stop()
    if not skills.DB.exists():
        return
    now = time.time() if now is None else now
    with routines.database() as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='routine_timers' AND type='table'").fetchone():
            return
        # The tray and companion share a single claim. A crash rolls back the
        # slot, every notebook change and the completion record together.
        db.execute("BEGIN IMMEDIATE")
        rows = db.execute("""SELECT t.name,t.version,t.command,t.trigger,t.created,t.marker
            FROM routine_timers t JOIN routines r ON t.name=r.name AND t.command=r.commands
            ORDER BY t.created""").fetchall()
        for name,version,command,rule,created,previous in rows:
            stop()
            pending = db.execute("""SELECT slot,attempt FROM routine_runs WHERE version=? AND state='retry'
                               AND stamp<=? ORDER BY stamp LIMIT 1""",(version,now-30)).fetchone()
            if pending:
                slot,attempt = pending
            else:
                slot = slot_for(db,version,rule,created,previous,now)
                if not slot or db.execute("SELECT 1 FROM routine_runs WHERE version=? AND slot=?",(version,slot)).fetchone():
                    continue
                attempt = 0
            attempt += 1
            db.execute("SAVEPOINT effects")
            try:
                result = execute(db,command,stop)
                status = "done"
            except InterruptedError:
                raise
            except (OSError, sqlite3.OperationalError, ValueError, NotImplementedError):
                db.execute("ROLLBACK TO effects")
                status = "retry" if attempt < 3 else "failed"
                result = "Could not finish. Changes rolled back." + (" Retrying in 30 seconds." if status=="retry" else "")
            db.execute("RELEASE effects")
            stop()
            db.execute("INSERT OR REPLACE INTO routine_runs VALUES(?,?,?,?,?,?,?)",
                       (name,version,slot,now,status,attempt,result))
            db.execute("""DELETE FROM routine_runs WHERE version=? AND state!='retry' AND rowid NOT IN
                (SELECT rowid FROM routine_runs WHERE version=? ORDER BY stamp DESC LIMIT 5)""",(version,version))
            return f"Scheduled routine {status}. Open Workflows for the report."


def handle(body, remote, stop, confirm):
    try:
        request = parse(body.text)
        if not request:
            return
        if remote:
            raise HTTPException(403,"Schedules are managed on this PC.")
        if body.document or body.choice:
            return {"kind":"system","reply":"Finish your choice or remove the attached text first."}
        if body.conversation_only and request[0] in {"schedule","retry"}:
            from backend.presence import offer
            return offer("Shall I show the schedule for approval?",body.text)
        result = configure(*request,stop,confirm)
        return {"kind":"system","reply":result,"private":True,"input_kind":"schedule","silent":request[0] in ("list","history")}
    except ValueError as error:
        raise HTTPException(422,str(error))
