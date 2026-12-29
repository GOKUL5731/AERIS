"""One-shot UI Automation helper. No global mouse, keystrokes or clipboard."""

import json
import sys
import time
from collections import deque

KINDS = {
    "EditControl": "field",
    "ButtonControl": "button",
    "CheckBoxControl": "checkbox",
    "TabItemControl": "tab",
    "TreeItemControl": "item",
    "MenuItemControl": "menu",
    "RadioButtonControl": "option",
    "ComboBoxControl": "list",
}
TYPES = {
    "fill": {"field"},
    "read_field": {"field"},
    "locate": {"button", "menu", "tab", "option", "checkbox", "item"},
    "click": {"button", "menu"},
    "press": {"button", "menu"},
    "check": {"checkbox", "button"},
    "uncheck": {"checkbox", "button"},
    "select tab": {"tab"},
    "select option": {"option"},
    "expand": {"item", "menu", "list", "button"},
    "collapse": {"item", "menu", "list", "button"},
}


def visible(control):
    import win32gui

    handle = control.NativeWindowHandle
    return not control.IsOffscreen and (not handle or win32gui.IsWindowVisible(handle))


def focused_field(ui, hwnd, pid, valid):
    """Only the currently focused blank edit. Never return field contents."""
    import win32gui
    field=ui.GetFocusedControl()
    if (not field or field.ProcessId!=pid or field.ControlTypeName!="EditControl"
            or field.IsPassword or not field.IsEnabled or not field.HasKeyboardFocus or not visible(field)):
        return False,None
    rect=field.BoundingRectangle
    point=((rect.left+rect.right)//2,(rect.top+rect.bottom)//2)
    if (win32gui.GetAncestor(win32gui.WindowFromPoint(point),2)!=hwnd
            or not ui.ControlsAreSame(field,ui.ControlFromPoint(*point))):
        return False,None
    label=field.Name.strip()
    runtime=list(field.GetRuntimeId())
    if not runtime or not label or len(label)>42:
        return False,None
    pattern=field.GetValuePattern()
    if pattern.IsReadOnly or pattern.Value or not valid() or not field.HasKeyboardFocus:
        return False,None
    return True,dict(label=label,runtime=runtime)


def scan(root, pid, protected_label=None):
    queue = deque([(root, 0)])
    found = []
    count = 0
    while queue:
        control, depth = queue.popleft()
        count += 1
        if count > 500:
            raise ValueError("Too many accessible elements")
        if protected_label and control.ProcessId == pid and (control.IsPassword or not control.IsEnabled):
            if " ".join(control.Name.split()).casefold()==protected_label:
                raise ValueError("Unavailable control")
        if control.ProcessId != pid or control.IsPassword:
            continue
        role = KINDS.get(control.ControlTypeName)
        if role and visible(control) and control.IsEnabled:
            label = " ".join(control.Name.split())
            if label and len(label) <= 90 and label.isprintable():
                found.append((role, label, control))
        if depth < 18 and control.ControlTypeName not in {"EditControl", "DocumentControl"}:
            queue.extend((child, depth + 1) for child in control.GetChildren())
    return found


def settings(items, patterns):
    """Only uniquely named controls with stable UIA IDs and readable states."""
    from collections import Counter

    names = Counter(name.casefold() for _, name, _ in items)
    result = []
    for kind, name, control in items:
        if names[name.casefold()] != 1:
            continue
        if kind == "checkbox":
            pattern = control.GetPattern(patterns.TogglePattern)
            if not pattern or pattern.ToggleState not in (0, 1):
                continue
            state = "check" if pattern.ToggleState else "uncheck"
        elif kind in ("tab","option"):
            pattern = control.GetPattern(patterns.SelectionItemPattern)
            if not pattern:
                continue
            state = "select "+kind if pattern.IsSelected else "inactive"
        elif kind == "item":
            pattern = control.GetPattern(patterns.ExpandCollapsePattern)
            if not pattern or pattern.ExpandCollapseState not in (0, 1):
                continue
            state = "expand" if pattern.ExpandCollapseState else "collapse"
        else:
            continue
        rid = list(control.GetRuntimeId() or [])
        if rid:
            result.append(dict(name=name, kind=kind, id=rid, state=state))
    return result


def apply_plan(data, root, valid, patterns):
    plan = data["plan"]
    count = 0
    linked = 0
    expected = [dict(c, state=verb) for verb, c in plan]

    def read():
        if not valid() or time.monotonic() >= data["deadline"]:
            return []
        current = settings(scan(root, data["pid"]), patterns)
        return current if valid() else []

    def report(current):
        lines = []
        for desired in expected:
            if desired in current:
                status = "Verified"
            elif any(c["id"] == desired["id"] and c["kind"] == desired["kind"]
                     and c["name"] == desired["name"] for c in current):
                status = "Still needed"
            else:
                status = "Unable to verify"
            lines.append(f"{status} · {desired['state']} {desired['name']}")
        return "\n".join(lines)

    snapshot = read()
    if any(original not in snapshot for _, original in plan):
        return False, "The window or settings changed during review. Nothing sent."
    for index, (verb, original) in enumerate(plan):
        if index:
            snapshot = read()
        if any(item not in snapshot for item in expected[:index]):
            return False, "A previous setting changed. I stopped before the next step.\n" + report(snapshot)
        if expected[index] in snapshot:
            linked += original["state"] != verb
            continue
        if original not in snapshot or original["state"] == verb:
            return False, "A setting changed after review. I stopped without repeating any steps.\n" + report(snapshot)
        ok, reason = perform(dict(data, verb=verb, label=original["name"], expected="", original=original))
        if not ok:
            if reason == UNVERIFIED:
                # Delayed UI updates get read-only recovery, never a second toggle.
                for _ in range(6):
                    if time.monotonic()+.2 >= data["deadline"] or not valid():
                        break
                    time.sleep(.15)
                    if expected[index] in read():
                        ok = True
                        break
            if not ok:
                return False, f"Stopped after {count} verified changes. {reason}\n" + report(read())
        count += 1
    final = read()
    if any(item not in final for item in expected):
        return False, "I couldn't verify all requested settings together.\n" + report(final)
    note = f" The app updated {linked} other requested settings automatically." if linked else ""
    return True, f"Verified all {len(plan)} proposed settings together after {count} changes." + note


def observed(items, data, patterns):
    """Read a fresh UIA tree without obtaining any invocation pattern."""
    original = data["operation"]
    expected = data["expected"].casefold()
    if expected and sum(name.casefold()==expected for _,name,_ in items) != 1:
        return False
    if original in {"click","press"}:
        return bool(expected)
    matches = [c for kind,name,c in items if kind in TYPES.get(original,())
               and name.casefold() == data["label"].casefold()]
    if len(matches) != 1:
        return False
    control = matches[0]
    if control.IsPassword or not control.IsEnabled or control.ProcessId != data["pid"]:
        return False
    if original == "fill":
        pattern = control.GetPattern(patterns.ValuePattern)
        return bool(pattern and not control.IsPassword and pattern.Value == data["value"])
    if original in {"check","uncheck"}:
        pattern = control.GetPattern(patterns.TogglePattern)
        return bool(pattern and pattern.ToggleState == int(original=="check"))
    if original in {"expand","collapse"}:
        pattern = control.GetPattern(patterns.ExpandCollapsePattern)
        return bool(pattern and pattern.ExpandCollapseState == int(original=="expand"))
    if original in {"select tab","select option"}:
        pattern = control.GetPattern(patterns.SelectionItemPattern)
        return bool(pattern and pattern.IsSelected)
    return False


def perform(data):
    import uiautomation as ui
    import win32process
    import win32gui
    import psutil

    hwnd, pid = data["hwnd"], data["pid"]

    def valid():
        return (
            win32process.GetWindowThreadProcessId(hwnd)[1] == pid
            and psutil.Process(pid).create_time() == data["born"]
            and win32gui.IsWindowVisible(hwnd)
            and win32gui.IsWindowEnabled(hwnd)
            and not win32gui.IsIconic(hwnd)
        )

    if not valid():
        return False, "The target window is unavailable."
    root = ui.ControlFromHandle(hwnd)
    verb = data["verb"]
    if verb=="focused_field":
        return focused_field(ui,hwnd,pid,lambda:valid() and win32gui.GetForegroundWindow()==hwnd)
    if verb == "verify_effect":
        for _ in range(6):
            if not valid() or time.monotonic() >= data["deadline"]:
                break
            if observed(scan(root,pid),data,ui.PatternId) and valid():
                return True,"Verified the delayed change."
            time.sleep(.16)
        return False,"The requested change is still unverified."
    if verb == "observe":
        return True, settings(scan(root, pid), ui.PatternId)[:30]
    if verb == "apply":
        return apply_plan(data, root, valid, ui.PatternId)
    label = data["label"].casefold()
    expected = data["expected"].casefold()
    items = scan(root, pid, label) if verb in {"locate","click","press"} else scan(root, pid)
    if verb=="alternatives":
        if not valid():
            return False,"Target changed."
        allowed=TYPES["click"] if data.get("operation") in ("click","press") else TYPES["locate"]
        return True,[name for kind,name,_ in items if kind in allowed or name.casefold() in (label,expected)]
    if verb == "list":
        if not valid() or not items:
            return False, "No accessible controls found in that window."
        rows = [f"{kind} · {name}" for kind, name, _ in items[:100]]
        return True, f"{len(items)} enabled controls. Showing {len(rows)}.\n" + "\n".join(rows)
    matches = [ctrl for kind, name, ctrl in items if kind in TYPES[verb] and name.casefold() == label]
    if data.get("learned_original") and any(
        name.casefold()==data["learned_original"].casefold() for _,name,_ in items
    ):
        return False,"The original button is now available. Nothing sent."
    if verb=="locate" and not matches and not any(name.casefold()==label for _,name,_ in items):
        return False, "no_accessible_target"
    if not matches and verb in ("click","press") and not any(
        name.casefold() in (label,expected) for _,name,_ in items
    ):
        return False, "no_accessible_button"
    if len(matches) != 1:
        return False, "No unique enabled control with that exact name. Try listing controls first."
    if expected and any(name.casefold() == expected for _, name, _ in items):
        return False, "The expected control is already visible. Nothing sent."
    control = matches[0]
    if verb=="locate":
        box = control.BoundingRectangle
        if not valid() or control.IsPassword or not visible(control) or not control.IsEnabled or control.Name.casefold()!=label:
            return False, "The target changed. Nothing sent."
        return True, [(box.left+box.right)//2,(box.top+box.bottom)//2]
    if "original" in data and data["original"] not in settings(items, ui.PatternId):
        return False, "The approved control changed. Nothing sent."
    patterns = ui.PatternId
    state = None
    if verb == "read_field":
        pattern = control.GetPattern(patterns.ValuePattern)
        if not pattern or control.IsPassword or not valid():
            return False, "Cannot read that field."
        value = pattern.Value
        if not value or len(value)>400 or not value.isprintable() or not value.strip():
            return False, "Choose a nonempty field containing one short line of text."
        if not valid() or control.IsPassword or not visible(control) or control.ProcessId!=pid:
            return False, "The source field changed."
        return True, value
    if verb == "fill":
        value = data["value"]
        if not value.isprintable() or not 1 <= len(value) <= 400:
            return False, "Use one short line of plain text."
        pattern = control.GetPattern(patterns.ValuePattern)
        if not pattern or pattern.IsReadOnly:
            return False, "The field is read-only."
        if pattern.Value and pattern.Value != value:
            return False, "The field has existing content. Nothing overwritten."
        state = lambda: pattern.Value == value
        action = "SetValue"
    elif verb in {"check", "uncheck"}:
        pattern = control.GetPattern(patterns.TogglePattern)
        state = lambda: pattern.ToggleState == int(verb == "check")
        action = "Toggle"
        if pattern and pattern.ToggleState not in (0, 1):
            return False, "The checkbox has an indeterminate state. Nothing sent."
    elif verb in ("select tab","select option"):
        pattern = control.GetPattern(patterns.SelectionItemPattern)
        state = lambda: pattern.IsSelected
        action = "Select"
    elif verb in {"expand", "collapse"}:
        pattern = control.GetPattern(patterns.ExpandCollapsePattern)
        state = lambda: pattern.ExpandCollapseState == int(verb == "expand")
        action = verb.capitalize()
    else:
        pattern = control.GetPattern(patterns.InvokePattern)
        action = "Invoke"
    if not pattern:
        return False, "The app does not expose that operation. Nothing sent."
    if state and state():
        if expected:
            return False, "The control already has that state but the expected control is missing."
        return True, "Verified the requested state was already set."
    if (
        not valid()
        or control.ProcessId != pid
        or not visible(control)
        or control.IsPassword
        or not control.IsEnabled
        or " ".join(control.Name.split()).casefold() != label
    ):
        return False, "The control changed. Nothing sent."
    from pathlib import Path

    try:
        if json.loads(Path(data["stop_file"]).read_text(encoding="utf8"))["active"] is not False:
            return False, "Emergency stop active. Nothing sent."
    except FileNotFoundError:
        pass
    if time.monotonic() >= data["deadline"]:
        return False, "Request expired. Nothing sent."
    if verb == "fill":
        if pattern.Value or control.IsPassword or pattern.IsReadOnly:
            return False, "The field changed. Nothing entered."
    if data.get("recovery"):
        import runpy
        commit = runpy.run_path(str(Path(__file__).with_name("dispatch_guard.py")))["commit"]
        if not commit(data) or not valid() or control.ProcessId != pid or control.IsPassword:
            return False,"The approved request expired or changed. Nothing sent."
        if not visible(control) or not control.IsEnabled or " ".join(control.Name.split()).casefold()!=label:
            return False,"The control changed. Nothing sent."
        if (state and state()) or (expected and any(name.casefold()==expected for _,name,_ in scan(root,pid))):
            return False,"The expected state changed before dispatch. Nothing sent."
    if data.get("track_effect") and (state or expected):
        # The worker has checked the precondition. Even if the UIA call
        # blocks, the parent can now verify the result without replaying.
        print("AERIS_CHECK_EFFECT",file=sys.stderr,flush=True)
    if verb == "fill":
        pattern.SetValue(value,waitTime=0)
    else:
        getattr(pattern, action)(waitTime=0)
    if not state and not expected:
        return False, "Sent the button request. I cannot verify its effect without an expected control."
    for _ in range(12):
        time.sleep(0.12)
        if not valid():
            break
        if state and not state():
            continue
        if expected and not any(name.casefold() == expected for _, name, _ in scan(root, pid)):
            continue
        return True, "Verified the requested control change."
    return False, UNVERIFIED


UNVERIFIED = "Sent the request but could not verify the expected state."


if __name__ == "__main__":
    print(json.dumps(perform(json.load(sys.stdin))))
