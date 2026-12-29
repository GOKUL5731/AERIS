"""Bounded accessibility snapshot of one owner-approved Windows app."""
from itertools import islice
import sys


def visible_labels(hwnd, pid):
    import uiautomation as ui
    import win32process
    if win32process.GetWindowThreadProcessId(hwnd)[1] != pid:
        return ""
    root = ui.ControlFromHandle(hwnd)
    if not root or root.ProcessId != pid:
        return ""
    types = {ui.ControlType.TextControl, ui.ControlType.ButtonControl, ui.ControlType.HyperlinkControl,
             ui.ControlType.MenuItemControl, ui.ControlType.TabItemControl, ui.ControlType.ListItemControl}
    seen = set()
    lines = []
    for control, _ in islice(ui.WalkControl(root, maxDepth=15), 240):
        if control.ControlType not in types or control.IsPassword or control.IsOffscreen:
            continue
        label = " ".join(control.Name.split())[:240]
        if label and label not in seen:
            seen.add(label)
            lines.append(label)
            if len(lines) >= 55:
                break
    return "\n".join(lines)[:3600]


if __name__ == "__main__":
    sys.stdout.buffer.write(visible_labels(int(sys.argv[1]), int(sys.argv[2])).encode("utf-8"))
