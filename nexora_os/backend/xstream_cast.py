"""A single local Chrome Cast session with a temporary, empty browser profile."""
import tempfile
import threading
import time
from contextlib import contextmanager

from backend import home_tv

_guard = threading.Lock()
_worker = None
_cancel = threading.Event()
_playing = threading.Event()
_finished = threading.Event()


@contextmanager
def receiver(stop):
    from playwright.sync_api import sync_playwright
    target = home_tv.load("tv.dat")["name"]
    if not target or target != "XstreamIPTV1-VT":
        raise ValueError("Unrecognized TV")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile, sync_playwright() as pw:
        # Playwright defaults disable Chrome's MediaRouter. Use normal browser settings
        # with a process-local pipe and no access to the user's existing profile.
        ctx = pw.chromium.launch_persistent_context(profile, channel="chrome",headless=False,
            chromium_sandbox=True,ignore_default_args=True,timeout=12000,
            args=["--remote-debugging-pipe","--user-data-dir="+profile,"--no-first-run",
                  "--no-default-browser-check","--start-minimized","about:blank"])
        try:
            page=ctx.pages[0]
            session=ctx.new_cdp_session(page)
            current=[]
            def update(event):
                current[:] = [s for s in event["sinks"] if s.get("name")==target]
            session.on("Cast.sinksUpdated",update)
            session.send("Cast.enable")
            for _ in range(28):
                stop()
                page.wait_for_timeout(400)
                if current:
                    break
            if len(current)!=1:
                raise LookupError("No unique Xstream receiver")
            yield page,session,current,target
        finally:
            ctx.close()


def discover(stop):
    with receiver(stop) as (_,__,current,target):
        return f"Chrome found {target} for Google Cast. No screen was shared.",True


def _run(stop, ready, result):
    from aeris_windows import desktop_unlocked
    def check():
        stop()
        if _cancel.is_set() or not desktop_unlocked():
            raise InterruptedError
    attempted=False
    try:
        with receiver(check) as (page,session,current,target):
            if current[0].get("session"):
                result.append(("Xstream is already casting. I left the current session alone.",False))
                return
            try:
                check()
                attempted=True
                session.send("Cast.startDesktopMirroring",{"sinkName":target})
                for _ in range(48):
                    check()
                    page.wait_for_timeout(250)
                    if len(current)==1 and current[0].get("session"):
                        _playing.set()
                        result.append(("Chrome reports an active Xstream Cast session. Say stop casting to end it.",True))
                        ready.set()
                        break
                while _playing.is_set() and current and current[0].get("session"):
                    check()
                    page.wait_for_timeout(400)
            finally:
                if attempted and len(current)==1 and current[0].get("session"):
                    session.send("Cast.stopCasting",{"sinkName":target})
    except Exception:
        pass
    finally:
        _playing.clear()
        if not result:
            result.append(("Chrome did not confirm Xstream mirroring. Check Wi-Fi and Chrome’s screen selection prompt.",False))
        ready.set()
        _finished.set()


def running():
    return _worker is not None and _worker.is_alive()


def start(stop):
    global _worker
    with _guard:
        if running():
            return ("Aeris is already casting." if _playing.is_set() else "A Cast request is pending."),_playing.is_set()
        _cancel.clear()
        _finished.clear()
        ready=threading.Event()
        result=[]
        _worker=threading.Thread(target=_run,args=(stop,ready,result),daemon=True,name="Aeris Cast")
        _worker.start()
    if ready.wait(42):
        return result[0]
    _cancel.set()
    return "Chrome timed out. Cancelling projection.",False


def end():
    if not running():
        return "No Aeris Xstream cast is running.",True
    _cancel.set()
    if not _finished.wait(6):
        return "Stopping Chrome Cast. Check the receiver.",False
    return "Aeris closed its Chrome Cast session.",True
