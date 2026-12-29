"""Local outcome review. Only category codes enter the counters and fixed probes."""
from collections import Counter, defaultdict, deque
from datetime import datetime, timezone
import json
import re
import threading
import time

REQUEST=re.compile(r"(?:(?:can|could|would) you )?(?:please )?(?:(?:show|check|review|analy[sz]e|investigate)"
                   r" (?:me )?(?:your |aeris['’]?s? |my |the )?(?:recent |repeated |task )?(?:failures|failed tasks|unverified tasks|reliability|improvement plan)"
                   r"|what (?:keeps failing|should you improve|can you improve)|run (?:your |aeris )?self checks)[.?!]*",re.I)
LOCAL="the local dashboard"
BAD={"unverified","error","failed","invalid_plan","unavailable"}
GOOD={"verified","completed","window_seen"}
CHECKS={
    "automation_report":("Saved reports","Compare all CPU and memory readings","Check that both reports exist and still match their saved copies."),
    "page_digest":("Web documents","Plan a page summary and verify Word and PowerPoint in memory","Check folder access and the captured evidence."),
    "embedded_browser":("Browser navigation","Resolve a student portal request","Check the institution link and the final browser address."),
    "open":("Opening apps","Route a Chrome launch","Check installed apps and verify that the expected window came to the front."),
    "draw":("Drawing","Recognize a bicycle drawing","Compare the planned subject with the saved drawing."),
    "image":("Image generation","Recognize a 4K image request","Check service availability and verify the returned image dimensions."),
    "draft_export":("Writing and export","Plan both requested formats","Check local Word availability and compare the saved text with the draft."),
}
_recent=defaultdict(lambda:deque(maxlen=5))
_last={}
_lock=threading.Lock()


def probe(action):
    """Never replay user text or perform a desktop, file or network action."""
    from backend import report_chat,page_digest,site_navigation,live_skills,generated_art,draft_export
    if action=="automation_report":
        text=report_chat.metrics("CPU 80% / 20% / 20% · memory 40% / 70% / 70%",
                                 "CPU 50% / 50% / 50% · memory 50% / 50% / 50%")
        return "40% → 50% (+10 percentage points)" in text and "60% → 50% (-10 percentage points)" in text
    if action=="page_digest":
        from backend import embedded_browser,research_sources,research_office
        if page_digest.parse("Open https://example.org then summarize it then save it as Word")!=(
                ("capture","https://example.org"),("digest",""),("save_digest","docx")):
            return False
        source=research_sources.Source("Example","https://example.org","Rainfall was recorded on Monday.","Example")
        report=embedded_browser.BrowserReport("","Rainfall",[source],"Monday's reading [1].")
        return all(research_office.verified(build(report),fmt,report)
                   for fmt,build in (("docx",research_office.word),("pptx",research_office.deck)))
    if action=="embedded_browser":
        return site_navigation.resolve("I need to access the Northwind studentportal")==("site","northwind student portal")
    if action in ("open","draw"):
        command,value=("open chrome","chrome") if action=="open" else ("draw a bicycle in paint","bicycle")
        steps=live_skills.plan(command)
        return len(steps)==1 and (steps[0].kind,steps[0].value)==(action,value)
    if action=="image":
        return generated_art.parse("Generate a 4k image of a bicycle")==("a bicycle",True)
    if action=="draft_export":
        request=draft_export.writing_request("Write a checklist for packing and save it as Word and PDF")
        return bool(request and request.formats=="word and pdf" and not request.notepad)
    raise ValueError("Unknown check")


def check(action):
    try:
        return "passed" if probe(action) else "failed"
    except Exception:
        # A diagnostic must never interrupt or cause a retry of the real task.
        return "unavailable"


def observe(source,action,result,scope=None):
    if source!=LOCAL or action not in CHECKS or result not in BAD|GOOD:
        return
    with _lock:
        key=(scope,action)
        if len(_recent)>=128 and key not in _recent:
            oldest=next(iter(_recent))
            del _recent[oldest]
            _last.pop(oldest,None)
        window=_recent[key]
        window.append(result in BAD)
        now=time.monotonic()
        if result not in BAD or sum(window)<2 or now-_last.get(key,-600)<600:
            return
        _last[key]=now
    return check(action)


def history(path,stop):
    counts=defaultdict(Counter)
    if not path.exists():
        return counts
    with path.open("rb") as stream:
        size=stream.seek(0,2)
        stream.seek(max(0,size-1024*1024))
        if stream.tell():
            stream.readline(1024*1024)
        lines=stream.read(1024*1024).splitlines()
    now=datetime.now(timezone.utc)
    for i,raw in enumerate(reversed(lines[-5000:])):
        if i%100==0:
            stop()
        if len(raw)>2048:
            continue
        try:
            row=json.loads(raw)
            if row["event"]!="presence" or row["source"]!=LOCAL or row["action"] not in CHECKS:
                continue
            result=row["result"]
            if result not in BAD|GOOD|{"missing_input"}:
                continue
            age=(now-datetime.fromisoformat(row["at"])).total_seconds()
            if not 0<=age<30*86400:
                continue
        except (KeyError,TypeError,ValueError,OverflowError,RecursionError):
            continue
        stats=counts[row["action"]]
        stats["missing" if result=="missing_input" else "issues" if result in BAD else "ok"]+=1
        if result in BAD and row.get("self_check") in ("passed","failed","unavailable"):
            stats[row["self_check"]]+=1
    return counts


def review(path,stop):
    counts=history(path,stop)
    lines=["Local dashboard · last 30 days · up to 5,000 recent log entries (1 MiB)"]
    failed=[]
    total=0
    for action in sorted(CHECKS,key=lambda a:(-counts[a]["issues"],a)):
        stop()
        label,description,next_step=CHECKS[action]
        status=check(action)
        if status!="passed":
            failed.append(label)
        c=counts[action]
        total+=c["issues"]
        lines.append(f"{label} · {c['issues']} flagged, {c['ok']} completed or verified, {c['missing']} missing inputs\n{description} · {status}")
        if c["passed"]+c["failed"]+c["unavailable"]:
            lines.append(f"Earlier automatic checks · {c['passed']} passed, {c['failed']} failed, {c['unavailable']} unavailable")
        if status!="passed":
            lines.append("Investigate this check on an isolated copy before changing the live app.")
        elif c["issues"]>=2:
            lines.append("Next check · "+next_step)
    heading=f"{total} flagged outcomes in {len(CHECKS)} monitored categories. "
    heading+=("Investigate "+", ".join(failed)+" first." if failed else "All sample checks passed.")
    lines.append("Flags include unverified results. These sample checks do not reproduce the original tasks or prove recovery.")
    return dict(kind="system",private=True,input_kind="diagnostics",verified=not failed,
                reply=heading+"\n\n"+"\n\n".join(lines),spoken_summary=heading)
