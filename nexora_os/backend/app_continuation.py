"""Short-lived, single-use continuations for local application steps.

The caller holds the desktop lock. Choices never contain executable instructions.
"""
from dataclasses import dataclass
import re
import time
import threading
from uuid import uuid4

import psutil
from backend import desktop_recovery as recovery, workflow_progress


@dataclass(frozen=True)
class Window:
    target: object
    born: float
    title: str
    draft_digest: bytes=b""

    @classmethod
    def capture(cls, target):
        import win32gui
        return cls(target, psutil.Process(target.pid).create_time(), win32gui.GetWindowText(target.hwnd))

    def current(self, include_minimized=False):
        import win32gui
        from backend.desktop_context import target_for
        target = target_for(self.target.hwnd, True) if include_minimized else target_for(self.target.hwnd)
        return (target == self.target
                and psutil.Process(self.target.pid).create_time() == self.born
                and win32gui.GetWindowText(self.target.hwnd) == self.title)


@dataclass(frozen=True)
class Question:
    windows: tuple
    labels: tuple = ()
    offset: int = 0
    profiles: tuple = ()
    effect: str = ""
    single_action: tuple = ()
    window_plan: tuple = ()
    setting_request: str = ""
    setting_options: tuple = ()
    setting_verb: str = ""
    renamed_setting: str = ""
    spatial_stamp: str = ""


@dataclass(frozen=True)
class Checkpoint:
    parts: tuple
    index: int
    question: Question
    deadline: float
    corrections: tuple = ()
    saved_id: str = ""

    def prompt(self):
        workflow_progress.checkpoint(self, "waiting")
        q = self.question
        if q.window_plan:
            step = self.parts[self.index]
            command, name = step.value.split(" ", 1)
            message = f"Which {name} window should I {command}?"
            choices = [f"{' '.join(w.title.split())[:96]} · PID {w.target.pid}" for w in q.windows]
        elif q.renamed_setting:
            message = f"I couldn't find “{q.renamed_setting}”. Which setting should I use instead? Nothing has changed."
            choices = list(q.labels)
        elif q.setting_options:
            direction = "on" if q.setting_verb == "check" else "off"
            message = f"Which setting should I turn {direction}?"
            choices = list(q.labels)
        elif q.effect:
            message = "I couldn’t verify the last change. Should I check again without repeating it?"
            choices = ["Check again", "Cancel"]
        elif q.profiles:
            message = "Which Chrome profile should I open?"
            choices = [name for _, name in q.profiles]
        elif q.spatial_stamp:
            message = "I found the same label more than once. No click sent. Which position should I use?"
            choices = list(q.labels)
        elif q.labels:
            message = "Which control did you mean?"
            choices = list(q.labels)
        else:
            message = "Which window should I use?"
            choices = [f"{w.title[:72]} · PID {w.target.pid}" for w in q.windows]
        progress = f"App {self.index + 1} of {len(self.parts)} · Step {q.offset + 1}"
        if q.window_plan:
            progress = f"Step {self.index + 1} of {len(self.parts)}"
        reply = f"{progress} · {message}\n" + "\n".join(
            f"{n}. {item}" for n, item in enumerate(choices, 1))
        if self.saved_id:
            reply = "Remaining work: " + " then ".join(self.parts) + "\n" + reply
        token = "flow-" + uuid4().hex
        now = time.monotonic()
        with _lock:
            for key, entry in list(_pending.items()):
                if entry.deadline <= now or len(_pending) >= 12:
                    _discard(key)
            try:
                if not self.saved_id and not q.window_plan and not q.setting_request and recovery.save(token,self):
                    _persisted.add(token)
            except Exception:
                # A missing Windows vault must not prevent a live question.
                pass
            _pending[token] = self
            timer = threading.Timer(max(0,self.deadline-now),_discard,args=(token,))
            timer.daemon = True
            _timers[token] = timer
            timer.start()
        spoken = (" ".join(f"{i}. {item}." for i,item in enumerate(choices,1))
                  if (q.labels or q.effect) and not q.setting_options and not q.renamed_setting else f"Say a number from one to {len(choices)}.")
        return dict(kind="system", verified=False, choice=token, choices=choices, reply=reply,
                    **({"can_defer":True} if token in _persisted and not q.effect else {}),
                    **({"private":True,"input_kind":"window"} if self.saved_id or q.window_plan or q.setting_request else {}),
                    spoken_summary=f"{message} {spoken}")


_pending = {}
_recent_windows = {}


def remember_window(result):
    """One opaque, single-use reference per successful local request."""
    key = uuid4().hex
    with _lock:
        while len(_recent_windows) >= 16:
            forget_window(next(iter(_recent_windows)))
        timer = threading.Timer(120, forget_window, args=(key,))
        timer.daemon = True
        controls = ()
        if getattr(result, "controls", False):
            controls = tuple(tuple(row.split(" · ", 1)) for row in result.splitlines()[1:]
                             if " · " in row)
        _recent_windows[key] = (time.monotonic() + 120, result.name, result.window, controls, timer)
        timer.start()
    return key


def forget_window(key):
    with _lock:
        entry = _recent_windows.pop(key, None)
        if entry:
            entry[-1].cancel()
            return entry[:4]


def control_reference(message):
    """Keep literal labels and field values intact. Explicit app names route normally."""
    text = re.sub(r"^(?:hey )?(?:mira|kai|aeris|g)[, ]+", "", message.strip(), flags=re.I)
    text = re.sub(r"^(?:(?:now|then|please|can you|could you)[, ]+)+", "", text, flags=re.I)
    if re.fullmatch(
        r"(?:(?:show(?: me)?|list|inspect) (?:its |the )?(?:visible )?controls(?: in (?:it|that window)| there)?|"
        r"what (?:controls|buttons) (?:are there|does it have|can you see)|(?:adhula |athula )?controls (?:kaatu|kattu))[.!?]*",
        text, re.I,
    ):
        return "list controls"
    scoped = re.match(r"^(?:in (?:it|that window|the same window)|there)[, ]+", text, re.I)
    if scoped:
        text = text[scoped.end():]
    elif re.search(r" (?:in (?:it|that window)|there)[.!?]*$", text, re.I) and not text.lower().startswith("fill "):
        text = re.sub(r" (?:in (?:it|that window)|there)[.!?]*$", "", text, flags=re.I)
        scoped = True
    if not scoped:
        if not re.match(r"^(?:click|select tab|select option|expand|collapse|fill|uncheck|check the box) ", text, re.I):
            return
        if re.search(r" in ", text.split(" with ", 1)[0], re.I):
            return
    text = re.sub(r"^check the box ", "check ", text, flags=re.I)
    if not re.match(r"^(?:click|press|check|uncheck|select tab|select option|expand|collapse|fill|verify) ", text, re.I):
        return
    return text if re.search(r"\bfill ", text, re.I) else text.rstrip(".!?")


def use_controls(name, window, instruction, source, stop, confirm):
    from backend import app_work, live_apps
    from backend.tool_bridge import name as tool_name, selected, TOOLS

    tool = tool_name(name)
    if (window.target.exe in app_work.EXCLUDED or name in app_work.EXCLUDED
            or (tool in TOOLS and selected(tool) != "default")):
        return False, "Use this application's controls directly."
    part = f"Use {name} to {instruction}"
    parsed = app_work.parse(part)
    if (not part.isprintable() or not parsed or parsed[0].casefold() != name.casefold()
            or app_work.is_chain(part) or any(
                app_work.SENSITIVE.search(step.get(field, ""))
                for step in parsed[1] for field in ("label", "expected")
            )):
        return False, "I couldn't bind those controls to the selected window. Nothing ran."
    try:
        if not app_work.workflow(part):
            return False, "Please name a visible control in that window."
        if not window.current(include_minimized=True):
            return False, "The selected window changed. No controls were used."
        if not window.current():
            return False, live_apps.WindowResult(
                "That window is minimized. Say restore it, then repeat your request.", name, window)
        return app_work.run_parts((part,), source, stop, confirm, window=window)
    except (ValueError, OSError, psutil.Error):
        return False, "I couldn't verify the window controls. Check the app before retrying."


def listed_action(text, controls):
    """Resolve the displayed order to a literal label, never to a screen coordinate."""
    direct = re.fullmatch(r"(check|press) (.{1,90})", text, re.I)
    if direct:
        role = "checkbox" if direct[1].lower() == "check" else "button"
        if any(kind == role and name.casefold() == direct[2].casefold() for kind, name in controls):
            return text
    match = re.fullmatch(
        r"(?:now |please )?(click|press|check|uncheck|select|choose|fill) (?:the )?"
        r"([\w\u0b80-\u0bff]+) (button|checkbox|check box|tab|option|field)"
        r"( with .{1,400}| and verify .{1,70} appears)?", text, re.I)
    if not match:
        return
    verb, number, kind, suffix = match.groups()
    if not controls:
        return "" if number.lower() == "last" or selection(number, [""]*100) is not None else None
    kind = kind.casefold().replace(" ", "")
    verb = verb.casefold()
    if verb not in {"button": ("click","press"), "checkbox": ("check","uncheck"),
                    "tab": ("select","choose"), "option": ("select","choose"),
                    "field": ("fill",)}[kind]:
        return ""
    labels = [name for role, name in controls if role == kind]
    if not labels:
        return ""
    if number.casefold() == "last":
        index = len(labels)-1
    else:
        index = selection(number, [""]*len(labels))
    if index is None:
        if not number.isdecimal() and selection(number, [""]*100) is None:
            return None
        return ""
    label = labels[index]
    if (sum(name.casefold() == label.casefold() for name in labels) != 1
            or re.search(r"\b(?:then|with|and verify)\b", label, re.I)):
        return ""
    if kind in ("tab","option"):
        verb = "select " + kind
    return verb + " " + label + (suffix or "")


def follow_window(key, text, source, stop, confirm):
    from backend.live_apps import parse_app, window_plan
    if source != "the local dashboard":
        return
    from backend.control_goals import contextual_goal, bound_goal
    original = text.strip()
    goal = contextual_goal(original)
    instruction = control_reference(original)
    text = re.sub(r"^(?:hey )?(?:mira|kai|aeris|g)[, ]+", "", text.strip().casefold()).rstrip(".!?")
    action = re.fullmatch(
        r"(?:(?:now|then|please|can you|could you)[, ]+)*"
        r"(restore|minimize|maximize|focus|switch to|close) "
        r"(?:it|that|that one|that window|the same window|the one you just minimized)(?: please)?",
        text,
    )
    mixed = re.fullmatch(
        r"(?:ippo )?(?:adha|atha|andha window|அதை) "
        r"(restore|minimize|maximize|focus|close) (?:pannu|pannunga|பண்ணு|பண்ணுங்க)", text
    )
    stop()
    entry = forget_window(key)
    listed = listed_action(original, entry[3] if entry else ())
    if listed == "":
        return False, "I couldn't identify one matching control in the list. Nothing was sent."
    if listed:
        instruction = listed
    if not (action or mixed or instruction or goal):
        return
    if not entry or entry[0] <= time.monotonic():
        return False, "That window reference expired. Name the app again so I can find it."
    deadline, name, window, _ = entry
    if instruction:
        return use_controls(name, window, instruction, source, stop, confirm)
    if goal and not (action or mixed):
        from backend.app_controls import request_worker
        request = f"In {name}, {goal}"
        return bound_goal(window, request, source, stop, confirm, request_worker)
    step = parse_app((action or mixed)[1] + " " + name)
    if not step or step.kind not in ("named_window", "close_window"):
        return False, "I couldn't verify that window request."
    return window_plan((step,), source, stop, confirm, {name: window}, deadline)

_timers = {}
_persisted = set()
_lock = threading.RLock()


def explain_pending(token,question):
    """Describe progress without exposing window titles, labels or field values."""
    if not re.fullmatch(r"(?:what (?:step (?:are we|am i|are you) on|are you waiting for|do you need from me|am i choosing)|"
                        r"which step (?:are we|am i|are you) on|why (?:did you stop|are you waiting)|"
                        r"how (?:far did you get|many steps are left))",question.casefold().rstrip(".!? ")):
        return None
    with _lock:
        state=_pending.get(token)
    if not state or time.monotonic()>=state.deadline:
        return None
    q=state.question
    if q.window_plan:
        return f"Step {state.index+1} of {len(state.parts)} needs a window selection."
    if q.effect:
        return "I couldn't verify the last change. Choose Check again to inspect the result without repeating the action."
    if q.setting_request:
        return "I'm waiting for you to choose a setting." if q.setting_options else "I need to know which window to use."
    from backend.app_work import parse
    parsed=[parse(part) for part in state.parts]
    if not all(parsed):
        return None
    sizes=[len(part[1]) for part in parsed]
    step=1+sum(sizes[:state.index])+q.offset
    need=("the position of the matching label" if q.spatial_stamp else "a Chrome profile" if q.profiles
          else "a control" if q.labels else "a window")
    return f"I'm on step {step} of {sum(sizes)}. Please choose {need} or cancel the remaining steps."


def _discard(token):
    with _lock:
        timer = _timers.pop(token,None)
        if timer:
            timer.cancel()
        state = _pending.pop(token,None)
        if token in _persisted:
            _persisted.discard(token)
            try:
                if not recovery.consume(recovery.key(token)):
                    return None
            except Exception:
                return None
        return state


def clear():
    with _lock:
        for key in list(_recent_windows):
            forget_window(key)
        for token in list(_pending):
            _discard(token)
        try:
            recovery.cleanup(all_choices=True)
        except Exception:
            # The emergency file generation also invalidates old receipts.
            pass


def task_number(identifier):
    # The full database id and live choice token remain local.
    return str(100000 + int(identifier[:12],16) % 900000)


def pending_summary(items):
    from backend.app_work import parse
    if not items:
        return dict(kind="system",reply="No recent desktop tasks are available to resume. Nothing ran.",verified=False)
    lines = []
    for identifier,state in items:
        q = state.question
        app = q.windows[0].target.exe
        sizes = [1] if q.single_action else [len(parse(part)[1]) for part in state.parts]
        done = sum(sizes[:state.index]) + q.offset
        waiting = ("verify the previous action without repeating it" if q.effect else
                   "choose a control" if q.labels else "choose a window")
        lines.append(f"Task {task_number(identifier)} · {app} · {done} of {sum(sizes)} steps verified · {waiting}")
    return dict(kind="system",private=True,verified=False,
                reply="\n".join(lines)+"\nSay “Resume desktop task” followed by its number or “for” and the app name.",
                spoken_summary=f"You have {len(items)} pending desktop {'task' if len(items)==1 else 'tasks'}. "
                               "Say resume desktop task followed by its number.")


def review_pending(stop):
    import sqlite3
    stop()
    try:
        items = recovery.inspect_pending()
    except sqlite3.Error:
        return dict(kind="system",reply="I couldn't read pending desktop tasks. Nothing ran.",verified=False)
    stop()
    return pending_summary(items)


def recover(cancel,stop,selector=None):
    """Reissue a choice only. A restart is never permission to perform a step."""
    from fastapi import HTTPException
    stop()
    with _lock:
        try:
            identifier = None
            if selector:
                items = recovery.inspect_pending()
                matches = [key for key,state in items if (
                    task_number(key)==selector if selector.isdecimal() else
                    state.question.windows[0].target.exe.casefold().removesuffix(".exe")==selector.removesuffix(".exe")
                )]
                if len(matches)!=1:
                    if not matches:
                        return "I couldn't find that pending desktop task. Nothing ran."
                    return "Several tasks match. Ask me to list pending desktop tasks and use a unique task number. Nothing ran."
                identifier = matches[0]
                stop()
            row = recovery.consume(identifier)
            if not row:
                return "No recent recoverable desktop task. Nothing ran."
            for token in list(_persisted):
                if recovery.key(token)==row[0]:
                    _persisted.remove(token)
                    _discard(token)
            if cancel:
                return "Cancelled the pending desktop task. Earlier changes may still be present."
            state = recovery.restore(row)
        except HTTPException:
            raise
        except Exception:
            return "I couldn't validate the saved desktop task. No further steps ran."
        stop()
        if not state or state.deadline <= time.monotonic():
            return "The window changed or the desktop task expired. Nothing ran."
        result = state.prompt()
        app = state.question.windows[0].target.exe
        result["reply"] = f"Resuming {app} · " + result["reply"]
        return result


def selection(text, choices):
    name = text.strip().casefold().rstrip(".!?")
    value = re.sub(r"^(?:(?:use|choose|option|window|number|the) )+| one$", "", name)
    words = ("first one onnu ஒன்று", "second two rendu இரண்டு", "third three moonu மூன்று",
             "fourth four", "fifth five", "sixth six", "seventh seven", "eighth eight",
             "ninth nine", "tenth ten")
    number = int(value) if re.fullmatch(r"[0-9]{1,2}", value) else next(
        (i for i, synonyms in enumerate(words, 1) if value in synonyms.split()), 0)
    if number:
        return number - 1 if number <= len(choices) else None
    exact = [i for i, choice in enumerate(choices) if choice.casefold() == name]
    return exact[0] if len(exact) == 1 else None


def resume(token, text, source, stop, confirm):
    from backend.app_work import run_parts
    if source != "the local dashboard":
        return False, "Use the local Windows dashboard."
    stop()
    state = _discard(token)
    if not state or time.monotonic() >= state.deadline:
        return False, "That workflow choice expired. No further steps ran."
    workflow_progress.checkpoint(state, "running")
    if text.strip().casefold().rstrip(".!?") in {"no", "cancel", "stop", "never mind", "vendam"}:
        workflow_progress.checkpoint(state, "cancelled")
        if state.saved_id:
            return False, "Cancelled this review. The task is still saved."
        return False, "Cancelled the remaining steps. Earlier changes may still be present."
    q = state.question
    if q.window_plan:
        from backend.live_apps import window_plan
        label = re.sub(r"^(?:open|pick|select|go to|switch to) +| +window$", "", text.strip().casefold().rstrip(".!?"))
        index = selection(label, [w.title for w in q.windows])
        if index is None:
            return False, state.prompt()
        bindings = dict(q.window_plan)
        name = state.parts[state.index].value.split(" ", 1)[1]
        bindings[name] = q.windows[index]
        return window_plan(state.parts, source, stop, confirm, bindings, state.deadline)
    if q.effect:
        from backend.app_work import check_effect, parse
        answer = text.strip().casefold().rstrip(".!?")
        choice = selection(answer, ["Check again","Cancel"])
        if choice == 1:
            workflow_progress.checkpoint(state, "cancelled")
            return False, "Cancelled. Earlier changes may still be present."
        if choice != 0 and answer not in {"yes","verify again","try again","check now","continue","seri","sari"}:
            return False, state.prompt()
        window = q.windows[0]
        if q.single_action:
            verb,label,expected = q.single_action
            step = dict(verb=verb,label=label,expected=expected)
        else:
            step = parse(state.parts[state.index])[1][q.offset]
        for index,offset,label in state.corrections:
            if (index,offset) == (state.index,q.offset):
                step["label"] = label
        verified = check_effect(window,step,q.effect,stop)
        if not window.current() or time.monotonic() >= state.deadline:
            return False,"The selected window changed or the check expired. No further steps ran."
        if not verified:
            return False,state.prompt()
        if q.single_action:
            return True,"Verified the delayed change without repeating the action."
        return run_parts(state.parts,source,stop,confirm,state.index,q.offset+1,
                         window,None,state.corrections)
    if q.profiles:
        from backend import browser_choice
        from backend.app_work import open_profile
        import sqlite3
        try:
            choice = browser_choice.resolve(text, pending=True, snapshot=q.profiles)
        except sqlite3.Error:
            return False, "Chrome preference storage is busy. Nothing opened."
        if not choice or "folder" not in choice:
            return False, state.prompt()
        ok, window = open_profile(choice["folder"], q.profiles, stop)
        if not ok:
            return False, window
        if q.setting_request:
            from backend import setting_routines
            return setting_routines.run(q.setting_request, source, stop, confirm, window)
        return run_parts(state.parts, source, stop, confirm, state.index, q.offset,
                         window, None, state.corrections)
    if q.spatial_stamp:
        from backend.live_pointer import position_name
        text=position_name(text)
    index = selection(text, q.labels or [w.title for w in q.windows])
    if index is None:
        return False, state.prompt()
    window = q.windows[0 if q.labels else index]
    if not window.current():
        return False, "The selected window changed. No further steps ran."
    if state.saved_id:
        from backend.deferred_work import claim
        from backend.app_work import parse,control_restriction
        stop()
        if reason:=control_restriction(parse(state.parts[0])[0].lower()):
            return False,reason
        if not claim(state):
            return False, "This saved task expired, was removed, or has already been claimed. Nothing ran."
    if q.spatial_stamp:
        return run_parts(state.parts,source,stop,confirm,state.index,q.offset,window,None,state.corrections,
                         spatial=dict(name=q.labels[index],stamp=q.spatial_stamp,expires=state.deadline))
    if q.renamed_setting:
        from backend import setting_routines
        if index == len(q.setting_options):
            return False, "Cancelled. No settings changed."
        return setting_routines.run(q.setting_request, source, stop, confirm, window,
                                    correction=(q.renamed_setting, q.setting_options[index]))
    if q.setting_options:
        from backend.control_goals import GOAL, apply_settings
        from backend.app_controls import request_worker
        from backend.setting_routines import verified
        name = GOAL.fullmatch(q.setting_request)[1]
        target = dict(hwnd=window.target.hwnd, pid=window.target.pid, born=window.born)

        def checked(data, check):
            check()
            if not window.current() or time.monotonic() >= state.deadline:
                return False, "The window changed or the choice expired. Nothing sent."
            return request_worker(data, check)

        where = f"{name} (PID {window.target.pid})"
        plan = [(q.setting_verb, q.setting_options[index])]
        ok, reply = apply_settings(target, where, plan, source, stop, confirm, checked)
        if ok and window.current():
            return True, verified(reply, name, window, plan)
        return ok, reply
    if q.setting_request:
        from backend import setting_routines
        if q.setting_request.startswith(setting_routines.PREFIX):
            return setting_routines.run(q.setting_request, source, stop, confirm, window)
        from backend.control_goals import bound_goal
        from backend.app_controls import request_worker
        return bound_goal(window, q.setting_request, source, stop, confirm, request_worker)
    return run_parts(state.parts, source, stop, confirm, state.index, q.offset,
                     window, q.labels[index] if q.labels else None, state.corrections)

