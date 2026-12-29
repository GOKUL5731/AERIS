"""Local, bounded desktop decisions. Observations never become executable commands."""
import ctypes
import sqlite3
import time
from dataclasses import dataclass
from threading import Lock

import psutil

from backend.live_skills import DB

WORK = {"code", "devenv", "pycharm64", "winword", "excel", "notepad", "powerpnt",
        "blender", "photoshop", "resolve", "adobe premiere pro"}
QUIET = {"zoom", "ms-teams", "teams", "webex", "obs64", "lockapp", "logonui"}


@dataclass(frozen=True)
class Situation:
    idle: int = 0
    working: bool = False
    quiet: bool = False
    battery: int | None = None
    tasks: int = 0
    due: tuple = ()


def observe():
    """Only coarse signals. No window titles, screenshots, keys or reminder text."""
    import win32api
    import win32gui
    import win32process

    class LastInput(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint), ("tick", ctypes.c_uint)]

    info = LastInput(8, 0)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return Situation(quiet=True)
    idle = ((ctypes.windll.kernel32.GetTickCount()-info.tick) & 0xffffffff)//1000
    hwnd = win32gui.GetForegroundWindow()
    if not hwnd:
        return Situation(quiet=True)
    try:
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        exe = psutil.Process(pid).name().lower().removesuffix(".exe")
        monitor = win32api.MonitorFromWindow(hwnd, 2)
        screen = win32api.GetMonitorInfo(monitor)["Monitor"]
        rect = win32gui.GetWindowRect(hwnd)
        full = rect == screen and exe != "explorer"
    except (win32gui.error, psutil.Error, OSError):
        return Situation(quiet=True)
    if full or exe in QUIET:
        return Situation(quiet=True)
    power = psutil.sensors_battery()
    battery = int(power.percent) if power and not power.power_plugged else None
    tasks, due = 0, ()
    if DB.is_file():
        try:
            from contextlib import closing
            with closing(sqlite3.connect(DB.as_uri()+"?mode=ro", uri=True, timeout=.2)) as db:
                tasks = db.execute("SELECT count(*) FROM items WHERE kind='task' AND done=0").fetchone()[0]
                due = tuple(r[0] for r in db.execute(
                    "SELECT id FROM items WHERE kind='reminder' AND done=0 AND due<=? ORDER BY due", (time.time(),)))
        except sqlite3.Error:
            pass
    return Situation(idle, exe in WORK, False, battery, tasks, due)


class Initiative:
    """One session of proactive assistance, using monotonic deadlines."""
    def __init__(self):
        self.lock = Lock()
        self.enabled = True
        self.quiet = True
        self.last_tick = None
        self.work_seconds = 0.
        self.seen = set()
        self.greeted = False
        self.away = False
        self.last_spoken = -float("inf")
        self.last_battery = -float("inf")
        self.last_welcome = -float("inf")

    def decide(self, now, state, busy=False):
        elapsed = 0 if self.last_tick is None else max(0, min(8, now-self.last_tick))
        self.last_tick = now
        self.quiet = state.quiet or state.idle >= 90 or busy or not self.enabled
        if state.idle >= 300:
            self.away = True
            self.work_seconds = 0.
        if self.quiet:
            return {}
        if state.working and state.idle < 60:
            self.work_seconds += elapsed
        self.seen.intersection_update(state.due)
        gap = now-self.last_spoken
        if gap < 20:
            return {}

        if not self.seen.issuperset(state.due):
            self.seen.update(state.due)
            message = "You have a reminder due." if len(state.due)==1 else f"You have {len(state.due)} reminders due."
        elif state.battery is not None and state.battery <= 15 and now-self.last_battery >= 1800:
            self.last_battery = now
            message = f"Your battery is down to {state.battery} percent. It might be a good time to plug in."
        elif not self.greeted:
            if state.tasks:
                message = f"I checked your list. You have {state.tasks} open " + ("task." if state.tasks == 1 else "tasks.")
            else:
                message = "I'm here. I'll keep an eye on reminders and give you space to work."
        elif gap >= 300 and self.work_seconds >= 1500:
            self.work_seconds = 0.
            message = "You've had about 25 minutes of focused work. How about a quick stretch?"
        elif self.away and gap >= 300 and now-self.last_welcome >= 1800:
            self.last_welcome = now
            message = "Welcome back. What would you like to pick up next?"
        else:
            self.away = False
            return {}

        self.greeted = True
        self.away = False
        self.last_spoken = now
        return {"message": message}


class Movement:
    """Short excursions along the nearest screen edge with manual overrides."""
    def __init__(self, now):
        self.next_at = now+5
        self.walking = False
        self.rest = False

    def override(self, now, seconds=90):
        self.next_at = now+seconds
        self.walking = False
        self.rest = False

    def choose(self, now, quiet, hover, x, left, right):
        if hover or quiet:
            if self.walking:
                self.override(now, 12)
                return "stand", 0
            if quiet and not hover and now >= self.next_at:
                self.override(now, 15)
                return "sit", 0
            return None
        if now < self.next_at:
            return None
        if self.walking:
            self.walking = False
            self.rest = not self.rest
            self.next_at = now+(48 if self.rest else 30)
            return ("sit" if self.rest else "stand"), 0
        edge = left if x < (left+right)/2 else right
        inward = 1 if edge == left else -1
        distance = abs(edge-x)
        direction = inward if distance < 75 else -inward
        travel = min(220, max(0, (right-left)*.22)) if distance < 75 else min(320, distance-18)
        self.next_at = now+travel/128
        self.walking = True
        return "walk", direction

