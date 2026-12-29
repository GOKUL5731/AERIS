"""Session-local suggestions for blank, focused, native Windows fields."""
import re
import secrets
import threading
import time

import psutil

from backend import app_controls, app_work, desktop_context, guided_input
from backend.initiative import QUIET
from backend.personal_memory import SECRET

SKIP=app_controls.EXCLUDED | QUIET | {
    "notepad","chrome","msedge","firefox","brave","opera","msedgewebview2","vivaldi",
    "outlook","olk","thunderbird","whatsapp","telegram","signal","discord","slack",
    "mstsc","anydesk","teamviewer","winlogon","regedit","mmc","systemsettings",
}
PRIVATE=re.compile(r"password|credential|passcode|passphrase|sign[ -]?in|log[ -]?in|token|otp|verification|billing|checkout|bank|payment|card|security|private|auth|recovery|wallet|address|account|pin\b|cvv|e-?mail|phone|chat|message|medical|passport",re.I)

def target_now():
    from aeris_windows import desktop_unlocked
    import win32gui
    if not desktop_unlocked():
        return
    target=desktop_context.current_target()
    if not target or target.exe in SKIP or app_work.control_restriction(target.exe):
        return
    title=win32gui.GetWindowText(target.hwnd)
    if not title or PRIVATE.search(title) or app_work.SENSITIVE.search(title):
        return
    return target,psutil.Process(target.pid).create_time(),title

class FieldHelp:
    def __init__(self,initiative):
        self.initiative=initiative
        self.lock=threading.Lock()
        self.saved=None
        self.next_check=0

    def inspect(self,stop):
        import win32api,win32gui
        from backend.initiative import observe
        if not self.lock.acquire(False):
            return {}
        try:
            now=time.monotonic()
            if not self.initiative.enabled:
                self.saved=None
                return {}
            state=observe()
            if state.quiet or state.idle>=90:
                self.saved=None
                return {}
            bound=target_now()
            if self.saved and (now>=self.saved[0] or self.saved[1]!=bound):
                self.saved=None
            if not bound:
                return {}
            target,born,_=bound
            if self.saved and (state.idle<3 or now<self.next_check):
                return self.saved[3]
            if state.idle<3 or state.idle>35 or now<self.next_check or win32gui.GetForegroundWindow()!=target.hwnd:
                return {}
            self.next_check=now+10
            stamp=win32api.GetLastInputInfo()
            ok,data=app_controls.request_worker(dict(verb="focused_field",hwnd=target.hwnd,pid=target.pid,born=born),stop)
            stop()
            if (not ok or not data or stamp!=win32api.GetLastInputInfo() or not self.initiative.enabled
                    or target_now()!=bound or not re.fullmatch(r"[^\W\d_][^\W\d_ .'-]*(?:[ .'-][^\W\d_]+)*",data["label"])
                    or PRIVATE.search(data["label"]) or app_work.SENSITIVE.search(data["label"])):
                self.saved=None
                return {}
            runtime=tuple(data["runtime"])
            if not runtime:
                return {}
            if not self.saved or self.saved[2]!=runtime or self.saved[3]["label"]!=data["label"]:
                self.saved=(now+75,bound,runtime,dict(ref=secrets.token_hex(16),label=data["label"],host=target.exe))
            return self.saved[3]
        except (OSError,psutil.Error,win32gui.error,ValueError):
            self.saved=None
            return {}
        finally:
            self.lock.release()

    def reply(self,ref,command,person,stop,confirm):
        fail="The field or window changed. I didn't enter anything."
        with self.lock:
            saved=self.saved
            if not saved or not self.initiative.enabled or time.monotonic()>=saved[0] or saved[3]["ref"]!=ref:
                return False,fail
            _,bound,runtime,info=saved
            if target_now()!=bound:
                self.saved=None
                return False,fail
            value=guided_input.field_answer(command)
            if value is None or SECRET.search(value) or app_work.SENSITIVE.search(value):
                return False,'Nothing entered. Give a short, non-sensitive value in quotes, or name the field and app.'
            if value:
                self.saved=None
        target=bound[0]
        from backend.app_continuation import Window
        plan=guided_input.InputPlan(target.exe,"field" if value else "point",info["label"],value,
                                     person=person,guide=True,role="EditControl",runtime=runtime,
                                     bound_window=Window(*bound))
        def guard():
            stop()
            if not self.initiative.enabled or time.monotonic()>=saved[0]:
                raise InterruptedError()
        result=guided_input.execute(target,plan,guard,confirm)
        return result["verified"],result["reply"]+(" What should I enter? Say “use” followed by the value." if result["verified"] and not value else "")
