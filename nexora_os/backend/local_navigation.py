"""Operate on verified Windows targets only. Never type into the foreground by default."""
from pathlib import Path
import re
import time


def previous(key,app):
    from backend.app_continuation import forget_window
    row=forget_window(key)
    if row and row[0]>time.monotonic() and row[1]==app and row[2].current():
        return row[2]


def blank_tab(value,key,stop,confirm,source):
    from backend import live_keyboard,live_apps,presence
    from backend.personal_memory import SECRET
    if not value.strip() or len(value)>500 or not value.isprintable() or SECRET.search(value):
        return False,"Use a short, printable line without sensitive details."
    stop()
    if key:
        window=previous(key,"notepad")
    else:
        handles=presence.app_windows("notepad")[0]
        if len(handles)!=1:
            return False,"I need one identifiable blank Notepad window. Nothing was typed."
        bound=live_apps.launched_result("","notepad",next(iter(handles)))
        window=getattr(bound,"window",None)
    if (not window or window.target.exe!="notepad" or not window.current() or
            not re.fullmatch(r"Untitled(?: \(\d+\))? - Notepad",window.title,re.I)):
        return False,"I couldn't verify the active untitled Notepad tab. Nothing was typed."
    if not confirm(source,"Type this text in the active blank Notepad tab without saving it?\n"+value):
        return False,"Text insertion declined."
    stop()
    result=live_keyboard.operate(window.target,window.born,("insert",value),stop,confirm,blank=window)
    if result!="Verified the inserted text.":
        return False,result
    return True,"I verified the text in the blank Notepad tab. I didn't save it."


def local_drive(root):
    import ctypes
    # Removable media, fixed disks and RAM disks only. Don't connect a
    # network mapping or trigger a credentials prompt to check a drive letter.
    return ctypes.windll.kernel32.GetDriveTypeW(str(root)) in (2,3,6)


# ssfDESKTOPDIRECTORY resolves the physical Desktop, including redirected desktops.
SHELL_LOCATIONS={"desktop":16,"documents":"shell:Personal","pictures":"shell:My Pictures",
                 "music":"shell:My Music","videos":"shell:My Video","downloads":"shell:Downloads"}


def navigate(shell,name,window,stop):
    from backend import live_apps
    stop()
    if re.fullmatch("[A-Z]:",name):
        path=Path(name+"\\")
        if not local_drive(path):
            return False,f"{name} isn't an available local drive. Check the drive letter or connect the disk."
    else:
        folder=shell.NameSpace(SHELL_LOCATIONS[name])
        if not folder:
            return False,"Windows couldn't locate that folder."
        path=Path(folder.Self.Path)
    if (not path.is_absolute() or str(path).startswith("\\\\")
            or (name in SHELL_LOCATIONS and not local_drive(path.anchor)) or not path.is_dir()):
        return False,"I couldn't verify a local folder."
    def windows():
        return [w for w in shell.Windows() if w and Path(w.FullName).name.casefold()=="explorer.exe"]
    before={int(w.HWND) for w in windows()}
    stop()
    if window is not None:
        candidates=[w for w in windows() if int(w.HWND)==window.target.hwnd]
        if (len(candidates)!=1 or getattr(candidates[0],"Busy",False)
                or candidates[0].Document.SelectedItems().Count or not window.current()):
            return False,"The Explorer window changed, has multiple tabs, or has a selection. Nothing moved."
        stop()
        candidates[0].Navigate(str(path))
    else:
        shell.Explore(str(path))
    def destination():
        # Shell.Windows can return several tabs with the same top-level HWND.
        # Count all siblings before looking at paths, including non-matching tabs.
        groups={}
        for w in windows():
            hwnd=int(w.HWND)
            if (hwnd!=window.target.hwnd if window else hwnd in before):
                continue
            groups.setdefault(hwnd,[]).append(w)
        matches=[]
        for hwnd,tabs in groups.items():
            if len(tabs)!=1 or getattr(tabs[0],"Busy",False):
                continue
            document=tabs[0].Document
            if document and Path(document.Folder.Self.Path)==path:
                matches.append(hwnd)
        return matches[0] if len(matches)==1 else None

    end=time.monotonic()+6
    while time.monotonic()<end:
        stop()
        hwnd=destination()
        if hwnd:
            reply=live_apps.launched_result("Verified "+name.title()+" in File Explorer.","file explorer",hwnd)
            stop()
            if isinstance(reply,live_apps.WindowResult):
                same=window is None or (window.target==reply.window.target and window.born==reply.window.born)
                if same and destination()==hwnd and reply.window.current():
                    return True,reply
        time.sleep(.12)
    return False,"I couldn't verify the folder in the requested Explorer window."


def folder(intent,key,stop):
    import pythoncom
    import pywintypes
    from win32com.client import Dispatch
    window=previous(key,"file explorer") if intent.follow else None
    if intent.follow and not window:
        return False,"I couldn't verify which File Explorer window you meant. No window changed."
    pythoncom.CoInitialize()
    try:
        return navigate(Dispatch("Shell.Application"),intent.value,window,stop)
    except (pywintypes.com_error,AttributeError):
        return False,"I lost access to the Explorer window. I couldn't verify the folder and didn't retry."
    finally:
        pythoncom.CoUninitialize()
