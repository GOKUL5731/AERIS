"""Save explicitly named notes and verify the exact document displayed by Notepad."""
import ctypes as ct
from ctypes import wintypes as w
import re
import hashlib
import subprocess
import time

from backend import live_files

SAVE=r'save (?:it |this |that |the draft |this draft )?as (.+?) (?:on|to) (?:my |the )?desktop[.!?]?'


def named_brief(command):
    from backend.live_keyboard import composition
    match=re.fullmatch(r'(.+?),? (?:and then|then|and) '+SAVE,command,re.I)
    if match and '"' not in match[1]:
        brief=composition(match[1]) or composition(match[1]+" in Notepad")
        if brief:
            return brief,match[2].strip('"')


def fingerprint(text):
    return hashlib.sha256(text.replace("\r\n","\n").replace("\r","\n").encode("utf-8")).digest()


def parse(command):
    match=re.fullmatch(
        r'(?:(?:can|could|would) you )?(?:please )?(?:open|launch|start) (?:a new |the )?notepad(?: window)?,? '
        r'(?:and then|then|and) (?:type|insert|write)(?: in it)?(?:\s*:\s?|\s+)"([^"]+)"'
        r',? (?:and then|then|and) save (?:it )?as (.+?) (?:on|to) (?:my |the )?desktop[.!?]?',
        command,re.I|re.S)
    if match:
        return match[2].strip('"'),match[1]
    match=re.fullmatch(r'(?:create|make) (?:a )?(?:text file|notepad document) (?:named |called )?(.+?) '
                       r'(?:on|to) (?:my |the )?desktop (?:containing|with (?:the )?text) "([^"]+)"[.!?]?',
                       command,re.I|re.S)
    if match:
        return match[1].strip('"'),match[2]


def read_editor(hwnd,size):
    import win32gui as gui
    import win32process
    import win32con as con
    pid=win32process.GetWindowThreadProcessId(hwnd)[1]
    editors=[]
    def visit(child,_):
        if (gui.GetClassName(child).lower() in {"edit","richeditd2dpt","richedit50w"}
                and gui.IsWindowVisible(child) and gui.GetWindowLong(child,con.GWL_STYLE)&con.ES_MULTILINE
                and win32process.GetWindowThreadProcessId(child)[1]==pid):
            editors.append(child)
    gui.EnumChildWindows(hwnd,visit,None)
    if len(editors)!=1:
        return None
    if gui.GetWindowLong(editors[0],con.GWL_STYLE)&con.ES_PASSWORD:
        return None
    buffer=ct.create_unicode_buffer(size)
    copied=ct.c_size_t()
    ok=ct.windll.user32.SendMessageTimeoutW(w.HWND(editors[0]),con.WM_GETTEXT,w.WPARAM(size),
        w.LPARAM(ct.addressof(buffer)),2,300,ct.byref(copied))
    if ok and copied.value<size-1:
        return buffer.value.replace("\r\n","\n").replace("\r","\n")


def editor_matches(hwnd,expected):
    value=expected.replace("\r\n","\n").replace("\r","\n")
    size=len(value.encode("utf-16-le"))//2+value.count("\n")+2
    return read_editor(hwnd,size)==value


def previous_text(key,stop):
    from backend.app_continuation import forget_window
    import psutil,pywintypes
    entry=forget_window(key)
    if not entry or entry[0]<=time.monotonic() or entry[1]!="notepad" or not getattr(entry[2],"draft_digest",None):
        return False,"I couldn't identify a recent Aeris draft. Nothing saved."
    window=entry[2]
    try:
        stop()
        text=read_editor(window.target.hwnd,3002) if window.current() else None
        if not text or fingerprint(text)!=window.draft_digest or not window.current():
            return False,"That draft changed or closed. Nothing saved."
    except (OSError,psutil.Error,pywintypes.error,UnicodeError):
        return False,"I couldn't recheck the draft. Nothing saved."
    return window,text


def save_previous(key,name,stop):
    window,text=previous_text(key,stop)
    if not window:
        return False,text
    return create(name,text,stop)


def show(path,text,stop):
    import win32gui as gui
    from backend import presence,live_apps
    def matches():
        return {h for h in presence.app_windows("notepad")[0]
                if gui.GetWindowText(h).casefold().startswith(path.name.casefold()+" - ")}
    if matches():
        return None
    stop()
    subprocess.Popen([str(presence.executable("notepad")),str(path)],shell=False)
    deadline=time.monotonic()+8
    while time.monotonic()<deadline:
        stop()
        active=matches()
        if len(active)>1:
            return None
        if active:
            handle=next(iter(active))
            candidate=live_apps.launched_result("","notepad",handle)
            if (isinstance(candidate,live_apps.WindowResult) and candidate.window.current()
                    and editor_matches(handle,text) and candidate.window.current() and matches()==active):
                return candidate.window
        time.sleep(.15)
    return None


def destination(name):
    from backend import desktop_research
    from backend.personal_memory import SECRET
    if "." not in name:
        name+=".txt"
    if not name.lower().endswith(".txt") or name.startswith(("-","/")) or SECRET.search(name):
        raise live_files.FileIssue("Choose a new .txt filename on your Desktop.")
    live_files.component(name)
    folder=desktop_research.target_dir()
    live_files.folder(folder)
    path=folder/name
    if path.exists():
        raise FileExistsError
    return path


def create(name,text,stop):
    from backend import live_apps,presence
    from backend.personal_memory import SECRET
    import pywintypes
    if (not text.strip() or any(not c.isprintable() and c not in "\r\n" for c in text)
            or SECRET.search(text) or SECRET.search(name)):
        return False,"Choose ordinary note text and a filename without sensitive details."
    try:
        path=destination(name)
        data=text.replace("\r\n","\n").replace("\r","\n").replace("\n","\r\n").encode("utf-8")
        stop()
        presence.signal("saving")
        with path.open("xb") as stream:
            stream.write(data)
        stop()
        presence.signal("verification")
        identity=live_files.regular(path)
        if identity[2]!=len(data) or path.read_bytes()!=data:
            return False,f"Check {path}. I couldn't verify the file contents."
    except FileExistsError:
        return False,"That filename already exists. Choose another name. Nothing was overwritten."
    except live_files.FileIssue as error:
        return False,str(error)
    except (OSError,UnicodeError):
        return False,"I couldn't verify the Desktop file. Check the folder before retrying."
    try:
        window=show(path,text,stop)
    except (OSError,pywintypes.error,subprocess.SubprocessError):
        window=None
    try:
        if live_files.regular(path)!=identity or path.read_bytes()!=data:
            return False,"The saved document changed. Check the Desktop file."
    except (OSError,live_files.FileIssue):
        return False,"I lost access to the saved document."
    if not window:
        return False,f"Saved and verified {path}. I couldn't confirm its contents in Notepad."
    from dataclasses import replace
    window=replace(window,draft_digest=fingerprint(text))
    return True,live_apps.WindowResult(f"Saved {path} and verified the text in Notepad.","notepad",window)
