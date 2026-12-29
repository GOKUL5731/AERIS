"""Windows desktop topology and user-directed projection to enrolled displays."""
import ctypes as c
from ctypes import wintypes as w
import os
import re
import time
import threading
from dataclasses import dataclass

SAMSUNG = "[TV] Samsung 7 Series (43)"
CAST_URI = "ms-settings-connectabledevices:devicediscovery"
MODES = {"internal":1,"mirror":2,"extend":4,"external":8}
busy = threading.Lock()
cancel = threading.Event()


class Adapter(c.Structure):
    _fields_ = [("low",w.DWORD),("high",w.LONG)]


class Endpoint(c.Structure):
    _fields_ = [("adapter",Adapter),("id",w.DWORD),("idx",w.DWORD),("flags",w.DWORD)]


class Target(c.Structure):
    _fields_ = [("adapter",Adapter),("id",w.DWORD),("idx",w.DWORD),("tech",w.DWORD),
                ("rotation",w.DWORD),("scaling",w.DWORD),("rate",w.DWORD*2),
                ("scan",w.DWORD),("available",w.BOOL),("flags",w.DWORD)]


class Path(c.Structure):
    _fields_ = [("source",Endpoint),("target",Target),("flags",w.DWORD)]


class TargetName(c.Structure):
    _fields_ = [("type",w.DWORD),("size",w.DWORD),("adapter",Adapter),("id",w.DWORD),
                ("flags",w.DWORD),("tech",w.DWORD),("manufacturer",w.WORD),
                ("product",w.WORD),("connector",w.DWORD),("name",w.WCHAR*64),("path",w.WCHAR*128)]


@dataclass(frozen=True)
class Display:
    name: str
    source: tuple
    tech: int

    @property
    def internal(self):
        return self.tech in (6,11,13,0x80000000)


def active():
    user = c.windll.user32
    for _ in range(4):
        n, m = w.DWORD(), w.DWORD()
        error = user.GetDisplayConfigBufferSizes(2,c.byref(n),c.byref(m))
        if error:
            raise c.WinError(error)
        paths = (Path*n.value)()
        modes = (c.c_uint64*(8*m.value))()
        error = user.QueryDisplayConfig(2,c.byref(n),paths,c.byref(m),modes,None)
        if error == 122:
            continue
        if error:
            raise c.WinError(error)
        result = []
        for row in paths[:n.value]:
            a,b = row.source,row.target
            info = TargetName(2,c.sizeof(TargetName),b.adapter,b.id)
            error = user.DisplayConfigGetDeviceInfo(c.byref(info))
            result.append(Display(info.name if not error else "",(a.adapter.low,a.adapter.high,a.id),b.tech))
        return result
    raise OSError("Display topology is changing")


def mode(rows):
    if len(rows)==1:
        return "internal" if rows[0].internal else "external"
    if not rows:
        return "unknown"
    return "extend" if len({r.source for r in rows})>1 else "mirror"


def describe(rows):
    names = [d.name or ("Laptop" if d.internal else "External display") for d in rows]
    return f"Windows display mode: {mode(rows)}. " + ", ".join(names)


def apply_mode(name, stop):
    before = active()
    if mode(before)==name:
        return describe(before), True
    if len(before)>2:
        return "Choose the display in Windows Display settings first. More than two displays are active.",False
    if name!="internal" and not any(not d.internal for d in before):
        return "Connect an external monitor or say Mirror my screen to Samsung first.", False
    stop()
    error = c.windll.user32.SetDisplayConfig(0,None,0,None,0x80 | MODES[name])
    if error:
        return f"Windows couldn't change the display layout (error {error}).",False
    for _ in range(28):
        time.sleep(.25)
        stop()
        rows = active()
        if mode(rows)==name:
            return describe(rows),True
    return "Requested "+name+". "+describe(active()),False


def open_picker():
    os.startfile(CAST_URI)


def picker_items():
    import psutil
    import uiautomation as ui
    for item in ui.GetRootControl().GetChildren():
        if item.ClassName!="Windows.UI.Core.CoreWindow" or item.Name!="Cast" or item.IsOffscreen:
            continue
        exe = psutil.Process(item.ProcessId).exe()
        if not exe.lower().startswith(os.path.join(os.environ["SystemRoot"], "SystemApps").lower()+"\\"):
            continue
        if os.path.basename(exe).lower() not in ("shellexperiencehost.exe","shellhost.exe"):
            continue
        return [node for node,_ in ui.WalkControl(item,maxDepth=15) if not node.IsOffscreen]
    return []


def wireless(rows):
    return [d for d in rows if d.tech==15]


def samsung(rows):
    # Some Windows indirect display drivers expose Miracast as HDMI (5).
    others = [d for d in rows if not d.internal]
    return len(others)==1 and others[0].name.casefold() in {"samsung", SAMSUNG.casefold(), "samsung 7 series (43)"}


def connect_samsung(layout, stop):
    import uiautomation as ui
    rows = active()
    if samsung(rows):
        return apply_mode(layout,stop)
    if any(not d.internal for d in rows):
        return "Another monitor is active. Select the display in Windows first.",False
    stop()
    with ui.UIAutomationInitializerInThread():
        if not picker_items():
            open_picker()
        for _ in range(30):
            stop()
            time.sleep(.35)
            matches = [x for x in picker_items() if x.ControlTypeName=="ListItemControl" and x.Name==SAMSUNG]
            if len(matches)==1:
                stop()
                matches[0].GetInvokePattern().Invoke()
                break
        else:
            return "Samsung was not uniquely available. Turn on screen mirroring on the TV and check Windows Cast.",False
    for _ in range(90):
        stop()
        time.sleep(.5)
        rows = active()
        if samsung(rows):
            time.sleep(.65)
            reply,ok = apply_mode(layout,stop)
            rows = active()
            if ok and samsung(rows) and mode(rows)==layout:
                return "Samsung connected. "+describe(rows),True
            return reply,False
    return "Windows has not confirmed Samsung projection. Check the TV for an Allow prompt.",False


def disconnect(stop):
    import uiautomation as ui
    rows = active()
    if samsung(rows) and not wireless(rows):
        return apply_mode("internal",stop)
    if not wireless(rows):
        return "No wireless display is active.",True
    if not samsung(rows):
        return "A different wireless display is active. Use Windows Cast to disconnect it.",False
    with ui.UIAutomationInitializerInThread():
        if not picker_items():
            open_picker()
        for _ in range(15):
            time.sleep(.25)
            items = picker_items()
            buttons = [x for x in items if x.ControlTypeName=="ButtonControl" and x.Name=="Disconnect"]
            if len(buttons)==1 and any(SAMSUNG in x.Name for x in items) and samsung(active()):
                buttons[0].GetInvokePattern().Invoke()
                break
    for _ in range(12):
        time.sleep(.25)
        if not wireless(active()):
            return "Disconnected Samsung. "+describe(active()),True
    if len(active())==2 and samsung(active()):
        return apply_mode("internal",stop)
    return "Check Disconnect in Windows Cast.",False


def parse(text):
    s = " ".join(text.casefold().strip(" .!?").split())
    s = re.sub(r"^(?:can you |could you |please )", "", s)
    s = re.sub(r"\b(?:my|the|this|your|an|a) +","",s)
    s = re.sub(r"\b(?:airtel +)?(?:xtream|xstream|extrem|extreme)(?: iptv| box| tv)?\b","airtel",s)
    s = re.sub(r"\bsamsung (?:tv|monitor)\b","samsung",s)
    s = re.sub(r"\b(?:laptop|computer|pc) (screen|display|desktop)\b",r"\1",s)
    s = re.sub(r"^(?:share|cast|mirror) (screen|desktop|display) (?:on|to) (?:both )?(?:samsung and airtel|airtel and samsung)$", "both destinations", s)
    if s=="both destinations":
        return "choose",""
    if s in ("mirror screen","mirror display","mirror desktop"):
        return "mirror","samsung"
    if s in ("share screen on external monitor","duplicate screen","duplicate desktop"):
        return "mode","mirror"
    if s in ("stop sharing","stop sharing screen","stop screen sharing","stop mirroring","stop casting",
             "stop casting screen","disconnect tv","disconnect samsung","disconnect wireless display",
             "stop screen share","stop projection","stop cast","disconnect airtel"):
        return "stop", "airtel" if "airtel" in s else "samsung" if "samsung" in s else ""
    if s in ("projection status","cast status","monitor status","screen sharing status","display status"):
        return "status",""
    if s in ("find cast devices","find airtel cast","check airtel cast","find airtel"):
        return "discover","airtel"
    if s in ("laptop only","pc screen only","laptop screen only","use laptop only"):
        return "mode","internal"
    if s in ("second screen only","external monitor only","external display only"):
        return "mode","external"
    if re.fullmatch(r"(?:extend|duplicate|mirror) (?:desktop|screen|display|monitor)(?: (?:to|on) (?:external|second) (?:monitor|display|screen))?",s):
        return ("mode","extend" if s.startswith("extend") else "mirror")
    if re.fullmatch(r"(?:use |connect )?(?:samsung|tv|airtel) as (?:external|second|extended) (?:monitor|display|screen)",s) or re.fullmatch(r"extend (?:desktop|screen|display) (?:to|on) (?:samsung|tv|airtel)",s):
        return "extend", "airtel" if "airtel" in s else "samsung"
    if m:=re.fullmatch(r"(?:share|mirror|cast|duplicate|project|show|display|watch|play) (?:screen|display|desktop|movie|anime|video|laptop|what i(?:'m| am) watching|(?:movie|anime|video) i(?:'m| am) watching(?: on laptop)?)(?: (?:on|to|with|onto) (airtel|samsung|tv))?",s):
        if not m[1] and not s.startswith(("share ","mirror ","cast ","duplicate ","project ")):
            return None
        return "mirror", "airtel" if m[1]=="airtel" else "samsung"
    if s in ("screen share","screen share pannu","screen mirror pannu","share screen pannu","connect samsung"):
        return "mirror","samsung"
    if m:=re.fullmatch(r"(?:move|send) (?:current |active |playing )?(?:movie|anime|video|window|player) (?:to|onto) (external monitor|second screen|second monitor|tv|samsung|laptop|primary monitor)",s):
        return "move","primary" if m[1] in ("laptop","primary monitor") else "secondary"
    if m:=re.fullmatch(r"(pause|resume|play) (?:shared |laptop )(movie|anime|video|playback)",s):
        return "media",m[1]
    return None


def move_window(direction,stop):
    import win32gui as gui
    import win32api as api
    import win32process
    import psutil
    monitors = [(h,api.GetMonitorInfo(h)) for h,_,_ in api.EnumDisplayMonitors()]
    if len(monitors)!=2:
        return "Use Extend with exactly two displays before moving a window.",False
    target,info = next((h,i) for h,i in monitors if bool(i["Flags"]&1)==(direction=="primary"))
    front = gui.GetForegroundWindow()
    def process(h):
        return psutil.Process(win32process.GetWindowThreadProcessId(h)[1]).name().lower()
    if not front or process(front) in ("pythonw.exe","python.exe","explorer.exe","shellexperiencehost.exe"):
        players = []
        def collect(h,_):
            if gui.IsWindowVisible(h) and not gui.IsIconic(h) and gui.GetWindowTextLength(h):
                if process(h) in {"vlc.exe","mpv.exe","wmplayer.exe","mediaplayer.exe","potplayermini64.exe","mpc-hc64.exe"}:
                    players.append(h)
        gui.EnumWindows(collect,None)
        if len(players)!=1:
            return "Focus the player, then say Mira, move window to second screen.",False
        front=players[0]
    if not gui.GetWindowTextLength(front) or gui.IsIconic(front):
        return "Select the window you want to move.",False
    if int(api.MonitorFromWindow(front,2))==int(target):
        return "The window is already on that display.",True
    stop()
    x,y,r,b = info["Work"]
    l,t,right,bottom=gui.GetWindowRect(front)
    maximized=gui.GetWindowPlacement(front)[1]==3
    if maximized:
        gui.ShowWindow(front,9)
    gui.SetWindowPos(front,0,x,y,min(right-l,r-x),min(bottom-t,b-y),0x0014)
    if maximized:
        gui.ShowWindow(front,3)
    time.sleep(.25)
    if int(api.MonitorFromWindow(front,2))==int(target):
        return "Window moved to the "+direction+" display.",True
    return "Windows did not confirm the move. Try leaving full-screen mode.",False


async def playback(action,stop):
    import asyncio
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
    manager = await Manager.request_async()
    session = manager.get_current_session()
    if not session:
        return "Windows has no active media session.",False
    stop()
    expected = "PAUSED" if action=="pause" else "PLAYING"
    if session.get_playback_info().playback_status.name != expected:
        accepted = await (session.try_pause_async() if action=="pause" else session.try_play_async())
        if not accepted:
            return "The current media player declined that control.",False
        await asyncio.sleep(.35)
    ok = session.get_playback_info().playback_status.name==expected
    return ("Laptop playback is "+expected.lower()+"." if ok else "Playback change unconfirmed."),ok


def handle(parsed, remote, registered, addressed, stop, *, panel=False):
    import asyncio
    from fastapi import HTTPException
    from backend import xstream_cast
    action, target = parsed
    if remote and (not registered or (not panel and action not in ("status","media","stop"))):
        raise HTTPException(403,"Use the TV remote on a registered device for desktop sharing.")
    if remote and action not in ("status","stop"):
        from aeris_windows import desktop_unlocked
        if not desktop_unlocked():
            return {"reply":"Unlock the laptop before changing its display or playback.","verified":False}
    if not addressed:
        return {"reply":"Address Mira or Kai directly before controlling screen sharing.", "verified":False}
    def respond(pair):
        return {"reply":pair[0],"verified":pair[1]}
    if action=="choose":
        return respond(("Choose Samsung for a wireless monitor or Airtel for Google Cast. Only one TV input is visible at a time.",False))
    if action=="stop" and target!="samsung" and (target=="airtel" or xstream_cast.running()):
        return respond(xstream_cast.end())
    if not busy.acquire(False):
        if action=="stop":
            cancel.set()
            return respond(("Requested cancellation. Check projection status when Windows finishes.",False))
        return respond(("A display change is already in progress.",False))
    try:
        cancel.clear()
        stop()
        if action=="status":
            cast = " Xstream Cast active." if xstream_cast._playing.is_set() else ""
            return respond((describe(active())+cast,True))
        if action=="stop":
            return respond(disconnect(stop))
        if action=="media":
            return respond(asyncio.run(asyncio.wait_for(playback(target,stop),6)))
        if action=="discover":
            return respond(xstream_cast.discover(stop))
        if action=="move":
            return respond(move_window(target,stop))
        if action=="mode":
            return respond(apply_mode(target,stop))
        if target=="airtel":
            if action=="extend":
                return respond(("Google Cast mirrors the desktop. Say Extend my screen to Samsung for a second workspace.",False))
            if samsung(active()):
                return respond(("Disconnect Samsung projection before starting Google Cast.",False))
            return respond(xstream_cast.start(stop))
        if xstream_cast.running():
            return respond(("Stop the Xstream cast before switching to Samsung.",False))
        def checkpoint():
            stop()
            if cancel.is_set():
                raise InterruptedError
        try:
            return respond(connect_samsung(action,checkpoint))
        except (InterruptedError,HTTPException):
            if samsung(active()):
                disconnect(lambda:None)
            raise
    except HTTPException:
        raise
    except Exception:
        return respond(("I couldn't confirm the display request. Check the TV, Wi-Fi and Windows display settings.",False))
    finally:
        busy.release()
