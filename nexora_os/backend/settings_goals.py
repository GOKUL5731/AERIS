"""Choose reversible Windows adjustments from the user's desired outcome."""
import re
import time
from contextlib import contextmanager

# Match the whole request. Never execute settings inferred from quoted text or model output.
GOALS = {
    "inspect": r"(?:show|check|read) (?:my |the )?(?:display and sound|desktop|windows) settings",
    "undo": r"(?:undo|revert|restore) (?:my |the |your )?(?:last )?(?:windows |desktop )?settings(?: changes?)?",
    "meeting": r"(?:get|make) (?:my |this |the )?(?:pc|computer|laptop|desktop) ready for (?:a |my )?(?:meeting|video call|class)",
    "night": r"(?:prepare|set up|adjust|optimi[sz]e) (?:my |this |the )?(?:pc|laptop|computer|desktop) for (?:night(?:time)?|late night work|bedtime)",
    "battery": r"(?:help me )?(?:save (?:my )?battery(?: power| life)?|make my battery last longer|reduce power consumption)",
    "read": r"make (?:my |the |this )?(?:screen|display) easier to read",
    "dim": r"(?:(?:my |the )?(?:screen|display) (?:is )?too bright|dim (?:my |the )?screen|make (?:my |the )?screen (?:darker|dimmer)|brightness (?:konjam )?kammi (?:pannu|pannunga))",
    "bright": r"(?:(?:my |the )?(?:screen|display) (?:is )?(?:too dim|too dark)|make (?:my |the )?screen brighter|brightness (?:konjam )?increase pannu)",
    "quiet": r"(?:make (?:it|my pc|my laptop) quieter|(?:the |my )?(?:sound|volume|audio) (?:is )?too loud|(?:sound|volume) (?:konjam )?kammi pannu)",
    "hear": r"(?:i (?:can't|cannot|cant) hear (?:anything|you|the audio)|(?:the |my )?(?:sound|volume|audio) (?:is )?too (?:quiet|low)|make it louder|(?:sound|audio) (?:eh )?(?:kekala|kekkala))",
    "slow": r"(?:(?:my |the )?(?:mouse|pointer|cursor) (?:is |moves )?too fast|make (?:my |the )?(?:mouse|pointer) more precise)",
    "fast": r"(?:my |the )?(?:mouse|pointer|cursor) (?:is |moves )?too slow",
}
_last = {}


def parse(text):
    text = " ".join(text.lower().replace("’", "'").split()).rstrip(".!")
    text, polite = re.subn(r"^(?:can|could|would) you (?:please )?", "", text)
    if polite:
        text = text.rstrip("?")
    if text.endswith("?"):
        return None
    goals = []
    for part in re.split(r",? (?:and|then) ", text.replace("display and sound settings", "desktop settings")):
        goal = next((k for k, pattern in GOALS.items() if re.fullmatch(pattern, part)), None)
        if not goal:
            return None
        goals.append(goal)
    if len(goals) > 1 and set(goals) & {"undo", "inspect"}:
        return None
    return tuple(goals)


def targets(goal, state):
    # Each reading includes a device identifier so a headset or screen swap invalidates a plan.
    result = {}
    if goal in ("read", "dim", "bright", "meeting", "night", "battery"):
        _, level = state["brightness"]
        target = {"read": max(50, min(level, 70)), "dim": max(10, level-15) if level > 10 else level,
                  "bright": min(100, level+15), "meeting": max(45, level),
                  "night": min(30, level), "battery": min(35, level)}[goal]
        result["brightness"] = (state["brightness"][0], target)
    if goal in ("quiet", "hear", "meeting", "night"):
        device, level, muted = state["sound"]
        if goal == "quiet":
            level = level if muted else max(0, level-15)
        elif goal == "night":
            level = min(level, 20)
        elif goal == "meeting":
            level, muted = min(55, max(35, level)), False
        elif muted:
            level, muted = min(40, max(25, level)), False
        else:
            level = max(level, min(75, level+15))
        result["sound"] = (device, level, muted)
    if goal in ("slow", "fast"):
        device, speed = state["pointer"]
        result["pointer"] = (device, max(1, min(20, speed + (2 if goal == "fast" else -2))))
    return result


@contextmanager
def windows():
    import pythoncom
    pythoncom.CoInitialize()
    try:
        yield Windows()
    finally:
        pythoncom.CoUninitialize()


class Windows:
    def panel(self, kind):
        import win32com.client
        wmi = win32com.client.GetObject(r"winmgmts:root\WMI")
        panels = list(wmi.ExecQuery("SELECT * FROM WmiMonitorBrightness"+kind+" WHERE Active=True"))
        if len(panels) != 1:
            raise OSError("No unique active panel")
        return panels[0]

    def speakers(self):
        from pycaw.pycaw import AudioUtilities
        return AudioUtilities.GetSpeakers()

    def read(self, key):
        if key == "brightness":
            m = self.panel("")
            return m.InstanceName, int(m.CurrentBrightness)
        if key == "sound":
            s = self.speakers()
            v = s.EndpointVolume
            return s.id, round(v.GetMasterVolumeLevelScalar()*100), bool(v.GetMute())
        if key == "pointer":
            import win32gui, win32con
            return "Windows", win32gui.SystemParametersInfo(win32con.SPI_GETMOUSESPEED)
        raise ValueError(key)

    def write(self, key, old, new, stop):
        if key == "brightness":
            panel = self.panel("Methods")
            if panel.InstanceName != new[0]:
                raise OSError("Panel changed")
            args = panel.Methods_("WmiSetBrightness").InParameters.SpawnInstance_()
            args.Properties_("Timeout").Value = 0
            args.Properties_("Brightness").Value = new[1]
            stop()
            panel.ExecMethod_("WmiSetBrightness", args)
        elif key == "sound":
            s = self.speakers()
            if s.id != new[0]:
                raise OSError("Output changed")
            v = s.EndpointVolume
            if new[2] and not old[2]:
                stop()
                v.SetMute(1, None)
            if old[1] != new[1]:
                stop()
                v.SetMasterVolumeLevelScalar(new[1]/100, None)
            if not new[2] and old[2]:
                stop()
                if self.read(key) != (new[0], new[1], True):
                    raise OSError("Volume not verified")
                v.SetMute(0, None)
        elif key == "pointer":
            import ctypes, win32con
            stop()
            if not ctypes.windll.user32.SystemParametersInfoW(win32con.SPI_SETMOUSESPEED, 0, new[1], 0):
                raise OSError("Windows rejected pointer speed")


def describe(key, value):
    if key == "sound":
        return f"volume {value[1]}%" + (" (muted)" if value[2] else " (unmuted)")
    if key == "pointer":
        return f"pointer speed {value[1]}/20"
    return f"brightness {value[1]}%"


def spoken(reply,ok,language):
    tamil=language=="tanglish"
    if not ok:
        return ("Settings verify panna mudiyala. Screen la paarunga." if tamil else
                "I couldn't verify all the settings. Check the details on screen.")
    facts=[]
    for part in reply.split(". "):
        if part.startswith("Say "):
            continue
        target=part.split(" → ")[-1].rstrip(".")
        facts.append(target.replace(" (muted)",", muted").replace(" (unmuted)",", unmuted"))
    details=". ".join(facts)
    if " → " in reply:
        return ("Settings maathitten. " if tamil else "I've updated the settings. ")+details+"."
    return ("Settings check pannitten. " if tamil else "I checked your settings. ")+details+"."


def run(goals, stop, signal):
    from fastapi import HTTPException
    with windows() as device:
        signal("planning")
        state = {}
        for key in ("brightness", "sound", "pointer"):
            stop()
            try:
                state[key] = device.read(key)
            except Exception:
                pass  # One unavailable Windows provider must not disable other controls.
        if goals == ("inspect",):
            return bool(state), ", ".join(describe(k,v) for k,v in state.items()) or "No settings available."
        undo = goals == ("undo",)
        plan = {}
        if undo:
            if not _last:
                return False, "There are no settings changes to undo this session."
            for key, (before, after) in _last.items():
                if state.get(key) != after:
                    return False, f"{key.capitalize()} changed since my adjustment. I left your settings alone."
                plan[key] = before
        else:
            for goal in goals:
                try:
                    changes = targets(goal, state)
                except KeyError as exc:
                    return False, f"I couldn't read {exc.args[0]} on this PC. Nothing changed."
                for key, value in changes.items():
                    if key in plan and plan[key] != value:
                        return False, f"Those goals need different {key} settings. Nothing changed."
                    plan[key] = value
        changed = {}
        messages = []
        signal("execution")
        for key, value in plan.items():
            stop()
            try:
                if device.read(key) != state[key]:
                    raise OSError("State changed")
                if value != state[key]:
                    device.write(key, state[key], value, stop)
                    for _ in range(8):
                        if device.read(key) == value:
                            break
                        time.sleep(.06)
                    else:
                        raise OSError("No readback")
                    changed[key] = (state[key], value)
                    if undo:
                        _last.pop(key)
                    else:
                        if len(changed) == 1:
                            _last.clear()
                        _last.update(changed)
                    messages.append(describe(key, state[key]) + " → " + describe(key, value))
                else:
                    messages.append(describe(key, value) + " unchanged")
            except HTTPException:
                raise
            except Exception:
                messages.append(f"I couldn't verify {key}. Check it before retrying.")
                if changed and not undo:
                    messages.append("Say “undo my settings changes” to restore the verified changes.")
                return False, ". ".join(messages)
        signal("verification")
        if changed and not undo:
            messages.append("Say “undo my settings changes” to restore them")
        return True, ". ".join(messages) + "."
