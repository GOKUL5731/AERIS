"""Volatile, view-only window sharing from a consenting Windows desktop."""
import base64
import io
import json
import re
import secrets
import threading
import time
from dataclasses import dataclass

import psutil


@dataclass(frozen=True)
class Window:
    target: object
    born: float
    title: str


def window_for(target):
    import win32gui as gui
    from backend.desktop_context import target_for
    try:
        if target_for(target.hwnd) != target:
            return None
        title = gui.GetWindowText(target.hwnd)
        if not title:
            return None
        return Window(target, psutil.Process(target.pid).create_time(), title)
    except (OSError, psutil.Error, gui.error):
        return None


def capture(window):
    import win32gui as gui
    from PIL import ImageGrab, ImageStat
    hwnd = window.target.hwnd

    def visible():
        if not hwnd or window_for(window.target) != window:
            raise ValueError("Window changed")
        return gui.GetForegroundWindow() == hwnd and gui.IsWindowEnabled(hwnd)

    if not visible():
        return None
    _, _, w, h = gui.GetClientRect(hwnd)
    if min(w,h) < 32 or w*h > 12000000:
        raise ValueError("Window size unavailable")
    # Never fall back to desktop pixels or another window.
    image = ImageGrab.grab(window=hwnd)
    if not visible() or image.size != (w,h):
        return None
    image.thumbnail((1280, 850))
    if max(ImageStat.Stat(image).stddev) < 1:
        return None
    for quality in (74, 50, 32):
        data = io.BytesIO()
        image.convert("RGB").save(data, "JPEG", quality=quality)
        if data.tell() <= 245760:
            return base64.b64encode(data.getvalue()).decode("ascii")
    return None


class Session:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.RLock()
        self.stop()

    def stop(self):
        with self.lock:
            self.owner = self.window = None
            self.code = ""
            self.deadline = self.alive = self.indicator = self.next_frame = 0

    def _current(self):
        now = self.clock()
        if self.owner and (now >= min(self.deadline,self.alive) or
                           self.window and now >= self.indicator):
            self.stop()
        return self.owner

    def status(self):
        with self.lock:
            return self._current(), self.code, self.window, max(0,int(self.deadline-self.clock()))

    def approve(self, owner, window):
        with self.lock:
            if not owner or owner != self._current() or self.window or not window:
                return False
            self.window = window
            self.deadline = self.clock()+300
            self.indicator = self.clock()+2
            return True

    def visible(self, owner):
        with self.lock:
            if owner == self._current() and self.window:
                self.indicator = self.clock()+2

    def request(self, device, data, check, grab=capture):
        if not device or not isinstance(data,dict) or not re.fullmatch("[a-f0-9]{32}",str(data.get("id",""))):
            return {"state":"ended"}
        action = data.get("action")
        owner = (device,data["id"])
        with self.lock:
            current = self._current()
            if action=="start" and not current:
                check()
                self.owner = owner
                self.code = f"{secrets.randbelow(1000000):06d}"
                self.deadline = self.clock()+90
            elif owner != current:
                return {"state":"busy" if action=="start" else "ended"}
            if action=="stop":
                self.stop()
                return {"state":"ended"}
            if action not in ("start","frame"):
                return {"state":"ended"}
            self.alive = self.clock()+12
            if not self.window:
                return {"state":"waiting","code":self.code}
            if action!="frame" or self.clock()<self.next_frame:
                return {"state":"paused"}
            self.next_frame = self.clock()+.85
            window = self.window
        check()
        try:
            image = grab(window)
        except Exception:
            with self.lock:
                if self.owner==owner:
                    self.stop()
            return {"state":"ended"}
        with self.lock:
            check()
            if self._current()!=owner or window is not self.window:
                return {"state":"ended"}
            if not image:
                return {"state":"paused"}
            return {"state":"live","jpeg":image,"remaining":int(self.deadline-self.clock())}


sharing = Session()


def handle(token, body):
    import aeris_devices
    from backend.presence import HTTPException, check_stop
    owner = aeris_devices.fingerprint(token)
    def check():
        check_stop()
        if not aeris_devices.accepts(token):
            raise PermissionError()
    try:
        check()
        return 200, sharing.request(owner,json.loads(body),check)
    except (PermissionError, HTTPException):
        with sharing.lock:
            if sharing.owner and sharing.owner[0]==owner:
                sharing.stop()
        return 403, {"detail":"Sharing unavailable. Check pairing and emergency stop."}
    except (TypeError, ValueError):
        return 400, {"detail":"Invalid sharing request."}
