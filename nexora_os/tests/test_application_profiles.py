import json
import pytest

from nexora_os.backend.computer.application_profiles import ApplicationProfiles, control_identity
from nexora_os.edge_runtime import EdgeJournal


def sample():
    return {"ok": True, "process": "widgetlab", "binary_identity": "a" * 64,
            "title": "Private document", "pid": 42}, {
        "ok": True, "truncated": False, "controls": [
            {"name": "private typed text", "automation_id": "editor", "role": "EditControl"},
            {"name": "Tools", "automation_id": "menu", "role": "MenuItemControl"}]}


def test_unknown_application_profile_survives_restart_without_document_text(tmp_path):
    path = tmp_path / "profiles.db"
    window, inspection = sample()
    profiles = ApplicationProfiles(path)
    first = profiles.observe(window, inspection)
    window["title"] = "Different private document"
    assert profiles.observe(window, inspection)["application_id"] == first["application_id"]
    profiles.close()
    reopened = ApplicationProfiles(path)
    result = reopened.list()
    assert result[0]["observations"] == 2
    assert result[0]["structure"]["roles"] == {"EditControl": 1, "MenuItemControl": 1}
    assert result[0]["structure"]["capabilities_verified"] == []
    assert result[0]["training_eligible"] is False
    assert "private" not in json.dumps(result)
    assert "pid" not in json.dumps(result)
    reopened.close()


@pytest.mark.parametrize("change", ["truncated", "unobserved", "missing_binary"])
def test_unverified_or_partial_inspection_is_not_saved(tmp_path, change):
    window, inspection = sample()
    if change == "truncated": inspection["truncated"] = True
    if change == "unobserved": window["ok"] = False
    if change == "missing_binary": window.pop("binary_identity")
    profiles = ApplicationProfiles(tmp_path / "profiles.db")
    with pytest.raises(ValueError): profiles.observe(window, inspection)
    assert profiles.list() == []
    profiles.close()


def test_method_preference_reuses_identity_across_document_changes(tmp_path):
    window, inspection = sample()
    profiles = ApplicationProfiles(tmp_path / "profiles.db")
    app = profiles.observe(window, inspection)["application_id"]
    selector = control_identity(inspection["controls"][1])
    journal = EdgeJournal(tmp_path / "journal.db")
    journal.record_method(app, selector, "pointer", False)
    journal.record_method(app, selector, "invoke", True)
    window["title"] = "Other document"
    same_app = profiles.observe(window, inspection)["application_id"]
    assert journal.rank_methods(same_app, selector, ["pointer", "invoke"])[0] == "invoke"
    window["binary_identity"] = "b" * 64
    upgraded = profiles.observe(window, inspection)["application_id"]
    assert upgraded != app
    assert journal.rank_methods(upgraded, selector, ["pointer", "invoke"])[0] == "pointer"
    journal.close()
    profiles.close()


def test_control_identity_uses_semantic_id_not_changing_text():
    assert control_identity({"automation_id": "result", "name": "0", "role": "TextControl"}) == control_identity(
        {"automation_id": "result", "name": "12", "role": "TextControl"})


def test_profile_endpoint_does_not_create_or_invent_profiles(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from nexora_os.backend import server
    path = tmp_path / "profiles.db"
    monkeypatch.setattr(server, "APPLICATION_PROFILE_PATH", path)
    response = TestClient(server.app).get("/api/applications/profiles")
    assert response.json()["profiles"] == []
    assert not path.exists()
    assert response.headers["cache-control"] == "no-store"
    profiles = ApplicationProfiles(path)
    profiles.observe(*sample())
    profiles.close()
    response = TestClient(server.app).get("/api/applications/profiles")
    assert response.json()["profiles"][0]["status"] == "OBSERVED"
    assert response.json()["capabilities_verified"] is False


@pytest.mark.parametrize("uncertain",[False,True])
def test_visual_executor_reuses_observed_application_method_after_document_change(tmp_path, monkeypatch,uncertain):
    from nexora_os import edge_agent, visible_controls, screen_planner
    from types import SimpleNamespace
    window, inspection = sample()
    window.update(native_handle=123, title="WidgetLab - first document", pid=7)
    monkeypatch.setattr(edge_agent, "RUNTIME_DIRECTORY", tmp_path)
    monkeypatch.setattr(edge_agent, "observe_desktop", lambda *args: {"ok": True})
    monkeypatch.setattr(edge_agent, "focus_window", lambda *args: {"ok": True})
    monkeypatch.setattr(edge_agent, "active_window_snapshot", lambda: window)
    monkeypatch.setattr(edge_agent, "window_snapshot", lambda *args: window)
    monkeypatch.setattr(edge_agent, "_safe_perceive_window", lambda *args, **kwargs: ({"ok": True, "fingerprint": "frame"}, None))
    monkeypatch.setattr(edge_agent, "visible_controls_with_bounds", lambda *args: inspection)
    async def propose(*args,**kwargs):
        return {"status":"PROPOSED","control":dict(inspection["controls"][1],preferred_method="pointer",score=1000)}
    monkeypatch.setattr(screen_planner,"propose_control",propose)
    monkeypatch.setattr(screen_planner,"remember_control",lambda *args:None)
    methods = []
    def activate(*args, **kwargs):
        method = kwargs["method"]
        methods.append(method)
        if uncertain:
            raise RuntimeError("Verification timed out after input")
        return {"ok": method == "invoke", "input_sent": method == "invoke",
                "verification": {"verified": method == "invoke"}}
    monkeypatch.setattr(visible_controls, "VisibleControls", lambda **kwargs: SimpleNamespace(activate=activate))
    first = edge_agent.visual_autonomous_action("click Tools", "WidgetLab")
    if uncertain:
        assert not first["ok"] and first["input_sent"] is None and methods==["pointer"]
        return
    window["title"] = "WidgetLab - different document"
    second = edge_agent.visual_autonomous_action("click Tools", "WidgetLab")
    assert first["ok"] and second["ok"]
    assert methods == ["pointer", "invoke", "invoke"]
    assert first["application_profile"]["application_id"] == second["application_profile"]["application_id"]


def test_success_counts_do_not_promote_a_procedure(tmp_path):
    journal = EdgeJournal(tmp_path / "journal.db")
    for _ in range(5): journal.record_method("widget", "menu", "invoke", True)
    procedure = journal.status()["procedures"][0]
    assert procedure["state"] == "EXPERIMENTAL"
    assert procedure["independently_audited"] is False
    assert procedure["training_eligible"] is False
    journal.close()


def test_shared_host_without_application_identity_is_not_profiled(tmp_path):
    window, inspection = sample()
    window["process"] = "ApplicationFrameHost"
    profiles = ApplicationProfiles(tmp_path / "profiles.db")
    with pytest.raises(ValueError, match="Shared host"):
        profiles.observe(window, inspection)
    window["hosted_application_id"] = "package-one"
    first = profiles.observe(window, inspection)
    window["hosted_application_id"] = "package-two"
    second = profiles.observe(window, inspection)
    assert first["application_id"] != second["application_id"]
    profiles.close()
