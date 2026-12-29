from fastapi.testclient import TestClient

from nexora_os.backend import server


def test_untrusted_website_cannot_control_loopback_runtime(monkeypatch):
    called = []
    monkeypatch.setattr(server, "_ensure_computer_agent", lambda: called.append(True))
    client = TestClient(server.app)
    response = client.post("/computer/run", json={"goal": "open chrome"}, headers={"Origin": "https://untrusted.example"})
    assert response.status_code == 403
    assert response.json()["reason"] == "UNTRUSTED_ORIGIN"
    assert called == []
    assert client.get("/api/brain/status", headers={"Host": "rebound.example"}).status_code == 400


def test_emergency_stop_blocks_mutations_and_persists(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "EMERGENCY_STOP_FILE", tmp_path / "emergency_stop.json")
    monkeypatch.setattr(server, "SECURITY_AUDIT_FILE", tmp_path / "security_audit.jsonl")
    client = TestClient(server.app)

    assert client.get("/security/status").json()["emergency_stop"] is False
    assert client.post("/security/emergency-stop").json()["emergency_stop"] is True
    assert client.get("/security/status").json()["emergency_stop"] is True
    blocked = client.post("/computer/plan", json={"goal": "open chrome"})
    assert blocked.status_code == 423
    assert blocked.json()["reason"] == "EMERGENCY_STOP"
    assert client.post("/security/emergency-stop/clear").json()["emergency_stop"] is False
    assert client.get("/security/audit").json()["items"][-1]["active"] is False


def test_unimplemented_actions_do_not_claim_success(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "EMERGENCY_STOP_FILE", tmp_path / "emergency_stop.json")
    client = TestClient(server.app)
    for path, payload in (
        ("/learning/jobs", {"domain": "python"}),
        ("/connectors/unknown/execute", {}),
        ("/companion/pair", {"device_id": "test"}),
    ):
        response = client.post(path, json=payload)
        assert response.status_code == 501, (path, response.text)


def test_local_brain_events_expose_metadata_without_payload():
    client = TestClient(server.app)
    marker = server.bus.publish("screen.observed", {"secret": "do-not-expose"}, "test")

    status = client.get("/api/brain/status")
    replay = client.get("/api/brain/events")

    assert status.status_code == 200
    assert status.json()["status"] == "PARTIAL"
    assert replay.status_code == 200
    entry = next(item for item in replay.json()["events"] if item["id"] == marker.event_id)
    assert entry["topic"] == "screen.observed"
    assert "payload" not in entry
    assert "do-not-expose" not in replay.text


def test_computer_endpoints_return_observation_and_actual_result(monkeypatch, tmp_path):
    class FakeAgent:
        async def observe(self, include_screen=False):
            return {"active_window": {"title": "Test app"}, "last_observation": {"screen": {"ok": include_screen}}}

        def plan(self, goal):
            return {"goal": goal, "candidates": [{"action": "visual_autonomous"}]}

        async def run_goal(self, goal, *, confirmed=False, max_steps=6):
            return {"ok": False, "status": "FAILED", "steps": [{"action": "visual_autonomous", "verification": {"verified": False}}]}

    monkeypatch.setattr(server, "_ensure_computer_agent", lambda: FakeAgent())
    goals = server.DurableGoalManager(tmp_path / "goals.db")
    monkeypatch.setattr(server, "execution_goals", goals)
    calls = []
    async def dispatch(goal, goal_id):
        calls.append((goal, goal_id))
        return {"result": {"ok": False, "status": "FAILED", "steps": [
            {"action": "visual_autonomous", "verification": {"verified": False}}]}}
    monkeypatch.setattr(server, "_run_computer_goal", dispatch)
    client = TestClient(server.app)
    observed = client.get("/computer/observe?screen=true").json()
    planned = client.post("/computer/plan", json={"goal": "select profile"}).json()
    executed = client.post("/computer/run", json={"goal": "select profile", "confirmed": True}).json()

    assert observed["last_observation"]["screen"]["ok"] is True
    assert planned["status"] == "PLANNED" and planned["executed"] is False
    assert executed["status"] == "FAILED" and executed["steps"][0]["verification"]["verified"] is False
    assert calls[0][0] == "select profile"
    assert goals.get_goal(calls[0][1]) is not None
    goals._db.close()


def test_startup_computer_agent_has_screen_observer():
    with TestClient(server.app):
        assert isinstance(server.computer_agent.vision, server.LocalScreenObserver)
