"""Small, typed plans for direct input. A choice resumes a bound target, never a title search."""
from dataclasses import dataclass,replace
import re
import time

from backend.task_intent import LEAD,strip_draft_constraints


def field_value(raw,limit=400):
    """Separate literal field data from changes of target and extra instructions."""
    value=strip_draft_constraints(raw.strip())
    value=re.sub(r"\s+instead[.!?]*$","",value,flags=re.I)
    literal=re.fullmatch(r'"([^"]+)"|“([^“”]+)”',value)
    if literal:
        value=next(part for part in literal.groups() if part is not None)
    elif (re.fullmatch(r"(?:it|this|that|them|those|these|(?:my|your|our|his|her|their) .+|(?:the )?(?:same|previous|last|other|above|highlighted|selected|copied)(?: .+)?|(?:that|this|the) (?:name|address|text|number|value|answer|one|thing|result|code|email|word|message|data))[.!?]*",value,re.I)
          or re.search(r'["“”]|\b(?:in|on|into|using|via|from|inside|and|then|unless|after|before|except|if|instead|without|don[’\x27]t|do not|never|there|here)\b',value,re.I)
          or re.search(r"\b(?:field|textbox|keyboard|mouse|clipboard|cursor|notepad|calculator|browser|window|button|tab|select|click|submit|press|launch|delete|paste|replace|cancel)\b",value,re.I)
          or re.match(r"(?:the |my |your )?(?:first|second|last|previous|same|other|next|highlighted|selected|current|different) (?:one|value|box|option)\b",value,re.I)):
        return None
    return value if value.strip() and value.isprintable() and len(value)<=limit else None


def changes_destination(command,person):
    """Only a recognized, explicit task can supersede a suggested field."""
    from backend import calculator_action,task_intent
    if re.match(r'^use\s+["“]',command,re.I):
        return False
    if parse(command,person):
        return True
    if not re.match(r"use\s",command,re.I):
        return False
    return bool(calculator_action.parse(command) or task_intent.parse(command))


def field_answer(command):
    """A bare confirmation only identifies the field. Entry needs an explicit value."""
    if re.fullmatch(r"(?:yes(?: please)?|ok(?:ay)?|sure|show me|point it out|highlight it|aama|seri)[.!?]*",command,re.I):
        return ""
    match=re.fullmatch(r"(?:fill(?: it| that| this| the field)? (?:with|as)|use|put|enter|type)(?: exactly)?(?:\s*:\s*| )(.+)",command,re.I)
    if match:
        return field_value(match[1],160)


@dataclass(frozen=True)
class InputPlan:
    app: str
    kind: str
    label: str=""
    value: str=""
    title: str=""
    person: str="man"
    guide: bool=False
    role: str=""
    runtime: tuple=()
    prior: str=""
    context_key: str=""
    focused: bool=False
    expected: str=""
    bound_window: object=None
    redirect: bool=False


def parse(text,person="man"):
    line=LEAD.sub("",text.strip(),count=1)
    point=r"(?:point (?:to|at|out)|highlight|mark|show me|indicate|draw an arrow to)"
    # A visual guide can explicitly forbid interaction. Never drop this
    # constraint for a request whose resulting plan could send input.
    guide_only=re.search(r"(?:[.,;]?\s+)(?:(?:and )?(?:don['’]t|do not) click|without clicking)(?: (?:it|anything))?[.!?]*$",line,re.I)
    if guide_only:
        prefix=line[:guide_only.start()]
        if re.search(r"\bclick(?:ing)?\b",prefix,re.I):
            return
        guide=parse(prefix,person)
        if not guide or guide.kind not in ("point","point_control") or guide.value:
            return
        return guide
    if not re.search(r"\b(type|enter|write|insert|put|fill|set)\b",line,re.I):
        line=line.rstrip(".!?")
    if re.search(r"\b(?:unless|if|except|before|without permission|don't click|do not click)\b",line,re.I):
        return
    calc=r"(?:the )?(?:windows )?(?:calculator|calc)(?: app)?"
    m=re.fullmatch(r"(?:use (?:the )?keyboard (?:in|on) "+calc+r" to (?:type|enter|input|calculate)|"
                   r"(?:type|enter|key in)) ([\d +*/.×÷-]{1,70}=)(?: (?:into|in|on) "+calc+r")?[.!?]?",line,re.I)
    if m and re.search(r"\b(?:calculator|calc)\b",line,re.I):
        return InputPlan("calculator","math",value=m[1].replace("×","*").replace("÷","/"),person=person)
    m=re.fullmatch(r"(?:press|hit|tap) (?:the )?([0-9])(?: key)? (?:in|on|inside) "+calc+r"[.!?]?",line,re.I)
    if m:
        return InputPlan("calculator","digit",value=m[1],person=person)
    app=r"(?P<app>[\w][\w .+-]{0,38}?)(?: window)?(?: (?:named|called|titled) [“\u0022]?(?P<title>[^”\u0022]{1,80}?)[”\u0022]?)?"
    field=r"(?:the )?(?:(?P<label>[\w .'-]{1,60}?) )?(?:field|(?:text ?)?box|input|editor|edit(?:ing)? area|document)"
    lead=r"(?:(?:use (?:the |your )?(?:mouse|pointer) to )?(?:click|focus|select)(?: on| inside| in)?|put the cursor in)"
    fill=r"(?:fill(?: in| out)?|set)"
    value=r"(?P<entry>[^\r\n]{1,400}?)"
    place=r"(?:in|on|inside)"
    # Keep field, window and value separate. Never feed literal data back
    # through the action parser, even when it contains another command.
    for pattern in (
        rf"{fill} {field} {place} {app} (?:with|to|as) {value}",
        rf"{place} {app},? {fill} {field} (?:with|to|as) {value}",
        rf"{fill} {field} (?:with|to|as) {value} {place} {app}",
        rf"(?:put|place) {value} (?:in|into) {field} {place} {app}",
        rf"{place} {app},? (?:put|type|enter|place) {value} (?:in|into) {field}",
    ):
        entry=re.fullmatch(pattern+r"(?:[.,;]? (?:and )?(?:don't|do not) (?:submit|save|press enter))?[.!?]?",line,re.I)
        if not entry:
            continue
        name=entry["app"].strip().lower()
        label=(entry["label"] or "").strip()
        literal=field_value(entry["entry"])
        if (not label or not literal or
                re.search(r"\b(?:and|then|or|with|to|named|called|titled|from|for|except|unless|without)\b",name) or
                re.search(r"\b(?:then|or|click|press|submit|send|save|delete|afterwards)\b",label,re.I)):
            return
        return InputPlan(name,"field",label,literal,entry["title"] or "",person,True)
    # Resolve target-first and value-first descriptions to the same plan.
    typed=re.fullmatch(rf"(?:enter|type|write|insert)(?: exactly)?[: ]+(.{{1,400}}?) (?:in|into) {field} (?:in|on|inside) {app}",line,re.I)
    if typed and typed["label"]:
        target=typed["app"]+(' named "'+typed["title"]+'"' if typed["title"] else "")
        line=f'click the {typed["label"]} field in {target} then type '+typed[1]
    type_part=r"(?:,? (?:and then|and|then) (?:use (?:the )?keyboard to )?(?:type|enter|insert|write)(?: exactly)?(?:\s*:\s?| )([^\r\n]{1,400}))?"
    for pattern in [rf"(?P<verb>{point}|{lead}) {field} (?:in|on|inside) {app}",
                    rf"(?:in|inside|on) {app},? (?P<verb>{point}|{lead}) {field}",
                    rf"(?P<verb>{lead}) (?:in|inside|into) (?:the )?{app}"]:
        match=re.fullmatch(pattern+type_part,line,re.I)
        if not match:
            continue
        group=match.groupdict()
        name=group["app"].strip().lower()
        if "label" not in group and re.search(r"\b(?:field|(?:text ?)?box|input)$",name):
            continue
        if re.search(r"\b(?:and|then|or|in|with|to|named|called|titled|from|for|key)\b",name):
            continue
        value=match.groups()[-1] or ""
        if value:
            value=field_value(value)
            if value is None:
                return
        pointing=bool(re.fullmatch(point,group["verb"],re.I))
        if pointing and value:
            return
        return InputPlan(name,"point" if pointing else "field",group.get("label") or "",value,group.get("title") or "",person,pointing or bool(group.get("label")))
    # Parse the expected UI change separately so it cannot become a window
    # name. Never turn an additional action into a verification target.
    expected=""
    check=re.search(r",? (?:and then|then|and) (?:verify|check for|confirm that) (.{1,90}?)(?: appears| is visible)?[.!?]*$",line,re.I)
    if check:
        expected=check[1].strip('“”" ')
        if not expected or re.search(r"\b(?:then|and|or|click|press|submit|send|delete|open|close)\b",expected,re.I):
            return
        line=line[:check.start()]
    click_verb=r"(?:(?:use (?:the |your )?(?:mouse|pointer) to |mouse )?(?:click|tap)(?: on)?)"
    prefix=re.fullmatch(rf"(?:in|inside|on) {app},? ((?:{point}|{click_verb}) .+? (?:button|checkbox|tab|control))",line,re.I)
    if prefix:
        line=prefix[3]+" in "+prefix["app"]+(' named "'+prefix["title"]+'"' if prefix["title"] else "")
    m=re.fullmatch(r"("+point+r"|"+click_verb+r") (?:the )?([\w .'-]{1,60}?) (button|checkbox|tab|control) (?:in|on) "+app+r"(,? (?:and|then|and then) click it)?",line,re.I)
    if m:
        if re.search(r"\b(?:and|then|or|verify|check)\b",m["app"],re.I):
            return
        click=re.fullmatch(click_verb,m[1],re.I) or m[6]
        if (expected and not click) or re.search(r"\b(?:and|then|or|click|press)\b",m[2],re.I):
            return
        role={"button":"ButtonControl","tab":"TabItemControl","checkbox":"CheckBoxControl","control":""}[m[3].lower()]
        return InputPlan(m["app"].lower(),"click_control" if click else "point_control",m[2],"",m["title"] or "",person,True,role,expected=expected)


def outcome(ok,text):
    return dict(kind="system",input_kind="typing",verified=ok,reply=text,private=True)


def choose(plan,stop,confirm,selected=None):
    from backend import app_work,live_pointer
    from backend.app_controls import EXCLUDED
    from backend.personal_memory import SECRET
    import win32gui as gui
    stop()
    if (app_work.control_restriction(plan.app) or app_work.SENSITIVE.search(" ".join((plan.label,plan.value,plan.title,plan.expected)))
            or plan.kind=="click_control" and re.search(r"\b(send|publish|post|pay|order|buy|purchase|submit|save|delete|remove|close|discard|reset|quit|install|uninstall|allow|confirm|approve|transfer)\b",plan.label,re.I)
            or SECRET.search(plan.value) or plan.value and not plan.value.isprintable()):
        return outcome(False,"This field or input needs manual control.")
    # Look up running windows only. Do not launch arbitrary app names.
    targets=[t for t in app_work.find_windows(plan.app,False) if t.exe not in EXCLUDED
             and not app_work.SENSITIVE.search(gui.GetWindowText(t.hwnd))]
    if selected:
        targets=[t for t in targets if t==selected]
    if plan.title:
        def title(t):
            return gui.GetWindowText(t.hwnd).casefold().lstrip("*").strip()
        wanted=plan.title.casefold()
        targets=[t for t in targets if title(t)==wanted or title(t).split(" - ")[0]==wanted]
    if not targets:
        return outcome(False,"I couldn't verify a matching open window. No input sent.")
    if len(targets)>1:
        result=live_pointer.ask((plan.app,"guided",plan),targets)
        result.update(private=True,input_kind="window")
        return result
    return execute(targets[0],plan,stop,confirm)


def wait_for(check,stop,seconds=1.4):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        stop()
        if check():
            return True
        time.sleep(.04)
    return False


def send_text(value):
    """One Unicode input batch, without changing the clipboard or submitting a form."""
    import ctypes as c
    from ctypes import wintypes as w
    from backend.computer.native_pointer import Input
    class Keyboard(c.Structure):
        _fields_=[("vk",w.WORD),("scan",w.WORD),("flags",w.DWORD),("time",w.DWORD),("extra",c.c_size_t)]
    raw=value.encode('utf-16-le')
    batch=(Input*len(raw))()
    for i in range(0,len(raw),2):
        for up in (0,1):
            batch[i+up].type=1
            event=Keyboard.from_buffer(batch[i+up].mi)
            event.scan=int.from_bytes(raw[i:i+2],"little")
            event.flags=4+2*up
    if c.windll.user32.SendInput(len(batch),batch,c.sizeof(Input))!=len(batch):
        raise InterruptedError()


def execute(target,plan,stop,confirm):
    import pythoncom
    from fastapi import HTTPException
    pythoncom.CoInitialize()
    try:
        return interact(target,plan,stop,confirm)
    except HTTPException:
        raise
    except Exception:
        return outcome(False,"I lost verification of the target. Check the window before retrying. I didn't repeat input.")
    finally:
        pythoncom.CoUninitialize()


def interact(target,plan,stop,confirm):
    from backend.presence import desktop_progress
    desktop_progress("Checking the target window")
    import uiautomation as ui
    import psutil,win32gui as gui,win32api as api,win32process,win32con as con
    from backend import calculator_action as calc,live_keyboard,field_guide,desktop_context as desktop,app_work
    from backend.computer.native_pointer import click_once
    hwnd=target.hwnd
    root=gui.GetAncestor(hwnd,2)
    title=gui.GetWindowText(hwnd)
    born=psutil.Process(target.pid).create_time()
    bound=plan.bound_window
    if bound is not None and (target,born,title)!=(bound.target,bound.born,bound.title):
        return outcome(False,"The earlier window changed before input. Nothing sent.")
    def same():
        stop()
        return (desktop.target_for(hwnd,True)==target and gui.GetAncestor(hwnd,2)==root
                and gui.IsWindowEnabled(hwnd) and psutil.Process(target.pid).create_time()==born
                and gui.GetWindowText(hwnd)==title and not app_work.SENSITIVE.search(title))
    if not same():
        return outcome(False,"The selected window changed. No input sent.")
    pointing=plan.kind.startswith("point")
    if not pointing:
        label="Use mouse or keyboard in "+plan.app+" ("+title[:90]+")"
        if plan.label:
            label+=(" in the previously focused field “" if plan.focused else " to click “")+plan.label+"”"
        if plan.value:
            label+=" to enter “"+plan.value+"”"
        if plan.expected:
            label+=" and check for “"+plan.expected+"”"
        if not confirm("the local dashboard",label):
            return outcome(False,"Input declined.")
    if not same():
        return outcome(False,"The selected window changed. No input sent.")
    if gui.IsIconic(root):
        gui.ShowWindow(root,con.SW_RESTORE)
        if not wait_for(lambda:not gui.IsIconic(root) and same(),stop):
            return outcome(False,"I couldn't verify the restored window.")
    if not desktop.focus_for_input(root,same,stop):
        return outcome(False,"I couldn't safely focus that window. Nothing was sent.")
    stamp=api.GetLastInputInfo()
    def ready():
        return (same() and gui.GetForegroundWindow()==root and api.GetLastInputInfo()==stamp
                and not any(api.GetAsyncKeyState(k)&0x8000 for k in (1,2,4,16,17,18,27,91,92)))
    app=ui.ControlFromHandle(hwnd)
    if plan.kind in ("math","digit"):
        controls={c.AutomationId:c for c,d in ui.WalkControl(app,maxDepth=14) if c.ProcessId==target.pid and c.AutomationId}
        display=controls.get("CalculatorResults")
        expression=controls.get("CalculatorExpression")
        if not display or not expression or "equalButton" not in controls or calc.observe(display.Name)!=0 or expression.Name.strip() not in ("","Expression is"):
            return outcome(False,"Choose a blank standard Calculator. I won't clear a calculation in progress.")
        keys=plan.value
        expected=int(keys) if plan.kind=="digit" else None
        if plan.kind=="math":
            match=re.fullmatch(r"(\d{1,12}) *([-+*/]) *(\d{1,12})=",keys)
            if not match:
                return outcome(False,"Use two whole numbers and a basic operator for direct key entry.")
            keys="".join(match.groups())+"="
            try:
                expected=calc.plan(keys[:-1])[-1][-1]
            except ValueError as exc:
                return outcome(False,str(exc))
        if keys=="0":
            return outcome(False,"The display is already zero. A zero keypress cannot be verified.")
        for i,k in enumerate(keys):
            if not ready() or (not i and (calc.observe(display.Name)!=0 or expression.Name.strip() not in ("","Expression is"))):
                return outcome(False,"Focus or input changed. Stopped before the next key.")
            live_keyboard.send_chord(({"*":106,"+":107,"-":109,"/":111,"=":13}.get(k,ord(k)),))
            stamp=api.GetLastInputInfo()
            time.sleep(.035)
        def done():
            return same() and calc.observe(display.Name)==expected and (plan.kind=="digit" or expression.Name.rstrip().endswith("="))
        if wait_for(done,stop) and done():
            return outcome(True,"Verified "+str(expected)+" on the Calculator display.")
        return outcome(False,"I sent the keys once but couldn't verify the Calculator result.")
    desktop_progress("Locating the control")
    observed=observe_control(app,target.pid,plan,ready,stop)
    if observed is None:
        return outcome(False,"I couldn't identify exactly one matching visible control. Nothing clicked.")
    control,runtime,rect=observed
    if tuple(control.GetRuntimeId())!=runtime:
        return outcome(False,"The suggested field was replaced. No input sent.")
    plan=replace(plan,runtime=runtime)
    def bounds(c):
        b=c.BoundingRectangle
        return b.left,b.top,b.right,b.bottom
    identity=(control.Name,control.ControlTypeName)
    def still_unique():
        nonlocal control
        # A UIA proxy can still answer queries after the form has replaced it.
        # Re-read the live tree, never switch to a new match or retry an action.
        try:
            current=locate(ui.ControlFromHandle(hwnd),target.pid,plan,stop=stop)
        except AmbiguousControl:
            return False
        if (current is None or (current.Name,current.ControlTypeName)!=identity
                or tuple(current.GetRuntimeId())!=runtime or not ui.ControlsAreSame(current,control)):
            return False
        control=current
        return True
    def with_reference(result):
        from backend.control_context import bind
        from backend.app_continuation import Window
        try:
            if still_unique() and ready() and uncovered() and (pointing or control.HasKeyboardFocus):
                return bind(result,replace(plan,runtime=runtime,role=identity[1],prior="",focused=False),
                            Window(target,born,title))
        except (AttributeError,TypeError,OSError):
            pass
        return outcome(False,"The control changed during verification. I couldn't confirm it. No further input sent.")
    x,y,r,b=rect
    point=((x+r)//2,(y+b)//2)
    def uncovered():
        hit=gui.WindowFromPoint(point)
        return (hit and gui.GetAncestor(hit,2)==root and win32process.GetWindowThreadProcessId(hit)[1]==target.pid
                and gui.IsWindowEnabled(hit) and bounds(control)==rect and not control.IsOffscreen
                and not control.IsPassword and control.IsEnabled
                and (control.Name,control.ControlTypeName)==identity
                and (not plan.runtime or tuple(control.GetRuntimeId())==plan.runtime)
                and ui.ControlsAreSame(control,ui.ControlFromPoint(*point)))
    if r<=x or b<=y or not wait_for(lambda:ready() and uncovered(),stop,.65):
        return outcome(False,"That control isn't safely visible. Nothing clicked.")
    if plan.guide:
        desktop_progress("Highlighting the control")
        shown,avatar=field_guide.show(rect,plan.label or "Text field",plan.person=="man",lambda:ready() and uncovered(),stop,brief=not pointing)
        if pointing:
            result=outcome(shown,("The character pointed to the control." if avatar else "I highlighted the control with an arrow.") if shown else "The guide couldn't display the target.")
            return with_reference(result) if shown else result
    clicking=plan.kind=="click_control"
    toggle=clicking and control.ControlTypeName=="CheckBoxControl"
    tab=clicking and control.ControlTypeName=="TabItemControl"
    def state():
        if toggle:
            return control.GetTogglePattern().ToggleState
        if tab:
            return control.GetSelectionItemPattern().IsSelected
    before=state()
    def expected_visible():
        from backend.control_worker import visible
        expected=" ".join(plan.expected.split()).casefold()
        for i,(item,_) in enumerate(ui.WalkControl(app,maxDepth=14)):
            if i>=500:
                raise ValueError("Too many elements for a reliable comparison")
            if (item.ProcessId==target.pid and not item.IsPassword
                    and item.ControlTypeName in ("TextControl","ButtonControl","StatusBarControl")
                    and visible(item) and " ".join(item.Name.split()).casefold()==expected):
                return True
        return False
    if plan.expected and expected_visible():
        return outcome(False,"That text is already visible. I didn't click.")
    def empty():
        if clicking:
            return state()==before
        if control.ControlTypeName=="DocumentControl":
            pattern=control.GetTextPattern()
            return (pattern.DocumentRange.GetText(-1) in ("","\r","\n","\r\n")
                    and not any(selection.GetText(1) for selection in pattern.GetSelection()))
        value=control.GetValuePattern()
        return not value.IsReadOnly and value.Value==""
    if not ready() or not empty():
        return outcome(False,"The field isn't empty or focus changed. No click or typing.")
    if not wait_for(lambda:ready() and uncovered(),stop,.5):
        return outcome(False,"The target changed before the click.")
    if not plan.focused:
        desktop_progress("Checking the click target")
        if not ready() or not uncovered():
            return outcome(False,"The target moved. Nothing clicked.")
        api.SetCursorPos(point)
        time.sleep(.06)
        # Hover can reveal a status or tooltip before the button is pressed.
        # Check again, then revalidate the target after walking the UI tree.
        if plan.expected:
            if not ready() or gui.GetCursorPos()!=point:
                return outcome(False,"The pointer or focus changed. Nothing clicked.")
            if expected_visible():
                return outcome(False,"That text appeared before the click. I didn't click.")
        if not still_unique() or gui.GetCursorPos()!=point or not ready() or not uncovered() or not empty():
            return outcome(False,"The pointer or target moved. Nothing clicked.")
        stop()
        click_once(con.MOUSEEVENTF_LEFTDOWN,con.MOUSEEVENTF_LEFTUP)
        stamp=api.GetLastInputInfo()
        desktop_progress("Checking the click result")
    elif not control.HasKeyboardFocus:
        return outcome(False,"Keyboard focus moved away from the original field. Nothing typed.")
    if clicking:
        def observed(check,seconds):
            # Losing ownership ends this observation even if focus later returns.
            lost=False
            def finished():
                nonlocal lost
                if not ready():
                    lost=True
                    return True
                changed=check()
                lost=not ready()
                return lost or changed
            return wait_for(finished,stop,seconds) and not lost
        if plan.expected:
            if observed(expected_visible,3):
                return outcome(True,"Verified that “"+plan.expected+"” appeared after the click.")
            return outcome(False,"I clicked once but couldn't verify the expected text.")
        if (tab or toggle) and observed(lambda:state()!=before and (not tab or state()),1.4):
            return outcome(True,"Verified the control's changed state.")
        return outcome(False,"I sent one click. I couldn't verify its effect and didn't click again.")
    if not wait_for(lambda:control.HasKeyboardFocus and ready(),stop):
        return outcome(False,"The click was sent once. I couldn't verify focus, so I didn't type.")
    if not plan.value:
        return with_reference(outcome(True,"Verified keyboard focus in the selected field."))
    if not still_unique() or not uncovered() or not empty() or not control.HasKeyboardFocus or not ready():
        return outcome(False,"The field changed after the click. Nothing typed.")
    stop()
    send_text(plan.value)
    desktop_progress("Verifying the field text")
    def verified():
        stop()
        if (desktop.target_for(hwnd)!=target or control.IsPassword or psutil.Process(target.pid).create_time()!=born
                or control.ProcessId!=target.pid or control.IsOffscreen or not control.IsEnabled
                or plan.runtime and tuple(control.GetRuntimeId())!=plan.runtime):
            return False
        if control.ControlTypeName=="DocumentControl":
            return control.GetTextPattern().DocumentRange.GetText(-1) in (plan.value,plan.value+"\r",plan.value+"\r\n",plan.value+"\n")
        return control.GetValuePattern().Value==plan.value
    if not wait_for(verified,stop):
        return outcome(False,"I typed once but couldn't verify the field contents. I didn't repeat it.")
    # Forms can asynchronously reset or normalize the value after the first
    # accessibility event. Re-read without re-sending a single character.
    time.sleep(.18)
    if not still_unique() or not verified():
        return outcome(False,"The field changed after typing. I couldn't verify the final text and didn't retype it.")
    return outcome(True,"I verified the exact text in the selected field. I didn't press Enter or save.")


class AmbiguousControl(Exception):
    pass


def observe_control(app,pid,plan,ready,stop):
    """Wait for a unique, stable control. No input is sent during observation."""
    deadline=time.monotonic()+1.4
    identity=None
    previous=None
    while time.monotonic()<deadline:
        stop()
        if not ready():
            return None
        try:
            candidate=locate(app,pid,plan,stop=stop)
        except AmbiguousControl:
            return None
        if candidate is None:
            # Don't re-acquire a vanished control or guess an unlabeled target.
            if identity or plan.runtime or not plan.label:
                return None
        else:
            runtime=tuple(candidate.GetRuntimeId())
            now=(runtime,candidate.Name,candidate.ControlTypeName)
            if not runtime or (plan.runtime and runtime!=plan.runtime) or (identity and identity!=now):
                return None
            identity=now
            rect=candidate.BoundingRectangle
            box=rect.left,rect.top,rect.right,rect.bottom
            if previous==box and ready() and time.monotonic()<deadline:
                return candidate,runtime,box
            previous=box
        time.sleep(.055)
    return None


def locate(app,pid,plan,*,stop=None):
    from backend.app_work import SENSITIVE
    from backend.control_worker import visible
    from collections import deque
    queue=deque([(app,0)])
    hits=[]
    for index in range(500):
        if not queue:
            break
        if stop and index%20==0:
            stop()
        c,d=queue.popleft()
        if c.ProcessId!=pid or c.IsPassword or not c.IsEnabled:
            continue
        role=c.ControlTypeName
        field=role in ("EditControl","DocumentControl")
        eligible=role in ("ButtonControl","TabItemControl","CheckBoxControl") if plan.kind.endswith("_control") else field
        if eligible and (not plan.role or role==plan.role) and visible(c):
            name=" ".join(c.Name.split()).casefold()
            if not SENSITIVE.search(name) and (not plan.label or name==plan.label.casefold()):
                hits.append(c)
                if len(hits)>1 and stop:
                    raise AmbiguousControl()
        # Chrome exposes webpage buttons beneath its document node.
        # Keep editable fields opaque when resolving typing requests.
        if not field or (role=="DocumentControl" and plan.kind.endswith("_control")):
            children=c.GetChildren()
            if d>=18 and children:
                # An unvisited branch can hide another control with the same label.
                if stop:
                    raise AmbiguousControl()
                return None
            queue.extend((child,d+1) for child in children)
    if queue and stop:
        raise AmbiguousControl()
    return hits[0] if not queue and len(hits)==1 else None
