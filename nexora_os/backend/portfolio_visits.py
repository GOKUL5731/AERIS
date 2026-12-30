"""Private, aggregate portfolio activity. No site visitor data reaches the desktop."""
from pathlib import Path
import os
import json
import re
import urllib.request
from datetime import date, datetime, timedelta, timezone

URL = "https://aeris-portfolio-counts.antique-bagel.workers.dev/report"


def scope(text):
    text = " ".join(text.lower().split()).rstrip(" .?!")
    interval = re.search(
        r" (?:(?:for|over|in) )?(?:the )?"
        r"(today|yesterday|this week|(?:last|past) (?:week|(?:[1-9]|[12]\d|30) days?))$", text)
    period = "today"
    if interval:
        period = interval[1]
        text = text[:interval.start()]
        if period=="past week":
            period = "7 days"
        elif period.endswith((" day"," days")):
            period = period.split(" ",1)[1]
    target = re.search(r"\b(aws|s3|firebase) portfolio\b| on (aws|s3|firebase)$",text)
    site = ""
    if target:
        site = "firebase" if "firebase" in target[0] else "aws"
        text = text[:target.start()]+("portfolio" if target[1] else "")+text[target.end():]
    if not re.fullmatch(
        r"(?:(?:show|give|tell|read|get|check)(?: me)? |how many (?:people )?(?:visited|viewed) |"
        r"how many (?:visits|visitors|views|page views) (?:did |on |to )?)?"
        r"(?:my |the )?portfolio(?: (?:visitors?|(?:page )?views|traffic|visits?|activity|analytics|have|get|receive))?"
        r"(?: report| stats| summary)?", text):
        return None
    if not re.search(r"visit|view|traffic|activity|analytics|report|stats|summary", text):
        return None
    return site,period


def requested(text):
    return scope(text) is not None


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def fetch():
    import win32crypt
    path = Path(os.environ["LOCALAPPDATA"]) / "Aeris" / "portfolio-report.dpapi"
    key = win32crypt.CryptUnprotectData(path.read_bytes(), None, None, None, 1)[1].decode("ascii")
    req = urllib.request.Request(URL, headers={"User-Agent": "AerisPortfolio/1.0", "Authorization": "Bearer " + key})
    with urllib.request.build_opener(NoRedirect).open(req, timeout=8) as response:
        return json.loads(response.read(65536))


def mobile_status(mobile):
    if not isinstance(mobile, dict) or not isinstance(mobile.get("enabled"), int):
        return "Mobile alert status unavailable."
    if not mobile["enabled"]:
        return "No mobile alerts enabled. In Aeris on your phone, open Cloud reminders and choose Enable portfolio alerts."
    summary = f"Portfolio alerts enabled on {mobile['enabled']} paired registration(s)."
    accepted = mobile.get("lastAccepted") or {}
    if accepted.get("site") in ("aws", "firebase") and isinstance(accepted.get("at"), int):
        ist = timezone(timedelta(hours=5, minutes=30))
        at = datetime.fromtimestamp(accepted["at"] / 1000, ist)
        summary += f" Last push service acceptance · {accepted['site'].upper()} · {at:%d %b %H:%M} IST. Phone delivery unconfirmed."
    return summary


def summarize(data, site="", period="today"):
    today = date.fromisoformat(data["today"])
    counts = {(r["d"],r["site"],r["event"]):int(r["n"]) for r in data["rows"]}
    def total(event, days=1, sites=("aws","firebase")):
        return sum(counts.get(((today-timedelta(days=i)).isoformat(),s,event),0)
                   for s in sites for i in range(days))
    def quantity(n,unit):
        return f"{n} {unit}" + ("" if n==1 else "s")
    def activity(days=1,sites=("aws","firebase")):
        guide=quantity(total("guide",days,sites),"page load")
        contact=quantity(total("contact",days,sites),"page load")
        exits=quantity(total("end",days,sites),"page exit")
        return f"{guide} with guide activity · {contact} with a contact click · {exits}"
    if site or period != "today":
        sites=(site,) if site else ("aws","firebase")
        label=period.capitalize()
        if period=="last week":
            today-=timedelta(days=today.weekday()+1)
            days=7
        elif period=="this week":
            days=today.weekday()+1
        elif period in ("today","yesterday"):
            days=1
            if period=="yesterday":
                today-=timedelta(days=1)
        else:
            days=int(period.split()[0])
            label=f"Last {days} {'day' if days==1 else 'days'}"
        span=str(today) if days==1 else f"{today-timedelta(days=days-1)} to {today}"
        views=total("view",days,sites)
        details=" · ".join(f"{s.upper() if s=='aws' else 'Firebase'} {total('view',days,(s,))}" for s in sites)
        return (f"Portfolio · {span} IST\n{label} · {quantity(views,'view')} ({details})\n"
                f"{activity(days,sites)}\nPage views include repeat visits. Exit reports are approximate.")
    return (f"Portfolio · {today} IST\n"
            f"Today · {quantity(total('view'),'view')} (AWS {total('view',sites=('aws',))}, Firebase {total('view',sites=('firebase',))})\n"
            f"{activity()}\n"
            f"Last 7 days · {quantity(total('view',7),'view')} · Last 30 days · {quantity(total('view',30),'view')}\n"
            "Page views include repeat visits. Exit reports are approximate.\n"
            + mobile_status(data.get("mobile")))


class VisitorReport(str):
    """A response built from validated aggregate counts."""


def verified_summary(data,filters):
    if not isinstance(data["rows"],list):
        raise ValueError("Missing portfolio counts")
    today=date.fromisoformat(data["today"])
    seen=set()
    for row in data["rows"]:
        key=(row["d"],row["site"],row["event"])
        day=date.fromisoformat(row["d"])
        if (key in seen or day>today or day.isoformat()!=row["d"]
                or row["site"] not in ("aws","firebase")
                or row["event"] not in ("view","guide","contact","end")
                or type(row["n"]) is not int or row["n"]<0):
            raise ValueError("Invalid portfolio counts")
        seen.add(key)
    return VisitorReport(summarize(data,*filters))


def report(query=""):
    try:
        filters=scope(query) if query else ("","today")
        if filters is None:
            return "Choose AWS, Firebase or both and a period within the last 30 days."
        return verified_summary(fetch(),filters)
    except Exception:
        return "Portfolio report unavailable. Check your connection and Windows report key."


def new_views(previous,current):
    def snapshot(text):
        match=re.match(r"Portfolio · ([^\n]+)\nToday · (\d+) views?\b",text)
        return (match[1],int(match[2])) if match else ("",0)
    old_day,old_count=snapshot(previous)
    day,count=snapshot(current)
    return count>(old_count if day==old_day else 0)


def install(menu, tray, folder):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QMessageBox
    from threading import Thread
    from queue import SimpleQueue
    if not (folder / "portfolio-report.dpapi").exists():
        return
    action = menu.addAction("Portfolio visitor report")
    alerts = menu.addAction("Portfolio activity alerts")
    alerts.setCheckable(True)
    muted = folder / "portfolio-alerts-muted"
    alerts.setChecked(not muted.exists())
    alerts.toggled.connect(lambda enabled: muted.unlink(missing_ok=True) if enabled else muted.touch())
    results = SimpleQueue()
    cache = folder / "portfolio-latest.txt"
    def load():
        results.put(report())
    def start(manual=False):
        if not action.isEnabled() or (not manual and not alerts.isChecked()):
            return
        action.setEnabled(False)
        action.setData(bool(manual))
        Thread(target=load,daemon=True).start()
    def poll():
        if results.empty():
            return
        text = results.get()
        action.setEnabled(True)
        if action.data():
            QMessageBox.information(None, "Aeris · Portfolio", text)
        if not text.startswith("Portfolio ·"):
            return
        try:
            old = cache.read_text(encoding="utf8") if cache.exists() else ""
            if old == text:
                return
            cache.write_text(text,encoding="utf8")
        except OSError:
            return
        if alerts.isChecked() and not action.data() and new_views(old,text):
            tray.showMessage("Aeris · Portfolio activity", "\n".join(text.splitlines()[1:3]))
    action.triggered.connect(lambda checked=False:start(True))
    for ms,callback in ((1000,poll),(300000,start)):
        timer=QTimer(menu)
        timer.timeout.connect(callback)
        timer.start(ms)
    QTimer.singleShot(5000,start)


if __name__ == "__main__":
    print(summarize(fetch()))

