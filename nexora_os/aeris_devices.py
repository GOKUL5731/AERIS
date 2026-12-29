"""The Windows account owns the paired browser list. No raw credentials on disk."""
import hashlib
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path

import win32crypt

STORE = Path(os.environ["LOCALAPPDATA"]) / "Aeris" / "browsers.bin"
SHARE_RUNS = STORE.with_name("share-automation-status")
LOCK = threading.RLock()
LIFE = 365 * 86400
LIMIT = 24


def fingerprint(value):
    return hashlib.sha256(value.encode()).hexdigest()


def registered():
    with LOCK:
        if not STORE.exists():
            return {}
        content = win32crypt.CryptUnprotectData(STORE.read_bytes(), None, None, None, 1)[1]
        return {k: row for k, row in json.loads(content).items() if row["expires"] > time.time()}


def save(rows):
    STORE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STORE.with_suffix(".new")
    tmp.write_bytes(win32crypt.CryptProtectData(json.dumps(rows).encode(), "Aeris browsers", None, None, None, 1))
    tmp.replace(STORE)


def register(label):
    with LOCK:
        rows = registered()
        if len(rows) >= LIMIT:
            raise ValueError("Remove an old device from the Windows tray first.")
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        safe = re.sub(r"[^\w .()-]", "", str(label))[:42].strip() or "Browser"
        rows[fingerprint(token)] = {"name": safe, "created": now, "expires": now + LIFE}
        save(rows)
        return token


def accepts(token):
    return bool(re.fullmatch(r"[\w-]{43}", token) and fingerprint(token) in registered())


def revoke(device):
    with LOCK:
        rows = registered()
        if rows.pop(device, None) is not None:
            save(rows)


def qr_png(url, code):
    import io
    import segno
    stream = io.BytesIO()
    segno.make_qr(url + "/#pair=" + code, error="m").save(stream, kind="png", scale=6, border=4)
    return stream.getvalue()



def monitor():
    import psutil
    from backend.system_metrics import graphics, transfer_rates
    def counters():
        try:
            return psutil.net_io_counters()
        except (OSError, psutil.Error):
            return None
    before = counters()
    start = time.monotonic()
    cpu = psutil.cpu_percent(interval=.35)
    rates = transfer_rates(before, counters(), time.monotonic()-start)
    disk = psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "/")
    ram = psutil.virtual_memory()
    battery = psutil.sensors_battery()
    return {"cpu": cpu, "ram": ram.percent, "graphics": graphics(), "network": rates,
            "disk": disk.percent, "free": round(disk.free / 2**30, 1),
            "uptime": int(time.time() - psutil.boot_time()),
            "battery": round(battery.percent) if battery else None,
            "charging": battery.power_plugged if battery else None}

# Ephemeral view state. Commands expire and cannot inject arbitrary text or code.
_live = {}
_pending = {}


def sync(token, data):
    now = time.monotonic()
    origin = fingerprint(token)
    with LOCK:
        rows = registered()
        if origin not in rows or not isinstance(data, dict):
            return 401, {"detail":"Pair this browser."}
        sharing = data.get("share") is True
        _live[origin] = (now, sharing)
        action = data.get("action")
        if action:
            target = next((k for k in rows if k[:16] == data.get("target")), None)
            seen, allows = _live.get(target, (-100, False))
            if (not target or target == origin or now - seen > 50 or not allows or
                    action not in ("orb", "mira", "kai")):
                return 403, {"detail":"This browser is offline or sharing is off."}
            _pending[target] = now, action, origin
        sent, command, sender = _pending.pop(origin, (-100, None, None))
        result = []
        if data.get("list") is True:
            for k, row in rows.items():
                stamp, enabled = _live.get(k, (-100,False))
                result.append({"id":k[:16],"name":row["name"],"self": k == origin,
                               "online":now-stamp <= 50, "shared":enabled})
        response = {"devices":result, "action":command if sharing and sender in rows and now-sent<=45 else None}
    if data.get("history") is True and SHARE_RUNS.is_file():
        from backend.live_watch import history
        import sqlite3
        try:
            response["history"] = history()
        except (OSError, sqlite3.Error):
            return 503, {"detail":"Automation history unavailable."}
    return 200, response
