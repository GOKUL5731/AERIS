import json
from unittest.mock import Mock

import pytest
from nexora_os import input_safety, edge_agent
from nexora_os.visible_controls import VisibleControls


@pytest.mark.parametrize('state', [{'active': True}, {'active': 'false'}, {}, [], 'not-json'])
def test_active_or_invalid_stop_state_blocks_late_input(tmp_path, monkeypatch, state):
    path = tmp_path / 'stop.json'
    path.write_text(state if state == 'not-json' else json.dumps(state), encoding='utf-8')
    monkeypatch.setattr(input_safety, 'STOP_FILE', path)
    with pytest.raises(input_safety.InputBlocked): input_safety.assert_local_input_allowed()


def test_absent_and_explicitly_cleared_stop_allow_local_input(tmp_path, monkeypatch):
    path = tmp_path / 'stop.json'
    monkeypatch.setattr(input_safety, 'STOP_FILE', path)
    input_safety.assert_local_input_allowed()
    path.write_text('{"active": false}', encoding='utf-8')
    input_safety.assert_local_input_allowed()


def test_late_cloud_goal_pause_blocks_input_and_scope_resets(monkeypatch):
    monkeypatch.setattr(edge_agent, 'assert_local_input_allowed', lambda: None)
    check = Mock(return_value={'active': False, 'goal_status': 'PAUSED'})
    monkeypatch.setattr(edge_agent, 'get_json', check)
    with edge_agent._input_scope({'_cloud_url': 'https://example.org', 'goal_id': 'goal_1'}):
        with pytest.raises(input_safety.InputBlocked, match='not active'):
            edge_agent._assert_input_allowed()
    edge_agent._assert_input_allowed()
    assert check.call_count == 1


def test_stop_after_uia_scan_prevents_activation():
    class Control:
        Name = 'File'
        IsEnabled = True
        IsOffscreen = IsPassword = False
        ControlTypeName = 'MenuItemControl'
        clicks = 0
        def GetChildren(self): return []
        def SetActive(self): pass
        def Click(self, **kwargs): self.clicks += 1
    menu = Control()
    window = Control()
    window.Name = 'Editor'
    window.GetChildren = lambda: [menu]
    class Automation:
        def GetRootControl(self): return self
        def GetChildren(self): return [window]
    stopped = Mock(side_effect=input_safety.InputBlocked('Stopped during scan'))
    runtime = VisibleControls(Automation(), input_check=stopped)
    with pytest.raises(input_safety.InputBlocked): runtime.activate('Editor', 'File')
    assert menu.clicks == 0
    stopped.assert_called_once()


def test_pointer_send_checks_safety_before_native_call(monkeypatch):
    blocked = Mock(side_effect=input_safety.InputBlocked('Stopped before input'))
    monkeypatch.setattr(edge_agent, '_assert_input_allowed', blocked)
    with pytest.raises(input_safety.InputBlocked): edge_agent._send_left_click()
    with pytest.raises(input_safety.InputBlocked): edge_agent._set_cursor_position(10, 20)


def test_stop_after_app_discovery_prevents_launch(monkeypatch):
    monkeypatch.setattr(edge_agent, 'discover_application', lambda target: {'best': {'path': 'notepad.exe'}})
    monkeypatch.setattr(edge_agent, 'resolve_executable', lambda target: target)
    monkeypatch.setattr(edge_agent, 'visible_window_candidates', lambda target: [])
    launch = Mock()
    monkeypatch.setattr(edge_agent.subprocess, 'Popen', launch)
    monkeypatch.setattr(edge_agent, '_assert_input_allowed', Mock(side_effect=input_safety.InputBlocked('Stopped after discovery')))
    with pytest.raises(input_safety.InputBlocked): edge_agent.open_application('notepad')
    launch.assert_not_called()


def test_send_keys_requires_target_and_verified_focus(monkeypatch):
    shell = Mock()
    monkeypatch.setattr(edge_agent, 'run_powershell', shell)
    monkeypatch.setattr(edge_agent, 'focus_window', lambda target: {'ok': False})
    assert edge_agent.send_keys('{F5}')['input_sent'] is False
    assert edge_agent.send_keys('{F5}', 'editor')['input_sent'] is False
    shell.assert_not_called()


def test_dispatched_shortcut_is_not_verified_work(monkeypatch):
    monkeypatch.setattr(edge_agent, 'focus_window', lambda target: {'ok': True, 'verification': {'verified': True}})
    monkeypatch.setattr(edge_agent, '_assert_input_allowed', lambda: None)
    shell = Mock()
    monkeypatch.setattr(edge_agent, 'run_powershell', shell)
    result = edge_agent.send_keys('{F5}', 'editor')
    assert result['input_sent'] is True
    assert result['ok'] is False
    assert result['verification']['verified'] is False
    shell.assert_called_once()


def test_late_stop_prevents_shortcut_dispatch(monkeypatch):
    monkeypatch.setattr(edge_agent, 'focus_window', lambda target: {'ok': True, 'verification': {'verified': True}})
    monkeypatch.setattr(edge_agent, '_assert_input_allowed', Mock(side_effect=input_safety.InputBlocked('Stopped')))
    shell = Mock()
    monkeypatch.setattr(edge_agent, 'run_powershell', shell)
    with pytest.raises(input_safety.InputBlocked): edge_agent.send_keys('{F5}', 'editor')
    shell.assert_not_called()


@pytest.mark.parametrize('operation', ['pause', 'resume'])
def test_spotify_state_commands_do_not_blindly_toggle(monkeypatch, operation):
    keys = Mock()
    monkeypatch.setattr(edge_agent, 'send_keys', keys)
    result = edge_agent.play_spotify(operation=operation)
    assert result['input_sent'] is False
    assert result['verification']['verified'] is False
    keys.assert_not_called()
