from backend.computer.app_adapters.codex import CodexAdapter
from backend.orchestration.project_orchestrator import ProjectOrchestrator
from backend.orchestration.workspace_manager import WorkspaceManager
from backend.core.event_bus import EventBus


def test_codex_diagnostics_distinguish_detection_from_prompt_transport(monkeypatch, tmp_path):
    adapter = CodexAdapter()
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(adapter, "_running", lambda: [])
    monkeypatch.setattr("shutil.which", lambda _: None)
    result = adapter.discover()
    assert result["installed"] is False
    assert result["capabilities"]["send_prompt"] is False

    # A running desktop shell alone does not provide prompt transport.
    from types import SimpleNamespace
    monkeypatch.setattr(adapter, "_running", lambda: [SimpleNamespace(pid=123)])
    shell = adapter.discover()
    assert shell["installed"] and shell["running"]
    assert not shell["capabilities"]["send_prompt"]


def test_orchestrator_exposes_adapter_diagnostics(tmp_path):
    orchestrator = ProjectOrchestrator(EventBus(), WorkspaceManager(tmp_path / "workspaces"))
    status = orchestrator.adapter_status()
    assert set(status) == {"cursor", "codex", "antigravity"}
    assert all("capabilities" in value for value in status.values())
