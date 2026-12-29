"""Windows-owned phone grants. Only a saved named destination and notebook steps."""
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from fastapi import HTTPException
from backend import live_routines as routines, live_skills, embedded_browser
from backend.drawing_revision import current_phone

ALLOW=re.compile(rf"allow routine ({routines.NAME}) on (?:my )?phone(?: ([0-9a-f]{{8}}))?",re.I)
REVOKE=re.compile(rf"stop sharing routine ({routines.NAME})",re.I)
RUN=re.compile(rf"(?:run|start) routine ({routines.NAME})",re.I)
STATUS=re.compile(rf"(?:check|show) routine status (?:for )?({routines.NAME})",re.I)
ACCESS=re.compile(r"(?:list|show)(?: my)? (?:shared routines|phone routine access)",re.I)
DENIED="No active permission for this phone. On Windows, type Allow routine followed by its name and on my phone."


def registered():
    import aeris_devices
    return aeris_devices.registered()


@contextmanager
def database():
    with routines.database() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS phone_routines(
            name TEXT PRIMARY KEY, owner TEXT, grant_id TEXT, stamp REAL, state TEXT)""")
        for event in ("UPDATE","DELETE"):
            db.execute(f"""CREATE TRIGGER IF NOT EXISTS drop_phone_routine_{event}
                        AFTER {event} ON routines BEGIN
                        DELETE FROM phone_routines WHERE name=OLD.name;
                        END""")
        db.execute("""CREATE TRIGGER IF NOT EXISTS drop_phone_routine_INSERT
                      AFTER INSERT ON routines BEGIN
                      DELETE FROM phone_routines WHERE name=NEW.name;
                      END""")
        yield db


def reply(text,ok=False):
    return dict(kind="system",private=True,input_kind="schedule",reply=text,verified=ok,silent=True)


def plan(command):
    steps=routines.browser_steps(command)
    if (not steps or not isinstance(steps[0],tuple)
            or any(isinstance(s,tuple) or s.kind not in {"task","note","reminder","list tasks","list reminders","list notes"}
                   for s in steps[1:])):
        raise ValueError("Unsupported routine")
    return steps


def allow(name,prefix,pc):
    with database() as db:
        row=db.execute("SELECT commands FROM routines WHERE name=?",(name,)).fetchone()
    if not row:
        return reply("Save the routine on Windows first.")
    try:
        plan(row[0])
    except ValueError:
        return reply("Use one named website first, followed only by tasks, reminders or notes.")
    devices=registered()
    if not devices:
        return reply("Register a phone first.")
    keys=[k for k in devices if k.startswith(prefix)]
    if len(keys)!=1:
        labels="\n".join(f"{d['name']} · {k[:8]}" for k,d in devices.items())
        return reply(f"Choose one phone. Type Allow routine {name} on phone followed by its eight characters.\n"+labels)
    owner=keys[0]
    label=f"{devices[owner]['name']} ({owner[:8]})"
    prompt=(f"Let {label} run “{name}” repeatedly until revoked or edited?\n{row[0]}\n"
            "Replaces previous phone access to this routine. Only completion status and requested item counts "
            "return to the phone. Grant this permission")
    if not pc.confirm("the local dashboard",prompt,persistent=True):
        return reply("Permission declined. No change.")
    pc.check_stop()
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        if owner not in registered() or db.execute("SELECT commands FROM routines WHERE name=?",(name,)).fetchone()!=row:
            return reply("The routine or phone changed. Review it again.")
        db.execute("INSERT OR REPLACE INTO phone_routines VALUES(?,?,?,0,?)",
                   (name,owner,secrets.token_hex(16),"No runs yet."))
    return reply(f"Allowed {label}. On that phone, type “Run routine {name}”. On Windows, type “Stop sharing routine {name}” to revoke.",True)


def access(db,name,owner):
    if not owner or owner not in registered():
        return
    return db.execute("""SELECT grant_id,commands,stamp,state FROM phone_routines JOIN routines USING(name)
                         WHERE name=? AND owner=?""",(name,owner)).fetchone()


def list_access():
    devices=registered()
    with database() as db:
        rows=db.execute("SELECT name,owner,state FROM phone_routines ORDER BY name").fetchall()
    lines=[f"{name} — {devices[owner]['name']} ({owner[:8]}) · {state}"
           for name,owner,state in rows if owner in devices]
    if not lines:
        return reply("No registered phones have routine access.",True)
    return reply("\n".join(lines)+"\nTo revoke access, type “Stop sharing routine” followed by the name.",True)


def execute(name,status,body,pc):
    owner=current_phone()
    if not owner or not live_skills.DB.exists():
        return reply(DENIED)
    with database() as db:
        grant=access(db,name,owner)
        if not grant:
            return reply(DENIED)
        key,command,stamp,state=grant
        if status:
            return reply(state,state.startswith("Completed"))
        if time.time()-stamp<90:
            return reply("Recent request. I didn't run it again. "+state)
    steps=plan(command)
    if not pc.desktop.acquire(False):
        return reply("Windows is busy. Nothing started.")
    try:
        def check():
            pc.check_stop()
            with database() as db:
                if (access(db,name,owner) or ())[:2]!=(key,command):
                    raise HTTPException(403,"Permission ended.")
        with database() as db:
            db.execute("BEGIN IMMEDIATE")
            if access(db,name,owner)!=grant:
                return reply("The routine changed or already started. Check its status.")
            db.execute("UPDATE phone_routines SET stamp=?, state=? WHERE grant_id=?",
                       (time.time(),"Started. Completion has not been verified.",key))
        check()
        ok,message=embedded_browser.execute(steps[0],check,pc.signal,pc.answer,body,lambda _:False)
        check()
        with database() as db:
            db.execute("BEGIN IMMEDIATE")
            if (access(db,name,owner) or ())[:2]!=(key,command):
                return reply(DENIED)
            if not ok:
                from backend.site_navigation import Question
                result=("Several sites matched. Run the routine on Windows to choose one." if isinstance(message,Question)
                        else "Windows couldn't verify the website.")+" No notebook changes."
            else:
                counts=[]
                for step in steps[1:]:
                    pc.check_stop()
                    if step.kind.startswith("list "):
                        kind=step.kind.split()[1][:-1]
                        exists=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='items'").fetchone()
                        n=db.execute("SELECT COUNT(*) FROM items WHERE kind=? AND done=0",(kind,)).fetchone()[0] if exists else 0
                        counts.append(f"{kind.capitalize()} count {n}.")
                    else:
                        live_skills.notebook_in(db,step)
                result=f"Completed {len(steps)} of {len(steps)} steps on Windows. Verified the website."
                if counts:
                    result+=" "+" ".join(counts)
            pc.check_stop()
            if owner not in registered():
                raise HTTPException(403,"Registration ended.")
            db.execute("UPDATE phone_routines SET stamp=?,state=? WHERE grant_id=?",(time.time(),result,key))
        return reply(result,ok)
    finally:
        pc.desktop.release()


def handle(command,body,remote,registered_turn):
    from backend import presence as pc
    text=" ".join(command.lower().split()).rstrip(".!?")
    allow_match=ALLOW.fullmatch(text)
    revoke=REVOKE.fullmatch(text)
    show=ACCESS.fullmatch(text)
    run=RUN.fullmatch(text) or routines.RUN_NAMED.fullmatch(text)
    status=STATUS.fullmatch(text)
    if not (allow_match or revoke or show or remote and (run or status)):
        return
    spoken=bool(body.conversation_only)
    addressed=re.match(r"^(?:hey )?(?:aeris|kai|mira)[, ]+",body.text.strip(),re.I)
    if body.document or body.choice or (spoken and not (remote and (status or run and addressed))):
        return reply("Type the routine request separately in chat.")
    pc.check_stop()
    try:
        if remote:
            if not registered_turn or not current_phone() or allow_match or revoke or show:
                raise HTTPException(403,"Manage routines on Windows.")
            result=execute((run or status)[1].strip(),bool(status),body,pc)
            if spoken:
                result["silent"]=False
                # Only speak the outcome. Keep device names, notebook data and counts private.
                tamil=body.language=="tanglish"
                if result["verified"]:
                    summary="Windowsல routine முடிஞ்சிடுச்சு." if tamil else "The routine finished on Windows."
                elif result["reply"].startswith("Recent request"):
                    summary="மறுபடியும் run பண்ணல." if tamil else "I didn't repeat the recent run."
                elif result["reply"].startswith("Started."):
                    summary="இன்னும் confirm ஆகல." if tamil else "Windows hasn't confirmed completion yet."
                elif result["reply"]==DENIED:
                    summary="இந்த phoneக்கு permission இல்லை." if tamil else "This phone doesn't have access to that routine."
                else:
                    summary="விவரங்களை phoneல பாருங்க." if tamil else "I couldn't confirm a completed run. Check your phone for details."
                result["spoken_summary"]=summary
            return result
        if show:
            return list_access()
        if revoke:
            with database() as db:
                removed=db.execute("DELETE FROM phone_routines WHERE name=?",(revoke[1].strip(),)).rowcount
            return reply("Phone access removed." if removed else "No phone access was active.",bool(removed))
        return allow(allow_match[1].strip(),allow_match[2] or "",pc)
    except (OSError,sqlite3.Error,ValueError):
        return reply("I couldn't verify the routine. Check Windows before retrying.")
