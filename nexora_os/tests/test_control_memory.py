import json
import pytest

from nexora_os.backend.computer.control_memory import ControlMemory
from nexora_os.backend.providers.base import ProviderResponse
from nexora_os.screen_planner import propose_control, remember_control


@pytest.mark.asyncio
async def test_verified_procedure_survives_restart_and_rebinds_controls(tmp_path):
    controls = [{'name': 'View', 'automation_id': 'view', 'role': 'TabItemControl', 'enabled': True},
                {'name': 'Home', 'automation_id': 'home', 'role': 'TabItemControl', 'enabled': True}]
    class Model:
        async def generate(self, request):
            return ProviderResponse('LOCAL_OLLAMA', 'fixture', output=json.dumps({'control_id': 0, 'method': 'invoke'}))
    first = await propose_control('show the view options', 'unfamiliar-app', 'frame1', controls, tmp_path, Model(), application_identity='binary1')
    assert first['provider'] == 'LOCAL_OLLAMA'
    assert not remember_control('show the view options', first, controls, tmp_path, False)
    assert remember_control('show the view options', first, controls, tmp_path, True)
    class NoModel:
        async def generate(self, request):
            pytest.fail('A verified, freshly rebound procedure should avoid inference')
    recalled = await propose_control('show the view options', 'unfamiliar-app', 'frame2', list(reversed(controls)), tmp_path, NoModel(), application_identity='binary1')
    assert recalled['provider'] == 'PROCEDURAL_MEMORY'
    assert recalled['control']['automation_id'] == 'view'
    memory = ControlMemory(tmp_path / 'control-memory.sqlite3')
    try:
        assert memory.recall('unfamiliar-app:binary2', 'show the view options', controls) is None
        assert memory.recall('unfamiliar-app:binary1', 'show the view options', [controls[1]]) is None
        assert memory.recall('unfamiliar-app:binary1', 'show the view options', [controls[0], controls[0]]) is None
    finally:
        memory.close()


def test_failed_and_secret_bearing_proposals_are_not_learned(tmp_path):
    memory = ControlMemory(tmp_path / 'memory.sqlite3')
    try:
        assert not memory.remember('app', 'goal', {'control_id': 0}, [{'name': 'View'}], verified=False)
        assert not memory.remember('app', 'goal', {'control_id': 0, 'expect_visible': 'gsk_abcdefghijklmnop'}, [{'name': 'View'}], verified=True)
    finally:
        memory.close()
