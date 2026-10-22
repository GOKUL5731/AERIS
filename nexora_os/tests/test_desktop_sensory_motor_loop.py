from __future__ import annotations

import subprocess
import sys
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from nexora_os.backend.connectors.desktop import DesktopConnector


@pytest.mark.parametrize("states,expected", [([False, True], True), ([False], False), ([False, None], None), ([], None)])
def test_typing_preserves_all_dispatch_evidence(monkeypatch, states, expected):
    from nexora_os import edge_agent
    monkeypatch.setitem(sys.modules, 'uiautomation', SimpleNamespace(UIAutomationInitializerInThread=nullcontext))
    monkeypatch.setattr(edge_agent, 'execute_task', lambda task: {"ok": False, "results": [{"input_sent": state} for state in states]})
    connector = DesktopConnector()
    connector._platform = 'win32'
    assert connector.type_text('fixture', 'notepad')["input_sent"] is expected


def test_exception_after_typing_dispatch_remains_uncertain(monkeypatch):
    from nexora_os import edge_agent
    monkeypatch.setitem(sys.modules, 'uiautomation', SimpleNamespace(UIAutomationInitializerInThread=nullcontext))
    def interrupted(task):
        raise RuntimeError('Receipt lost after dispatch')
    monkeypatch.setattr(edge_agent, 'execute_task', interrupted)
    connector = DesktopConnector()
    connector._platform = 'win32'
    result = connector.type_text('fixture', 'notepad')
    assert result['ok'] is False
    assert result['input_sent'] is None


class SensoryMotorDesktop(DesktopConnector):
    def __init__(self, *, cursor_after: dict, before_hash: str = "a", after_hash: str = "b") -> None:
        super().__init__()
        self._platform = "win32"
        self.cursor_after = cursor_after
        self.before_hash = before_hash
        self.after_hash = after_hash
        self.cursor_calls = 0
        self.snapshot_calls = 0

    def list_monitors(self) -> dict:
        return {
            "ok": True,
            "monitors": [{"id": "DISPLAY1", "x": 0, "y": 0, "width": 800, "height": 600}],
        }

    def cursor_position(self) -> dict:
        self.cursor_calls += 1
        if self.cursor_calls == 1:
            return {"ok": True, "x": 5, "y": 5}
        return self.cursor_after

    def screen_snapshot(self) -> dict:
        self.snapshot_calls += 1
        screen_hash = self.before_hash if self.snapshot_calls == 1 else self.after_hash
        return {"ok": True, "hash": screen_hash, "width": 800, "height": 600}


def test_mouse_click_blocks_targets_outside_monitor_bounds() -> None:
    connector = SensoryMotorDesktop(cursor_after={"ok": True, "x": 10, "y": 10})

    result = connector.mouse_click(900, 10)

    assert result["ok"] is False
    assert result["error"] == "target_outside_monitor_bounds"
    assert result["verification"]["clicked"] is False


def test_mouse_click_requires_cursor_arrival(monkeypatch) -> None:
    connector = SensoryMotorDesktop(cursor_after={"ok": True, "x": 123, "y": 123})

    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(args=args, returncode=0, stdout="", stderr=""),
    )

    result = connector.mouse_click(200, 150)

    assert result["ok"] is False
    assert result["verification"]["clicked"] is True
    assert result["verification"]["cursor_arrived"] is False
    assert result["error"] == "mouse_click_not_verified"


def test_mouse_click_can_verify_screen_change_when_requested(monkeypatch) -> None:
    connector = SensoryMotorDesktop(cursor_after={"ok": True, "x": 200, "y": 150})

    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(args=args, returncode=0, stdout="", stderr=""),
    )

    result = connector.mouse_click(200, 150, expect_screen_change=True)

    assert result["ok"] is True
    assert result["verification"]["cursor_arrived"] is True
    assert result["verification"]["screen_change_required"] is True
    assert result["verification"]["screen_changed"] is True


def test_sensory_motor_actions_are_exposed() -> None:
    capabilities = DesktopConnector().get_capabilities()

    assert "mouse_click" in capabilities
    assert "cursor_position" in capabilities
    assert "screen_snapshot" in capabilities
