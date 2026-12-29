"""Only standalone household commands can operate paired equipment."""
import asyncio
import re
import subprocess
import sys
import threading
from pathlib import Path

from fastapi import HTTPException
from backend import home_tv, home_bridge, samsung_remote

_lock = threading.Lock()
PANEL = "aeris-tv/"


def panel_request(command, remote, registered, stop):
    """A closed command set. Never send remote button labels to the language planner."""
    from backend import home_display
    if remote and not registered:
        raise HTTPException(403,"Register this device before using TV controls.")
    device, _, action = command[len(PANEL):].partition("/")
    if device=="display":
        parsed=home_display.parse(action)
        if not parsed:
            raise HTTPException(422,"Unknown display action.")
        return home_display.handle(parsed,remote,registered,True,stop,panel=True)
    if device not in ("samsung","xstream"):
        raise HTTPException(422,"Unknown TV.")
    if action=="pair" and remote:
        raise HTTPException(403,"Pair the TV on the laptop.")
    allowed = (set(samsung_remote.KEYS)|{"on","pair"} if device=="samsung"
               else set(home_tv.KEYS)|set(home_tv.APPS))
    if not (action in allowed or action=="status" or re.fullmatch(r"channel [0-9]{1,4}",action)
            or (device=="xstream" and (re.fullmatch(r"volume [0-9]{1,3}",action) or
                (action.startswith("type ") and 0<len(action[5:])<=160 and action[5:].isprintable())))):
        raise HTTPException(422,"Unknown TV button.")
    if not _lock.acquire(False):
        raise HTTPException(429,"Another TV command is in progress.")
    try:
        stop()
        if device=="samsung":
            message, ok=samsung_remote.control(action,stop)
        else:
            message, ok=asyncio.run(home_tv.control(action,stop))
    except HTTPException:
        raise
    except FileNotFoundError:
        message,ok="Pair this TV in the Windows app first.",False
    except Exception:
        message,ok="No confirmation. Check the TV power, network and pairing.",False
    finally:
        _lock.release()
    return {"reply":message,"verified":ok}
NAMES = {
    "tv":r"(?:airtel )?(?:xstream|xtream|extreme|extrem|x stream)(?: tv| box| iptv)?|airtel tv|tv|television",
    "sony":r"(?:sony )?home theat(?:er|re)|sony(?: soundbar| speakers?)?",
    "ac":r"ac|a c|air conditioner|aircon",
    "light":r"lights?",
    "fan":r"fan",
}


def app_request(text):
    text = " ".join(text.casefold().strip(" .!?").split())
    text = re.sub(r"^(?:(?:hey )?(?:mira|kai|aeris)[, ]+)?(?:(?:please|can you|could you|you) )?", "", text)
    text = re.sub(r"\b(?:the|my) ", "", text)
    return text


def app_name(label):
    name = re.sub(r" (?:app|application)$", "", label)
    compact = name.replace(" ", "")
    if compact == "hotstar":
        compact = "jiohotstar"
    return next((key for key in home_tv.APPS if key.replace(" ", "") == compact), None)


def resolve_app(command, history):
    """Only inherit the missing slot from a recent user's explicit app request."""
    target = "(?:" + NAMES["tv"] + ")"
    correction = rf"(?:(?:no|instead|i meant)[, ]+)?(?:open|launch|play)(?: it| that)? (?:in|on) {target}"
    launch = r"(?:open|launch|play) (.+)"
    current = app_request(command)
    prior = [app_request(t.content) for t in history if t.role == "user"][-2:]
    if not prior:
        return command
    previous = prior[-1]
    if re.fullmatch(correction, current):
        match = re.fullmatch(launch, previous)
    else:
        if previous in ("yes", "ok", "okay") and len(prior) == 2:
            previous = prior[0]
        if not re.fullmatch(correction, previous):
            return command
        match = re.fullmatch(launch, current)
    name = app_name(match[1]) if match else None
    return f"open {name} on xstream" if name else command


def parse(text):
    request = app_request(text)
    target = "(?:" + NAMES["tv"] + ")"
    match = (re.fullmatch(rf"(?:open|launch|play) (.+) (?:on|in) {target}", request)
             or re.fullmatch(rf"(?:on |in )?{target}[, ]+(?:open|launch|play) (.+)", request))
    if match and (name := app_name(match[1])):
        return "tv", name
    text = " ".join(text.lower().strip(" .!?").split())
    text = re.sub(r"^(?:can you |could you |please )", "", text)
    text = re.sub(r"\b(?:the|my)\s+", "", text)
    text = re.sub(r" (?:pannu|pannunga|please)$", "", text)
    text = re.sub(r"^(?:turn|switch|power) (on|off) (.+)$", r"\2 \1", text)
    text = re.sub(r"^(?:turn|switch|power) (.+) (on|off)$", r"\1 \2", text)
    text = re.sub(r"^(?:open|launch|play) (youtube|netflix) on (.+)$", r"\2 \1", text)
    tv = "(?:" + NAMES["tv"] + ")"
    if re.fullmatch(rf"is {tv} (?:on|off|connected)", text):
        return "tv","status"
    if m := re.fullmatch(rf"{tv} (?:open |launch )?(.+) (?:open|launch)",text):
        if m[1] in home_tv.APPS:
            return "tv", m[1]
    if m := re.fullmatch(rf"(?:open|launch|play) (.+) (?:on|in) {tv}", text):
        if m[1] in home_tv.APPS:
            return "tv", m[1]
    if m := re.fullmatch(rf"(?:(?:set |change |switch |go to )?{tv} (?:to )?(volume|channel) (?:to )?([0-9]{{1,4}})|(?:set |change |switch |go to )?(volume|channel) (?:to )?([0-9]{{1,4}}) on {tv})", text):
        kind, digits = (m[1],m[2]) if m[1] else (m[3],m[4])
        if kind=="channel" or len(digits)<=3:
            return "tv", kind+" "+digits
    if re.fullmatch(rf"(?:check |what is )?{tv} (?:volume|power status)", text):
        return "tv","status"
    if m := re.fullmatch(rf"(?:press |go )(.+) on {tv}",text):
        if m[1] in home_tv.KEYS:
            return "tv",m[1]
    if m := re.fullmatch(rf"(?:increase|raise|decrease|lower) {tv} volume",text):
        return "tv","volume up" if text.startswith(("increase","raise")) else "volume down"
    text = re.sub(r"^(?:set )?(ac|a c|air conditioner|aircon)(?: temperature)? (?:to )?(\d{2})(?: ?(?:degrees?(?: celsius)?|°c|c))?$", r"\1 \2", text)
    for device, pattern in NAMES.items():
        allowed = {"on","off","status"}
        if device == "tv":
            allowed.update(home_tv.KEYS)
            allowed.update(home_tv.APPS)
        if device == "sony":
            allowed.update(home_bridge.SERVICES)
        for action in allowed:
            if re.fullmatch(rf"(?:(?:{pattern}) (?:press |open |go )?{action}|{action} (?:on )?(?:{pattern}))", text):
                return device, action
        if device == "ac" and (m := re.fullmatch(rf"(?:{pattern}) (\d{{2}})", text)):
            return device, int(m[1])
    return None


def handle(command, remote, registered, addressed, stop):
    from backend import home_display
    if command.startswith(PANEL):
        return panel_request(command,remote,registered,stop)
    name=command.casefold().strip(" .!?")
    if name=="pair samsung" and not remote and addressed:
        return panel_request(PANEL+"samsung/pair",remote,registered,stop)
    if addressed and re.search(r"\bsamsung\b",name):
        tv_command=parse(re.sub(r"\bsamsung(?: tv)?\b","tv",name))
        if tv_command and tv_command[0]=="tv" and (tv_command[1] in samsung_remote.KEYS
                or tv_command[1] in ("on","status") or re.fullmatch(r"channel [0-9]{1,4}",tv_command[1])):
            return panel_request(PANEL+"samsung/"+tv_command[1],remote,registered,stop)
    projection = home_display.parse(command)
    if projection:
        return home_display.handle(projection,remote,registered,addressed,stop)
    key = command.casefold().strip(" .!?")
    if re.fullmatch(r"(?:use bluetooth to find|find|search for|scan for) (?:(?:my|the) )?(?:sony )?(?:home theat(?:er|re)|soundbar)(?: (?:using|via|on) bluetooth)?",key):
        if remote or not addressed:
            raise HTTPException(403,"Start Bluetooth discovery directly on the PC.")
        from backend.home_bluetooth import discover
        try:
            return {"reply":asyncio.run(discover(stop))}
        except (OSError, RuntimeError, ImportError):
            return {"reply":"Bluetooth discovery is unavailable. Check the Windows Bluetooth adapter."}
    if key in ("smart home status","list home devices","smart home help"):
        if remote and not registered:
            raise HTTPException(403,"Use a registered device.")
        paired = (home_tv.folder()/"tv.dat").is_file()
        bridge = (home_tv.folder()/"bridge.dat").is_file()
        return {"reply":("Xstream paired. Try TV status, TV home, TV back, pause TV or open YouTube on TV."
                         if paired else "Say Pair Xstream on Windows.") +
                         (" Home Assistant configured." if bridge else " Sony, AC, light and fan require setup. Say Set up smart home on Windows.")}
    panel = key in ("open tv remote","open xstream remote","open airtel remote","show tv remote")
    setup = panel or key in ("pair xstream","pair airtel tv","set up smart home","setup smart home")
    parsed = parse(command)
    if not parsed and not setup:
        return None
    if remote and (setup or not registered):
        raise HTTPException(403,"Pair devices on the Windows dashboard. Remote control requires a registered phone.")
    if not addressed:
        return {"reply":"Say Mira or Kai before the device command.", "verified":False}
    stop()
    if setup:
        module = ["backend.home_tv","XstreamIPTV1-VT"] if key.startswith("pair") else ["backend.home_bridge"]
        if panel:
            module = ["backend.xstream_panel"]
        subprocess.Popen([sys.executable,"-m",*module],cwd=Path(__file__).resolve().parents[1],
                         creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        if panel:
            return {"reply":"Started the Xstream remote on Windows."}
        return {"reply":"Finish setup in the local Aeris window. Keep codes and tokens out of chat."}
    device, action = parsed
    if not _lock.acquire(False):
        raise HTTPException(429,"Another home device is responding. Try again shortly.")
    try:
        if device == "tv":
            message, verified = asyncio.run(home_tv.control(action, stop))
        else:
            message, verified = home_bridge.control(device, action, stop)
    except HTTPException:
        raise
    except FileNotFoundError:
        message = ("Use Pair Xstream on Windows." if device=="tv" else
                   f"{device.title()} isn't linked yet. Use Set up smart home on Windows to select a Home Assistant device.")
        verified = False
    except Exception:
        message = f"Could not verify {device}. Check power, Wi-Fi and pairing before retrying."
        verified = False
    finally:
        _lock.release()
    return {"reply":message,"verified":verified}
