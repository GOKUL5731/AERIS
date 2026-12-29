"""Coordinate local report workers without handing them unrequested data."""
from contextlib import closing
from datetime import datetime
import re
import sqlite3
from copy import deepcopy
from threading import Lock
from time import monotonic, time
from uuid import uuid4

from backend import live_skills as skills
from backend.live_reports import SOURCES, delegate

KINDS = {"list tasks":"tasks", "list reminders":"reminders", "list notes":"notes",
         "health":"health", "diagnose":"performance", "windows":"windows", "services":"services"}


class Briefing(str):
    def __new__(cls, text, checks, sections=()):
        result = super().__new__(cls, text)
        result.checks = checks
        result.sections = tuple(sections)
        result.verified = all(c["verified"] for c in checks)
        return result


_cache = {}
_lock = Lock()


def _expire():
    now = monotonic()
    for key, (expiry, *_) in list(_cache.items()):
        if expiry <= now:
            del _cache[key]


def remember(report, full=False, pending=None):
    """Keep the displayed readings local to this process, outside chat history."""
    key = uuid4().hex
    with _lock:
        _expire()
        if len(_cache) >= 12:
            del _cache[next(iter(_cache))]
        snapshot = Briefing(str(report), deepcopy(report.checks), report.sections)
        _cache[key] = (monotonic()+600, snapshot, full, pending)
    return key


def follow(command):
    from backend.draft_export import FORMAT
    text = " ".join(command.lower().split()).rstrip(".!?")
    text = re.sub(r"^(?:(?:can|could|would) you )?(?:please )?(?:now )?", "", text)
    if re.fullmatch(r"(?:retry|repeat|rerun)(?: only)?(?: the)? failed (?:checks|steps)|try again|retry", text):
        return "retry", " only " not in text
    match = re.fullmatch(
        r"(?:save|export|convert|turn|put) (?:it|this|that|these|them|(?:this|that|the|my) (?:report|briefing|summary|results)) "
        r"(?:as|to|into|in) ("+FORMAT+r"(?: and "+FORMAT+r")?)( (?:to|on) (?:my |the )?desktop)?", text)
    if match:
        return match[1], bool(match[2])


def continue_report(key, action, stop, signal, *, allow_save=True):
    with _lock:
        _expire()
        entry = _cache.get(key)
    failed = dict(kind="system", private=True, silent=True, verified=False, input_kind="office")
    if not entry:
        return dict(failed, reply="That briefing expired. Ask for a fresh briefing before continuing.")
    _, report, full, pending = entry
    formats, option = action
    stop()
    if formats != "retry":
        return publish(report, formats, option, stop, signal, full)
    missing = [source for check in report.checks if not check["verified"] for source in check["sources"]]
    if not missing:
        return dict(failed, reply="All checks already passed. No checks repeated.", briefing_ref=key, agents=report.checks)
    retry = run(" ".join(missing), stop, full=full)
    kept = [(check, section) for check, section in zip(report.checks, report.sections) if check["verified"]]
    checks = [c for c,_ in kept] + retry.checks
    sections = [s for _,s in kept] + list(retry.sections)
    combined = assemble(checks, sections)
    if pending and option and allow_save:
        # Consume the pending save before publication. Replaying a retry must
        # never create a duplicate copy, even after an uncertain write.
        with _lock:
            _expire()
            if _cache.pop(key,None) is None:
                return dict(failed,reply="That retry is no longer active. No additional file saved.")
        return publish(combined, *pending, stop, signal, full)
    return dict(failed, verified=combined.verified, agents=checks, briefing_ref=remember(combined, full),
                reply=str(combined)+"\n\nRechecked only "+", ".join(missing)+".")


def assemble(checks, sections):
    total = sum(len(c["sources"]) for c in checks)
    count = sum(len(c["sources"]) for c in checks if c["verified"])
    heading = f"Verified {count} of {total} checks across {len(checks)} agent" + ("s." if len(checks)!=1 else ".")
    if count < total:
        heading = "Incomplete. " + heading
    return Briefing("\n\n".join([heading, *sections]), checks, sections)


def coordinate(steps):
    if len(steps) > 1 and all(s.kind in KINDS and not s.value for s in steps):
        return [skills.Step("agent_team", " ".join(dict.fromkeys(KINDS[s.kind] for s in steps)))]
    return steps


def parse(phrase):
    if phrase in {"show agent performance", "show team performance", "show report agent performance"}:
        return skills.Step("agent_team", "performance_history")
    if phrase in {"show agent history", "show team history", "list agent runs"}:
        return skills.Step("agent_team", "history")
    if phrase in {"give me a morning briefing", "morning briefing", "run my morning briefing"}:
        return skills.Step("agent_team", "tasks reminders health")
    match = re.fullmatch(r"(?:use (?:my |the )?agents to (?:check|review|show)|(?:give me )?(?:a )?team briefing (?:on|for)) (.+)", phrase)
    if match:
        from backend.live_dispatch import REPORTS
        sources = []
        for part in re.split(r",\s*(?:and )?|\s+(?:and|plus)\s+", match[1]):
            topic = re.sub(r"^(my|the) ", "", part)
            kind = next((k for k, pattern in REPORTS.items() if re.fullmatch(pattern, topic)), topic)
            source = KINDS.get(kind, kind)
            if source not in SOURCES:
                return None
            if source not in sources:
                sources.append(source)
        return skills.Step("agent_team", " ".join(sources))


def export_request(command):
    """Join a bounded set of local readings to an explicit file destination."""
    from backend.draft_export import FORMAT
    text = " ".join(command.lower().split()).rstrip(".!?")
    text = re.sub(r"^(?:(?:can|could|would) you )?(?:please )?", "", text)
    location = re.search(r" (?:on|to) (?:my |the )?desktop$", text)
    if location:
        text = text[:location.start()]
    formats = f"({FORMAT}(?: and {FORMAT})?)"
    prefix = re.fullmatch(r"(?:create|make|prepare|write|give me) " + formats +
                          r" (?:report|summary|briefing) (?:of|for|on) (.+)", text)
    if prefix:
        output, topics = prefix.groups()
    else:
        suffix = re.fullmatch(
            r"(?:(?:use (?:my |the )?agents to )?(?:check|review|list|show|summarize|collect)|save|export) (.+?)"
            r"(?:,? (?:and then|then|and) (?:export|save)(?: (?:it|them|that|the results|the report|the summary))?)?"
            r" (?:as|to|in) " + formats, text)
        if not suffix:
            if re.match(r"(?:save|export) my (?:tasks|reminders|notes|pc health)\b",text) and re.search(r"\b(?:docx|word|pdf)\b",text):
                raise ValueError("I couldn't verify every topic or action. Ask for the local report separately.")
            return
        topics, output = suffix.groups()
    step = parse("morning briefing" if topics in ("my morning briefing", "morning briefing")
                 else "team briefing on " + topics)
    if step:
        return step.value, output, bool(location)
    if re.search(r"\bmy (?:open |pending |upcoming |saved )?(?:tasks|reminders|notes|pc health)\b", topics):
        raise ValueError("I couldn't verify every topic. Choose tasks, reminders, notes, PC health, performance, open windows or services.")


def export(request, stop, signal):
    sources, formats, desktop = request
    report = run(sources, stop, full=True)
    return publish(report, formats, desktop, stop, signal, True)


def publish(report, formats, desktop, stop, signal, full):
    from backend import draft_export
    if not report.verified:
        key = remember(report, full, (formats,desktop))
        destination = "the desktop" if desktop else "Exports"
        return dict(kind="system", input_kind="office", private=True, silent=True,
                    verified=False, agents=report.checks, briefing_ref=key,
                    reply=f"{report}\nNothing exported. Retry failed checks to finish saving {formats} to {destination}.")
    key = remember(report, full)
    stop()
    result = draft_export.publish(str(report), formats, desktop, stop, signal, title="Aeris briefing")
    result.update(agents=report.checks, briefing_ref=key, reply=f"{report}\n\n{result['reply']}")
    return result


def routing_history(db, now):
    """Temporary routing evidence never includes readings, exception text or user prompts."""
    db.execute("""CREATE TABLE IF NOT EXISTS report_attempts(
        id INTEGER PRIMARY KEY, stamp REAL, agent TEXT, version INTEGER, tools TEXT,
        full INTEGER, outcome TEXT, elapsed_ms INTEGER)""")
    records = {}
    for stamp,name,version,tools,full,outcome,elapsed in db.execute(
            """SELECT stamp,agent,version,tools,full,outcome,elapsed_ms FROM report_attempts
               WHERE stamp BETWEEN ? AND ? ORDER BY id DESC LIMIT 256""",(now-86400,now)):
        records.setdefault((name,version,tools,full),[]).append((stamp,outcome,elapsed))
    return records


def cooling(history, now):
    # Only count failed group validation followed by successful independent
    # checks of the same readings. A broken input is not an agent failure.
    return {key for key,rows in history.items()
            if len(rows)>=2 and rows[0][0]>now-1800 and rows[1][0]>now-3600
            and all(row[1]=="recovered" for row in rows[:2])}


def describe(history, skipped):
    from statistics import median
    lines=["Report agents · last 24 hours · up to 256 attempts"]
    for key,rows in list(history.items())[:20]:
        name,version,tools,full=key
        passed=[ms for _,status,ms in rows if status=="verified"]
        recovered=sum(status=="recovered" for _,status,_ in rows)
        label=f"{name} v{version}" if version else f"{name} specialist"
        lines.append(f"{label} ({tools.replace(' ', ', ')}) · {'full' if full else 'brief'} · "
                     f"{len(passed)}/{len(rows)} verified · {recovered} recovered through specialists"
                     + (f" · median {median(passed):g} ms" if passed else ""))
        if key in skipped:
            lines.append("Using another route for these checks. This group becomes eligible 30 minutes after its last failure.")
    if not history:
        lines.append("No recent attempts recorded.")
    return Briefing("\n".join(lines),[])


def assignments(db, requested, *, skipped=(), full=False):
    """Minimum saved-agent cover, restricted to the requested tools (at most 128 subsets)."""
    rows = db.execute("""SELECT name,version,sources FROM report_agents
                         JOIN (SELECT name,MAX(version) AS version FROM report_agents GROUP BY name)
                         USING (name,version) ORDER BY name""")
    plans = {frozenset(): ()}
    for name, version, tools in rows:
        available = set(tools.split())
        if not available <= SOURCES or not re.fullmatch(r"[a-z][a-z0-9_-]{1,24}", name):
            continue
        for covered, team in list(plans.items()):
            added = tuple(s for s in requested if s in available and s not in covered)
            if not added:
                continue
            if (name,version," ".join(added),int(full)) in skipped:
                continue
            key = covered.union(added)
            candidate = team + ((name, version, added),)
            if key not in plans or len(candidate) < len(plans[key]):
                plans[key] = candidate
    covered = max(plans, key=lambda k:(len(k), -len(plans[k])))
    yield from plans[covered]
    for source in requested:
        if source not in covered:
            yield source, 0, (source,)


def run(value, check_stop, *, full=False):
    skills.DB.parent.mkdir(exist_ok=True)
    with closing(sqlite3.connect(skills.DB)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS report_agents(name TEXT, version INTEGER,
                      sources TEXT, PRIMARY KEY(name,version))""")
        db.execute("""CREATE TABLE IF NOT EXISTS report_runs(
            id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, summary TEXT)""")
        if value == "history":
            rows = db.execute("SELECT at,summary FROM report_runs ORDER BY id DESC LIMIT 10")
            return Briefing("\n".join(f"{at}  {summary}" for at, summary in rows) or "No team reports yet.", [])
        now=time()
        history=routing_history(db,now)
        skipped=cooling(history,now)
        if value=="performance_history":
            return describe(history,skipped)
        requested = tuple(dict.fromkeys(value.split()))
        if not requested or not set(requested) <= SOURCES:
            raise ValueError("Unknown report tool")
        checks, sections, attempts, readings = [], [], [], {}
        def collect(name, version, tools):
            check_stop()
            label = f"{name} v{version}" if version else f"{name} specialist"
            started=monotonic()
            def record(outcome,elapsed):
                attempts.append((time(),name,version," ".join(tools),int(full),outcome,elapsed))
            try:
                summary = delegate(name, list(tools), check_stop, report_db=db if full else None,
                                   readings_cache=readings)
                ok = True
            except (ValueError, OSError, sqlite3.Error):
                if len(tools) > 1:
                    elapsed=round((monotonic()-started)*1000)
                    complete=all(source in readings for source in tools)
                    start=len(checks)
                    for source in tools:
                        collect(source, 0, (source,))
                    verified=complete and all(c["verified"] for c in checks[start:])
                    record("recovered" if verified else "unverified",elapsed)
                    return
                ok = False
                summary = "Could not verify " + ", ".join(tools) + "."
            record("verified" if ok else "unverified",round((monotonic()-started)*1000))
            checks.append(dict(agent=name, version=version, sources=list(tools), verified=ok))
            sections.append(label + "\n" + summary)
        for assignment in assignments(db, requested, skipped=skipped, full=full):
            collect(*assignment)
        check_stop()
        db.executemany("""INSERT INTO report_attempts(stamp,agent,version,tools,full,outcome,elapsed_ms)
                          VALUES(?,?,?,?,?,?,?)""",attempts)
        db.execute("""DELETE FROM report_attempts WHERE stamp<? OR id NOT IN
                      (SELECT id FROM report_attempts ORDER BY id DESC LIMIT 256)""",(now-86400,))
        briefing = assemble(checks, sections)
        heading = briefing.splitlines()[0]
        # Save provenance only. Notebook contents and window titles stay out of history.
        record = heading + " " + " / ".join(
            c["agent"] + (f" v{c['version']}" if c["version"] else " specialist") + f" ({', '.join(c['sources'])})" + ("" if c["verified"] else " failed")
            for c in checks)
        db.execute("INSERT INTO report_runs(at,summary) VALUES(?,?)",
                   (datetime.now().isoformat(timespec="seconds"), record))
        db.execute("DELETE FROM report_runs WHERE id NOT IN (SELECT id FROM report_runs ORDER BY id DESC LIMIT 100)")
        return briefing
