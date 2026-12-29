"""Windows-only, bounded memory of verified portal sources and web alternatives."""
import os
import re
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from backend.personal_memory import seal, unseal

TTL = 30 * 86400
MANAGE = re.compile(r"(show|list|forget|clear) (?:all )?(?:my )?(?:saved |remembered )?(portals|web alternatives|website shortcuts)[.!?]*", re.I)


def location(web=False):
    from backend.presence import DATA, ROOT
    base = Path(os.environ["LOCALAPPDATA"]) / "Aeris" if DATA == ROOT / "data" else DATA
    return base / ("web-alternatives.dpapi" if web else "portal-sources.dpapi")


def origin(url):
    return urlsplit(url)._replace(path="/", query="", fragment="").geturl()


def records(web=False):
    from backend.site_navigation import direct, PORTAL, public_name
    path = location(web)
    if not path.exists():
        return {}
    data = unseal(path.read_bytes())
    now = time.time()
    return {name: row for name, row in data.items()
            if public_name(name) and bool(PORTAL.fullmatch(name)) != web
            and 0 <= now-row["verified"] < TTL
            and all(direct(u) and origin(u)==u for u in row["origins"])}


def lookup(web=False):
    try:
        return records(web)
    except Exception:
        # A different Windows account or damaged file must never block navigation.
        return {}


def remember(query, result, web=False):
    from backend.site_navigation import PORTAL, public_name, matches_name, host, direct
    match = PORTAL.fullmatch(query)
    if not public_name(query) or not all(direct(url) for url in result):
        return False
    if web:
        if (match or result[0]!=result[1] or not matches_name(host(result[0]),query)
                or re.search(r"\b(?:app|application|desktop|windows|program|local|offline)\b",query)):
            return False
    elif not match or not match[2] or match[2]=="patient":
        return False
    tmp = None
    try:
        path = location(web)
        data = records(web)
        data.pop(query, None)
        data[query] = dict(verified=time.time(), origins=list(map(origin, result)))
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = seal(dict(list(data.items())[-32:]))
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
            tmp = Path(f.name)
            f.write(payload)
        os.replace(tmp, path)
        return True
    except Exception:
        return False
    finally:
        if tmp:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass


def manage(action,web=False):
    from backend.site_navigation import _lock, _cache, _questions
    label = "web alternatives" if web else "portals"
    with _lock:
        if action.lower() in ("forget", "clear"):
            try:
                location(web).unlink(missing_ok=True)
            except OSError:
                return f"I couldn’t clear the saved {label} on this PC."
            from backend.site_navigation import PORTAL
            for key in list(_cache):
                if bool(PORTAL.fullmatch(key)) != web:
                    del _cache[key]
            for key, (_,question) in list(_questions.items()):
                if bool(question.role or PORTAL.fullmatch(question.query)) != web:
                    del _questions[key]
            return f"Cleared saved {label} on this PC."
        try:
            data = records(web)
        except Exception:
            return f"I couldn’t read saved {label} under this Windows account."
        if not data:
            return f"No saved {label} on this PC."
        lines = [f"Verified {label} on this PC"]
        for name, row in reversed(data.items()):
            date = datetime.fromtimestamp(row["verified"], timezone.utc).date()
            target, source = (urlsplit(u).hostname for u in row["origins"])
            detail = target if web else f"{target} via {source}"
            lines.append(f"{name} · {detail} · {date}")
        return "\n".join(lines + [f"Say “Forget saved {label}” to clear this list."])
