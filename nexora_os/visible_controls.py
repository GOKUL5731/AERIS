"""Bounded, exact-name desktop interactions. Never guess coordinates or targets."""
from __future__ import annotations

import time
from collections import deque
from typing import Any
try:
    from .input_safety import assert_local_input_allowed, InputBlocked
except ImportError:
    from input_safety import assert_local_input_allowed, InputBlocked


class VisibleControls:
    def __init__(self, automation=None, *, node_limit=600, depth_limit=24, input_check=None):
        if automation is None:
            import uiautomation as automation
        self.auto = automation
        self.node_limit = node_limit
        self.depth_limit = depth_limit
        self.input_check = input_check or assert_local_input_allowed

    def window(self, target, native_handle=None):
        if not str(target).strip():
            raise ValueError("Name the app/window before interacting with a control.")
        query = str(target).strip().casefold()
        if native_handle:
            window = self.auto.ControlFromHandle(int(native_handle))
            matches = bool(window and query in str(window.Name).casefold())
            if window and not matches:
                try:
                    import psutil
                    matches = query in psutil.Process(window.ProcessId).name().casefold()
                except (AttributeError, psutil.Error):
                    matches = False
            if not window or window.IsOffscreen or not matches:
                raise ValueError("Bound window is missing or no longer matches the target.")
            return window
        windows = [w for w in self.auto.GetRootControl().GetChildren()
                   if query in str(w.Name).casefold() and not w.IsOffscreen]
        if len(windows) != 1:
            raise ValueError("Window target is missing or ambiguous; specify its full title.")
        return windows[0]

    def controls(self, window):
        queue = deque([(window, 0)])
        nodes = []
        visited = 0
        depth_truncated = False
        deadline = time.monotonic() + 4
        while queue and visited < self.node_limit and time.monotonic() < deadline:
            control, depth = queue.popleft()
            visited += 1
            try:
                if control.IsOffscreen or control.IsPassword:
                    continue
                if control.Name:
                    nodes.append(control)
                children = control.GetChildren()
                if depth < self.depth_limit:
                    queue.extend((child, depth + 1) for child in children)
                elif children:
                    depth_truncated = True
            except Exception:
                depth_truncated = True
                continue  # A failed subtree cannot establish target uniqueness.
        # A partial tree is fine to inspect, but cannot prove uniqueness for writes.
        return nodes, bool(queue) or depth_truncated

    def inspect(self, target):
        nodes, truncated = self.controls(self.window(target))
        return {"ok": True, "action": "ui.inspect", "truncated": truncated,
                "controls": [{"name": str(c.Name)[:200], "role": c.ControlTypeName,
                              "enabled": bool(c.IsEnabled)} for c in nodes],
                "verification": {"verified": True, "method": "uia_visible_tree"}}

    def find(self, window, name, role=""):
        if not str(name).strip():
            raise ValueError("A visible control name is required.")
        nodes, truncated = self.controls(window)
        if truncated:
            raise ValueError("Control scan was truncated; narrow the window before acting.")
        matches = [c for c in nodes if str(c.Name).casefold() == str(name).strip().casefold()
                   and c.IsEnabled and (not role or c.ControlTypeName == role)]
        if len(matches) != 1:
            raise ValueError("Control is missing or ambiguous; no click or text was sent.")
        return matches[0]

    @staticmethod
    def pattern(control, name):
        getter = getattr(control, "Get" + name + "Pattern", None)
        return getter() if getter else None

    def label_text(self, window, automation_id):
        nodes, truncated = self.controls(window)
        matches = [c for c in nodes if str(getattr(c, "AutomationId", "")) == automation_id]
        if truncated or len(matches) != 1:
            raise ValueError("Result label is missing or ambiguous; cannot verify its identity.")
        return str(matches[0].Name)

    def activate(self, target, name, *, expect_visible="", expect_value=None, expect_label=None, method="pointer", role="",
                 native_handle=None, process_id=None, observed_bounds=None, expect_closed=False):
        window = self.window(target, native_handle)
        if process_id is not None and int(getattr(window, "ProcessId", 0)) != int(process_id):
            raise ValueError("Bound window process changed; no input was sent.")
        if getattr(window, "NativeWindowHandle", 0):
            foreground = self.auto.GetForegroundControl()
            if foreground.NativeWindowHandle != window.NativeWindowHandle:
                window.SetActive()
                foreground = self.auto.GetForegroundControl()
            if foreground.NativeWindowHandle != window.NativeWindowHandle:
                raise ValueError("Target lost foreground focus; no input was sent.")
        else:
            window.SetActive()
        control = self.find(window, name, role)
        expansion = self.pattern(control, "ExpandCollapse")
        selection = self.pattern(control, "SelectionItem")
        toggle = self.pattern(control, "Toggle")
        initial_toggle = toggle.ToggleState if toggle else None
        before, truncated = self.controls(window)
        before_names = {str(c.Name).casefold() for c in before}
        if truncated:
            raise ValueError("Control scan incomplete; no input was sent.")
        label_target = None
        if expect_label is not None:
            if (expect_visible or expect_value is not None or not isinstance(expect_label, dict)
                or set(expect_label) != {"automation_id", "name"}
                or not all(isinstance(expect_label[key], str) and 1 <= len(expect_label[key]) <= 200
                           for key in ("automation_id", "name"))):
                raise ValueError("Expected label requires one bounded ID and exact name postcondition.")
            label_target = dict(expect_label)
            if self.label_text(window, label_target["automation_id"]) == label_target["name"]:
                raise ValueError("Expected label already present; cannot prove this transition.")
        value_target = None
        if expect_value is not None:
            if (not isinstance(expect_value, dict) or set(expect_value) != {"name", "value"}
                or not all(isinstance(expect_value[key], str) and expect_value[key]
                           for key in ("name", "value"))
                or len(expect_value["name"]) > 200 or len(expect_value["value"]) > 2000):
                raise ValueError("Expected value requires bounded control name and exact string value.")
            if expect_visible:
                raise ValueError("Choose one explicit postcondition.")
            value_target = dict(expect_value)
            value_control = self.find(window, value_target["name"])
            value_pattern = self.pattern(value_control, "Value")
            if value_pattern is None:
                raise ValueError("Expected result control has no readable value; no input was sent.")
            if value_pattern.Value == value_target["value"]:
                raise ValueError("Expected value already present; cannot prove this transition.")
        if expect_visible and expect_visible.casefold() in before_names:
            raise ValueError("Expected control is already visible; cannot verify this transition.")
        is_menu = control.ControlTypeName == "MenuItemControl"
        if not (expect_visible or value_target or label_target or expansion or selection or toggle or is_menu or expect_closed):
            raise ValueError("Control needs an explicit expected outcome before activation.")
        if expansion and expansion.ExpandCollapseState == 1 and not value_target and not label_target:
            return {"ok": True, "input_sent": False, "verification": {
                "verified": True, "method": "uia_expanded_readback", "already_satisfied": True}}
        if selection and selection.IsSelected and not expect_visible and not value_target and not label_target:
            return {"ok": True, "input_sent": False, "verification": {
                "verified": True, "method": "uia_selection_readback", "already_satisfied": True}}
        invoke = self.pattern(control, "Invoke")
        if method == "invoke" and not invoke:
            return {"ok": False, "input_sent": False, "verification": {
                "verified": False, "reason": "Invoke pattern unavailable", "error_type": "METHOD_UNAVAILABLE"}}
        # UIA scanning may take seconds. Recheck the bound target at the input boundary.
        control = self.find(window, name, role)
        if getattr(window, "NativeWindowHandle", 0):
            foreground = self.auto.GetForegroundControl()
            if foreground.NativeWindowHandle != window.NativeWindowHandle:
                raise ValueError("Target lost foreground focus during inspection; no input was sent.")
        if process_id is not None and int(getattr(window, "ProcessId", 0)) != int(process_id):
            raise ValueError("Bound window process changed during inspection; no input was sent.")
        if observed_bounds is not None:
            rect = control.BoundingRectangle
            if any(abs(float(getattr(rect, key)) - float(observed_bounds[key])) > 1 for key in ("left", "top", "right", "bottom")):
                raise ValueError("Observed control moved; capture and target it again before input.")
        invoke = self.pattern(control, "Invoke")
        if method == "invoke" and not invoke:
            return {"ok": False, "input_sent": False, "verification": {"verified": False, "error_type": "METHOD_UNAVAILABLE"}}
        if value_target:
            value_control = self.find(window, value_target["name"])
            value_pattern = self.pattern(value_control, "Value")
            if value_pattern is None or value_pattern.Value == value_target["value"]:
                raise ValueError("Expected result changed during inspection; observe again before input.")
        if label_target and self.label_text(window, label_target["automation_id"]) == label_target["name"]:
            raise ValueError("Expected result changed during inspection; observe again before input.")
        # Once input may have been sent, a failure is uncertain: never retry it blindly.
        self.input_check()
        try:
            if method == "invoke":
                invoke.Invoke()
            else:
                control.Click(simulateMove=True)
            deadline = time.monotonic() + 4
            while time.monotonic() < deadline:
                if expect_closed:
                    if not window.Exists(0, 0):
                        return {'ok': True, 'input_sent': True, 'verification': {'verified': True, 'method': 'bound_window_closed_readback'}}
                    time.sleep(0.1)
                    continue
                proof = ""
                nodes, incomplete = self.controls(window)
                if not incomplete:
                    names = {str(c.Name).casefold() for c in nodes}
                    if label_target:
                        if self.label_text(window, label_target["automation_id"]) == label_target["name"]:
                            proof = "uia_expected_label_transition"
                    elif value_target:
                        value_control = self.find(window, value_target["name"])
                        value_pattern = self.pattern(value_control, "Value")
                        if value_pattern is not None and value_pattern.Value == value_target["value"]:
                            proof = "uia_expected_value_transition"
                    elif expect_visible and expect_visible.casefold() in names:
                        proof = "uia_expected_control_visible"
                    elif not expect_visible:
                        if expansion and expansion.ExpandCollapseState == 1:
                            proof = "uia_expanded_readback"
                        elif selection and selection.IsSelected:
                            proof = "uia_selection_readback"
                        elif toggle and toggle.ToggleState != initial_toggle:
                            proof = "uia_toggle_readback"
                        elif is_menu and any(c.ControlTypeName == "MenuItemControl" and
                                             str(c.Name).casefold() not in before_names for c in nodes):
                            proof = "uia_new_menu_items"
                if proof:
                    return {"ok": True, "input_sent": True, "verification": {
                        "verified": True, "method": proof, "control": name}}
                time.sleep(0.15)
        except Exception as exc:
            return {"ok": False, "input_sent": True, "verification": {
                "verified": False, "reason": str(exc), "error_type": "UNCERTAIN_EFFECT"}}
        return {"ok": False, "input_sent": True, "verification": {
            "verified": False, "reason": "Expected UI state was not observed; automatic repeat refused."}}

    def execute(self, action: dict[str, Any]):
        kind = str(action.get("type", ""))
        target = str(action.get("target", ""))
        native_handle = action.get("window_handle")
        if kind == "ui.inspect":
            if native_handle:
                nodes, truncated = self.controls(self.window(target, native_handle))
                return {"ok": True, "action": "ui.inspect", "truncated": truncated,
                        "controls": [{"name": str(c.Name)[:200], "role": c.ControlTypeName,
                                      "enabled": bool(c.IsEnabled)} for c in nodes],
                        "verification": {"verified": True, "method": "uia_visible_tree"}}
            return self.inspect(target)
        if kind not in {"ui.fill", "ui.click", "ui.append"}:
            raise ValueError("Unsupported visible-control action.")
        if kind == "ui.click" and ("expect_value" in action or "expect_label" in action):
            return self.activate(target, str(action.get("name", "")),
                expect_value=action.get("expect_value"), expect_label=action.get("expect_label"),
                expect_visible=str(action.get("expect_visible", "")),
                native_handle=native_handle, process_id=action.get("process_id"),
                role=str(action.get("role", "")))
        window = self.window(target, native_handle)
        name = str(action.get("name", ""))
        if kind == "ui.append":
            nodes, truncated = self.controls(window)
            editors = [c for c in nodes if c is not window and c.IsEnabled
                       and c.ControlTypeName in {"EditControl", "DocumentControl"}]
            if truncated or len(editors) != 1:
                raise ValueError("A unique visible editor is required; no text was sent.")
            control = editors[0]
            text = action.get("text")
            if not isinstance(text, str) or not text or len(text) > 20000:
                raise ValueError("Text must contain 1 to 20000 characters.")
            pattern = control.GetValuePattern()
            if pattern.IsReadOnly:
                raise ValueError("Editor is read-only; no text was sent.")
            before = pattern.Value
            if not isinstance(before, str) or len(before) > 100000:
                raise ValueError("Editor content is too large or unreadable; no text was sent.")
            expected_text = before + text
            self.input_check()
            pattern.SetValue(expected_text)
            verified = pattern.Value == expected_text
            return {"ok": verified, "action": "keyboard.type", "target": target,
                    "chars": len(text), "input_sent": True,
                    "verification": {"verified": verified, "method": "uia_append_readback",
                    "reason": "Text read-back matched." if verified else "Read-back mismatch; do not retry automatically."}}
        control = self.find(window, name)
        # A click is not equivalent to task completion. Require an observed postcondition.
        expected = str(action.get("expect_visible", "")).strip()
        if kind == "ui.click" and not expected:
            raise ValueError("Click requires the name of a control expected afterward.")
        if expected:
            nodes, truncated = self.controls(window)
            if truncated or any(str(c.Name).casefold() == expected.casefold() for c in nodes):
                raise ValueError("Expected control must be newly visible after the click.")
        window.SetActive()
        # Re-resolve after activation, since menus and dialogs can change.
        control = self.find(window, name)
        if kind == "ui.fill":
            text = action.get("text")
            if not isinstance(text, str) or len(text) > 20000:
                raise ValueError("Text must be a string of at most 20000 characters.")
            pattern = control.GetValuePattern()
            if pattern.IsReadOnly:
                raise ValueError("This control is read-only.")
            self.input_check()
            pattern.SetValue(text)
            verified = pattern.Value == text
            method = "uia_value_readback"
        else:
            self.input_check()
            control.Click(simulateMove=True)
            verified = False
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                nodes, truncated = self.controls(window)
                if not truncated and any(str(c.Name).casefold() == expected.casefold() for c in nodes):
                    verified = True
                    break
                time.sleep(0.15)
            method = "uia_postcondition_visible"
        return {"ok": verified, "action": kind, "target": target,
                "verification": {"verified": verified, "method": method}}


def execute_visible_action(action, input_check=None):
    try:
        return VisibleControls(input_check=input_check).execute(action)
    except InputBlocked as exc:
        return {"ok": False, "input_sent": False, "action": action.get("type"),
                "verification": {"verified": False, "error_type": "INPUT_BLOCKED", "reason": str(exc)}}
    except Exception as exc:
        return {"ok": False, "action": action.get("type"),
                "verification": {"verified": False, "reason": str(exc),
                                 "error_type": type(exc).__name__}}
