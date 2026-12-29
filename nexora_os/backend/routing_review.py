"""Evaluate a proposed routing profile separately and monitor only its primary requests."""
from __future__ import annotations

import json
import math
from statistics import median
import time

from backend.brain.model_router import ModelRouter

ROLES = {"MAIN":"Conversation", "FAST":"Short requests", "CODING":"Coding"}
LIMIT = 3


class Candidates(list):
    """Carry the selection generation through inference, even across a rollback."""
    def __init__(self, names, generation, measured_role, digests=()):
        super().__init__(names)
        self.ticket = (generation, measured_role, names[0]) if generation and measured_role and names else None
        self.identity = (tuple(zip(names,digests)) if not generation and len(digests)==2
                         and all(isinstance(d,str) and d for d in digests) else ())


# Accessed only while the local inference lock is held. Profile rollbacks and
# explicit model choices have separate rules and never use this short-term state.
_recoveries = {}


def recovery_order(candidates, role, task):
    identity=getattr(candidates,"identity",())
    if not identity or len(candidates)!=2:
        return candidates,None
    key=(identity,role,task)
    count,last=_recoveries.get(key,(0,0))
    if count>=2 and time.monotonic()-last<120:
        return list(reversed(candidates)),key
    return candidates,key


def accepted(key, model, tried):
    if not key:
        return
    primary=key[0][0][0]
    if model is None or model==primary:
        _recoveries.pop(key,None)
    elif tried==2:
        now=time.monotonic()
        count,last=_recoveries.get(key,(0,0))
        if len(_recoveries)>=64 and key not in _recoveries:
            del _recoveries[next(iter(_recoveries))]
        _recoveries[key]=(count+1 if now-last<300 else 1,now)


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS selection_events(
            id INTEGER PRIMARY KEY AUTOINCREMENT, stamp REAL NOT NULL, action TEXT NOT NULL,
            test INTEGER, previous INTEGER, reason TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS selection_health(
            generation INTEGER, role TEXT, model TEXT, calls INTEGER, failures INTEGER,
            consecutive INTEGER, PRIMARY KEY(generation,role,model));
    """)


def current(db):
    return db.execute("""SELECT c.test,e.id FROM model_choices c
        LEFT JOIN selection_events e ON e.id=(SELECT max(id) FROM selection_events) AND e.test=c.test
        ORDER BY c.id DESC LIMIT 1""").fetchone()


def record(db, action, previous, reason):
    row = db.execute("SELECT test FROM model_choices ORDER BY id DESC LIMIT 1").fetchone()
    db.execute("INSERT INTO selection_events(stamp,action,test,previous,reason) VALUES(?,?,?,?,?)",
               (time.time(),action,row[0] if row else None,previous,reason))
    db.execute("DELETE FROM selection_events WHERE id <= (SELECT max(id)-100 FROM selection_events)")
    db.execute("DELETE FROM selection_health WHERE generation NOT IN (SELECT id FROM selection_events)")


def observe(db, ticket, success):
    # Called inside the same write transaction as the timing sample.
    generation, role, model = ticket
    active = current(db)
    if not active or active[1] != generation:
        return
    failed = int(not success)
    db.execute("""INSERT INTO selection_health VALUES (?,?,?,1,?,?)
        ON CONFLICT(generation,role,model) DO UPDATE SET
        calls=calls+1, failures=failures+excluded.failures,
        consecutive=CASE WHEN excluded.failures=0 THEN 0 ELSE consecutive+1 END""",
        (generation,role,model,failed,failed))
    streak = db.execute("SELECT consecutive FROM selection_health WHERE generation=? AND role=? AND model=?",
                        (generation,role,model)).fetchone()[0]
    if streak >= LIMIT:
        db.execute("DELETE FROM model_choices WHERE id=(SELECT max(id) FROM model_choices)")
        record(db,"automatic rollback",active[0],f"{model} failed {streak} consecutive {ROLES[role].lower()} requests.")


def qualifies(row, cases):
    count = len(cases.get(row.get("role"), ()))
    return (count > 0 and row.get("suite")==2 and row.get("ok") is True
            and row.get("passed")==row.get("attempted")==row.get("total")==count
            and row.get("failed_cases")==[] and row.get("quality")==1
            and isinstance(row.get("latency_ms"), (float,int)) and 0 < row["latency_ms"] < math.inf
            and isinstance(row.get("tokens_per_sec"), (float,int)) and 0 <= row["tokens_per_sec"] < math.inf
            and bool(row.get("digest")))


def routes(models, results):
    from backend.live_models import install
    router = ModelRouter(lambda: {"provider":"ollama","models":models})
    install(router,models,results)
    assigned = {}
    for role in ROLES:
        requested = "MAIN" if role=="FAST" and not any(k.startswith("FAST:") for k in router.benchmarks) else role
        assigned[role] = router.route("chat", {"role":requested})
    return assigned


def review(db, models):
    latest = db.execute("SELECT id,results,stamp FROM model_tests ORDER BY id DESC LIMIT 1").fetchone()
    active = current(db)
    active_test = active[0] if active else None
    previous = db.execute("SELECT results FROM model_tests WHERE id=?",(active_test,)).fetchone()
    raw = json.loads(latest[1]) if latest else []
    available = {(m["name"],m.get("digest")) for m in models if m.get("digest")}
    matched = [r for r in raw if (r.get("model"),r.get("digest")) in available]
    baseline = routes(models,json.loads(previous[0]) if previous else [])
    candidate = routes(models,matched)
    comparison = []
    for role, label in ROLES.items():
        current_name = baseline[role].get("selected_model")
        proposed = candidate[role].get("selected_model")
        qualified = candidate[role].get("reason")=="best_benchmark" and candidate[role]["role"] == role
        def score(name):
            row = next((r for r in matched if r["role"]==role and r["model"]==name),None)
            if not row:
                return
            return dict(passed=row["passed"],total=row["total"],ms=round(row["latency_ms"]))
        old, new = score(current_name), score(proposed)
        comparison.append(dict(role=role,label=label,current=current_name,proposed=proposed,
                               qualified=qualified,baseline=old,candidate=new,
                               delta_ms=old["ms"]-new["ms"] if old and new else None))
    events = [dict(time=int(t),action=a,test=n,previous=p,reason=r)
              for t,a,n,p,r in db.execute("SELECT stamp,action,test,previous,reason FROM selection_events ORDER BY id DESC LIMIT 6")]
    health = []
    if active and active[1]:
        for role,name,calls,failed,streak in db.execute(
            "SELECT role,model,calls,failures,consecutive FROM selection_health WHERE generation=?",(active[1],)):
            health.append(dict(role=role,model=name,calls=calls,failures=failed,consecutive=streak))
    samples = {}
    for role,name,ms,ok in db.execute("SELECT role,model,latency,success FROM response_times ORDER BY id DESC LIMIT 200"):
        samples.setdefault((role,name),[]).append((ms,ok))
    issues = []
    for (role,name), rows in samples.items():
        good = [ms for ms,ok in rows if ok]
        failures = len(rows)-len(good)
        if failures>=3 and failures/len(rows)>=.2:
            issues.append(f"{role} · {name} failed {failures} of {len(rows)} requests.")
        if len(good)>=5 and median(good)>5000:
            issues.append(f"{role} · {name} took a median {median(good)/1000:.1f} seconds across {len(good)} successful requests.")
    allowed = bool(latest and latest[0]!=active_test and any(r["qualified"] for r in comparison))
    # A fresh run is required after the same profile has already failed.
    if latest and db.execute("SELECT 1 FROM selection_events WHERE action='automatic rollback' AND previous=? LIMIT 1",
                             (latest[0],)).fetchone():
        allowed = False
    return dict(active=active_test,latest=latest[0] if latest else None,
                measured=int(latest[2]) if latest else None,roles=comparison,events=events,
                health=health,issues=issues,can_apply=allowed,limit=LIMIT)


def summary(report):
    lines = list(report["issues"])
    for row in report["roles"]:
        current = row["current"] or "unavailable"
        proposed = row["proposed"] or "unavailable"
        evidence = row["candidate"]
        label = "default routing"
        if row["qualified"]:
            label = f"{evidence['passed']}/{evidence['total']} checks · {evidence['ms']} ms"
            if row["delta_ms"] and row["baseline"]:
                label += f" · {abs(row['delta_ms'])} ms " + ("faster" if row["delta_ms"]>0 else "slower")
        lines.append(f"{row['label']} · {current} → {proposed} · {label}")
    if report["events"]:
        last = report["events"][0]
        lines.append(f"Last change · {last['action']} · {last['reason']}")
    if report["can_apply"]:
        lines.append("Apply model recommendations requires Windows approval.")
    elif report["active"] != report["latest"] or not report["latest"]:
        lines.append("Run Benchmark my models for a fresh comparison.")
    lines.append(f"Automatic rollback after {LIMIT} consecutive primary failures for one measured role.")
    return "\n".join(lines)
