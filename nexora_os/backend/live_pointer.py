"""One bounded pointer gesture in an explicitly named Windows client area."""
import re
import time
from backend.app_controls import APP, EXCLUDED


NAMED = {"label": "click", "hover": "hover", "label_right": "right click",
         "label_double": "double click", "label_drag": "drag"}


def without_app(command):
    """Only ask for a target when the entire utterance describes one gesture."""
    from backend import live_keyboard
    shortcut=live_keyboard.parse(command+" in unspecified")
    if shortcut:
        return shortcut
    command=re.sub(r"^drag and drop ","drag ",command)
    if re.search(r"\b(?:in|then|and|verify)\b",command):
        return
    if re.fullmatch(r"click (?:on )?.{1,80}",command):
        command="mouse "+re.sub(r"^click on ","click ",command)
    return parse(command+" in unspecified")


def parse(text):
    text = re.sub(r"^(?:please |use (?:the )?mouse to )", "", text.lower().strip().rstrip(".!?"))
    from backend import live_keyboard
    shortcut=live_keyboard.parse(text)
    if shortcut:
        return shortcut
    transfer=re.fullmatch(APP+r" la (.{1,80}?) (?:to|irunthu) (.{1,80}?) (?:ku )?drag pannu(?:nga)?",text)
    if transfer:
        text=f"drag {transfer[2]} to {transfer[3]} in {transfer[1]}"
    local=re.fullmatch(APP+r" la (.{1,80}?) (hover|mouse click|double click|right click) pannu(?:nga)?",text)
    if local:
        text=f"{local[3]} {local[2]} in {local[1]}"
    scroll=re.fullmatch(APP+r" la (mela|keela|keezha|up|down) scroll pannu(?:nga)?",text)
    if scroll:
        text=f"scroll {'up' if scroll[2] in ('up','mela') else 'down'} in {scroll[1]}"
    drag=re.fullmatch(r"drag (?:and drop )?(?:from )?(.{1,80}?) (?:to|onto) (.{1,80}?) (?:in|on) "
                      +APP+r"(?: and verify (.{1,70}?) appears)?",text)
    if drag and not any(re.fullmatch(r"\d{1,5}(?:,\s*| )\d{1,5}",s) for s in drag.groups()[:2]):
        if " and verify " in drag[3] or not all(s.strip() for s in drag.groups()[:2]):
            return
        return drag[3],"label_drag",(drag[1].strip(),drag[2].strip(),drag[4] or "")
    named = re.fullmatch(
        r"((?:double|right)[ -]click(?: on)?|mouse click|click with (?:the )?mouse on|hover(?: over)?|move (?:the )?(?:mouse|cursor) to) "
        r"(.{1,80}?) (?:in|on) "+APP+r"(?: and verify (.{1,70}?) appears)?",text)
    if named and not re.fullmatch(r"(?:at )?\d{1,5}(?:,\s*| )\d{1,5}",named[2]):
        label=named[2].strip()
        if " and verify " in named[3] or not label:
            return
        verb="label" if "click" in named[1] else "hover"
        if named[1].startswith(("right","double")):
            verb="label_"+named[1].replace("-"," ").split()[0]
        return named[3],verb,(label,named[4] or "")
    match = re.fullmatch(r"(.+?) (?:in|on) " + APP, text)
    if not match:
        return
    command, app = match.groups()
    point = r"(\d{1,5})(?:,\s*| )(\d{1,5})"
    move = re.fullmatch(r"(move (?:the )?(?:mouse|cursor)|(?:mouse )?click|double[ -]click|right[ -]click)(?: at| to)? " + point, command)
    if move:
        verb = move[1].replace("-", " ").replace("mouse click","click")
        return app, "move" if verb.startswith("move") else verb, [(int(move[2]), int(move[3]))]
    drag = re.fullmatch(r"drag(?: the mouse)?(?: from)? " + point + " to " + point, command)
    if drag:
        return app, "drag", [(int(drag[1]),int(drag[2])), (int(drag[3]),int(drag[4]))]
    wheel = re.fullmatch(r"scroll (up|down)(?: ([1-9]|10)(?: steps?)?)?", command)
    if wheel:
        return app, "scroll", (1 if wheel[1]=="up" else -1) * int(wheel[2] or 3)


# One-use continuation handles keep window identifiers out of the browser.
_pending = {}


def clear_pending():
    _pending.clear()


def ask(request, targets=(), profiles=None, labels=(), slot=0, *, interrupted="",stamp=""):
    from uuid import uuid4
    import win32gui
    import psutil
    now=time.monotonic()
    for key in list(_pending):
        if _pending[key][0]<now or len(_pending)>=16:
            del _pending[key]
    options=[(t,psutil.Process(t.pid).create_time(),win32gui.GetWindowText(t.hwnd)) for t in targets[:10]]
    token="mouse-"+uuid4().hex
    _pending[token]=(now+(45 if interrupted or stamp else 120),request,options,profiles,labels,slot,interrupted,stamp)
    if interrupted:
        reply=interrupted+" Say continue to try again, or cancel."
        return {"kind":"system","reply":reply,"choice":token,"choices":["Continue"],
                "spoken_summary":reply}
    if stamp:
        reply="I see the same label more than once. No click sent. Which position should I use?"
    elif labels:
        role=("drop target" if slot else "item to drag") if request[1]=="label_drag" else "control"
        reply=f"I couldn't find that exact {role}. Which one did you mean?\n"+"\n".join(
            f"{i}. {label}" for i,label in enumerate(labels,1))
    elif profiles:
        reply="Which Chrome profile should I open for this mouse action?\n"+"\n".join(
            f"{i}. {name}" for i,(_,name) in enumerate(profiles,1))
    elif options:
        reply="Which window should I use?\n"+"\n".join(f"{i}. {name[:80]}" for i,(_,_,name) in enumerate(options,1))
    else:
        reply="Which open app should I use for this mouse action?"
    choices=list(labels) if labels else ([name for _,name in profiles] if profiles else
                                         [title[:80] for _,_,title in options])
    if options and not labels and not profiles and len(set(choices))!=len(choices):
        choices=[f"{name[:65]} (window {t.hwnd})" for t,_,name in options]
        reply="Which window should I use?\n"+"\n".join(f"{i}. {name}" for i,name in enumerate(choices,1))
    if request[1]=="keys":
        reply=reply.replace("mouse action","keyboard action")
    spoken=reply.splitlines()[0]
    if labels:
        spoken+=" "+" ".join(f"{i}. {label}." for i,label in enumerate(labels,1))
    elif choices:
        spoken+=f" Say a number from one to {len(choices)}."
    return {"kind":"system","reply":reply,"choice":token,"choices":choices,"spoken_summary":spoken}


def choice_number(name, choices):
    """Accept a spoken ordinal or a unique exact label."""
    value=re.sub(r"^(?:(?:please|open|use|choose|select|the|option|window|number|click) )+", "", name.casefold())
    value=re.sub(r"(?: (?:window|option|please|pannu|pannunga))+$", "", value).removesuffix(" one")
    words=("one first 1st onnu mudhal", "two second 2nd rendu rendavathu",
           "three third 3rd moonu", "four fourth 4th", "five fifth 5th",
           "six sixth 6th", "seven seventh 7th", "eight eighth 8th",
           "nine ninth 9th", "ten tenth 10th")
    if re.fullmatch(r"\d{1,2}", value):
        return int(value)
    for index,names in enumerate(words,1):
        if value in names.split():
            return index
    exact=[i for i,title in enumerate(choices,1) if title.casefold()==name.casefold()]
    return exact[0] if len(exact)==1 else 0


def position_name(text):
    name=text.strip().rstrip(".!?").casefold()
    name=re.sub(r"^(?:the |choose |use )+","",name).removesuffix(" one")
    directions={"மேலே":"top","கீழே":"bottom","mela":"top","keela":"bottom","keezha":"bottom",
                "இடது":"left","வலது":"right","upper":"top","lower":"bottom"}
    return " ".join(directions.get(word,word) for word in name.removesuffix(" side").replace("-"," ").split())


def resume(token, text, stop, confirm):
    import win32gui
    import psutil
    import sqlite3
    saved=_pending.pop(token,None)
    if not saved or time.monotonic()>saved[0]:
        return "That mouse request expired. Please repeat the gesture."
    _,request,options,profiles,labels,slot,interrupted,stamp=saved
    name=text.strip().rstrip(".!?")
    if name.casefold() in ("cancel","stop","never mind","no"):
        return "Cancelled. No gesture sent."
    if interrupted:
        if name.casefold() not in {"1","one","continue","try again","retry","go ahead","thodaru","தொடரு"}:
            return "I cancelled the paused action. Nothing was sent."
        target,born,title=options[0]
        from backend.desktop_context import target_for
        stop()
        if (target_for(target.hwnd)!=target or psutil.Process(target.pid).create_time()!=born
                or win32gui.GetWindowText(target.hwnd)!=title):
            return "The window changed while paused. Nothing was sent."
        # Resolve the label again, including the normal approval and input checks.
        return operate(request,stop,confirm,target)
    if labels:
        if stamp:
            name=position_name(name)
        n=choice_number(name,labels)
        target,born,title=options[0]
        if psutil.Process(target.pid).create_time()!=born or win32gui.GetWindowText(target.hwnd)!=title:
            return "The app changed while you were choosing. No gesture sent."
        if not 1<=n<=len(labels):
            return ask(request,[target],labels=labels,slot=slot,stamp=stamp)
        if stamp:
            return operate(request,stop,confirm,target,spatial={"name":labels[n-1],"stamp":stamp})
        app,verb,args=request
        updated=list(args)
        updated[slot]=labels[n-1]
        return operate((app,verb,tuple(updated)),stop,confirm,target)
    if profiles:
        from backend import browser_choice
        try:
            if browser_choice.profiles()!=profiles:
                return "Chrome profiles changed. Please repeat the request to see the current choices."
            choice=browser_choice.resolve(name,True,snapshot=profiles)
        except (OSError,KeyError,TypeError,ValueError,AttributeError,sqlite3.Error):
            return "I couldn't check the Chrome profile list. Nothing opened."
        if not choice or "folder" not in choice:
            return ask(request,profiles=profiles)
        return operate(request,stop,confirm,profile=choice["folder"])
    if not options:
        if not re.fullmatch(APP,name):
            return "Please repeat the command with an app name."
        return operate((name,*request[1:]),stop,confirm)
    n=choice_number(name,[title for _,_,title in options])
    if not 1<=n<=len(options):
        for target,born,title in options:
            if psutil.Process(target.pid).create_time()!=born or win32gui.GetWindowText(target.hwnd)!=title:
                return "The window list changed. No gesture sent."
        return ask(request,[target for target,_,_ in options])
    target,born,title=options[n-1]
    if psutil.Process(target.pid).create_time()!=born or win32gui.GetWindowText(target.hwnd)!=title:
        return "The selected window changed. Please repeat the gesture."
    return operate(request,stop,confirm,target)


def suggest_controls(request,target,window,nearby,stop,worker,slot=0):
    """Rank possible controls only for clarification. Never act on a fuzzy match."""
    import psutil
    from backend.app_work import SENSITIVE
    from backend.desktop_context import target_for
    label,expected=request[2][slot],request[2][-1]
    stop()
    ok,items=worker(dict(window,verb="alternatives",label=label,expected=expected),stop)
    if not ok or target_for(target.hwnd)!=target or psutil.Process(target.pid).create_time()!=window["born"]:
        return "I couldn't recheck that window. No gesture sent."
    choices=rank_controls(label,expected,items,nearby,SENSITIVE)
    if request[1]=="label_drag":
        choices=[item for item in choices if item.casefold()!=request[2][1-slot].casefold()]
    if not choices:
        return "No exact or similar visible control found. No gesture sent."
    return ask(request,[target],labels=choices,slot=slot)


def rank_controls(label,expected,items,nearby,sensitive):
    from collections import Counter
    from difflib import SequenceMatcher
    wanted=label.casefold()
    counts=Counter(x.casefold() for x in items)
    if wanted in counts or expected and expected.casefold() in counts:
        return []
    ranked={}
    for item in items+nearby:
        value=item.casefold()
        if (counts[value]>1 or sensitive.search(item) or not item.isprintable()
                or not 2<=len(item)<=80 or re.search(r"@|https?://|\d{5}",value)):
            continue
        score=SequenceMatcher(None,wanted,value).ratio()
        if len(wanted)>=3 and wanted in value.split():
            score=max(score,.75)
        if score>=.62:
            ranked.setdefault(value,(score,item))
    return [item for _,item in sorted(ranked.values(),reverse=True)[:3]]


def locate_control(window, label, expected, stop, worker, screen_to_client, size, spatial=None):
    """Prefer accessibility. Only missing controls may fall back to an image."""
    data=dict(window,verb="locate",label=label,expected=expected)
    accessible, result=worker(data,stop)
    if spatial:
        if accessible or result!="no_accessible_target":
            return False,"The available controls changed. No gesture sent."
        data["spatial"]=spatial
    if not accessible and result!="no_accessible_target":
        return False,result
    if accessible:
        point=screen_to_client(window["hwnd"],tuple(result))
        if not expected:
            return True,point
    # A verified gesture needs a before-image, even if UI Automation found its target.
    stop()
    ok, position=worker(dict(data,visual=True,alternatives=not accessible,allow_positions=not accessible),stop)
    if not ok:
        return False,position
    visual=tuple(round(fraction*length) for fraction,length in zip(position,size))
    if accessible:
        if any(abs(a-b)>24 for a,b in zip(visual,point)):
            return False,"The app and the visible label disagree on the position. No gesture sent."
        return True,point
    return True,visual


AUTO_OPEN = {"paint","calculator","notepad","chrome","edge","file explorer"}


def open_target(request, stop, profile=None):
    """Recover a request for a closed app without guessing an account or replaying a click."""
    from backend import browser_choice, presence, app_work
    app=request[0]
    if app not in AUTO_OPEN:
        return "This app must already be open."
    if app=="chrome":
        try:
            profiles=browser_choice.profiles()
        except (OSError,KeyError,TypeError,ValueError,AttributeError):
            return "I couldn't read the Chrome profile list. No gesture sent."
        if not profiles:
            return "Complete Chrome setup first. No gesture sent."
        if profile is None and len(profiles)>1:
            return ask(request,profiles=profiles)
        if profile is None:
            profile=profiles[0][0]
        if profile not in {entry[0] for entry in profiles}:
            return "The Chrome profile changed. No gesture sent."
    stop()
    before={t.hwnd for t in app_work.find_windows(app)}
    if before:
        return "The window list changed while choosing the app. No gesture sent."
    opened = presence.launch(app,profile)
    if not opened:
        return "I couldn't verify a new window. No gesture sent."
    stop()
    targets=[t for t in app_work.find_windows(app) if t.hwnd not in before]
    if profile and type(opened) is int:
        targets = [t for t in targets if t.hwnd == opened]
    if not targets:
        return "The app opened but its window is unavailable. No gesture sent."
    if profile and len(targets)==1:
        import sqlite3
        try:
            browser_choice.preference(profile)
        except sqlite3.Error:
            pass
    return targets


def operate(request, stop, confirm, selected=None, profile=None, *, spatial=None):
    if request[1]=="guided":
        from backend.guided_input import choose
        return choose(request[2],stop,confirm,selected)
    import win32gui as gui
    import win32api as api
    import win32con as con
    import win32process
    import psutil
    from backend.app_work import find_windows, SENSITIVE
    from backend.desktop_context import target_for
    from backend.app_controls import request_worker
    app, verb, arg = request
    stop()
    if app in EXCLUDED:
        return "This application requires manual control."
    if verb in NAMED and any(SENSITIVE.search(x) for x in arg):
        return "Please use manual control for sensitive fields."
    targets = find_windows(app)
    if selected:
        targets=[t for t in targets if t==selected]
        if not targets:
            return "The selected window disappeared. No gesture sent."
    if profile and targets:
        return "A Chrome window opened while you were choosing. No gesture sent."
    if not targets and (verb in NAMED or verb in {"scroll","keys"}):
        if app not in AUTO_OPEN:
            result=ask(request)
            result["reply"]=result["spoken_summary"]=f"I couldn't locate {app}. Which open app should I use instead?"
            return result
        targets=open_target(request,stop,profile)
        if not isinstance(targets,list):
            return targets
    targets=[t for t in targets if t.exe not in EXCLUDED and target_for(t.hwnd,True)==t]
    if not targets:
        return f"I couldn't find an available {app} window. No gesture sent."
    if len(targets)>1:
        return ask(request,targets)
    target = targets[0]
    hwnd = target.hwnd
    if gui.IsIconic(hwnd):
        if verb not in NAMED and verb not in {"scroll","keys"}:
            return "Restore the app first so you can check the coordinates. No gesture sent."
        stop()
        if target_for(hwnd,True)!=target:
            return "The minimized window changed. No gesture sent."
        gui.ShowWindow(hwnd,con.SW_RESTORE)
        time.sleep(.15)
    if target.exe in EXCLUDED or target_for(hwnd)!=target or not gui.IsWindowEnabled(hwnd):
        return "That window is unavailable for mouse control."
    born = psutil.Process(target.pid).create_time()
    title = gui.GetWindowText(hwnd) if verb in NAMED or verb in {"keys","scroll"} else ""
    def pause(reason):
        if spatial:
            return reason+" Please repeat the request to check the positions again."
        if (target_for(hwnd)!=target or psutil.Process(target.pid).create_time()!=born
                or gui.GetWindowText(hwnd)!=title or SENSITIVE.search(title)):
            return "The window changed or needs manual control. Nothing was sent."
        return ask(request,[target],interrupted=reason)
    if verb=="keys":
        from backend import live_keyboard
        # Do not retain typed content, clipboard commands or partially sent sequences.
        retry=pause if len(arg)==1 and arg[0] not in live_keyboard.EDIT else None
        return live_keyboard.operate(target,born,arg,stop,confirm,on_unfocused=retry)
    rect = gui.GetClientRect(hwnd)
    w,h = rect[2:]
    named=verb in NAMED
    expected=""
    if named:
        label,expected=arg[0],arg[-1]
        if verb=="label_drag" and label.casefold()==arg[1].casefold():
            return "Choose two different visible labels. No drag sent."
    if not named and verb!="scroll" and any(not (0<=x<w and 0<=y<h) for x,y in arg):
        return f"Choose a point inside the {w} by {h} app area, measured from the top left."
    if verb not in {"move","scroll","hover"}:
        description=f"Mouse {verb} {arg}"
        if named:
            description=f"{NAMED[verb].capitalize()} “{label}”"
            if spatial:
                description+=f" at the {spatial['name'].lower()} position"
            if verb=="label_drag":
                description+=f" onto “{arg[1]}”"
            if expected:
                description+=f" and verify “{expected}” appears"
            description+=" using Windows controls or local text recognition"
        if not confirm("the local dashboard", f"{description} in {app} ({target.exe}.exe, PID {target.pid})? This can change the app or submit information."):
            return "The PC owner declined the gesture."
    stop()
    if target_for(hwnd)!=target or psutil.Process(target.pid).create_time()!=born:
        return "The window changed. Nothing sent."
    from backend.desktop_context import focus_for_input
    def valid():
        return (target_for(hwnd)==target and psutil.Process(target.pid).create_time()==born
                and gui.IsWindowEnabled(hwnd) and (not title or gui.GetWindowText(hwnd)==title))
    if not focus_for_input(hwnd,valid,stop):
        if named or verb=="scroll":
            return pause(f"Bring {app} to the front. No gesture was sent.")
        return "Bring that window to the front and repeat the command."
    from backend.computer.native_pointer import click_once
    input_stamp=api.GetLastInputInfo()
    window=dict(hwnd=hwnd,pid=target.pid,born=born)
    origin=gui.ClientToScreen(hwnd,(0,0))
    if verb=="label_drag":
        ok, pair=request_worker(dict(window,visual=True,verb="locate",label=label,
                                     destination=arg[1],expected=expected,alternatives=True),stop)
        if not ok:
            if isinstance(pair,dict) and "nearby" in pair:
                return suggest_controls(request,target,window,pair["nearby"],stop,request_worker,pair["slot"])
            return pair
        arg=[(round(x*w),round(y*h)) for x,y in pair]
    elif named:
        ok, point=locate_control(window,label,expected,stop,request_worker,gui.ScreenToClient,(w,h),spatial)
        if not ok:
            if isinstance(point,dict) and "positions" in point:
                if not valid() or SENSITIVE.search(title):
                    return "The window changed or needs manual control. Nothing was sent."
                return ask(request,[target],labels=point["positions"],stamp=point["stamp"])
            if isinstance(point,dict) and "nearby" in point:
                return suggest_controls(request,target,window,point["nearby"],stop,request_worker)
            return point
        arg=[point]
    if named and api.GetLastInputInfo()!=input_stamp:
        return pause("I noticed input while locating the control. I stopped before moving the mouse.")
    gesture=verb
    verb=NAMED.get(verb,verb)
    points = [(w//2,h//2)] if verb=="scroll" else arg
    if verb=="drag":
        (x,y),(a,b)=points
        points=[(round(x+(a-x)*i/30),round(y+(b-y)*i/30)) for i in range(31)]
    def guard(point, holding=False):
        stop()
        child = gui.WindowFromPoint(point)
        if (not child or (child!=hwnd and not gui.IsChild(hwnd,child)) or
            win32process.GetWindowThreadProcessId(child)[1]!=target.pid or
            not gui.IsWindowEnabled(child) or gui.GetForegroundWindow()!=hwnd or
            target_for(hwnd)!=target or gui.GetClientRect(hwnd)!=rect or gui.ClientToScreen(hwnd,(0,0))!=origin or
            not (0<=point[0]-origin[0]<w and 0<=point[1]-origin[1]<h) or
            any(api.GetAsyncKeyState(k)&0x8000 for k in [27,16,17,18,91,92,2,4]+([] if holding else [1]))):
            raise InterruptedError()
    def mouse(flag, delta=0):
        api.mouse_event(flag,0,0,delta,0)
    release = None
    try:
        if verb=="drag":
            # Check the entire path before pressing, then check again as we move.
            for p in points:
                guard(gui.ClientToScreen(hwnd,p))
        previous=None
        for i,p in enumerate(points):
            point=gui.ClientToScreen(hwnd,p)
            guard(point,release is not None)
            if not i and named and api.GetLastInputInfo()!=input_stamp:
                return pause("I noticed input before moving the mouse. Nothing was sent.")
            if previous and gui.GetCursorPos()!=previous:
                raise InterruptedError()
            api.SetCursorPos(point)
            previous=point
            time.sleep(.012)
            guard(point,release is not None)
            if gui.GetCursorPos()!=point:
                raise InterruptedError()
            if verb=="scroll":
                mouse(con.MOUSEEVENTF_WHEEL,120*arg)
            elif verb=="drag" and i==0:
                release=con.MOUSEEVENTF_LEFTUP
                mouse(con.MOUSEEVENTF_LEFTDOWN)
            elif verb not in {"drag","move","hover"}:
                right=verb=="right click"
                for n in range(2 if verb=="double click" else 1):
                    if n:
                        time.sleep(.07)
                        guard(point)
                        if gui.GetCursorPos()!=point:
                            raise InterruptedError()
                    click_once(con.MOUSEEVENTF_RIGHTDOWN if right else con.MOUSEEVENTF_LEFTDOWN,
                               con.MOUSEEVENTF_RIGHTUP if right else con.MOUSEEVENTF_LEFTUP)
    except InterruptedError:
        return "Mouse control interrupted. Check the app before retrying."
    finally:
        if release is not None:
            mouse(release)
    if expected:
        stop()
        time.sleep(.2)
        ok,_=request_worker(dict(window,visual=True,after_pointer=True,verb="verify_text",label=expected,expected=""),stop)
        if ok:
            return {"kind":"system","reply":f"Verified “{expected}” appeared in {app}.",
                    "verified":True,"gesture":gesture}
        return f"Sent a mouse gesture to {app}, but I couldn't verify “{expected}”. I didn't repeat the gesture."
    if verb=="hover":
        return f"Moved the pointer over “{label}” in {app}."
    return f"Moved the pointer in {app}." if verb=="move" else f"Sent a mouse {'click' if verb=='label' else verb} to {app}. I haven't verified the app's response."

