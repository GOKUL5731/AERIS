"""Run explicit Windows workflows. Bind actions to individual processes and verify each step."""
import re
import time

from backend.desktop_recovery import journal
from backend import workflow_progress
from backend.app_controls import APP, EXCLUDED, request_worker, run_step

START = re.compile(r"(?:(?:open|launch|start) "+APP+r" and (?:then )?|(?:use|in|inside) "+APP+r"(?:[:,]\s*| to ))(.+)",re.I)
SENSITIVE = re.compile(r"\b(password|passcode|one.time|security code|secret|token|credential|pin|address bar|url|command line|terminal|powershell|api key|payment|card number|otp)\b", re.I)


def parse(text):
    match = START.fullmatch(text)
    if not match:
        return
    app, rest = match[1] or match[2], match[3]
    if not re.match(r"(?:list controls|show controls|verify |fill |click |press |check |uncheck |select tab |select option |expand |collapse )", rest, re.I):
        from backend.control_goals import is_control_goal
        request = f"In {app}, {rest}"
        if text.lower().startswith(("open ","launch ","start ")) and re.match(r"(?:turn |enable |disable |switch to |set |activate |deactivate |choose )",rest,re.I) and is_control_goal(request):
            return app.strip(), [{"verb":"goal","request":request}]
        return
    result = []
    for part in re.split(r"\s+(?:and )?then\s+", rest, flags=re.I):
        if part.lower() in ("show controls", "list controls"):
            result.append({"verb":"list","label":"","expected":""})
            continue
        check = re.fullmatch(r"verify (.{1,70}?) is visible",part,re.I)
        if check and not SENSITIVE.search(check[1]):
            if result and result[-1]["verb"] in ("click","press") and not result[-1]["expected"]:
                result[-1]["expected"]=check[1]
            else:
                result.append({"verb":"verify_text","label":check[1],"expected":"","visual":True})
            continue
        fill = re.fullmatch(r'fill (.{1,90}?) with (.{1,400})', part, re.I)
        if fill and not SENSITIVE.search(fill[1]):
            result.append({"verb":"fill","label":fill[1],"value":fill[2],"expected":""})
            continue
        action = re.fullmatch(r"(click|press|check|uncheck|select tab|select option|expand|collapse) (.{1,90}?)(?: and verify (.{1,70}?) appears)?",part,re.I)
        if not action:
            return
        result.append({"verb":action[1].lower(),"label":action[2],"expected":action[3] or ""})
    if 1<=len(result)<=6 and all(s["verb"]!="list" for s in result[:-1]):
        return app.strip(), result


def application_windows():
    """Resolve packaged apps to their actual process, never the shared host."""
    import win32gui
    from backend.desktop_context import target_for
    from backend.live_apps import windows
    for window in windows():
        if window.exe!="applicationframehost":
            yield window
            continue
        children=[]
        def collect(hwnd,_):
            if win32gui.GetClassName(hwnd)=="Windows.UI.Core.CoreWindow":
                child=target_for(hwnd)
                if child and child.pid!=window.pid:
                    children.append(child)
        try:
            win32gui.EnumChildWindows(window.hwnd,collect,None)
        except win32gui.error:
            continue
        if len(children)==1 and not win32gui.IsIconic(window.hwnd):
            yield children[0]


def find_windows(query, identity=None):
    from backend import live_apps
    windows = list(application_windows())
    matched = [w for w in windows if live_apps.match_target(w,query)]
    if matched:
        return matched
    if identity is None:
        identity = live_apps.installed_identity(query)
    if identity:
        return [w for w in windows if live_apps.has_identity(w,identity)]
    return []


def control_restriction(query):
    from backend import live_apps
    if query in EXCLUDED or live_apps.BLOCKED.search(query):
        return "This application requires manual control."
    from backend.tool_bridge import name as tool_name, selected, TOOLS
    tool=tool_name(query)
    if tool in TOOLS and selected(tool)!="default":
        return "I cannot confirm the account from window controls. Use the app’s selected profile directly."


def resolve(name, stop, *, allow_choice=False):
    import psutil
    from backend import live_apps, live_skills
    from backend.desktop_context import target_for
    query = name.lower()
    stop()
    if reason:=control_restriction(query):
        return False,reason
    def matching():
        return find_windows(query,identity)
    identity = False if query in live_skills.APPS else None
    targets = matching()
    if not targets:
        from backend.presence import launch
        if query in live_skills.APPS:
            if not launch(query):
                return False,"Could not verify the application's window."
        else:
            identity = live_apps.installed_identity(query)
            ok, message = live_apps.operate(live_skills.Step("installed",query),stop)
            if not ok:
                return False,message
        # UWP windows can have a title while still cloaked during startup.
        for _ in range(25):
            stop()
            targets=matching()
            if targets:
                break
            time.sleep(.12)
    if not targets:
        return False,"I could not locate the application’s accessible window."
    if len(targets)!=1:
        if allow_choice and len(targets)<=10 and all(t.exe not in EXCLUDED and target_for(t.hwnd)==t for t in targets):
            from backend.app_continuation import Question, Window
            return False,Question(tuple(Window.capture(t) for t in targets))
        return False,"I need one matching window. Close any duplicate windows and try again."
    target=targets[0]
    if target.exe in EXCLUDED:
        return False,"This application requires manual control."
    if target_for(target.hwnd)!=target:
        ok, message=live_apps.operate(live_skills.Step("named_window","focus "+query),stop)
        if not ok or target_for(target.hwnd)!=target:
            return False,"The window is unavailable."
    try:
        born=psutil.Process(target.pid).create_time()
    except psutil.Error:
        return False,"The application closed."
    return True,(target,born)


def chrome_profiles():
    from backend import browser_choice
    try:
        return tuple(browser_choice.profiles())
    except (ValueError, KeyError, OSError, TypeError, AttributeError):
        return ()


def open_profile(folder, snapshot, stop):
    import sqlite3
    from backend import browser_choice, presence
    from backend.app_continuation import Window

    stop()
    if chrome_profiles() != snapshot or folder not in dict(snapshot):
        return False, "Chrome profiles changed. No further steps ran."
    hwnd = presence.launch("chrome", folder)
    stop()
    targets = [t for t in find_windows("chrome", False)
               if t.exe == "chrome" and t.hwnd == hwnd] if hwnd else []
    if len(targets) != 1:
        return False, "I couldn't verify the chosen Chrome profile. No controls were used."
    window = Window.capture(targets[0])
    if not window.current():
        return False, "Chrome changed during launch. No controls were used."
    try:
        browser_choice.preference(folder)
    except sqlite3.Error:
        pass
    return True, window


def check_effect(window, step, method, stop):
    """Reobserve the bound window. No path through this function sends input."""
    stop()
    if not window.current():
        return False
    target = window.target
    data = dict(hwnd=target.hwnd,pid=target.pid,born=window.born)
    if method == "visual" and step["verb"] in ("click","press") and step["expected"]:
        data.update(visual=True,verb="verify_text",label=step["expected"],expected="",after_pointer=True)
    elif method == "accessible":
        data.update(step)
        data.update(verb="verify_effect",operation=step["verb"])
    else:
        return False
    ok,_ = request_worker(data,stop)
    stop()
    return ok and window.current()


def run_part(text, parsed, source, stop, confirm, offset=0, window=None, replacement=None, *, position=None, spatial=None, learned=False):
    from backend.desktop_context import target_for
    name, actions = parsed
    if name.lower() == "chrome" and window is None and (
            re.match(r"^(?:open|launch|start) ", text, re.I) or not find_windows("chrome", False)):
        from backend.app_continuation import Question
        profiles = chrome_profiles()
        if not profiles:
            return False, "I couldn't read Chrome profiles. No controls were used."
        if len(profiles) > 1:
            return False, Question((), profiles=profiles)
        ok, window = open_profile(profiles[0][0], profiles, stop)
        if not ok:
            return False, window
    if window is None:
        ok, result = resolve(name, stop, allow_choice=True)
        if not ok:
            return False, result
        target,born = result
    else:
        target,born = window.target,window.born
        if target.exe in EXCLUDED or not window.current() or target not in find_windows(name.lower()):
            return False,"The chosen application changed. Nothing further ran."
        if offset == len(actions):
            return True,f"Verified the delayed result in {name} without repeating the action."
        if replacement:
            actions[offset]=dict(actions[offset],label=replacement)
        if replacement or offset or spatial:
            text=f"Continue from step {offset+1} in {name}?\n"+"\n".join(
                f"{i}. {a['verb']} {a.get('label','')}" +
                (f" with {a['value']}" if 'value' in a else "") +
                (f" and verify {a['expected']} appears" if a.get('expected') else "")
                for i,a in enumerate(actions[offset:],offset+1))
    stop()
    def verified(message, *, controls=False):
        if source != "the local dashboard":
            return True, message
        from backend.live_apps import WindowResult
        from backend.app_continuation import Window
        current = Window.capture(target)
        if current.born != born or not current.current():
            return False, "The target changed before I could verify the result."
        result = WindowResult(message, name.lower(), current)
        result.controls = controls
        return True, result

    if actions[0]["verb"]=="goal":
        from backend.control_goals import bound_goal
        from backend.app_continuation import Window
        return bound_goal(window or Window.capture(target), actions[0]["request"],
                          source, stop, confirm, request_worker)
    note = ""
    def prior_selection(i):
        if not position or spatial or source!="the local dashboard":
            return
        step=actions[i]
        if step["verb"] not in ("click","press") or not step["expected"] or (i==offset and replacement):
            return
        from backend import control_memory
        from backend.app_continuation import Window
        from backend.live_pointer import rank_controls
        parts,index,_=position
        current=window or Window.capture(target)
        label=control_memory.recall(parts,index,i,current)
        if not label or current.born!=born or not current.current():
            return
        stop()
        found,items=request_worker(dict(hwnd=target.hwnd,pid=target.pid,born=born,
            verb="alternatives",operation=step["verb"],label=step["label"],expected=step["expected"]),stop)
        if found and current.current() and label in rank_controls(step["label"],step["expected"],items,[],SENSITIVE):
            return control_memory.Match(current,i,label)

    if match:=prior_selection(offset):
        return False,match
    if learned:
        note = "\nThis control name was verified on a previous run. Check the corrected step before continuing."
    if spatial:
        note = f"\nUse the {spatial['name'].lower()} match for step {offset+1}. Recheck the window image locally before clicking."
    if any(step.get("visual") for step in actions):
        note += "\nRead the window image or its visible screen area locally to verify text. No screenshot is saved."
    if actions[0]["verb"]!="list" and not confirm(source, f"Use {target.exe}.exe (PID {target.pid}) for these steps?\n{text}{note}") :
        return False,"Cancelled before changing controls."
    if window and not window.current():
        return False,"The selected window changed during review. No further steps ran."
    for i,step in enumerate(actions[offset:],offset):
        if position:
            workflow_progress.mark(position[0],position[1],i)
        stop()
        if target_for(target.hwnd)!=target:
            return False,f"Stopped after {i} steps. The application window changed."
        if i!=offset and (match:=prior_selection(i)):
            return False,match
        binding=dict(hwnd=target.hwnd,pid=target.pid,born=born)
        from backend.app_continuation import Question, Window
        tracked = (source == "the local dashboard" and step["verb"] not in ("list","verify_text")
                   and (step["verb"] not in ("click","press") or bool(step["expected"])))
        snapshot = Window.capture(target) if tracked else None
        if snapshot and snapshot.born != born:
            return False,"The application restarted. No further steps ran."
        if snapshot and position:
            from backend.app_continuation import Checkpoint
            parts,index,corrections = position
            binding["_checkpoint"] = Checkpoint(parts,index,Question((snapshot,),offset=i),0,corrections)
        if spatial and i==offset:
            # A selected position must never fall through to a different native control.
            if (not snapshot or not step["expected"] or step["verb"] not in ("click","press")
                    or time.monotonic()>=spatial["expires"]):
                return False,"The position choice expired. No gesture sent."
            found,reason=request_worker(dict(binding,verb="locate",label=step["label"],expected=step["expected"]),stop)
            if found or reason!="no_accessible_target" or not window.current():
                return False,"The available controls changed. No further steps ran."
            ok,msg=request_worker(dict(binding,track_effect=True,visual=True,spatial=spatial,**step),stop)
        else:
            if learned and replacement and i==offset:
                binding["learned_original"]=parse(parts[index])[1][i]["label"]
            ok,msg=run_step(dict(binding,alternatives=True,allow_positions=bool(position and snapshot),
                                 track_effect=tracked,**step),stop,source,confirm)
        binding.pop("_checkpoint",None)
        if not ok and isinstance(msg,dict) and "positions" in msg:
            if not snapshot or not snapshot.current() or SENSITIVE.search(snapshot.title):
                return False,"The window changed or needs manual control. No further steps ran."
            return False,Question((snapshot,),tuple(msg["positions"]),i,spatial_stamp=msg["stamp"])
        if not ok and snapshot and isinstance(msg,dict) and "check_effect" in msg:
            method = msg["check_effect"]
            if check_effect(snapshot,step,method,stop):
                continue
            if not snapshot.current():
                return False,"The result was not verified because the application changed. I did not repeat the action."
            return False,Question((snapshot,),offset=i,effect=method)
        if not ok and isinstance(msg,dict) and "nearby" in msg:
            from backend.app_continuation import Question,Window
            from backend.live_pointer import rank_controls
            stop()
            if "native_items" in msg:
                found,items=True,msg["native_items"]
            else:
                found,items=request_worker(dict(binding,verb="alternatives",label=step["label"],expected=step["expected"]),stop)
            if found and target_for(target.hwnd)==target:
                options=rank_controls(step["label"],step["expected"],items,msg["nearby"],SENSITIVE)
                snapshot=Window.capture(target)
                if options and snapshot.born==born:
                    return False,Question((snapshot,),tuple(options),i)
            msg="No exact or similar control found. No click sent."
        if not ok:
            return False,f"Stopped at step {i+1} of {len(actions)}. {msg}"
        if (replacement and not learned and not spatial and i==offset and snapshot and position
                and step["verb"] in ("click","press") and step["expected"]):
            from backend import control_memory
            control_memory.remember(parts,index,i,snapshot,replacement)
        if step["verb"]=="list" or (step["verb"]=="verify_text" and len(actions)==1):
            return verified(msg, controls=step["verb"] == "list")
    unit = "step" if len(actions)==1 else "steps"
    return verified(f"Verified {len(actions)} {unit} in {name}.")


NEXT_APP = re.compile(r"\s+(?:and )?then\s+(?=(?:use|open|start|launch|inside|in)\s)", re.I)
COPY = re.compile(
    r"copy (?:the )?field (.{1,90}?) from " + APP +
    r" to (?:the )?field (.{1,90}?) in " + APP, re.I
)


def is_chain(text):
    return NEXT_APP.search(text) is not None


def workflow(text):
    if COPY.fullmatch(text):
        return True
    parts = NEXT_APP.split(text)
    first = parse(parts[0])
    if not first:
        return False
    if len(parts) == 1:
        if any(s["verb"] in ("click","press") and not s["expected"] for s in first[1][:-1]):
            raise ValueError("Before the next step, include 'and verify NAME appears' for each click. Nothing ran.")
        return True
    parsed = [first] + [parse(part) for part in parts[1:]]
    if len(parts)>4 or not all(parsed) or sum(len(p[1]) for p in parsed)>12:
        raise ValueError("Use up to four app instructions and twelve steps. Nothing ran.")
    for _, actions in parsed:
        if any(s["verb"] in ("click","press") and not s["expected"] for s in actions):
            raise ValueError("For each button, include 'and verify NAME appears'. Nothing ran.")
    return True


def transfer(fields, source, stop, confirm):
    from backend.desktop_context import target_for
    label, origin, destination, app = (part.strip() for part in fields)
    if any(SENSITIVE.search(s) for s in (label,destination)) or origin.casefold()==app.casefold():
        return False, "Choose ordinary text fields in two different applications."
    resolved = []
    for name in (origin, app):
        ok, result = resolve(name, stop)
        if not ok:
            return False, result
        resolved.append(result)
    (src, started), (dst, created) = resolved
    if src.hwnd == dst.hwnd:
        return False, "Both names refer to the same window."

    def read():
        stop()
        if target_for(src.hwnd)!=src or target_for(dst.hwnd)!=dst:
            return False, "One of the windows changed."
        return request_worker(dict(hwnd=src.hwnd,pid=src.pid,born=started,verb="read_field",
                                   label=label,expected=""),stop)

    if not confirm(source,f"Read “{label}” in {src.exe} (PID {src.pid}) for a local preview?"):
        return False, "Read declined."
    ok, value = read()
    if not ok:
        return False, value
    if not confirm(source,f"Copy “{label}” from {src.exe} into “{destination}” in {dst.exe} (PID {dst.pid})?\n"
                          f"The destination may sync its contents online.\n\nExact text\n{value}"):
        return False, "Copy declined. No text sent."
    ok, current = read()
    if not ok or current!=value:
        return False, "The source changed. No text sent."
    stop()
    ok,msg = request_worker(dict(hwnd=dst.hwnd,pid=dst.pid,born=created,verb="fill",
                                 label=destination,value=value,expected=""),stop)
    if not ok:
        return False, msg
    return True, f"Verified the text from {origin} in the {destination} field of {app}."


def work(text, source, stop, confirm):
    from backend import setting_routines
    if text.startswith(setting_routines.PREFIX):
        return setting_routines.run(text, source, stop, confirm)
    if source!="the local dashboard" or not workflow(text):
        return False,"Choose a supported action on this PC."
    copy = COPY.fullmatch(text)
    if copy:
        return transfer(copy.groups(),source,stop,confirm)
    return run_parts(tuple(NEXT_APP.split(text)),source,stop,confirm)


@journal
def run_parts(parts,source,stop,confirm,start=0,offset=0,window=None,replacement=None,corrections=(),*,spatial=None,learned=False):
    from backend.control_memory import Match
    from backend.app_continuation import Checkpoint,Question
    from backend.live_routines import completed
    if replacement:
        corrections=tuple(item for item in corrections if item[:2]!=(start,offset))+((start,offset,replacement),)
    results = [f"Resumed at app {start+1}, step {offset+1}."] if start or offset else []
    for index,part in enumerate(parts[start:],start+1):
        workflow_progress.mark(parts,index-1,offset)
        stop()
        parsed = parse(part)
        if spatial:
            for app_index,step_index,label in corrections:
                if (app_index,step_index)==(index-1,offset):
                    parsed[1][offset]["label"]=label
        ok,msg = run_part(part,parsed,source,stop,confirm,offset,window,replacement,
                          position=(parts,index-1,corrections),spatial=spatial,learned=learned)
        if isinstance(msg,Match):
            return run_parts(parts,source,stop,confirm,index-1,msg.offset,msg.window,msg.label,
                             corrections,learned=True)
        spatial=None
        if isinstance(msg,Question):
            return False,Checkpoint(parts,index-1,msg,time.monotonic()+(45 if msg.spatial_stamp else 120),corrections).prompt()
        if ok and index==len(parts):
            workflow_progress.mark(parts,index-1,len(parsed[1]),"completed")
        offset,window,replacement=0,None,None
        if len(parts)==1:
            if ok and hasattr(msg, "window"):
                draft = completed(msg, parts, corrections)
                if not getattr(msg, "command", None):
                    msg.command = getattr(draft, "command", None)
                return True, msg
            return ok,completed(msg,parts,corrections) if ok else msg
        if not ok:
            results.append(f"Stopped at {index} of {len(parts)} · {parsed[0]}\n{msg}")
            return False,"\n\n".join(results)
        results.append(f"{index} · {parsed[0]}\n{msg}")
    return True,completed("\n\n".join(results),parts,corrections)

