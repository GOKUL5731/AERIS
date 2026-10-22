"""GUI compatibility adapter using the same journaled executor as cloud tasks."""
from __future__ import annotations

from .desktop import DesktopConnector


class EdgeDesktopConnector(DesktopConnector):
    goal_id: str | None = None
    _new_notepad_pending = False

    def execute(self, action, params):
        params = params or {}
        target = str(params.get("app_name") or params.get("title_contains") or "")
        actions = None
        if action == "launch_app" and not params.get("args"):
            actions = [{"type": "application.open", "target": target}]
        elif action == "type_text":
            actions = [{"type": "keyboard.type", "target": target, "text": str(params.get("text") or "")}]
            if target.casefold() == 'notepad' and self._new_notepad_pending:
                actions.insert(0, {'type': 'document.new', 'target': target})
        elif action == "focus_window":
            actions = [{"type": "window.focus", "target": target}]
        elif action == 'new_tab' and target.casefold() == 'notepad':
            actions = [{'type': 'document.new_tab', 'target': target}]
        elif action in {"maximize_window", "minimize_window", "restore_window"}:
            actions = [{"type": f"window.{action.split('_')[0]}", "target": target}]
        elif action == "evaluate_calculator_expression":
            actions = [{"type": "calculator.evaluate", "target": "calculator", "expression": str(params.get("expression") or "")}]
        elif action == "select_first_profile":
            actions = [{"type": "visual.select_first_profile", "target": "chrome", "ordinal": int(params.get("ordinal") or 1)}]
        if actions is None:
            return super().execute(action, params)
        try:
            try:
                from nexora_os import edge_agent
            except ModuleNotFoundError:
                import edge_agent
            import uiautomation as auto
            with auto.UIAutomationInitializerInThread():
                result = edge_agent.execute_task({"goal_id": self.goal_id, "actions": actions})
            step = (result.get("results") or [{}])[-1]
            verified = result.get("ok") is True and result.get("verification", {}).get("verified") is True
            if verified and target.casefold() == 'notepad':
                if action == 'launch_app':
                    self._new_notepad_pending = True
                elif action in {'type_text', 'new_tab'}:
                    self._new_notepad_pending = False
            return {"ok": verified, "verification": {**result.get("verification", {}),
                    "content_verified": verified if action == "type_text" else False,
                    "focused_after": verified if action == "focus_window" else False},
                    "input_sent": step.get("input_sent", not verified), "result": result}
        except Exception as exc:
            return {"ok": False, "error": str(exc), "input_sent": True,
                    "verification": {"verified": False, "error_type": type(exc).__name__}}
