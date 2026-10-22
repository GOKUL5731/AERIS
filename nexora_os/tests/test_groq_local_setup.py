import asyncio

from nexora_os.backend import server
from nexora_os.backend.providers.groq_provider import GroqProvider


def test_groq_free_route_requires_explicit_owner_plan_confirmation():
    provider = GroqProvider(config={'account_plan': 'owner_confirmed_free'})
    assert provider._free_status(provider.default_model, {}) == 'ZERO_COST_ELIGIBLE'
    assert provider._free_status('unapproved-model', {}) != 'ZERO_COST_ELIGIBLE'
    assert GroqProvider()._free_status(provider.default_model, {}) != 'ZERO_COST_ELIGIBLE'


def test_greeting_goes_to_answer_path_without_core_execution(monkeypatch):
    async def answer(text, session_id):
        return 'Hello from the verified test provider'
    class Core:
        def process(self, *args):
            raise AssertionError('Greeting must not execute a task')
    monkeypatch.setattr(server, 'core_runtime', Core())
    monkeypatch.setattr(server, '_answer_request', answer)
    result = asyncio.run(server._process_chat(server.ChatRequest(text='hi')))
    assert result.route == 'assistant_answer'
    assert result.response == 'Hello from the verified test provider'


def test_notepad_new_tab_routes_to_observed_action(monkeypatch):
    from nexora_os.backend.computer.agent import ComputerUseAgent
    assert server._looks_like_computer_goal('in notepad create new tab')
    agent = ComputerUseAgent(None)
    plan = agent.plan('in notepad create new tab')
    assert plan['selected']['action'] == 'new_tab'
    assert [step['action'] for step in agent._execution_sequence(plan)] == ['launch_app', 'new_tab']


def test_numeric_click_target_excludes_application_name():
    from nexora_os import edge_agent
    assert edge_agent._action_keywords('in calculator click 7') == ['seven']
    assert edge_agent._action_keywords('click 1 in calculator') == ['one']
