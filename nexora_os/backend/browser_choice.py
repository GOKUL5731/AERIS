"""Resolve local Chrome choices by directory, never by coordinates or account credentials."""
import json
import os
import re
import sqlite3
import threading
import time
from uuid import uuid4
from contextlib import closing
from pathlib import Path
from backend import live_skills


def profiles():
    root = Path(os.environ["LOCALAPPDATA"]) / "Google/Chrome/User Data"
    state = json.loads((root / "Local State").read_bytes())["profile"]
    cache = state["info_cache"]
    order = dict.fromkeys([*state.get("profiles_order", []), *cache])
    result = []
    for folder in order:
        if not re.fullmatch(r"Default|Profile [1-9]\d*", folder) or folder not in cache:
            continue
        entry = cache[folder]
        directory = root / folder
        if entry.get("is_omitted") or entry.get("is_ephemeral") or not directory.is_dir() or directory.resolve().parent != root.resolve():
            continue
        name = " ".join(str(entry.get("name") or folder).split())[:48]
        result.append((folder, name))
    return result


def window_matches(hwnd, folder, executable):
    """Check the browser binary and profile identity, never the page title."""
    import psutil
    import pywintypes
    import win32process
    from win32com.propsys import propsys, pscon

    try:
        pid = win32process.GetWindowThreadProcessId(hwnd)[1]
        process = psutil.Process(pid)
        if not Path(process.exe()).samefile(executable):
            return False
        root = Path(os.environ["LOCALAPPDATA"]) / "Google/Chrome/User Data"
        for arg in process.cmdline():
            if arg.lower().startswith("--user-data-dir"):
                if not arg.startswith("--user-data-dir=") or not Path(arg.split("=", 1)[1]).samefile(root):
                    return False
        import pythoncom
        initialized = True
        try:
            pythoncom.CoInitializeEx(pythoncom.COINIT_MULTITHREADED)
        except pywintypes.com_error as exc:
            if exc.hresult != -2147417850:
                raise
            initialized = False
        try:
            store = propsys.SHGetPropertyStoreForWindow(hwnd, propsys.IID_IPropertyStore)
            app_id = store.GetValue(pscon.PKEY_AppUserModel_ID).GetValue()
            del store
        finally:
            if initialized:
                pythoncom.CoUninitialize()
        suffix = folder.replace(" ", "")
        return app_id in {"Chrome.UserData." + suffix, "Chrome." + suffix}
    except (OSError, psutil.Error, pywintypes.error, pywintypes.com_error, ValueError):
        return False


def preference(value=None):
    with closing(sqlite3.connect(live_skills.DB, timeout=1)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS browser_choice (id INTEGER PRIMARY KEY, folder TEXT)")
        if value is not None:
            db.execute("INSERT OR REPLACE INTO browser_choice VALUES(1,?)", (value,))
        row = db.execute("SELECT folder FROM browser_choice WHERE id=1").fetchone()
        return row[0] if row else ""


def spoken_number(value):
    words = ("one first 1st onnu mudhal முதல் ஒன்று", "two second 2nd rendu rendavathu இரண்டாவது இரண்டு", "three third 3rd moonu moonravathu மூன்றாவது மூன்று", "four fourth 4th", "five fifth 5th", "six sixth 6th", "seven seventh 7th", "eight eighth 8th", "nine ninth 9th", "ten tenth 10th")
    value=value.removesuffix(" one") if value.endswith(" one") and value.split()[0] in {"first","second","third","last","same"} else value
    index = next((i for i, names in enumerate(words, 1) if value in names.split()), None)
    if re.fullmatch(r"[0-9]{1,4}", value):
        index = int(value)
    return index


def resolve(text, pending=False, remote=False, *, snapshot=None):
    text = re.sub(r"^(?:hey )?(?:aeris|kai|mira)[, ]+", "", text.lower().strip())
    text = re.sub(r"^(?:please |(?:can|could|would) you )", "", text).rstrip(".!? ")
    local=re.fullmatch(r"(?:(?:google )?(?:chrome|குரோம்)(?: la)? )?(.{1,52}?) (?:open pannu(?:nga)?|திற|ஓபன் பண்ணு(?:ங்க)?)",text)
    if re.fullmatch(r"(?:chrome|குரோம்) (?:திற|ஓபன் பண்ணு(?:ங்க)?|open pannu(?:nga)?)",text):
        text="chrome"
    elif local and (pending or text.startswith(("chrome ","google chrome ","குரோம் "))):
        text="chrome "+local[1]
    if not remote and text in ("forget chrome profile", "forget my chrome profile"):
        preference("")
        picker_preference(False)
        return {"reply": "I cleared the last Chrome profile choice and picker preference."}
    if pending:
        text=re.sub(r",? please$","",text)
        if text in {"cancel", "never mind", "nevermind", "stop"}:
            return {"reply": "Cancelled. I left Chrome alone."}
    text = re.sub(r"^(?:open|launch|start|choose|select|use|pick|go with) (?:the )?", "", text)
    named = bool(re.match(r"^(?:google )?chrome(?:$| )", text))
    value = re.sub(r"^(?:google )?chrome(?: with| in)?(?: the)?(?: |$)", "", text)
    explicit = bool(re.fullmatch(r"(?:profile (?:number )?[\w#]+|[\w#]+ profile)", value))
    if not (named or pending or explicit):
        return
    value = re.sub(r"^(?:profile |number |the )+| profile$", "", value).lstrip("#").strip()
    if pending:
        value=re.sub(r"^(?:option|position|choice|card) (?:number )?#?","",value)
        ordinal=re.fullmatch(r"(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|[1-9]\d?(?:st|nd|rd|th)|same) one",value)
        if ordinal:
            value=ordinal[1]
    index = spoken_number(value)
    repeat = value in {"same", "last", "same as before", "previous", "last used"}
    if not named and not pending and not (index is not None or repeat):
        return
    try:
        choices = profiles() if snapshot is None else snapshot
    except (ValueError, KeyError, OSError, TypeError, AttributeError):
        choices = []
    if not choices:
        if named and not value:
            return
        if index is not None or explicit or repeat:
            return {"reply": "I couldn't read the Chrome profile list. Open Chrome once to finish setup, then try again."}
        return
    if pending and value=="last one":
        index=len(choices)
    last = "" if remote else preference()
    matches = [i for i, (folder, name) in enumerate(choices, 1)
               if (folder == last if repeat else not remote and name.casefold() == value.casefold())]
    if index is None and len(matches) == 1:
        index = matches[0]
    if not pending and not value and len(choices) == 1:
        index = 1
    if index and 1 <= index <= len(choices):
        folder, name = choices[index - 1]
        return {"folder": folder, "index": index, "_profiles": tuple(choices)}
    if value and index is None and not (repeat or matches or explicit or named):
        return
    if named and value and index is None and not (repeat or matches or explicit):
        return
    return _prompt(choices, remote, last)


def _prompt(choices, remote, last=""):
    if not remote:
        names=[name.casefold() for _,name in choices]
        labels=[name if names.count(name.casefold())==1 else f"{name} ({folder})" for folder,name in choices]
    else:
        labels=[str(i) for i in range(1,len(choices)+1)]
    options = [str(i) if remote else f"{i}. {labels[i-1]}" + (" (last used)" if folder == last else "")
               for i, (folder, name) in enumerate(choices, 1)]
    return {"_profiles": tuple(choices), "reply": "Which Chrome profile should I open?\n" + "\n".join(options),
            "choices":labels,
            "choice": "chrome", "spoken_summary": f"Which Chrome profile should I open? Say a number from one to {len(choices)}."}



# Only an opaque, single-use identifier leaves this process. Never trust the
# order of a fresh Local State read to interpret an earlier numbered prompt.
_questions = {}
_lock = threading.Lock()


def explain_pending(token,question,*,remote=False,origin=None):
    """Read only the count from the original snapshot, without extending it."""
    with _lock:
        pending=_questions.get(token)
    if (not pending or pending[1]!=remote or pending[0]<=time.monotonic()
            or remote and (not origin or not origin[1] or len(pending)<5 or pending[4]!=origin)):
        if remote:
            return "That profile question is no longer available. Ask me to open Chrome again."
        return None
    count=len(pending[2])
    q=question.casefold().rstrip(".!? ")
    if re.fullmatch(r"(?:what(?:'s| is) (?:a |an |the )?(?:chrome |browser )?profile|(?:chrome )?profile (?:na |naa )?enna)",q):
        return ("A Chrome profile keeps bookmarks, history and settings separate. "
                f"There are {count} choices here. Say a number or cancel.")
    if re.fullmatch(r"(?:how many (?:chrome )?(?:profiles|options|choices)(?: are there| do i have| are available)?|"
                    r"what (?:am i choosing|are you waiting for|do you need from me)|why are you asking|"
                    r"(?:chrome )?profiles? (?:ethana|ethanai)|ethana profiles?(?: irukku)?)",q):
        return f"I'm waiting for you to choose one of {count} Chrome profiles. Say a number from 1 to {count}, or cancel."


def current(snapshot):
    try:
        return tuple(profiles()) == snapshot
    except (ValueError, KeyError, OSError, TypeError, AttributeError):
        return False


def picker_first(text, pending):
    """Separate launch order from an ordinal profile selection."""
    line=" ".join(re.sub(r"[,!.?]+"," ",text.casefold()).split())
    if not (pending or "chrome" in line.split()):
        return False
    if re.search(r"\b(?:not|never|don't|dont|without|instead|then (?!ask)|send|delete|close|type|visit|search|go to|profile \d+)\b",line):
        return False
    return bool(re.fullmatch(
        r"(?:please )?(?:(?:show|open|launch) (?:me )?(?:the )?(?:chrome )?profile (?:picker|chooser|selector)"
        r"|(?:first (?:open|launch)|(?:open|launch|start)(?: (?:google )?chrome)? first)(?: chrome)?"
        r"(?: (?:and |then )?(?:i(?:'ll| will)? (?:choose|pick|select)|let me choose|ask me|ask)"
        r"(?: (?:a|the|my|which|profile|after|see|i|it|later|for|future|use|also|open|chrome|ask|me|always|every|time|from|now|on|to|choose|first|then|next))*)?"
        r"|(?:open|launch) chrome (?:and |then )?(?:let me (?:choose|pick)|ask me)(?: (?:the |which |a )?profile)?"
        r"|let me (?:choose|pick) (?:in chrome|myself))",line))


def plain_launch(text):
    from backend.task_intent import request_line
    return bool(re.fullmatch(r"(?:(?:open|launch|start|bring up) )?(?:google )?chrome",request_line(text),re.I))


def picker_cards(window,stop,profile_names=None,*,select=None):
    """Read only chooser controls. Chrome populates the web accessibility tree lazily."""
    import uiautomation as u
    import win32gui,win32process,pywintypes
    from _ctypes import COMError
    hwnd,pid=window
    deadline=time.monotonic()+2.5
    attempted=False
    previous=None
    def current():
        return (win32gui.IsWindowVisible(hwnd) and not win32gui.IsIconic(hwnd)
                and win32process.GetWindowThreadProcessId(hwnd)[1]==pid
                and win32gui.GetWindowText(hwnd)=="Google Chrome")
    def read_cards():
        cards=[]
        for control,_ in u.WalkControl(u.ControlFromHandle(hwnd),maxDepth=12):
            if control.ControlTypeName!="ButtonControl" or control.AutomationId!="profileCardButton":
                continue
            match=re.fullmatch(r"Open (.+) profile",control.Name,re.I)
            if not match or control.IsOffscreen or not control.IsEnabled:
                return []
            rect=control.BoundingRectangle
            cards.append((rect.top,rect.left," ".join(match[1].split()),control))
        return sorted(cards,key=lambda c:c[:2])
    try:
        with u.UIAutomationInitializerInThread():
            while time.monotonic()<deadline:
                stop()
                if not current():
                    return ()
                try:
                    cards=read_cards()
                except (OSError,RuntimeError,AttributeError,COMError,pywintypes.error):
                    if select or profile_names is None:
                        return ()
                    cards=[]
                if not current() or time.monotonic()>=deadline:
                    return ()
                # A partially populated picker can change order as Chrome loads.
                # Retry observation only, never replay an ordinal selection.
                if profile_names is not None and not select:
                    layout=tuple(c[:3] for c in cards)
                    if (not cards or sorted(c[2] for c in cards)!=sorted(profile_names)
                            or len({c[:2] for c in cards})!=len(cards)):
                        layout=None
                    if not layout or layout!=previous:
                        previous=layout
                        time.sleep(.12)
                        continue
                if cards:
                    if len({c[:2] for c in cards})!=len(cards):
                        return ()
                    names=tuple(c[2] for c in cards)
                    if select:
                        expected,index=select
                        if expected!=names or not 1<=index<=len(cards):
                            return ()
                        stop()
                        if not current() or time.monotonic()>=deadline:
                            return ()
                        # A detached UIA control may still expose cached properties.
                        fresh=read_cards()
                        if [c[:3] for c in cards]!=[c[:3] for c in fresh]:
                            return ()
                        top,left,name,button=fresh[index-1]
                        invoke=button.GetInvokePattern()
                        stop()
                        rect=button.BoundingRectangle
                        if (not invoke or not button.IsEnabled or button.IsOffscreen
                                or button.AutomationId!="profileCardButton" or (rect.top,rect.left)!=(top,left)
                                or " ".join(button.Name.split())!=f"Open {name} profile"
                                or not current() or time.monotonic()>=deadline):
                            return ()
                        attempted=True
                        invoke.Invoke()
                    return names
                time.sleep(.12)
    except (OSError,RuntimeError,AttributeError,COMError,pywintypes.error):
        if attempted:
            return None  # The accessibility call may have reached Chrome.
    return ()


def picker_visible(handles, binary):
    import win32gui,win32process,psutil
    from _ctypes import COMError
    import pywintypes
    import uiautomation as u
    for hwnd in handles:
        try:
            if not win32gui.IsWindowVisible(hwnd) or win32gui.GetWindowText(hwnd)!="Google Chrome":
                continue
            pid=win32process.GetWindowThreadProcessId(hwnd)[1]
            if not Path(psutil.Process(pid).exe()).samefile(binary):
                continue
            with u.UIAutomationInitializerInThread():
                if any(c.Name.replace("’","'")=="Who's using Chrome?" for c in u.ControlFromHandle(hwnd).GetChildren()):
                    return hwnd,pid
        except (OSError,psutil.Error,RuntimeError,AttributeError,COMError,pywintypes.error):
            continue
    return False


def same_window(window):
    import win32gui,win32process,pywintypes
    hwnd,pid=window
    try:
        return bool(win32gui.IsWindowVisible(hwnd) and
                    win32process.GetWindowThreadProcessId(hwnd)[1]==pid and
                    win32gui.GetWindowText(hwnd)=="Google Chrome")
    except (OSError,pywintypes.error):
        return False


def retire_picker(token):
    """Release a question that never reached the dashboard."""
    with _lock:
        _questions.pop(token,None)


def pending_picker(token):
    """Retire the chat choice after a manual selection or dismissal in Chrome."""
    with _lock:
        entry=_questions.get(token)
        if not entry:
            return False
        if entry[0]>time.monotonic() and (len(entry)<6 or same_window(entry[5])):
            return True
        _questions.pop(token,None)
        return False


def dismiss_picker(window,cards,binary,selected,stop):
    """Chrome normally dismisses its own chooser. Never close a browser window."""
    from _ctypes import COMError
    import uiautomation as ui
    import pywintypes
    hwnd=window[0]
    if hwnd==selected:
        return False
    for _ in range(6):
        if not same_window(window):
            return True
        time.sleep(.1)
    stop()
    if picker_visible([hwnd],binary)!=window or picker_cards(window,stop)!=cards:
        return not same_window(window)
    try:
        with ui.UIAutomationInitializerInThread():
            root=ui.ControlFromHandle(hwnd)
            pattern=root.GetWindowPattern()
            stop()
            if not pattern or not same_window(window) or root.ProcessId!=window[1]:
                return not same_window(window)
            pattern.Close()
    except (OSError,RuntimeError,AttributeError,COMError,pywintypes.error):
        return not same_window(window)
    for _ in range(10):
        if not same_window(window):
            return True
        time.sleep(.08)
    return not same_window(window)


def bind_picker(token, window, origin, cards):
    """A spoken choice expires with the specific native window we showed."""
    with _lock:
        entry=_questions.get(token)
        if not entry or len(entry)!=3 or entry[1] or entry[0]<=time.monotonic():
            return False
        if sorted(cards)!=sorted(name for _,name in entry[2]):
            return False
        _questions[token]=entry+(None,origin,window,cards)
        return True


def screen_prompt(cards):
    labels=[name if cards.count(name)==1 else f"{name} (position {i})" for i,name in enumerate(cards,1)]
    return labels,"\n".join(f"{i}. {name}" for i,name in enumerate(labels,1))


def dialog(text, token, remote, *, plan=None,origin=None):
    pending = bool(token)
    snapshot = None
    window=None
    if pending:
        with _lock:
            entry = _questions.get(token)
            if entry and len(entry)>4 and entry[4]!=origin:
                return {"reply":"That request belongs to another device. No steps ran."}
            _questions.pop(token,None)
        if entry and entry[0] > time.monotonic() and entry[1] == remote:
            snapshot = entry[2]
            if len(entry)>5:
                window=entry[5]
                cards=entry[6]
                if re.fullmatch(r"(?:i(?:'ve| have)? )?(?:already )?(?:chose|picked|selected|opened)(?: (?:it|one|my profile|a profile))?(?: (?:in|on) chrome)?",text.lower().strip(" .!?")):
                    return {"reply":"Okay, I’ll leave Chrome as you chose it.","verified":False}
            plan=entry[3] if len(entry)>3 else None
            if plan and plan[1]!=origin:
                return {"reply":"That request belongs to another device. No steps ran."}
        elif text.lower().strip(" .!?") not in {"cancel", "never mind", "nevermind", "stop"}:
            return {"reply": "That profile question expired. Ask me to open Chrome again."}
    plain=not pending and not remote and not plan and plain_launch(text)
    picker=picker_first(text,pending)
    remember=picker and re.search(r"\b(?:future|always|every time|from now on|next time)\b",text,re.I)
    if picker and remote:
        return {"reply":"The Chrome chooser is local to the PC. Request Chrome and choose a profile number here."}
    if (picker or plain) and not plan:
        result=resolve("open chrome",True,False,snapshot=snapshot)
        if not result:
            return {"reply":"I couldn't read the local Chrome profiles."}
    elif window:
        # Position is defined by the visible buttons, never by Local State.
        # Only a unique display name can map a remembered directory to a card.
        by_name={name:folder for folder,name in snapshot if cards.count(name)==1}
        display=tuple((by_name.get(name,str(i)),name) for i,name in enumerate(cards,1))
        result=resolve(text,True,False,snapshot=display)
        if result and "_profiles" in result:
            result["_profiles"]=snapshot
            if "folder" in result:
                result["_cards"]=cards
                result.pop("folder")
            if "choice" in result:
                result["choices"],options=screen_prompt(cards)
                result["reply"]="Which Chrome profile should I open?\n"+options
    else:
        result = resolve(text, pending, remote, snapshot=snapshot)
    if pending and plan and not result:
        # A mistyped profile must not turn into a new desktop command.
        result=_prompt(snapshot,remote)
    if not result or "_profiles" not in result:
        return result
    if snapshot and not current(snapshot):
        return refresh(remote,plan=plan,origin=origin)
    if not remote and not plan and "choice" in result and (picker or plain):
        result["_picker"]=bool(remember)
        result["_picker_names"]=tuple(name for _,name in result["_profiles"])
    if window and "_cards" in result:
        result["_picker_window"]=window
    bound=_bind(result, remote,plan=plan,origin=origin)
    if window and "choice" in bound and "_picker" not in bound:
        bind_picker(bound["choice"],window,origin,cards)
    return bound


def picker_preference(enabled=None):
    with closing(sqlite3.connect(live_skills.DB, timeout=1)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS browser_choice (id INTEGER PRIMARY KEY, folder TEXT)")
        if enabled is not None:
            db.execute("INSERT OR REPLACE INTO browser_choice VALUES(2,?)",("picker" if enabled else "",))
        return db.execute("SELECT 1 FROM browser_choice WHERE id=2 AND folder='picker'").fetchone() is not None


def refresh(remote,*,plan=None,origin=None):
    """Require a new answer even if only one profile remains."""
    try:
        choices = tuple(profiles())
    except (ValueError, KeyError, OSError, TypeError, AttributeError):
        choices = ()
    reason = "The Chrome profile list changed. Nothing opened."
    if not choices:
        return {"reply": reason + " I couldn't read a new list."}
    result = _bind(_prompt(choices, remote), remote,plan=plan,origin=origin)
    for field in ("reply", "spoken_summary"):
        result[field] = reason + " " + result[field]
    return result


def _bind(result, remote, *, plan=None,origin=None):
    if "choice" in result:
        key = "chrome-" + uuid4().hex
        now = time.monotonic()
        with _lock:
            for old in list(_questions):
                if _questions[old][0] <= now or len(_questions) >= 32:
                    del _questions[old]
            entry = (now + 120, remote, result.pop("_profiles"))
            if remote and origin and origin[1]:
                _questions[key]=entry+(plan,origin)
            else:
                _questions[key] = entry+(plan,) if plan else entry
        result["choice"] = key
        if plan:
            result["reply"]=result["reply"].replace("Which Chrome profile should I open?",
                f"Which Chrome profile should I use for this {len(plan[0])}-step request? Nothing has run yet.")
    elif plan:
        result["_plan"]=plan
    return result
