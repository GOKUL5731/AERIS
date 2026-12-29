"""Opt-in monitoring of specific loopback HTTP health endpoints, never response bodies in history."""
from contextlib import closing, contextmanager
from datetime import datetime
from http.client import HTTPConnection, HTTPException
import json
import re
import sqlite3
import time
from uuid import uuid4

INTERVAL = 30
TARGET = r"(?:(?:my |the )?(?:backend|api|app|server|deployment) (?:on |at )?)?(?:(?:http://)?(?:localhost|127\.0\.0\.1):|port )(\d{1,5})(/(?:health|healthz|ready|readyz|api/health|status)/?)?"
ACTIONS = {
    "service_deploy": "Notify when a local deployment script reports a failed exit code to Aeris",
    "service_undeploy": "Disable local deployment alerts",
    "service_start": "Monitor every 30 seconds while background automations are on and notify on outages and recovery",
    "service_stop": "Stop local health monitoring",
    "service_check": "Check local HTTP health",
    "service_history": "Show local service monitors and recent changes",
    "service_help": "Explain local service monitoring",
}


def parse(text):
    subject=r"(?:my |the )?(?:local )?(?:backend|back end|api|server)"
    if re.fullmatch(r"(?:(?:check|test)(?: whether| if)? "+subject+r"(?: is(?: running| up| healthy| responding))?"
                    r"|is "+subject+r" (?:running|up|healthy|responding)|check (?:all |my )?monitored services)",text):
        return "service_check",""
    explicit=re.fullmatch(r"(?:is|check (?:whether|if)) "+subject+r"(?: is)? (?:running|healthy|up|responding) (?:at|on) (.+)",text)
    if explicit:
        text="check "+explicit[1]
    if re.fullmatch(r"(?:notify|alert|tell) me (?:when|if) (?:a |my |the )?deployment fails|(?:enable|start) deployment alerts",text):
        return "service_deploy",""
    if re.fullmatch(r"(?:stop|disable|mute) deployment (?:alerts|notifications)",text):
        return "service_undeploy",""
    if re.fullmatch(r"(?:list|show|check)(?: me)? (?:my |the )?(?:backend|service|deployment) (?:alerts|monitors|monitoring history|history)",text):
        return "service_history",""
    if re.fullmatch(r"(?:notify|alert|tell) me (?:when|if) (?:a |my |the )?(?:deployment|backend|api|server) (?:fails|goes down|stops responding)",text):
        return "service_help",""
    for action,pattern in (
        ("service_stop",r"(?:stop (?:watching|monitoring)|disable alerts for|stop alerts for) "+TARGET),
        ("service_start",r"(?:monitor|watch|keep an eye on) "+TARGET+r"(?: and (?:notify|alert) me (?:when|if) it (?:fails|goes down|stops responding))?"),
        ("service_start",r"(?:notify|alert|tell) me (?:when|if) "+TARGET+r" (?:fails|goes down|stops responding)"),
        ("service_check",r"(?:check (?:whether |if )?|is )"+TARGET+r"(?: is)?(?: running| healthy| up| responding)?"),
    ):
        m=re.fullmatch(pattern,text)
        if m:
            port=int(m[1])
            if not 1<=port<=65535:
                return "service_help",""
            return action,str(port)+(m[2] or "/health")


def target(value):
    match=re.fullmatch(r"([1-9][0-9]{0,4})(/(?:health|healthz|ready|readyz|api/health|status)/?)",value)
    if not match or int(match[1])>65535:
        raise ValueError("Invalid health endpoint")
    return int(match[1]),match[2]


def unhealthy(value):
    status=re.sub(r"[\s-]+","_",str(value).strip().casefold())
    return status in {"error","down","fail","failed","failure","unhealthy","unavailable","not_ready",
                      "degraded","false","0","offline","not_healthy","stopped","out_of_service"}


def probe(value):
    port,path=target(value)
    connection=HTTPConnection("127.0.0.1",port,timeout=2)
    try:
        connection.request("GET",path,headers={"Accept":"application/json","Connection":"close"})
        with connection.getresponse() as response:
            code=response.status
            if not 200<=code<300:
                return False,f"HTTP {code}"
            if code==204:
                return True,"HTTP 204"
            media=response.headers.get_content_type()
            raw=response.read(16385)
            if len(raw)>16384:
                return False,"oversized health response"
            if media in {"text/html","application/xhtml+xml"} or raw.lstrip().startswith(b"<"):
                return False,"unexpected page instead of health status"
            if media=="application/json" or media.endswith("+json") or raw.lstrip().startswith((b"{",b"[")):
                data=json.loads(raw)
                if isinstance(data,dict):
                    if any(unhealthy(data.get(k)) for k in ("status","ok","healthy","ready","success","state")):
                        return False,"service reported a problem"
                elif data is None or unhealthy(data):
                    return False,"service reported a problem"
            elif unhealthy(raw.decode("utf-8",errors="replace")):
                return False,"service reported a problem"
            return True,f"HTTP {code}"
    except (ValueError,RecursionError):
        return False,"invalid health response"
    except TimeoutError:
        return False,"timed out"
    except (HTTPException,OSError):
        return False,"unreachable"
    finally:
        connection.close()


@contextmanager
def store():
    from backend.live_skills import DB
    DB.parent.mkdir(exist_ok=True,parents=True)
    with closing(sqlite3.connect(DB,timeout=3)) as db,db:
        db.execute("""CREATE TABLE IF NOT EXISTS service_checks(
            endpoint TEXT PRIMARY KEY,version TEXT,due REAL,state TEXT,failures INTEGER,checked REAL,detail TEXT)""")
        db.execute("""CREATE TABLE IF NOT EXISTS service_changes(
            stamp REAL,endpoint TEXT,event TEXT,detail TEXT)""")
        db.execute("""CREATE TABLE IF NOT EXISTS deployment_alerts(
            id INTEGER PRIMARY KEY CHECK(id=1),enabled INTEGER NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS deployment_queue(
            id INTEGER PRIMARY KEY,project TEXT,code INTEGER)""")
        yield db


def event(db,when,value,label,detail=""):
    db.execute("INSERT INTO service_changes VALUES(?,?,?,?)",(when,value,label,detail))
    db.execute("DELETE FROM service_changes WHERE rowid NOT IN (SELECT rowid FROM service_changes ORDER BY rowid DESC LIMIT 100)")


class HealthResult(str):
    def __new__(cls, message, endpoint, checks):
        result=super().__new__(cls,message)
        result.endpoint=endpoint
        result.checks=checks
        result.verified=bool(checks) and all(c["healthy"] for c in checks)
        return result


def check_now(endpoint, stop):
    """A one-off read never advances the background outage or recovery counters."""
    if endpoint:
        endpoints=[endpoint]
    else:
        with store() as db:
            endpoints=[row[0] for row in db.execute("SELECT endpoint FROM service_checks ORDER BY endpoint LIMIT 6")]
    if not endpoints:
        return HealthResult("Which port does your backend use? Reply with a port such as 3000 or "
                            "localhost:3000/healthz. I haven't checked a service yet.", "", [])
    checks=[]
    lines=[]
    for value in endpoints:
        stop()
        ok,detail=probe(value)
        stop()
        checks.append(dict(endpoint=value,healthy=ok,detail=detail))
        lines.append(f"http://127.0.0.1:{value} · {'responding' if ok else 'health check failed'} · {detail}")
        if detail=="HTTP 404":
            lines.append("The server answered, but this health route was missing. Try the port with /healthz, /ready or /status.")
    if not endpoint:
        lines.insert(0,f"Configured services checked now · {sum(c['healthy'] for c in checks)} of {len(checks)} passed")
    return HealthResult("\n".join(lines),endpoint,checks)


_contexts={}


def controls(result):
    now=time.monotonic()
    for ref,(expiry,_) in list(_contexts.items()):
        if expiry<=now:
            _contexts.pop(ref,None)
    if len(_contexts)>=32:
        _contexts.pop(next(iter(_contexts)),None)
    ref=uuid4().hex
    _contexts[ref]=(now+300,result.endpoint)
    count=len(result.checks)
    good=sum(c["healthy"] for c in result.checks)
    speech=("Which port does your backend use?" if not count else
            "The health check passed." if count==1 and good else
            "The health check failed. See the details in chat." if count==1 else
            f"{good} of {count} local health checks passed.")
    return dict(service_ref=ref,service_checks=result.checks,verified=result.verified,spoken_summary=speech)


def follow(ref,command):
    text=" ".join(command.casefold().strip(" .?!").split())
    again=text in {"check again","check it again","retry the health check","is it running now","try again"}
    match=re.fullmatch(r"(?:(?:try|check|on|it is on|it's on) )?(?:(?:http://)?(?:localhost|127\.0\.0\.1):|port )?"
                       r"([0-9]{1,5})(/(?:health|healthz|ready|readyz|api/health|status)/?)?",text)
    if not again and not match:
        return None
    expiry,endpoint=_contexts.get(ref,(0,""))
    if time.monotonic()>=expiry:
        raise ValueError("The service context expired. Ask to check your backend again.")
    if match:
        if not 1<=int(match[1])<=65535:
            raise ValueError("Choose a local port between 1 and 65535.")
        endpoint=str(int(match[1]))+(match[2] or "/health")
    return endpoint


def manage(action,value,stop):
    stop()
    if action=="service_check":
        return check_now(value,stop)
    if action in {"service_deploy","service_undeploy"}:
        enabled=action=="service_deploy"
        with store() as db:
            db.execute("INSERT OR REPLACE INTO deployment_alerts VALUES(1,?)",(int(enabled),))
            if not enabled:
                db.execute("DELETE FROM deployment_queue")
        if not enabled:
            return "Deployment alerts disabled. Existing history was kept."
        return ("Deployment alerts enabled for local scripts that report results. "
                "No deployment provider is connected by this command. After deploying, pass the project name and exit code to "
                "scripts/report_deployment.py. Ask for deployment history to check delivery.")
    if action=="service_help":
        return ("Which local HTTP health endpoint should I monitor? For example, “Monitor my backend on port 3000/health”. "
                "This checks the running app. A failed deployment that leaves an older version healthy needs a deployment event.")
    if action=="service_history":
        from backend.live_watch import enabled
        with store() as db:
            alerts=db.execute("SELECT enabled FROM deployment_alerts WHERE id=1").fetchone()
            rows=db.execute("SELECT endpoint,state,checked,detail FROM service_checks ORDER BY endpoint").fetchall()
            events=db.execute("SELECT stamp,endpoint,event,detail FROM service_changes ORDER BY rowid DESC LIMIT 10").fetchall()
        lines=["Local health checks" if enabled() else "Local health checks paused"]
        lines.append("Local deployment alerts "+("enabled" if alerts and alerts[0] else "disabled"))
        for endpoint,state,stamp,detail in rows:
            status=f"{state} · {detail} · {datetime.fromtimestamp(stamp):%H:%M:%S}" if stamp else "awaiting first check"
            lines.append(f"127.0.0.1:{endpoint} · {status}")
        if not rows:
            lines.append("No active monitors.")
        if events:
            lines.append("Recent changes")
            lines.extend(f"{datetime.fromtimestamp(stamp):%d %b %H:%M:%S} · {endpoint} · {label} {detail}".rstrip()
                         for stamp,endpoint,label,detail in events)
        return "\n".join(lines)
    target(value)
    url="http://127.0.0.1:"+value
    with store() as db:
        db.execute("BEGIN IMMEDIATE")
        stop()
        if action=="service_stop":
            if db.execute("DELETE FROM service_checks WHERE endpoint=?",(value,)).rowcount:
                event(db,time.time(),value,"stopped")
                return "Stopped monitoring "+url
            return "No monitor was active for "+url
        if action!="service_start":
            raise ValueError("Unknown monitor command")
        if db.execute("SELECT 1 FROM service_checks WHERE endpoint=?",(value,)).fetchone():
            return "Already monitoring "+url
        if db.execute("SELECT COUNT(*) FROM service_checks").fetchone()[0]>=6:
            return "Six local monitors are already active. Stop one before adding another."
        db.execute("INSERT INTO service_checks VALUES(?,?,0,'pending',0,0,'')",(value,uuid4().hex))
        event(db,time.time(),value,"enabled")
    from backend.live_watch import enabled
    return (f"Monitoring {url} every 30 seconds. I'll notify you after two failed checks and once when it recovers."
            + ("" if enabled() else " Background automations are paused."))


def report_deployment(project,code):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,47}",project) or type(code)!=int or not -2147483648<=code<=4294967295:
        raise ValueError("Use a short project label and a process exit code.")
    with store() as db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM deployment_alerts WHERE id=1 AND enabled=1").fetchone():
            return False
        if code:
            if db.execute("SELECT COUNT(*) FROM deployment_queue").fetchone()[0]>=100:
                raise ValueError("Deployment queue is full.")
            db.execute("INSERT INTO deployment_queue(project,code) VALUES(?,?)",(project,code))
        event(db,time.time(),project,"deployment failed" if code else "deployment succeeded",f"exit {code}")
    return True


def deployment_notice(db,stop):
    row=db.execute("SELECT id,project,code FROM deployment_queue ORDER BY id LIMIT 1").fetchone()
    if row:
        stop()
        if db.execute("DELETE FROM deployment_queue WHERE id=? AND project=? AND code=?",row).rowcount:
            return f"Deployment failed for {row[1]} (exit {row[2]}). Check the deployment log."


def tick(stop,clock=time.time):
    from backend.live_skills import DB
    stop()
    if not DB.exists():
        return
    with store() as db:
        now=clock()
        row=db.execute("SELECT endpoint,version,state,failures FROM service_checks WHERE due<=? ORDER BY due,rowid LIMIT 1",(now,)).fetchone()
        if not row:
            return deployment_notice(db,stop)
        value,version,state,failures=row
        # The dashboard and floating avatar may poll concurrently.
        if not db.execute("UPDATE service_checks SET due=? WHERE endpoint=? AND version=? AND due<=?",
                          (now+INTERVAL,value,version,now)).rowcount:
            return
    stop()
    healthy,detail=probe(value)
    stop()
    failures=0 if healthy else min(failures+1,2)
    new="responding" if healthy else ("down" if failures==2 else "retrying")
    alert="recovered" if healthy and state=="down" else "down" if new=="down" and state!="down" else ""
    with store() as db:
        stop()
        if not db.execute("""UPDATE service_checks SET state=?,failures=?,checked=?,detail=?
                          WHERE endpoint=? AND version=? AND due=?""",(new,failures,clock(),detail,value,version,now+INTERVAL)).rowcount:
            return
        if alert:
            event(db,clock(),value,alert,detail)
            return f"Local service {value} {alert} · {detail}."


def run(monitor,stop):
    while not monitor.quit.wait(2):
        try:
            notice=tick(stop)
            if notice:
                monitor.messages.put(notice)
        except (InterruptedError,OSError,sqlite3.Error,ValueError):
            continue
        except Exception:
            # An emergency stop can also be reported by the dashboard as HTTP 423.
            continue

