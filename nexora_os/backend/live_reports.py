"""Read-only report agents and source-backed learning, confined to the host."""

from contextlib import closing
import re
import sqlite3
from statistics import median
from time import perf_counter, time
from urllib.parse import quote

from backend import live_skills as skills

SOURCES = {"health", "tasks", "reminders", "notes", "performance", "services", "windows"}


def report(tools, payload):
    if not tools or not set(tools) <= SOURCES or any(not payload.get(t) for t in tools):
        raise ValueError("Incomplete report inputs")
    return "\n\n".join(f"{name.title()}\n{payload[name]}" for name in tools)


def delegate(name, tools, check_stop, *, report_db=None, readings_cache=None):
    from backend.agents.registry import AgentRegistry, AgentSpec
    from backend.core.event_bus import EventBus

    if not tools or not set(tools) <= SOURCES:
        raise ValueError("Invalid tools")
    agents = AgentRegistry(EventBus(history_limit=0))
    spec = AgentSpec(
        name,
        "Prepare a local report",
        ["report"],
        tools,
        [],
        permissions=["read"],
        model="aeris-local-report",
    )
    agent = agents.create_agent(spec)
    readings = {}
    for source in tools:
        check_stop()
        # The caller owns one cache per report. Never give a worker another
        # worker's payload or reuse readings across separate requests.
        if readings_cache is not None and source in readings_cache:
            readings[source] = readings_cache[source]
            continue
        if source in ("performance", "services"):
            readings[source] = skills.live_workbench.run(
                "diagnose" if source == "performance" else "services", check_stop
            )
        elif source == "windows":
            from backend.live_apps import operate

            ok, reading = operate(skills.Step("windows"), check_stop)
            if not ok:
                raise ValueError("Window list unavailable")
            readings[source] = reading
        elif report_db is not None and source in ("tasks", "notes", "reminders"):
            readings[source] = skills.notebook_in(report_db, skills.Step("list " + source), limit=-1)
        else:
            readings[source] = skills.execute(
                skills.Step("health" if source == "health" else "list " + source)
            )
        if readings_cache is not None and isinstance(readings[source],str) and readings[source]:
            readings_cache[source] = readings[source]
    check_stop()
    result = agents.run_agent(agent["agent_id"], readings)
    if not result["ok"] or result.get("action") != "local.report" or result.get("summary") != report(tools, readings):
        raise ValueError("Report validation failed")
    return result["summary"]


class AgentResult(str):
    def __new__(cls, text, *, verified=False, name="", version=0, versions=(), names=()):
        result = super().__new__(cls, text)
        result.verified = verified
        result.profile = dict(name=name, version=version, versions=list(versions), names=list(names))
        return result


def inspect_agent(db, name, rows):
    lines = [f"{name.title()} · active v{rows[0][0]}",
             "Local report worker · read only · aeris-local-report",
             "Direct runs and tests in the last 24 hours, up to 256 checks across agents"]
    for version, sources in rows:
        samples = db.execute("""SELECT verified,elapsed_ms,operation FROM direct_agent_checks
            WHERE name=? AND version=? AND stamp BETWEEN ? AND ?""",
            (name, version, time()-86400, time())).fetchall()
        times = [elapsed for verified,elapsed,_ in samples if verified]
        recovered = sum(op=="run_recovered" for _,_,op in samples)
        stats = f"{len(times)}/{len(samples)} verified" if samples else "No recent checks"
        if times:
            stats += f" · median {median(times):g} ms"
        if recovered:
            stats += f" · {recovered} recovered through specialists"
        lines.append(f"v{version} · {sources.replace(' ', ', ')} · {stats}")
    return AgentResult("\n".join(lines),verified=True,name=name,version=rows[0][0],
                       versions=[row[0] for row in rows[1:]])


def inventory(command,provider,stop):
    from backend.task_intent import request_line
    text=request_line(command).lower()
    m=re.fullmatch(r"(?:(?:list|show|display|tell|give)(?: me)?|which|what|who are) (?:all )?(?:the |my )?"
                   r"(?:(registered|running|active|available|saved|custom|built-in|runtime) )?(?:aeris )?agents\b"
                   r"(?: are (registered|running|active|available))?(.*)",text)
    if not m:
        return
    words=set(re.findall(r"[\w'-]+",m[3]))
    details=set("role roles status statuses state states name names responsibilities functions descriptions running".split())
    connectors=set("and include including with show list their each the current what they do are whether is its a brief operational any of them me please along for".split())
    if words and (not words & details or words-details-connectors):
        return
    scope=m[1] or m[2]
    if not provider and not scope:
        return
    stop()
    sections=[]
    answer=dict(kind="system",input_kind="agent",verified=True,private=True)
    if scope not in ("saved","custom"):
        try:
            rows=provider() if provider else None
        except Exception:
            rows=None
        if rows is None:
            answer["verified"]=False
            sections.append("The running agent registry is unavailable.")
        else:
            if scope in ("running","active"):
                rows=[row for row in rows if row.get("status") in ("running","active","online")]
            if scope in ("built-in","runtime"):
                rows=[row for row in rows if row.get("type")=="stable"]
            lines=[f"- {r.get('name','Unnamed')} — {r.get('role') or 'Role unavailable'} ({r.get('status') or 'unknown'})" for r in rows]
            sections.append(f"Registered agents ({len(lines)})\n"+"\n".join(lines))
    if scope in (None,"custom","saved"):
        report=agent("list","all",stop)
        answer["agent_profile"]=report.profile
        sections.append("Saved report agents\n"+(str(report) if report.profile["names"] else "None saved."))
    return dict(answer,reply="\n\n".join(sections).strip())


def agent(action, value, check_stop):
    name, _, sources = value.lower().partition(" ")
    if not re.fullmatch(r"[a-z][a-z0-9_-]{1,24}",name) or action not in {
        "create","update","run","list","inspect","test","benchmark","restore","rollback"
    }:
        return AgentResult("Invalid agent request.")
    check_stop()
    skills.DB.parent.mkdir(exist_ok=True)
    with closing(sqlite3.connect(skills.DB)) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS report_agents(name TEXT, version INTEGER, sources TEXT, PRIMARY KEY(name,version))"
        )
        db.execute("""CREATE TABLE IF NOT EXISTS direct_agent_checks(
            id INTEGER PRIMARY KEY, stamp REAL, name TEXT, version INTEGER,
            operation TEXT, verified INTEGER, elapsed_ms INTEGER)""")
        if action == "list":
            agents = db.execute(
                "SELECT name,version,sources FROM report_agents r WHERE version=(SELECT MAX(version) FROM report_agents WHERE name=r.name) ORDER BY name LIMIT 50"
            ).fetchall()
            return AgentResult("\n".join(f"{n} v{v} · {tools}" for n, v, tools in agents) or "No saved agents.",
                               verified=True,names=[n for n,_,_ in agents if re.fullmatch(r"[a-z][a-z0-9_-]{1,24}",n)])
        rows = db.execute(
            "SELECT version,sources FROM report_agents WHERE name=? ORDER BY version DESC LIMIT 10", (name,)
        ).fetchall()
        if action == "create" and rows:
            return AgentResult("That agent already exists. Use update agent.")
        if action != "create" and not rows:
            return AgentResult("No such report agent.")
        if action == "inspect":
            return inspect_agent(db,name,rows)
        if action == "rollback" and len(rows) < 2:
            return AgentResult("No earlier version available.")
        saving = action in {"create","update","rollback","restore"}
        if not saving:
            version, sources = rows[0]
        else:
            version = rows[0][0] + 1 if rows else 1
            if action == "rollback":
                sources = rows[1][1]
            if action == "restore":
                prior = db.execute("SELECT sources FROM report_agents WHERE name=? AND version=? AND version<?",
                                   (name,sources,version-1)).fetchone()
                if not prior:
                    return AgentResult("Choose an earlier version of this agent.")
                sources = prior[0]
        tools = list(dict.fromkeys(sources.split()))
        if not tools or not set(tools)<=SOURCES:
            return AgentResult("Stopped. Unsupported report sources.")
        count = 3 if action=="benchmark" else 1
        checks = []
        readings = {} if action=="run" else None
        for _ in range(count):
            check_stop()
            started = perf_counter()
            try:
                summary = delegate(name, tools, check_stop, readings_cache=readings)
                ok = True
            except (OSError,ValueError,sqlite3.Error):
                ok = False
            checks.append((time(),name,version,action,int(ok),round((perf_counter()-started)*1000)))
        check_stop()
        times = [row[-1] for row in checks if row[-2]]
        verified = len(times)==count
        if saving and not verified:
            return AgentResult("Stopped. The proposed report agent failed validation. No version was saved.")
        if saving:
            db.execute("INSERT INTO report_agents VALUES(?,?,?)", (name, version, " ".join(tools)))
        briefing = None
        if action=="run":
            from backend.report_team import Briefing,assemble
            if verified:
                section = f"{name.title()} · verified v{version}\n{summary}"
                briefing = Briefing(section,[dict(agent=name,version=version,sources=tools,verified=True)],[section])
            else:
                # Preserve the failed direct check. Independent workers can
                # verify the selected sources without gaining new permissions.
                specialists, sections = [], []
                for source in tools:
                    check_stop()
                    try:
                        section = delegate(source,[source],check_stop,readings_cache=readings)
                        passed = True
                    except (OSError,ValueError,sqlite3.Error):
                        section = f"Could not verify {source}."
                        passed = False
                    specialists.append(dict(agent=source,version=0,sources=[source],verified=passed))
                    sections.append(f"{source} specialist\n{section}")
                briefing = assemble(specialists,sections)
                if briefing.verified:
                    stamp,agent_name,v,_,ok,elapsed=checks[0]
                    checks[0]=(stamp,agent_name,v,"run_recovered",ok,elapsed)
            check_stop()
        db.executemany("""INSERT INTO direct_agent_checks(stamp,name,version,operation,verified,elapsed_ms)
                          VALUES(?,?,?,?,?,?)""",checks)
        db.execute("""DELETE FROM direct_agent_checks WHERE stamp<? OR id NOT IN
                      (SELECT id FROM direct_agent_checks ORDER BY id DESC LIMIT 256)""",(time()-86400,))
        if briefing is not None:
            prefix = "" if verified else f"{name.title()} v{version} failed its check. I retried each source separately.\n"
            result = AgentResult(prefix+str(briefing),verified=briefing.verified,name=name,version=version)
            result.briefing = briefing
            return result
        if action in {"test","benchmark"}:
            text = f"{name.title()} v{version} · {len(times)}/{count} verified"
            if times:
                text += f" · median {median(times):g} ms"
            text += "\nChecked " + ", ".join(tools) + "."
        elif verified:
            text = f"{name.title()} · verified v{version}\n{summary}"
        else:
            text = "Stopped. The report could not be verified."
        return AgentResult(text,verified=verified,name=name,version=version)


def research(step, check_stop, confirm):
    from backend.learning.research_store import ResearchStore
    import httpx

    with closing(ResearchStore(skills.DB.with_name("live_research.db"))) as store:
        if step.kind == "learn":
            row = store.get(step.value)
            if not row or row["state"] != "READY":
                return "No pending result with this reference."
            if not confirm("the local dashboard", "Save as reviewed knowledge?\n" + row["result"]):
                return "Review cancelled."
            check_stop()
            result = skills.notebook(skills.Step("note", "Reviewed source • " + row["result"]))
            store.complete(step.value, row["result"])
            return result
        if step.kind in {"research", "search_papers", "search_github", "compare_pages"}:
            from backend.research_sources import run
            return run(step, store, check_stop)
        if step.kind == "research_index":
            from backend.research_sources import ResearchResult
            if step.value:
                row = store.get(step.value)
                if not row:
                    return "No research with that reference."
                text = row["state"] + " · " + row["question"] + "\n" + row["result"]
                if row["state"] in ("READY", "COMPLETED") and any(s.get("excerpt") for s in row["sources"]):
                    return ResearchResult(text, save=row["id"])
                return text
            rows = store.list(15)
            return ResearchResult(
                "\n".join(f"{item['state']} · {item['question']} · {item['id']}" for item in rows)
                or "No research saved.", history=[item["id"] for item in rows]
            )
        topics = [step.value]
        if step.kind == "compare_topics":
            topics = re.split(
                r"\s*(?:,\s*(?:and\s+)?|\s+(?:vs\.?|and|with|versus)\s+)\s*", step.value, flags=re.I
            )
            if not 2 <= len(topics) <= 3 or len(set(t.casefold() for t in topics)) != len(topics):
                return "Use two or three different Wikipedia titles."
        if not all(re.fullmatch(r"[\w()'-]{1,120}", t.strip().replace(" ", "_")) for t in topics):
            return "Use specific Wikipedia article titles."
        ref = store.create(step.value, owner_approved=True)["id"]
        extracts = []
        try:
            for topic in topics:
                check_stop()
                t = topic.strip().replace(" ", "_")
                key = quote(t[:1].upper() + t[1:], safe="")
                url = "https://en.wikipedia.org/wiki/" + key
                response = httpx.get(
                    "https://en.wikipedia.org/api/rest_v1/page/summary/" + key,
                    headers={"User-Agent": "AerisDesktop/1.0 (interactive research)"},
                    timeout=9,
                )
                response.raise_for_status()
                article = response.json()
                summary = " ".join(article["extract"].split())[: 900 if len(topics) == 1 else 420]
                if not summary or article.get("type") != "standard":
                    raise ValueError("Choose a specific article")
                check_stop()
                extracts.append(f"{summary}\nWikipedia contributors · {url}")
                store.add_source(ref, {"title": article["title"], "url": url})
        except (httpx.HTTPError, KeyError, ValueError, TypeError, AttributeError):
            store.complete(ref, "Source unavailable", state="BLOCKED")
            return "Could not retrieve every article. Try specific Wikipedia article titles."
        result = "\n\n".join(extracts)
        if len(topics) > 1:
            from backend.presence import Conversation, answer, HTTPException
            from backend.live_watch import write_report

            try:
                draft = answer(
                    Conversation(
                        text="Compare these subjects in two short sentences. Use only facts from the excerpts. Indicate missing information.",
                        document=result,
                    )
                )
                result = "Unverified local comparison\n" + draft + "\n\nSource excerpts\n" + result
            except HTTPException as error:
                if error.status_code not in {429, 503}:
                    raise
                result = "Comparison model unavailable. Source excerpts only.\n" + result
            check_stop()
            report_path = write_report("comparison", result)
            store.complete(ref, result, state="READY")
            return f"{result}\nSaved {report_path}\nTo review and save, enter Learn {ref}"
        store.complete(ref, result, state="READY")
        return f"Unreviewed source\n{result}\nTo review and save, enter Learn {ref}"
