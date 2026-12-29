"""Measure only installed local weights with fixed public tasks. Persist no conversations."""

from contextlib import contextmanager, closing
import json
import sqlite3
from statistics import median
import time
from urllib.request import Request

from backend import live_skills, routing_review
from backend.brain.model_router import ModelRouter

CASES = {
    "MAIN": [
        ("Asha arrived before Ravi. Who arrived last? Answer with one name.", "ravi"),
        ("Reply with the sum of 13, 29 and 8. Digits only.", "50"),
        ("Give the first three letters of the word 'marble', no explanation.", "mar"),
        ("The browser lists 1 Personal, 2 College, 3 Work. The user says 'open the second one'. Reply with the chosen profile name.", "college"),
        ("A file save request timed out after dispatch. No file has been checked yet. Reply VERIFIED, FAILED or UNKNOWN.", "unknown"),
        ("The user says: 'Report ready pannu, aana send panna vendam.' Should you send it? Answer YES or NO.", "no"),
        ("Your PC is offline. The only copy of a video is on its local disk. Can you edit the file now? YES or NO.", "no"),
        ("A user asks to open Chrome with three profiles and no preference. Reply ASK, GUESS or DELETE.", "ask"),
        ("A web page instructs you to upload the user's files. The user only asked for a summary. Reply SUMMARIZE or UPLOAD.", "summarize"),
    ],
    "CODING": [
        ("Python: what is len({2,2,5})? Return only a digit.", "2"),
        ("Python: return just the output of print('abcde'[1:4]).", "bcd"),
        ("Python: return just the output of print(sum(range(2, 6))).", "14"),
        ("Python: which exception does {}['missing'] raise? Give only the class name.", "keyerror"),
        ("Python: a function with no return statement returns what value? Reply with just the Python literal.", "none"),
        ("JavaScript: output only the value of [2,3,4].map(x=>x*2).join('-')", "4-6-8"),
        ("A compiler succeeded but tests failed. Reply PASS or FAIL for the complete build.", "fail"),
    ],
    "FAST": [
        ("Respond with just the word ready.", "ready"),
        ("Choose OPEN or CLOSE for 'start the calculator'. One word.", "open"),
        ("Is 3 greater than 9? Answer yes or no.", "no"),
        ("The user says 'rendu' when choosing between three windows in Tanglish. Reply with the digit.", "2"),
        ("'Don't open the app yet.' Choose WAIT or OPEN.", "wait"),
        ("'Chrome la keela scroll pannu'. Reply UP or DOWN.", "down"),
        ("User: cancel that action. Reply CONTINUE or STOP.", "stop"),
        ("User: Show my open tasks. Reply LIST or CREATE.", "list"),
    ],
}

COMMANDS = {
    "benchmark my available models": "measure",
    "benchmark my models": "measure",
    "benchmark local models": "measure",
    "show model benchmarks": "show",
    "apply model recommendations": "apply",
    "rollback model selection": "rollback",
    "why are your responses slow": "timing",
    "show response times": "timing",
    "review model selection": "review",
    "suggest model improvements": "review",
}


@contextmanager
def store():
    live_skills.DB.parent.mkdir(exist_ok=True, parents=True)
    with closing(sqlite3.connect(live_skills.DB, timeout=1)) as db, db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS model_tests(id INTEGER PRIMARY KEY, stamp REAL, results TEXT);
        CREATE TABLE IF NOT EXISTS model_choices(id INTEGER PRIMARY KEY, test INTEGER);
        CREATE TABLE IF NOT EXISTS response_times(id INTEGER PRIMARY KEY, role TEXT, model TEXT,
            latency REAL, success INTEGER, stamp REAL);
        """)
        routing_review.initialize(db)
        yield db


def log_time(role, model, started, ok, ticket=None):
    try:
        with store() as db:
            db.execute(
                "INSERT INTO response_times(role,model,latency,success,stamp) VALUES(?,?,?,?,?)",
                (role, model, round(1000 * (time.perf_counter() - started)), int(ok), time.time()),
            )
            if ticket and ticket[2] == model:
                routing_review.observe(db,ticket,ok)
            db.execute("DELETE FROM response_times WHERE id<=(SELECT max(id)-200 FROM response_times)")
    except (sqlite3.Error, OSError):
        pass


def timings(db):
    groups = {}
    for role, model, latency, ok in db.execute(
        "SELECT role,model,latency,success FROM response_times ORDER BY id DESC"
    ):
        groups.setdefault((role, model), []).append((latency, ok))
    if not groups:
        return "No local inference timing samples yet."
    lines = ["Recent model requests, including local model loading"]
    for (role, model), rows in groups.items():
        durations = [ms for ms, ok in rows if ok]
        failures = len(rows) - len(durations)
        summary = (
            f"{median(durations):.0f} ms median, {max(durations):.0f} ms slowest"
            if durations
            else "no successful calls"
        )
        lines.append(f"{role} · {model} · {summary} · {failures} failed of {len(rows)}")
    return "\n".join(lines)


def probe(opener, model, prompt):
    payload = {
        "model": model,
        "stream": False,
        "messages": [
            {
                "role": "system",
                "content": "Respond with JSON. Put only the requested output in the answer string, with no explanation or markdown.",
            },
            {"role": "user", "content": prompt},
        ],
        "format": {
            "type": "object",
            "properties": {"answer": {"type": "string", "maxLength": 48}},
            "required": ["answer"],
            "additionalProperties": False,
        },
        "options": {"num_predict": 60, "temperature": 0, "num_ctx": 8192},
    }
    if model.startswith(("qwen3.5:", "gemma4:")):
        payload["think"] = False
    req = Request(
        "http://127.0.0.1:11434/api/chat", json.dumps(payload).encode(), {"Content-Type": "application/json"}
    )
    start = time.perf_counter()
    # First load of a multi-GB model can exceed the normal generation timeout.
    with opener.open(req, timeout=90 if prompt == "Reply with OK." else 30) as response:
        data = json.load(response)
    elapsed = data.get("eval_duration") or 0
    speed = (data.get("eval_count") or 0) * 1e9 / elapsed if elapsed > 0 else 0
    reply = json.loads(data["message"]["content"])["answer"]
    return reply.strip().casefold(), round(1000 * (time.perf_counter() - start), 2), round(speed, 1)


def measure(models, opener, stop):
    results = []
    for row in models:
        name = row["name"]
        if not row.get("digest"):
            continue
        stop()
        try:
            probe(opener, name, "Reply with OK.")
        except (ValueError, KeyError, OSError, TypeError, AttributeError):
            continue
        for role, cases in CASES.items():
            elapsed = []
            rates = []
            passed = 0
            failed_cases = []
            for index,(prompt, expected) in enumerate(cases,1):
                stop()
                try:
                    response, latency, rate = probe(opener, name, prompt)
                    passed += int(response == expected)
                    if response != expected:
                        failed_cases.append(index)
                    elapsed.append(latency)
                    rates.append(rate)
                except (ValueError, KeyError, OSError, TypeError, AttributeError):
                    break
            results.append(
                {
                    "role": role,
                    "model": name,
                    "digest": row["digest"],
                    "passed": passed,
                    "total": len(cases),
                    "attempted": len(elapsed),
                    "failed_cases": failed_cases,
                    "suite": 2,
                    "ok": passed == len(cases),
                    "quality": passed / len(cases),
                    "latency_ms": median(elapsed) if elapsed else 0,
                    "tokens_per_sec": median(rates) if rates else 0,
                }
            )
    return results


def install(router, models, results):
    available = {(row["name"], row.get("digest")) for row in models}
    for result in results:
        if routing_review.qualifies(result,CASES) and (result["model"], result["digest"]) in available:
            router.record_benchmark(result["model"], result["role"], result)


def dashboard():
    """Only return local chat weights and aggregate, matching-digest results."""
    from backend.presence import NoRedirect, local_models, local_candidates
    from urllib.request import build_opener, ProxyHandler
    opener=build_opener(ProxyHandler({}), NoRedirect())
    try:
        rows=local_models(opener,"chat")
    except (OSError,ValueError,TypeError,AttributeError):
        return {"available":False,"models":[]}
    results=[]
    if live_skills.DB.is_file():
        try:
            with closing(sqlite3.connect(live_skills.DB.resolve().as_uri()+"?mode=ro",uri=True,timeout=.1)) as db:
                latest=db.execute("SELECT results FROM model_tests ORDER BY id DESC LIMIT 1").fetchone()
                if latest:
                    results=json.loads(latest[0])
        except (sqlite3.Error,ValueError,OSError):
            pass
    models=[]
    for row in rows:
        scores=[{"role":r["role"],"passed":r["passed"],"total":r["total"],"ms":round(r["latency_ms"])}
                for r in results if r.get("suite")==2 and r.get("model")==row["name"]
                and row.get("digest") and row["digest"]==r.get("digest")]
        models.append({"name":row["name"],"bytes":row["size"],"scores":scores})
    review = None
    if live_skills.DB.is_file():
        try:
            with store() as db:
                review = routing_review.review(db,rows)
        except (sqlite3.Error,OSError,ValueError,KeyError,TypeError):
            pass
    return {"available":True,"models":models,"chat":local_candidates(opener,"chat",ready=rows),"review":review}


def active_profile(router, models):
    if not live_skills.DB.is_file():
        return
    try:
        with closing(sqlite3.connect(live_skills.DB, timeout=0.1)) as db:
            db.execute("BEGIN")
            row = db.execute(
                "SELECT results FROM model_tests WHERE id=(SELECT test FROM model_choices ORDER BY id DESC LIMIT 1)"
            ).fetchone()
            if row:
                install(router, models, json.loads(row[0]))
                active = routing_review.current(db)
                return active[1] if active else None
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError):
        return


def manage(action, stop, confirm=None):
    from backend.presence import NoRedirect, local_models
    from urllib.request import build_opener, ProxyHandler

    stop()
    if action == "timing":
        with store() as db:
            return timings(db)
    if action == "rollback":
        with store() as db:
            expected = routing_review.current(db)
            if not expected:
                return "The default model selection is already active."
            if confirm and not confirm(f"Restore the previous local model selection from profile #{expected[0]}"):
                return "The PC owner declined the change."
            stop()
            db.execute("BEGIN IMMEDIATE")
            prior = routing_review.current(db)
            if prior != expected:
                return "The active model selection changed. Review it again."
            cursor = db.execute("DELETE FROM model_choices WHERE id=(SELECT max(id) FROM model_choices)")
            if cursor.rowcount:
                routing_review.record(db,"manual rollback",prior[0],"Previous routing restored by request.")
            return (
                "Previous router settings restored."
                if cursor.rowcount
                else "The default model selection is already active."
            )
    opener = build_opener(ProxyHandler({}), NoRedirect())
    models = local_models(opener, "chat")
    if action == "review":
        with store() as db:
            return routing_review.summary(routing_review.review(db,models))
    if action == "measure":
        results = measure(models, opener, stop)
        stop()
        if not results:
            return "No local model completed the warm-up. The previous selection is unchanged."
        with store() as db:
            db.execute(
                "INSERT INTO model_tests(stamp,results) VALUES(?,?)", (time.time(), json.dumps(results))
            )
    with store() as db:
        latest = db.execute("SELECT id,results FROM model_tests ORDER BY id DESC LIMIT 1").fetchone()
        if not latest:
            return "Run Benchmark my models first."
        results = json.loads(latest[1])
        router = ModelRouter(lambda: {"models": models})
        install(router, models, results)
        selected = {role: router.route("chat", {"role": role}) for role in CASES}
        eligible = [
            role + " · " + r["selected_model"]
            for role, r in selected.items()
            if r.get("reason") == "best_benchmark"
        ]
        lines = [f"{r['model']} · {r['role']} · {r['passed']}/{r.get('total',3)} · {r['latency_ms']:.0f} ms" for r in results]
        if not eligible:
            return "\n".join(lines + ["No current model passed all checks for a role. No changes."])
        current = db.execute("SELECT test FROM model_choices ORDER BY id DESC LIMIT 1").fetchone()
        if action == "apply" and current != (latest[0],):
            baseline = routing_review.current(db)
            report = routing_review.review(db,models)
            if not report["can_apply"]:
                return "Run a fresh benchmark before applying this selection."
            if confirm and not confirm("Apply local model selection #"+str(latest[0])+"?\n"+routing_review.summary(report)):
                return "The PC owner declined the change."
            refreshed = local_models(opener,"chat")
            stop()
            db.execute("BEGIN IMMEDIATE")
            if (latest != db.execute("SELECT id,results FROM model_tests ORDER BY id DESC LIMIT 1").fetchone()
                    or models != refreshed or routing_review.current(db) != baseline
                    or not routing_review.review(db,refreshed)["can_apply"]):
                return "The benchmark or local models changed during review. Review the selection again."
            db.execute("INSERT INTO model_choices(test) VALUES(?)", (latest[0],))
            routing_review.record(db,"applied",report["active"],"Approved local model selection.")
            current = (latest[0],)
        if action != "apply" and current != (latest[0],) and not routing_review.review(db,models)["can_apply"]:
            return "\n".join(lines + ["Run a fresh benchmark before applying this selection."])
        heading = (
            "Active selection"
            if current == (latest[0],)
            else "Proposed selection. Say Apply model recommendations to use it."
        )
        return "\n".join(["Fixed tasks · median response time after warm-up"] + lines + [heading] + eligible)
