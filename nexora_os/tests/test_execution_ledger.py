import json
import subprocess
import sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

import pytest

from nexora_os.backend.brain.execution_ledger import ExecutionLedger


@pytest.mark.parametrize('in_flight,expected', [(False, 'PAUSED'), (True, 'UNCERTAIN')])
def test_recovery_after_real_owner_process_exits(tmp_path, in_flight, expected):
    path = tmp_path / 'child.db'
    script = '''import sys
from pathlib import Path
from nexora_os.backend.brain.execution_ledger import ExecutionLedger
ledger = ExecutionLedger(Path(sys.argv[1]))
run = ledger.create('goal', [{'action': 'fixture_only'}])
ledger.acquire(run, ['desktop:input'])
if sys.argv[2] == 'yes': ledger.before_action(run, 0)
print(run, flush=True)
'''
    child = subprocess.run([sys.executable, '-c', script, str(path), 'yes' if in_flight else 'no'],
                           cwd=Path(__file__).resolve().parents[2], capture_output=True, text=True, timeout=15, check=True)
    run = child.stdout.strip().splitlines()[-1]
    ledger = ExecutionLedger(path)
    assert ledger.recover_interrupted() == [{'run_id': run, 'state': expected}]
    assert ledger.details('goal')['resources'] == []
    assert ledger.get(run)['next_step'] == 0


@pytest.mark.parametrize('in_flight,expected', [(False, 'PAUSED'), (True, 'UNCERTAIN')])
def test_dead_execution_owner_is_recovered_without_replaying(tmp_path, monkeypatch, in_flight, expected):
    path = tmp_path / 'restart.db'
    ledger = ExecutionLedger(path)
    run = ledger.create('goal', [{'action': 'type', 'text': 'PRIVATE'}])
    assert ledger.acquire(run, ['desktop:input'])
    if in_flight:
        ledger.before_action(run, 0)
    reopened = ExecutionLedger(path)
    monkeypatch.setattr(reopened, '_owner_alive', lambda *args: False)
    assert reopened.recover_interrupted() == [{'run_id': run, 'state': expected}]
    assert reopened.get(run)['next_step'] == 0
    assert reopened.details('goal')['resources'] == []
    assert 'PRIVATE' not in json.dumps(reopened.events('goal'))
    assert reopened.recover_interrupted() == []
    if in_flight:
        with pytest.raises(ValueError): reopened.acquire(run, ['desktop:input'])
    else:
        assert reopened.acquire(run, ['desktop:input'])


@pytest.mark.parametrize('alive', [True, None])
def test_live_or_unobservable_owner_resources_are_not_stolen(tmp_path, monkeypatch, alive):
    ledger = ExecutionLedger(tmp_path / 'journal.db')
    run = ledger.create('goal', [{'action': 'open'}])
    assert ledger.acquire(run, ['desktop:input'])
    monkeypatch.setattr(ledger, '_owner_alive', lambda *args: alive)
    assert ledger.recover_interrupted() == []
    assert ledger.get(run)['state'] == 'RUNNING'
    assert ledger.details('goal')['resources']


def test_other_process_cannot_acquire_an_owned_run(tmp_path):
    ledger = ExecutionLedger(tmp_path / 'journal.db')
    run = ledger.create('goal', [{'action': 'open'}])
    ledger.acquire(run, ['desktop:input'])
    with ledger.connection() as db:
        db.execute('UPDATE execution_owners SET process_started=process_started-1 WHERE run_id=?', (run,))
    assert ledger.acquire(run, ['desktop:input']) is False
    for operation in (lambda: ledger.before_action(run, 0), lambda: ledger.after_action(run, 0, True), lambda: ledger.suspend(run)):
        with pytest.raises(ValueError, match='another process'):
            operation()
    assert ledger.details('goal')['resources']


def test_verified_checkpoint_survives_restart_and_skips_finished_action(tmp_path):
    path = tmp_path / "journal.db"
    ledger = ExecutionLedger(path)
    run = ledger.create("goal", [{"action": "open"}, {"action": "type", "text": "PRIVATE"}])
    assert ledger.acquire(run, ["desktop:input"])
    ledger.before_action(run, 0)
    ledger.after_action(run, 0, True)
    ledger.suspend(run)
    ledger = ExecutionLedger(path)
    assert ledger.get(run)["next_step"] == 1
    assert ledger.acquire(run, ["desktop:input"])
    with pytest.raises(ValueError):
        ledger.before_action(run, 0)
    ledger.before_action(run, 1)
    ledger.after_action(run, 1, True)
    ledger.suspend(run)
    assert ledger.get(run)["state"] == "COMPLETED"
    assert ledger.details("goal")["resources"] == []
    assert "PRIVATE" not in json.dumps(ledger.events("goal"))
    assert "PRIVATE" not in json.dumps(ledger.details("goal"))


@pytest.mark.parametrize("verified", [False, None])
def test_unverified_side_effect_is_not_replayed(tmp_path, verified):
    ledger = ExecutionLedger(tmp_path / "journal.db")
    run = ledger.create("goal", [{"action": "type"}])
    ledger.acquire(run, ["desktop:input"])
    ledger.before_action(run, 0)
    if verified is not None:
        ledger.after_action(run, 0, verified)
    ledger.suspend(run)
    assert ledger.get(run)["state"] == "UNCERTAIN"
    with pytest.raises(ValueError):
        ledger.acquire(run, ["desktop:input"])


def test_atomic_resource_contention_and_independent_work(tmp_path):
    path = tmp_path / "journal.db"
    ledger = ExecutionLedger(path)
    first = ledger.create("g1", [{"action": "open"}])
    second = ledger.create("g2", [{"action": "open"}])
    with ThreadPoolExecutor(2) as pool:
        outcomes = list(pool.map(lambda run: ExecutionLedger(path).acquire(run, ["desktop:input", "file:one"]), [first, second]))
    assert sorted(outcomes) == [False, True]
    winner, loser = (first, second) if outcomes[0] else (second, first)
    assert not ledger.details("g2" if outcomes[0] else "g1")["resources"]
    independent = ledger.create("g3", [{"action": "research"}])
    assert ledger.acquire(independent, ["http:research"])
    ledger.suspend(winner)
    assert ledger.acquire(loser, ["desktop:input"])


def test_outbox_cursor_is_stable_and_goal_scoped(tmp_path):
    ledger = ExecutionLedger(tmp_path / "journal.db")
    run = ledger.create("one", [{"action": "open"}])
    ledger.create("two", [{"action": "open"}])
    first = ledger.events("one")
    ledger.acquire(run, ["desktop:input"])
    second = ledger.events("one", after=first[-1]["cursor"])
    assert len(second) == 1
    assert second[0]["phase"] == "resources"
    assert ledger.events("one") == first + second


def test_goal_cannot_complete_with_pending_execution(tmp_path):
    from nexora_os.backend.brain.goal_manager import GoalManager
    manager = GoalManager(tmp_path / "goals.db")
    goal = manager.resolve("open", "owner")
    manager.record_task(goal["id"], "task", "SUCCESS", True)
    manager.ledger.create(goal["id"], [{"action": "open"}])
    with pytest.raises(ValueError, match="execution plans"):
        manager.transition(goal["id"], "complete")
    manager._db.close()


def test_goal_event_api_returns_metadata_not_action_text(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from nexora_os.backend import server
    from nexora_os.backend.brain.goal_manager import GoalManager
    manager = GoalManager(tmp_path / "goals.db")
    monkeypatch.setattr(server, "execution_goals", manager)
    goal = manager.resolve("type PRIVATE", "owner")
    manager.ledger.create(goal["id"], [{"action": "type", "text": "PRIVATE"}])
    client = TestClient(server.app)
    result = client.get(f"/api/goals/{goal['id']}/events")
    assert result.status_code == 200
    assert result.json()["schema_version"] == 1
    assert "PRIVATE" not in result.text
    assert client.get("/api/goals/unknown/events").status_code == 404
    assert "execution" in client.get(f"/api/goals/{goal['id']}").json()
    manager._db.close()


def test_agent_resume_observes_and_executes_only_remaining_actions(monkeypatch):
    import asyncio
    from nexora_os.backend.computer.agent import ComputerUseAgent
    agent = ComputerUseAgent(None)
    observed = []
    dispatched = []
    checkpoints = []
    async def observe(**kwargs):
        observed.append(True)
        return {}
    async def execute(action):
        assert observed
        dispatched.append(action)
        return {"ok": True}
    monkeypatch.setattr(agent, "observe", observe)
    monkeypatch.setattr(agent, "plan", lambda goal: {"goal": goal, "protected": False})
    monkeypatch.setattr(agent, "_execute_selected", execute)
    monkeypatch.setattr(agent, "_verify", lambda *args: {"verified": True})
    monkeypatch.setattr(agent, "_update_session_after_step", lambda *args: None)
    agent.checkpoint = lambda phase, payload: checkpoints.append((phase, payload))
    remaining = [{"action": "maximize_window", "target": "editor"}]
    result = asyncio.run(agent.run_goal("open editor", resume_actions=remaining))
    assert result["ok"] is True
    assert dispatched == remaining
    assert [phase for phase, _ in checkpoints] == ["plan", "before", "after"]


def test_existing_database_is_backed_up_before_schema_extension(tmp_path):
    import sqlite3
    path = tmp_path / "existing.db"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE original(value TEXT)")
        db.execute("INSERT INTO original VALUES('preserved')")
    ExecutionLedger(path)
    with sqlite3.connect(path.with_name(path.name + ".pre-execution-ledger.bak")) as db:
        assert db.execute("SELECT value FROM original").fetchone()[0] == "preserved"
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='execution_runs'").fetchone()


def test_server_pause_resume_preserves_task_identity_and_completion(tmp_path, monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from fastapi.testclient import TestClient
    from nexora_os.backend import server
    from nexora_os.backend.brain.goal_manager import GoalManager
    manager = GoalManager(tmp_path / "goals.db")
    goal = manager.resolve("edit", "owner")
    memory = server.CognitiveMemory(tmp_path / "memory.db", server.bus)
    monkeypatch.setattr(server, "cognitive_memory", memory)
    dispatched = []
    class Agent:
        session = SimpleNamespace(active_app="editor")
        async def run_goal(self, text, max_steps=6, resume_actions=None):
            sequence = resume_actions if resume_actions is not None else [{"action": "open"}, {"action": "type"}]
            self.checkpoint("plan", sequence)
            self.checkpoint("before", 0)
            dispatched.append(sequence[0]["action"])
            self.checkpoint("after", (0, True))
            if resume_actions is None:
                manager.transition(goal["id"], "pause")
                return {"ok": False, "status": "BLOCKED", "verification": {"verified": False}}
            return {"ok": True, "status": "SUCCESS", "verification": {"verified": True}}
    agent = Agent()
    monkeypatch.setattr(server, "execution_goals", manager)
    monkeypatch.setattr(server, "_ensure_computer_agent", lambda: agent)
    monkeypatch.setattr(server, "computer_execution_lock", asyncio.Lock())
    monkeypatch.setattr(server, "EMERGENCY_STOP_FILE", tmp_path / "stop.json")
    asyncio.run(server._run_computer_goal("edit", goal["id"]))
    run = manager.ledger.details(goal["id"])["runs"][0]
    assert run["state"] == "PAUSED"
    client = TestClient(server.app)
    assert client.post(f"/api/goals/{goal['id']}/runs/{run['id']}/resume").status_code == 409
    client.post(f"/api/goals/{goal['id']}/resume")
    result = client.post(f"/api/goals/{goal['id']}/runs/{run['id']}/resume")
    assert result.status_code == 200
    assert result.json()["status"] == "ok"
    assert dispatched == ["open", "type"]
    assert len(manager.tasks(goal["id"])) == 1
    assert client.post(f"/api/goals/{goal['id']}/complete").status_code == 200
    events = client.get(f"/api/goals/{goal['id']}/events").json()["events"]
    assert len({event["event_id"] for event in events}) == len(events)
    assert memory.outcome_counts() == {"verified": 1, "unverified": 1}
    memory.close()
    manager._db.close()


def test_server_goal_switch_clears_previous_transient_context(tmp_path, monkeypatch):
    import asyncio
    from nexora_os.backend import server
    from nexora_os.backend.computer.agent import DesktopWorkSession
    manager = server.DurableGoalManager(tmp_path / "goals.db")
    first = manager.resolve("first", "owner-a")
    second = manager.resolve("second", "owner-b")
    manager.update_goal(second["id"], result={"purpose": "evaluation", "active_app": "calculator"})
    class Agent:
        session = DesktopWorkSession(session_id=first["id"], active_app="notepad",
                                     observations=[{"private": "previous goal"}])
        async def run_goal(self, text, max_steps=6):
            assert self.session.session_id == second["id"]
            assert self.session.active_app == "calculator"
            assert self.session.observations == []
            assert self.session.completed_steps == []
            return {"ok": False, "status": "NO_ACTION", "verification": {"verified": False}}
    monkeypatch.setattr(server, "_ensure_computer_agent", lambda: Agent())
    monkeypatch.setattr(server, "execution_goals", manager)
    monkeypatch.setattr(server, "computer_execution_lock", asyncio.Lock())
    asyncio.run(server._run_computer_goal("second", second["id"]))
    manager._db.close()


@pytest.mark.parametrize("action,proof_key", [
    ("launch_app", "verified"), ("focus_window", "focused_after"),
    ("type_text", "content_verified"), ("maximize_window", "verified"),
])
def test_verifier_rejects_missing_and_truthy_non_boolean_evidence(action, proof_key):
    from nexora_os.backend.computer.agent import ComputerUseAgent
    agent = ComputerUseAgent(None)
    selected = {"action": action}
    assert agent._verify(selected, {"ok": True})["verified"] is False
    assert agent._verify(selected, {"ok": True, "verification": "verified"})["verified"] is False
    for fake_proof in ("false", "true", 1, {}, []):
        result = agent._verify(selected, {"ok": True, "verification": {proof_key: fake_proof}})
        assert result["verified"] is False
    assert agent._verify(selected, {"ok": True, "verification": {proof_key: True}})["verified"] is True
