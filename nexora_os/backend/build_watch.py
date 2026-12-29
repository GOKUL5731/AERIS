"""Local, read-only Aeris build observer. Never read Codex messages or run commands."""
from datetime import datetime
import json
from pathlib import Path
import re
import time
import uuid

import psutil

from backend import live_skills as skills
from backend import live_watch as watch
from backend.runtime_revision import probe_running_revision

ROOT = Path(__file__).resolve().parents[1]
RULE = "codex"
SUFFIX = re.compile(r"(?: and |,? then | & )(?:report|update|tell|notify|inform|let me know)\b.*$")
REVISION = {"MATCHES_IMPORT_SNAPSHOT":"The running backend matches the source.",
            "SOURCE_CHANGED":"Backend files changed. A restart is needed to load them.",
            "VERSION_UNAVAILABLE":"The local backend is unreachable."}


def parse(text):
    text = re.sub(r"\s+", " ", text.lower().replace("codex's", "codex")).strip(" .?!")
    alert = re.fullmatch(
        r"(stop|mute|disable|turn off|silence|resume|enable|turn on|unmute|start) (?:the )?"
        r"(?:(?:notifications?|alerts?) (?:for|from|about|on) (?:the )?(?P<after>.+)|(?P<before>.+) (?:notifications?|alerts?))",
        text,
    )
    if alert and re.fullmatch(r"(?:codex(?: aeris)?(?: build)?|aeris build(?: in codex)?|build)", alert["after"] or alert["before"]):
        return "mute" if alert[1] in ("stop","mute","disable","turn off","silence") else "unmute"
    if text in {"codex status", "codex report", "codex progress", "build status", "build report", "build progress", "show build status", "show build report"}:
        return "status"
    if re.fullmatch(r"(?:stop|cancel|disable) (?:the )?(?:aeris |codex |build )(?:build )?(?:monitor|watch|updates|monitoring)",text):
        return "stop"
    if not re.search(r"\b(codex|aeris)\b", text):
        return
    if "codex" not in text and not re.search(r"\b(build|built|building)\b", text):
        return
    scope = r"(?:(?:the|my|current|in|on|for|of|this|codex|aeris|build|built|building|project|progress|development|app|update|status|work|task|report|is|doing|going|now|with|from|s|me|it|to|please)\b[ ,:-]*)+"
    if re.fullmatch(r"(?:stop|cancel|disable) (?:watching |monitoring |tracking )" + scope, text):
        return "stop"
    base = SUFFIX.sub("", text).strip(" ,")
    if re.fullmatch(r"(?:watch|monitor|follow|track|keep watching|keep an eye on) " + scope, base):
        return "start"
    if re.fullmatch(r"(?:(?:show|check|report|tell|what is|what's|how is|how's|get|give) )?" + scope, base):
        if re.search(r"\b(progress|report|status|update|doing)\b|^(?:how|what)",base):
            return "status"
    if text in ("aeris build", "codex aeris build", "check aeris build"):
        return "status"


def snapshot():
    """Only modification times, sizes and relative names from known source trees."""
    files = {}
    for folder, suffixes in (("backend", {".py"}), ("tests", {".py"}), ("scripts", {".py",".ps1"}),
                             ("frontend/src", {".tsx",".ts",".css",".js"})):
        for path in (ROOT / folder).rglob("*"):
            if path.suffix.lower() in suffixes and not path.is_symlink():
                stat = path.stat()
                files[path.relative_to(ROOT).as_posix()] = [stat.st_mtime_ns,stat.st_size]
    for name in ("frontend/dist/index.html", "aeris_windows.py", "aeris_desktop.py", "aeris_movie.py", "launcher.py"):
        path = ROOT / name
        if path.is_file():
            stat = path.stat()
            files[name] = [stat.st_mtime_ns,stat.st_size]
    return files


def classify(cwd, args):
    cwd = Path(cwd)
    if cwd not in {ROOT, ROOT.parent, ROOT / "frontend"}:
        return
    parts = [x.lower().replace("\\", "/") for x in args]
    if not parts:
        return
    if cwd == ROOT.parent and not any("nexora_os/" in x for x in parts):
        return
    if any(x.endswith("/npm-cli.js") for x in parts) and "run" in parts:
        if "build" in parts:
            return "UI build"
        if "check" in parts:
            return "TypeScript check"
    if "pytest" in parts or parts[0].endswith("/pytest.exe"):
        return "Python tests"
    if any(re.search(r"(?:^|/)scripts/check_[\w-]+\.py$", x) for x in parts):
        return "Aeris UI check"
    if "pyinstaller" in parts or parts[0].endswith("/pyinstaller.exe"):
        return "Windows package"


def running():
    matches = {}
    for p in psutil.process_iter(["name"]):
        if (p.info["name"] or "").lower() not in {"node.exe","python.exe","pytest.exe","pyinstaller.exe"}:
            continue
        try:
            cwd = Path(p.cwd())
            if cwd not in {ROOT, ROOT.parent, ROOT / "frontend"}:
                continue
            parents = p.parents()
            if not any(parent.name().lower() == "codex.exe" for parent in parents):
                continue
            stage = classify(cwd,p.cmdline())
            if stage and parents and parents[0].name().lower() == "python.exe" and p.name().lower() == "python.exe":
                # Windows venv launches a second interpreter with the same arguments.
                if parents[0].cmdline()[1:] == p.cmdline()[1:]:
                    continue
            if stage:
                matches[f"{p.pid}:{p.create_time()}"] = stage
        except (psutil.Error, OSError):
            continue
    return matches


def acquire(identity):
    import win32api
    pid, born = identity.split(":")
    try:
        handle = win32api.OpenProcess(0x00101000, False, int(pid))  # synchronize, limited query
        if str(psutil.Process(int(pid)).create_time()) == born:
            return handle
        handle.Close()
    except (psutil.Error, OSError, win32api.error):
        return None


def finish(handle):
    if handle is None:
        return "ended · result unknown"
    import win32event, win32process
    if win32event.WaitForSingleObject(handle, 0) != win32event.WAIT_OBJECT_0:
        return None
    code = win32process.GetExitCodeProcess(handle)
    return "passed" if code == 0 else f"failed · exit code {code}"


def initialize(db):
    db.execute("CREATE TABLE IF NOT EXISTS build_state(version TEXT PRIMARY KEY, state TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS build_events(version TEXT, stamp REAL, message TEXT)")


def muted():
    with watch.store() as db:
        db.execute("CREATE TABLE IF NOT EXISTS build_preferences(name TEXT PRIMARY KEY, value INTEGER)")
        return bool(db.execute("SELECT 1 FROM build_preferences WHERE name='muted' AND value=1").fetchone())


def current(db):
    row = db.execute("SELECT version FROM automation_rules WHERE rule=?", (RULE,)).fetchone()
    return row[0] if row else None


def report(action, stop):
    stop()
    if action in ("mute","unmute"):
        with watch.store() as db:
            db.execute("CREATE TABLE IF NOT EXISTS build_preferences(name TEXT PRIMARY KEY, value INTEGER)")
            db.execute("INSERT OR REPLACE INTO build_preferences VALUES('muted',?)", (int(action=="mute"),))
        if muted() != (action=="mute"):
            raise OSError("Could not verify build notification preference")
        return ("Codex Aeris build notifications are muted. Your build history is unchanged."
                if action=="mute" else "Codex Aeris build notifications are enabled when the watcher is running.")
    if action == "stop":
        with watch.store() as db:
            initialize(db)
            db.execute("DELETE FROM automation_rules WHERE rule=?", (RULE,))
            db.execute("DELETE FROM build_state")
            db.execute("DELETE FROM build_events")
        return "Stopped watching the Aeris build and cleared the local activity log."
    quiet = muted()
    tasks = running()
    files = snapshot()
    revision = probe_running_revision()["status"]
    stop()
    with watch.store() as db:
        initialize(db)
        db.execute("BEGIN IMMEDIATE")
        version = current(db)
        if action == "start" and not version:
            version = uuid.uuid4().hex
            db.execute("INSERT INTO automation_rules VALUES(?,?)", (RULE, version))
            db.execute("INSERT INTO build_state VALUES(?,?)",
                       (version, json.dumps(dict(files=files, tasks=tasks, revision=revision))))
        rows = db.execute("SELECT stamp,message FROM build_events WHERE version=? ORDER BY rowid DESC LIMIT 6",
                          (version,)).fetchall()
    if version and quiet:
        first = "Build watch is saved. Codex Aeris build notifications are muted."
    elif version:
        first = ("I’m watching the Aeris build in Codex. I’ll report changes and check results here and through Windows notifications."
                 if watch.enabled() else "Build watch is saved. Resume background automations to receive updates.")
    else:
        first = "Build watch is off. Say “Watch Codex build Aeris and report” to start."
    lines = [first, "Codex running · " + ", ".join(tasks.values()) if tasks else "No Codex build or test command detected right now."]
    if files.get("frontend/dist/index.html"):
        stamp = files["frontend/dist/index.html"][0]
        stale = any(v[0] > stamp for k,v in files.items() if k.startswith("frontend/src/"))
        lines.append("UI output · " + datetime.fromtimestamp(stamp/1e9).strftime("%d %b %H:%M") +
                     (" · newer edits need a rebuild." if stale else "."))
    lines.append(REVISION.get(revision, "Couldn’t verify the running backend version."))
    lines.extend(datetime.fromtimestamp(t).strftime("%H:%M:%S") + " · " + m for t,m in rows)
    return "\n".join(lines)


def recent():
    if not skills.DB.exists():
        return {"active":False, "events":[]}
    with watch.store() as db:
        version = current(db)
        if not version:
            return {"active":False, "events":[]}
        initialize(db)
        rows = db.execute("SELECT stamp,message FROM build_events WHERE version=? ORDER BY rowid DESC LIMIT 5",
                          (version,)).fetchall()
        return {"active":True, "paused":not watch.enabled(), "events":[
            {"time":datetime.fromtimestamp(t).strftime("%H:%M:%S"), "message":message} for t,message in rows]}


class Observer:
    def __init__(self):
        self.handles = {}
        self.version = None
        self.next_files = 0

    def clear(self):
        for handle in self.handles.values():
            if handle is not None:
                handle.Close()
        self.handles.clear()
        self.version = None
        self.next_files = 0

    def poll(self, stop):
        stop()
        if not skills.DB.exists():
            self.clear()
            return
        with watch.store() as db:
            version = current(db)
            if not version:
                self.clear()
                return
            initialize(db)
            row = db.execute("SELECT state FROM build_state WHERE version=?", (version,)).fetchone()
        if not row:
            return
        if self.version != version:
            self.clear()
            self.version = version
        state = json.loads(row[0])
        messages = []
        tasks = running()
        for ident, label in tasks.items():
            if ident not in self.handles:
                self.handles[ident] = acquire(ident)
            if ident not in state["tasks"]:
                messages.append(f"Codex started {label}.")
        for ident, label in state["tasks"].items():
            if ident in tasks:
                continue
            result = finish(self.handles.get(ident))
            if result is None:
                tasks[ident] = label
            else:
                messages.append(f"{label} {result}.")
        state["tasks"] = tasks
        if time.monotonic() >= self.next_files:
            self.next_files = time.monotonic() + 8
            files = snapshot()
            old = state["files"]
            changed = [k for k in set(old) | set(files) if old.get(k) != files.get(k)]
            if "frontend/dist/index.html" in changed:
                changed.remove("frontend/dist/index.html")
                messages.append("Aeris UI output updated." if "frontend/dist/index.html" in files else "UI output missing.")
            if changed:
                labels = {"backend":"backend","frontend":"interface","tests":"tests","scripts":"scripts"}
                areas = sorted({labels.get(path.split("/")[0], "Windows app") for path in changed})
                count = "1 project file" if len(changed) == 1 else f"{len(changed)} project files"
                messages.append(f"{count} changed · " + ", ".join(areas) + ".")
            state["files"] = files
            revision = probe_running_revision()["status"]
            if revision != state["revision"]:
                messages.append(REVISION.get(revision, "Backend version not verified."))
            state["revision"] = revision
        for key in set(self.handles) - set(tasks):
            handle = self.handles.pop(key)
            if handle:
                handle.Close()
        if not messages:
            return
        stop()
        with watch.store() as db:
            db.execute("BEGIN IMMEDIATE")
            if version != current(db):
                return
            # The tray and floating companion may see the same transition.
            if not db.execute("UPDATE build_state SET state=? WHERE version=? AND state=?",
                              (json.dumps(state), version, row[0])).rowcount:
                return
            db.executemany("INSERT INTO build_events VALUES(?,?,?)",
                           [(version,time.time(),m) for m in messages])
            db.execute("DELETE FROM build_events WHERE rowid NOT IN (SELECT rowid FROM build_events ORDER BY rowid DESC LIMIT 50)")
        return " ".join(messages)


def run(monitor, initiative, check_stop, interval=1.5):
    def stop():
        check_stop()
        if monitor.quit.is_set() or not watch.enabled() or (initiative and not initiative.enabled):
            raise InterruptedError()
    observer = Observer()
    try:
        while not monitor.quit.wait(interval):
            try:
                message = observer.poll(stop)
                if message and not muted():
                    stop()
                    monitor.messages.put(message)
            except Exception:
                observer.clear()
    finally:
        observer.clear()
