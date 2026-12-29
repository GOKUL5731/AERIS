"""Local shortcuts. Match a fixed vocabulary and bind each operation to a Windows target."""
import re
import time

ACTIONS = {
    "next field": (9,), "previous field": (16,9),
    "select all": (17,65), "find": (17,70), "new tab": (17,84),
    "next tab": (17,9), "previous tab": (17,16,9), "address bar": (17,76),
    "copy": (17,67), "paste": (17,86),
}
ALIASES = {
    "tab":"next field", "shift tab":"previous field", "ctrl a":"select all",
    "ctrl c":"copy", "ctrl v":"paste", "ctrl f":"find", "ctrl t":"new tab",
    "ctrl tab":"next tab", "ctrl shift tab":"previous tab", "ctrl l":"address bar",
    "copy selection":"copy", "copy selected text":"copy", "paste text":"paste",
    "go to next field":"next field", "go to previous field":"previous field",
    "switch to next tab":"next tab", "switch to previous tab":"previous tab",
}
BROWSER = {"new tab","next tab","previous tab","address bar"}
EDIT = {"copy","paste"}
BROWSERS = {"chrome","msedge","firefox","brave","opera","vivaldi"}


def draft_text(command):
    """Parse the payload before splitting commands. Preserve punctuation and spaces."""
    match=re.fullmatch(r"(?:(?:can|could|would) you )?(?:please )?(?:open|launch|start) "
                       r"(?:a new |the )?notepad(?: window)?[,]? (?:and then|then|and) "
                       r"(?:type|insert|write)(?: in it)?(?:\s*:\s?|\s+)(.+)",command,re.I|re.S)
    if not match:
        return None
    value=match[1]
    if value.startswith('"') and value.endswith('"'):
        return value[1:-1]
    return value


def composition(command):
    """Separate a writing brief from literal dictation before parsing desktop actions."""
    prefix=r"(?:(?:can|could|would) you )?(?:please )?"
    verb=r"(?:draft|compose|write|prepare|create)"
    kind=r"(?:(?:me )?(?:a |an )?(?:(?:short|polite|professional|friendly|formal|simple|brief|leave|thank you|meeting) ){0,3}(?:email|letter|request|message|note|invitation|agenda|checklist|outline|plan|speech|announcement|application|apology))"
    for pattern in (verb+r" ("+kind+r" .+?) in (?:a new )?notepad",
                    r"(?:open|launch|start) (?:a new )?notepad,? (?:and then|then|and) "+verb+r" ("+kind+r" .+)",
                    r"in notepad,? "+verb+r" ("+kind+r" .+)"):
        match=re.fullmatch(prefix+pattern,command.rstrip(".!?"),re.I)
        if match:
            return match[1]


def generate_draft(brief,body,stop,*,filename=None):
    import json
    from fastapi import HTTPException
    from backend import presence,live_files,notepad_file
    from backend.app_work import SENSITIVE
    from backend.personal_memory import SECRET
    if (len(brief)>900 or not brief.isprintable() or SENSITIVE.search(brief) or SECRET.search(brief)
            or re.search(r"\b(?:and|then|also)\s+(?:send|submit|save|post|publish|open|run|delete|upload)\b",brief,re.I)):
        return False,"Give me a short writing brief without sensitive details or extra actions."
    if filename is not None:
        try:
            notepad_file.destination(filename)
        except FileExistsError:
            return False,"That filename already exists. Nothing was overwritten."
        except live_files.FileIssue as exc:
            return False,str(exc)
    system=("Write a short, finished plain-text draft for the user's request. Output JSON with one draft string. "
            "Use real line breaks between paragraphs. No markdown, preface or explanation. "
            "Never add reasons for requests, promises, dates, addresses, numbers or names not supplied. "
            "If asked to reschedule, simply ask for the change with no justification. Use brackets for missing names. "
            "Do not execute actions or claim anything was sent. Keep it under 90 words. "
            "Match the requested language and tone.")
    if body.language=="tanglish":
        system+=" Unless asked otherwise, use conversational Tamil in Latin letters mixed with English."
    if body.tone!="auto":
        system+=" Prefer a "+body.tone+" tone unless otherwise specified."
    schema={"type":"object","properties":{"draft":{"type":"string","maxLength":1200}},
            "required":["draft"],"additionalProperties":False}
    checklist=bool(re.search(r"\bchecklist\b",brief,re.I))
    if checklist:
        system=system.replace("one draft string","an items array")+" Each item is one short task without bullets or numbers."
        schema={"type":"object","properties":{"items":{"type":"array","items":{"type":"string"},
                "minItems":2,"maxItems":8}},"required":["items"],"additionalProperties":False}
    stop()
    try:
        raw=presence.answer(presence.Conversation(text=brief),control_plan=(system,schema))
        data=json.loads(raw)
        if checklist:
            items=data["items"]
            if (not isinstance(items,list) or not 2<=len(items)<=8 or
                    any(not isinstance(item,str) or not item.strip() or not item.isprintable() for item in items)):
                raise ValueError("Invalid checklist")
            value="\n".join("[ ] "+item.strip() for item in items)
        else:
            value=data["draft"]
    except HTTPException as exc:
        if exc.status_code not in (429,503):
            raise
        return False,"The local writing model is unavailable. No draft was opened."
    except (ValueError,KeyError,TypeError):
        return False,"I couldn't read the local model's draft. Nothing was typed."
    if (not isinstance(value,str) or len(value)>1200 or not value.strip()
            or (not checklist and re.search(r"\b(?:due to|because|owing to|unexpected conflict)\b",value,re.I)
                and not re.search(r"\b(?:due to|because|owing to|conflict|reason|sick|fever)\b",brief,re.I))
            or set(re.findall(r"\d+",value))-set(re.findall(r"\d+",brief))):
        return False,"I couldn't verify the draft details. Nothing was typed."
    if (SENSITIVE.search(value) or SECRET.search(value)
            or any(not c.isprintable() and c not in "\r\n" for c in value)):
        return False,"I couldn't verify the generated text. Nothing saved."
    return True,value.strip()


def compose(brief,body,stop,*,filename=None):
    from backend import notepad_file
    ok,value=generate_draft(brief,body,stop,filename=filename)
    if not ok:
        return False,value
    if filename is not None:
        return notepad_file.create(filename,value.strip(),stop)
    return draft(value.strip(),stop,multiline=True)


def draft(value,stop,*,multiline=False):
    """Only write to an empty multiline editor in a newly verified Notepad window."""
    from backend import presence,live_apps
    from backend.app_work import SENSITIVE
    from backend.personal_memory import SECRET
    value=value.replace("\r\n","\n").replace("\r","\n")
    if (not value.strip() or len(value)>(1500 if multiline else 500)
            or not (value.replace("\n"," ") if multiline else value).isprintable()
            or SENSITIVE.search(value) or SECRET.search(value)):
        return False,"Use ordinary text without sensitive details. Put multiline text in double quotes."
    stop()
    before,_=presence.app_windows("notepad")
    presence.signal("execution")
    handle=presence.launch("notepad")
    if type(handle) is not int or handle in before:
        return False,"I couldn't verify a new Notepad window. No text was sent."
    stop()
    launched=live_apps.launched_result("","notepad",handle)
    if not isinstance(launched,live_apps.WindowResult) or not launched.window.current():
        return False,"The new Notepad window changed. No text was sent."
    window=launched.window
    if window.target.exe!="notepad" or window.target.hwnd!=handle:
        return False,"I couldn't verify Notepad. No text was sent."
    result=operate(window.target,window.born,("insert",value.replace("\n","\r\n")),stop,presence.confirm,blank=window)
    if result!="Verified the inserted text.":
        return False,result
    presence.signal("verification","verified")
    from backend.notepad_file import fingerprint
    from dataclasses import replace
    reply=live_apps.launched_result("I verified your text in the new Notepad window. It is unsaved.","notepad",handle)
    if isinstance(reply,live_apps.WindowResult) and reply.window.born==window.born and reply.window.target==window.target:
        reply.window=replace(reply.window,draft_digest=fingerprint(value))
    return True,reply


def insertion(text):
    """Preserve case and spaces. Never interpret the text as a shortcut sequence."""
    from backend.app_controls import APP
    text=re.sub(r"^(?:(?:hey )?(?:kai|mira|aeris)[, ]+)?(?:please )?","",text.strip(),flags=re.I)
    match=re.fullmatch(r"(?:type|insert) in "+APP+r":\s?(.+)",text,re.I|re.S)
    if match:
        app,value=match.groups()
    else:
        match=re.fullmatch(r'(?:type|insert) "([^"]+)" in '+APP,text,re.I|re.S)
        if not match:
            return
        value,app=match.groups()
    return app.lower().strip(),"keys",("insert",value)


def parse(text):
    from backend.app_controls import APP
    local=re.fullmatch(APP+r" la (.+?) (?:press )?pannu(?:nga)?",text)
    if local:
        text=f"press {local[2]} in {local[1]}"
    match=re.fullmatch(r"(.+?) (?:in|on) "+APP,text)
    if not match:
        return
    app=match[2].strip()
    if re.search(r"\b(?:then|and|verify)\b",app):
        return
    steps=[]
    for raw in re.split(r" (?:and )?then | and (?=copy$)",match[1]):
        value=re.sub(r"^(?:press |hit |use shortcut )","",raw)
        value=re.sub(r"\s*(?:\+| plus )\s*"," ",value.replace("control ","ctrl ").replace("control+","ctrl+"))
        action=ALIASES.get(value,value)
        if action not in ACTIONS:
            return
        steps.append(action)
    if len(steps)<=5:
        return app,"keys",tuple(steps)


def operate(target, born, actions, stop, confirm, *, on_unfocused=None,blank=None):
    import ctypes as ct
    from ctypes import wintypes as w
    import win32api as api
    import win32gui as gui
    import win32con as con
    import win32clipboard as clipboard
    import win32process
    import psutil
    from backend.app_work import SENSITIVE
    from backend.desktop_context import target_for
    from backend.app_controls import EXCLUDED
    hwnd=target.hwnd
    user=ct.windll.user32
    if target.exe in EXCLUDED or target.exe in {"wt","wezterm-gui","mintty","putty","alacritty","windowsterminal"}:
        return "This application requires manual control."
    value=None
    if actions[0]=="insert":
        value=actions[1]
        actions=("insert",)
        checked=value.replace("\r\n","\n") if blank is not None else value
        if (not (checked.replace("\n"," ") if blank is not None else checked).isprintable()
                or len(checked)>(1500 if blank is not None else 500) or SENSITIVE.search(value)):
            return "Use one line of up to 500 printable characters without sensitive information."
    if any(action in BROWSER for action in actions) and target.exe not in BROWSERS:
        return "Use browser shortcuts in a supported browser."
    title=gui.GetWindowText(hwnd)
    if SENSITIVE.search(title):
        return "Use manual control for a sensitive window."
    thread,_=win32process.GetWindowThreadProcessId(hwnd)

    class Info(ct.Structure):
        _fields_=[("size",w.DWORD),("flags",w.DWORD),("active",w.HWND),("focus",w.HWND),
                  ("capture",w.HWND),("menu",w.HWND),("move",w.HWND),("caret",w.HWND),("rect",w.RECT)]

    def valid():
        return (target_for(hwnd)==target and psutil.Process(target.pid).create_time()==born
                and gui.IsWindowEnabled(hwnd) and not SENSITIVE.search(gui.GetWindowText(hwnd)))

    def activate():
        from backend.desktop_context import focus_for_input
        return focus_for_input(hwnd,valid,stop)

    def focus():
        stop()
        info=Info()
        info.size=ct.sizeof(info)
        if (not valid() or gui.GetForegroundWindow()!=hwnd or
            not user.GetGUIThreadInfo(thread,ct.byref(info)) or info.active!=hwnd or info.capture
            or info.flags & 30 or not info.focus or not gui.IsWindowEnabled(info.focus)
            or not gui.IsWindowVisible(info.focus)
            or (info.focus!=hwnd and not gui.IsChild(hwnd,info.focus))
            or win32process.GetWindowThreadProcessId(info.focus)[1]!=target.pid
            or any(api.GetAsyncKeyState(k)&0x8000 for k in (1,2,4,16,17,18,27,91,92))):
            raise InterruptedError()
        return info.focus

    def message(control, code, value=0, extra=0):
        result=ct.c_size_t()
        if not user.SendMessageTimeoutW(w.HWND(control),code,w.WPARAM(value),w.LPARAM(extra),
                                        2,500,ct.byref(result)):
            raise InterruptedError()
        return result.value

    def editor(control):
        name=gui.GetClassName(control).lower()
        if name not in {"edit","richedit20w","richedit50w","richeditd2dpt"}:
            return False
        return not (gui.GetWindowLong(control,con.GWL_STYLE)&con.ES_PASSWORD or
                    message(control,con.EM_GETPASSWORDCHAR))

    def selection(control):
        start,end=w.DWORD(),w.DWORD()
        message(control,con.EM_GETSEL,ct.addressof(start),ct.addressof(end))
        return start.value,end.value

    def draft_editor():
        """A new Notepad draft can be addressed directly without global keyboard focus."""
        stop()
        if (target.exe!="notepad" or blank.target!=target or blank.born!=born or not valid()
                or not gui.IsWindowVisible(hwnd) or gui.IsIconic(hwnd)):
            raise InterruptedError()
        matches=[]
        def collect(child,_):
            if (gui.IsWindowVisible(child) and gui.IsWindowEnabled(child)
                    and win32process.GetWindowThreadProcessId(child)[1]==target.pid
                    and gui.GetClassName(child).lower() in {"edit","richedit20w","richedit50w","richeditd2dpt"}
                    and gui.GetWindowLong(child,con.GWL_STYLE)&con.ES_MULTILINE):
                matches.append(child)
            return True
        gui.EnumChildWindows(hwnd,collect,None)
        if len(matches)!=1 or not gui.IsChild(hwnd,matches[0]):
            raise InterruptedError()
        return matches[0]

    direct=blank is not None and actions==("insert",) and target.exe=="notepad"
    if not direct and not activate():
        if on_unfocused and valid():
            return on_unfocused(f"Bring {target.exe} to the front. No shortcut was sent.")
        return "Bring that app to the front and repeat the shortcut."
    results=[]
    try:
        for action in actions:
            control=draft_editor() if direct else focus()
            current_title=gui.GetWindowText(hwnd)
            if action=="insert":
                if not editor(control) or gui.GetWindowLong(control,con.GWL_STYLE)&con.ES_READONLY:
                    return finish(results,"Choose a standard editable Windows text field without password protection.")
                if target.exe=="notepad" and not gui.GetWindowLong(control,con.GWL_STYLE)&con.ES_MULTILINE:
                    return finish(results,"Focus the Notepad document. No text was sent.")
                before=selection(control)
                if before[0]!=before[1]:
                    return finish(results,"Clear the selection first so existing text is preserved.")
                size=message(control,con.WM_GETTEXTLENGTH)
                if blank is not None:
                    if (target.exe!="notepad" or blank.target!=target or not blank.current()
                            or size or before!=(0,0) or not gui.GetWindowLong(control,con.GWL_STYLE)&con.ES_MULTILINE):
                        return finish(results,"I couldn't confirm an empty Notepad document. No text was sent.")
                elif not confirm("the local dashboard",f"Insert this text in {target.exe} (PID {target.pid})?\n{value}\nNo Enter key will be sent."):
                    return finish(results,"Text insertion declined.")
                if direct:
                    if not blank.current() or draft_editor()!=control:
                        raise InterruptedError()
                elif not activate() or focus()!=control:
                    raise InterruptedError()
                if (gui.GetWindowText(hwnd)!=current_title or not editor(control)
                        or gui.GetWindowLong(control,con.GWL_STYLE)&con.ES_READONLY or selection(control)!=before
                        or message(control,con.WM_GETTEXTLENGTH)!=size):
                    raise InterruptedError()
                buffer=ct.create_unicode_buffer(value)
                message(control,con.EM_REPLACESEL,1,ct.addressof(buffer))
                if direct and "\n" in value:
                    from backend.notepad_file import editor_matches
                    if draft_editor()==control and editor(control) and editor_matches(hwnd,value):
                        return finish(results,"Verified the inserted text.")
                    return finish(results,"Sent text once. I couldn't verify all lines. Check Notepad before retrying.")
                length=len(value.encode("utf-16-le"))//2
                end=before[0]+length
                if (draft_editor() if direct else focus())!=control or not editor(control) or selection(control)!=(end,end):
                    return finish(results,"Sent text once. I couldn't verify the new cursor position.")
                # Native single-line and standard multiline Edit offsets are UTF-16 code units.
                if (blank is not None or gui.GetClassName(control).lower()=="edit") and before[0]<=size and size+length<=65535:
                    check=ct.create_unicode_buffer(size+length+1)
                    copied=message(control,con.WM_GETTEXT,len(check),ct.addressof(check))
                    raw=ct.string_at(ct.addressof(check)+before[0]*2,length*2)
                    if copied==size+length and raw==value.encode("utf-16-le"):
                        return finish(results,"Verified the inserted text.")
                return finish(results,"Sent text and checked the cursor position. Review the text before saving.")
            if action in EDIT:
                if not editor(control):
                    return finish(results,"Choose a standard Windows text field without password protection.")
                before=selection(control)
                seq=clipboard.GetClipboardSequenceNumber()
                if action=="copy" and before[0]==before[1]:
                    return finish(results,"Select text first.")
                if action=="paste" and (not clipboard.IsClipboardFormatAvailable(con.CF_UNICODETEXT)
                        or gui.GetWindowLong(control,con.GWL_STYLE)&con.ES_READONLY):
                    return finish(results,"Paste requires clipboard text and an editable field.")
                description=("Replace the clipboard with selected text from" if action=="copy"
                             else "Paste clipboard contents into the current text field in")
                if not confirm("the local dashboard",f"{description} {target.exe} (PID {target.pid})?"):
                    return finish(results,"Clipboard action declined.")
                if (not activate() or focus()!=control or gui.GetWindowText(hwnd)!=current_title
                        or not editor(control) or selection(control)!=before
                        or clipboard.GetClipboardSequenceNumber()!=seq):
                    raise InterruptedError()
                message(control,con.WM_COPY if action=="copy" else con.WM_PASTE)
                changed=(clipboard.GetClipboardSequenceNumber()!=seq if action=="copy"
                         else focus()==control and selection(control)!=before)
                if not changed:
                    return finish(results,f"Sent {action} once. I couldn't verify a change.")
                results.append("Clipboard updated" if action=="copy" else "Paste sent and selection changed")
            elif action=="select all" and gui.GetClassName(control).lower() in {"edit","richedit20w","richedit50w","richeditd2dpt"}:
                if not editor(control):
                    return finish(results,"Use manual control for a password field.")
                if focus()!=control:
                    raise InterruptedError()
                message(control,con.EM_SETSEL,0,-1)
                if focus()!=control or selection(control)!=(0,message(control,con.WM_GETTEXTLENGTH)):
                    return finish(results,"Could not verify the full selection.")
                results.append("Selected all text")
            else:
                keys=ACTIONS[action]
                if any(api.GetAsyncKeyState(k)&0x8000 for k in keys) or focus()!=control:
                    raise InterruptedError()
                send_chord(keys)
                time.sleep(.12)
                after=focus()
                if action in {"next field","previous field"} and control!=after:
                    results.append("Moved to the "+action)
                elif len(actions)>1:
                    return finish(results,f"Sent {action} once. I couldn't verify the new focus, so I stopped.")
                else:
                    results.append("Sent "+action+" once. Check the app for the result")
    except InterruptedError:
        if direct:
            return "I couldn't verify one new Notepad editor. Check the draft before retrying."
        return finish(results,"Keyboard control stopped. Check the app before retrying.")
    return finish(results)


def finish(results,reason=""):
    return " ".join([r+"." for r in results]+([reason] if reason else []))


def send_chord(keys):
    """Submit one complete chord as a contiguous Windows input batch."""
    import ctypes as ct
    from ctypes import wintypes as w
    class Key(ct.Structure):
        _fields_=[("vk",w.WORD),("scan",w.WORD),("flags",w.DWORD),("time",w.DWORD),("extra",ct.c_size_t)]
    class Input(ct.Structure):
        _fields_=[("kind",w.DWORD),("key",Key),("padding",ct.c_byte*8)]
    events=[Input(1,Key(k,0,flag,0,0)) for flag,order in ((0,keys),(2,reversed(keys))) for k in order]
    batch=(Input*len(events))(*events)
    n=ct.windll.user32.SendInput(len(batch),batch,ct.sizeof(Input))
    if n!=len(events):
        if n:
            for key in reversed(keys):
                ct.windll.user32.keybd_event(key,0,2,0)
        raise InterruptedError()

