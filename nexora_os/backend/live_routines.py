"""A named routine stores validated commands. Every run repeats the current permission checks."""

import re
import sqlite3
import shutil
import time
from pathlib import Path
from contextlib import contextmanager, closing

from backend import live_skills as skills

NAME = r"[a-z][a-z0-9 -]{1,39}"
PREVIEW=re.compile(rf"(?:(?:show|preview|describe|explain) (?:the steps (?:in|of) )?(?:my |the )?({NAME}) routine|"
                   rf"what (?:does|will) (?:my |the )?({NAME}) routine do|"
                   rf"(?:preview|describe|explain) routine ({NAME}))[?!.]*",re.I)
RUN_NAMED=re.compile(rf"(?:(?:can|could|would) you )?(?:please )?(?:start|run) (?!routine )(?:my |the )?({NAME}) routine[?!.]*",re.I)
REUSABLE = {
    "diagnose",
    "services",
    "health",
    "briefing",
    "firewall",
    "windows",
    "apps",
    "named_window",
    "radio_status",
    "open",
    "list notes",
    "list tasks",
    "list reminders",
    "reminder",
    "note",
    "task",
    "recall",
    "find",
    "media",
}


class VerifiedWorkflow(str):
    """String-compatible result carrying an optional reviewed replay command."""
    def __new__(cls, message, command):
        value=super().__new__(cls,message)
        value.command=command
        return value


def replay_command(parts, corrections=(), *, start=0, offset=0):
    """Serialize only app names, control labels, and verifiable operations."""
    from backend import app_work
    from backend.app_controls import EXCLUDED
    plan=[]
    for part in parts:
        parsed=app_work.parse(part)
        if not parsed:
            return
        name,actions=parsed
        if name.lower() in EXCLUDED or app_work.SENSITIVE.search(name):
            return
        plan.append((name,actions))
    for index,position,label in corrections:
        plan[index][1][position]["label"]=label
    if start or offset:
        if not 0 <= start < len(plan) or not 0 <= offset < len(plan[start][1]):
            return
        plan=plan[start:]
        plan[0]=(plan[0][0],plan[0][1][offset:])
    commands=[]
    for name,actions in plan:
        lines=[]
        for step in actions:
            verb=step["verb"]
            if verb not in {"check","uncheck","select tab","select option","expand","collapse","click","press","verify_text"}:
                return
            label,expected=step["label"],step["expected"]
            if any(app_work.SENSITIVE.search(s) or re.search(r"@|https?://|\d{5}|\bthen\b",s,re.I) or
                   (s and not s.isprintable()) for s in (label,expected)):
                return
            if verb in {"click","press"} and not expected:
                return
            line=f"verify {label} is visible" if verb=="verify_text" else f"{verb} {label}"
            if expected:
                line+=f" and verify {expected} appears"
            lines.append(line)
        commands.append(f"Use {name} to "+" then ".join(lines))
    command=" then ".join(commands)
    if not command or len(command)>850 or not command.isprintable():
        return
    # A corrected label is data. It must never introduce another workflow step.
    if [app_work.parse(p) for p in app_work.NEXT_APP.split(command)]!=plan:
        return
    return command


def completed(message,parts,corrections):
    command=replay_command(parts,corrections)
    return VerifiedWorkflow(message,command) if command else message


WINDOW_CONDITIONS = {f"{label} is open": app for app,label in (
    ("chrome","Chrome"), ("edge","Edge"), ("calculator","Calculator"), ("notepad","Notepad"),
    ("paint","Paint"), ("vs code","VS Code"), ("file explorer","File Explorer"), ("task manager","Task Manager")
)}
CONDITIONS = ("there are open tasks", "a reminder is due", "the PC is on battery",
              "free disk space is below 10 GB", *WINDOW_CONDITIONS)


def ensure_app(command):
    """Recognize a single explicit request to avoid opening a second window."""
    phrase=" ".join(command.casefold().split()).rstrip(".!?")
    match=re.fullmatch(r"(?:open|launch|start) (.+?) (?:only )?if (?:it(?:'s| is) )?not (?:already )?(?:open|running)",phrase)
    if not match:
        match=re.fullmatch(r"(?:make sure|ensure) (.+?) is (?:open|running)",phrase)
    if match:
        name=match[1].removeprefix("the ")
        if name in WINDOW_CONDITIONS.values():
            return name
        raise ValueError("Choose a supported app window such as Notepad, Chrome or VS Code.")


def open_windows(app):
    from backend.presence import app_windows
    try:
        return app_windows(app)
    except (OSError,ImportError,NotImplementedError) as exc:
        raise ValueError("Windows couldn't check the app. No steps ran.") from exc


def split_branch(command):
    parts = re.split(r"\s+otherwise\s+", command, flags=re.I)
    first = re.fullmatch(r"if (.+?) then (.+)", parts[0], re.I)
    if len(parts) != 2 or not first or not parts[1].strip():
        raise ValueError("Use If there are open tasks then List tasks otherwise List reminders.")
    condition = next((c for c in CONDITIONS if c.lower() == first[1].lower()), None)
    if not condition:
        raise ValueError("Choose a condition from Workflows.")
    return condition, first[2].strip(), parts[1].strip()


def matches(condition):
    if condition in WINDOW_CONDITIONS:
        return bool(open_windows(WINDOW_CONDITIONS[condition])[0])
    if condition == CONDITIONS[2]:
        import psutil
        battery = psutil.sensors_battery()
        if battery is None or battery.power_plugged is None:
            raise ValueError("Battery status is unavailable. No steps ran.")
        return not battery.power_plugged
    if condition == CONDITIONS[3]:
        return shutil.disk_usage(Path.home()).free < 10_000_000_000
    if condition not in CONDITIONS[:2]:
        raise ValueError("Unknown condition.")
    if not skills.DB.exists():
        return False
    with closing(sqlite3.connect(skills.DB.resolve().as_uri()+"?mode=ro", uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='items'").fetchone():
            return False
        kind = "task" if condition == CONDITIONS[0] else "reminder"
        return bool(db.execute("SELECT 1 FROM items WHERE kind=? AND done=0 "
                               "AND (kind='task' OR due<=?) LIMIT 1", (kind, time.time())).fetchone())


LOOP = re.compile(r"for each app\b", re.I)


def app_loop(command):
    """Compile only a bounded list of named apps into the verified Windows executor."""
    from backend import app_work
    from backend.app_controls import APP
    match = re.fullmatch(r"for each app (.+?):\s*(.+)", command, re.I)
    if not match or not command.isprintable() or len(command)>850:
        raise ValueError("Use For each app Editor, Studio: check Preview.")
    apps = [name.strip() for name in match[1].split(",")]
    if not 2 <= len(apps) <= 4 or any(not re.fullmatch(APP, name) for name in apps):
        raise ValueError("List two to four applications separated by commas.")
    if len({" ".join(name.casefold().split()) for name in apps}) != len(apps):
        raise ValueError("List each application only once.")
    body = match[2].strip()
    parts = [f"Use {name} to {body}" for name in apps]
    for name, part in zip(apps, parts):
        parsed = app_work.parse(part)
        if not parsed or parsed[0] != name or app_work.NEXT_APP.search(part):
            raise ValueError("Use the same control steps in each app, such as check Preview.")
    expanded = replay_command(parts)
    if not expanded or not app_work.workflow(expanded):
        raise ValueError("Use verifiable controls. Include and verify NAME appears after each click.")
    return apps, body, expanded


BROWSER_COMMANDS={"health":"system health","briefing":"daily briefing","firewall":"firewall status",
                  "windows":"list windows","apps":"list installed apps","list tasks":"list tasks",
                  "list reminders":"list reminders","list notes":"list notes"}


def browser_steps(command):
    """Rebuild reviewed commands without asking a model or following a stored URL."""
    from backend import site_navigation
    from backend.personal_memory import SECRET
    parts=re.split(r"\s+then\s+",command,flags=re.I)
    if not 1<=len(parts)<=5 or len(command)>850 or not command.isprintable():
        return
    steps=[]
    for part in parts:
        site=site_navigation.resolve(part) if part.lower().startswith("open ") else None
        steps.append(site or part)
    if not any(isinstance(s,tuple) for s in steps):
        return
    if SECRET.search(command) or re.search(r"@|://|\b(?:token|credentials?|username)\b",command,re.I):
        raise ValueError("Leave private fields and links out of browser routines.")
    for i,step in enumerate(steps):
        if isinstance(step,tuple):
            if step[0]!="site":
                raise ValueError("Name the organization in a browser routine.")
        else:
            parsed=skills.plan(step)
            if len(parsed)!=1 or parsed[0].kind not in REUSABLE.intersection(
                    {"open","task","note","reminder",*BROWSER_COMMANDS}):
                raise ValueError("Combine a named website with known apps, status, tasks, notes or reminders.")
            steps[i]=parsed[0]
    return tuple(steps)


def browser_draft(steps):
    """Only offer a replay when the visible command recreates every verified step."""
    from backend.site_navigation import PORTAL
    if not any(isinstance(s,tuple) and s[0]=="site" for s in steps):
        return
    parts=[]
    for s in steps:
        if isinstance(s,tuple):
            if s[0]!="site":
                return
            parts.append("open "+s[1]+("" if PORTAL.fullmatch(s[1]) else " website"))
        elif s.kind in ("task","note","open"):
            parts.append({"task":"add a task to ","note":"take a note ","open":"open "}[s.kind]+s.value)
        elif s.kind=="reminder":
            unit,amount=next((u,s.delay//n) for u,n in (("day",86400),("hour",3600),("minute",60),("second",1)) if s.delay%n==0)
            parts.append(f"remind me in {amount} {unit}"+("s" if amount!=1 else "")+" to "+s.value)
        else:
            alias=BROWSER_COMMANDS.get(s.kind)
            if not alias:
                return
            parts.append(alias)
    command=" then ".join(parts)
    try:
        if browser_steps(command)==steps:
            return command
    except ValueError:
        return


def validated(command, *, allow_branch=True):
    if re.match(r"if\b", command, re.I):
        if not allow_branch:
            raise ValueError("Use one condition per workflow.")
        _, yes, no = split_branch(command)
        for path in (yes, no):
            validated(path, allow_branch=False)
        return [skills.Step("routine_branch", command)]
    from backend import setting_routines
    if command.startswith(setting_routines.PREFIX):
        if not setting_routines.parse(command):
            raise ValueError("Use only unique, verifiable, non-sensitive settings in one application.")
        return [skills.Step("app_work", command)]
    if browser_steps(command):
        if not allow_branch:
            raise ValueError("Run browser routines directly, outside conditional branches.")
        return [skills.Step("browser_routine",command)]
    steps = skills.plan(command)
    if len(steps)==1 and steps[0].kind=="app_work":
        from backend import app_work
        canonical=replay_command(app_work.NEXT_APP.split(steps[0].value))
        if not canonical:
            raise ValueError("Save only named controls with a checkable result. Typed values, transfers and sensitive fields stay out of routines.")
        return [skills.Step("app_work",canonical)]
    if not steps or any(s.kind not in REUSABLE for s in steps):
        raise ValueError(
            "Use one to five routine steps such as checking status, opening a known app or adding a reminder."
        )
    return steps


@contextmanager
def database():
    skills.DB.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(skills.DB)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS routines(name TEXT PRIMARY KEY, commands TEXT NOT NULL)")
        yield db


def resolve(text):
    match = re.fullmatch(rf"(?:teach|save|create) (?:a )?routine ({NAME})\s*[:=]\s*(.+)", text, re.I)
    if not match:
        match = re.fullmatch(rf"when i say ({NAME}),\s*(.+)", text, re.I)
    if match:
        name, commands = match[1].lower().strip(), match[2].strip()
        if not commands.isprintable() or len(commands) > 850:
            raise ValueError("Use one line with up to 850 characters.")
        steps=validated(commands)
        if steps[0].kind=="app_work" and not LOOP.match(commands):
            commands=steps[0].value
        return [skills.Step("routine_save", name + ": " + commands)]
    if text.lower() in ("list routines", "show my routines"):
        return [skills.Step("routines")]
    match = re.fullmatch(rf"(?:forget|delete|remove) routine ({NAME})", text, re.I)
    if match:
        return [skills.Step("routine_remove", match[1].lower().strip())]
    match = re.fullmatch(rf"(?:run|start) routine ({NAME})", text, re.I)
    name = match[1].strip().lower() if match else text.strip(" .?!").lower()
    if not match and (
        len(name.split()) < 2
        or name
        in (
            "not now",
            "no thanks",
            "never mind",
            "stop listening",
            "go ahead",
            "yes please",
            "do it",
            "end conversation",
        )
    ):
        return []
    if not re.fullmatch(NAME, name) or (not match and not skills.DB.exists()):
        return []
    with database() as db:
        item = db.execute("SELECT commands FROM routines WHERE name=?", (name,)).fetchone()
    if item:
        steps=validated(item[0])
        if not match and steps[0].kind in {"app_work","routine_branch","browser_routine"}:
            return []  # Never start a desktop workflow from casual conversation.
        return steps
    if match:
        raise ValueError("No matching routine. Say List routines to see the available names.")
    return []


def manage(step):
    with database() as db:
        if step.kind == "routine_save":
            name, command = step.value.split(": ", 1)
            validated(command)
            existing = db.execute("SELECT commands FROM routines WHERE name=?", (name,)).fetchone()
            if existing:
                return "A routine already uses that name. Remove it first or choose another name."
            db.execute("INSERT INTO routines VALUES (?,?)", (name, command))
            return "Saved. Say Run routine " + name + " to repeat these steps."
        if step.kind == "routine_remove":
            row = db.execute("DELETE FROM routines WHERE name=?", (step.value,))
            return "Removed the routine." if row.rowcount else "No matching routine."
        rows = db.execute("SELECT name,commands FROM routines ORDER BY name LIMIT 30")
        return "\n".join(f"{name} · {command}" for name, command in rows) or "No saved routines."


def describe(name, command):
    """Read back what the current parser would execute, including verification."""
    from backend import app_work
    row=dict(id="routine:"+name,name=name,kind="routine",steps=0,status="unavailable",nodes=[])
    if not re.fullmatch(NAME,name) or not command.isprintable() or len(command)>850:
        return row
    try:
        steps=validated(command)
    except ValueError:
        return row
    if steps[0].kind == "routine_branch":
        condition, yes, no = split_branch(command)
        branches = dict(yes=describe(name, yes), no=describe(name, no))
        return dict(row, command=command, status="saved", condition=condition,
                    branches=branches, steps=sum(b["steps"] for b in branches.values()))
    if LOOP.match(command):
        apps, body, _ = app_loop(command)
        row["loop"] = {"apps":apps,"body":body}
    nodes=[]
    if steps[0].kind=="browser_routine":
        steps=browser_steps(command)
    for step in steps:
        if isinstance(step,tuple):
            nodes.append(dict(group="Browser",title="Open "+step[1],expected="Recheck the source and confirm the loaded site"))
        elif step.kind=="app_work":
            from backend import setting_routines
            body = step.value.removeprefix(setting_routines.PREFIX)
            for part in app_work.NEXT_APP.split(body):
                app,actions=app_work.parse(part)
                for action in actions:
                    nodes.append(dict(group=app,title=action["verb"].replace("_"," ")+" "+action["label"],
                                      expected=action["expected"]))
        else:
            nodes.append(dict(group="Windows",title=step.describe(),expected=""))
    return dict(row,steps=len(nodes),nodes=nodes,status="saved",command=command)


def library():
    if not skills.DB.exists():
        return []
    with database() as db:
        rows=db.execute("SELECT name,commands FROM routines ORDER BY name").fetchall()
        from backend.routine_schedule import summaries
        schedules = summaries(db)
    result = [describe(*row) for row in rows]
    for item in result:
        if item["name"] in schedules:
            item["schedule"] = schedules[item["name"]]
    return result


def preview(match):
    """Describe the stored definition without evaluating a condition or running a tool."""
    name=next(v.strip().lower() for v in match.groups() if v)
    item=None
    if skills.DB.exists():
        with database() as db:
            item=db.execute("SELECT commands FROM routines WHERE name=?",(name,)).fetchone()
    result=dict(private=True,kind="system",input_kind="schedule",verified=False)
    if not item:
        return dict(result,reply="I couldn't find that routine. Say list routines to see the saved names.")
    row=describe(name,item[0])
    if row["status"]!="saved":
        return dict(result,reply="This routine needs review in Workflows. Nothing ran.")
    def lines(plan):
        return [f"{i}. {node['group']} · {node['title']}"+(f" — {node['expected']}" if node["expected"] else "")
                for i,node in enumerate(plan["nodes"],1)]
    text=[f"{name.capitalize()} · Preview only"]
    if "branches" in row:
        text.extend(["If "+row["condition"],*lines(row["branches"]["yes"]),
                     "Otherwise",*lines(row["branches"]["no"])])
    else:
        text.extend(lines(row))
    result.update(verified=True,reply="\n".join(text),spoken_summary="I showed the saved steps. Nothing ran.")
    return result


def prepare(name,text):
    name=" ".join(name.lower().split())
    if not re.fullmatch(NAME,name):
        raise ValueError("Use 2 to 40 letters, digits, spaces or hyphens starting with a letter.")
    command=text.strip()
    if not command or not command.isprintable() or len(command)>850:
        raise ValueError("Use one line with up to 850 characters.")
    steps=validated(command)
    if steps[0].kind=="app_work" and not LOOP.match(command):
        command=steps[0].value
    return skills.Step("routine_save",name+": "+command),describe(name,command)
