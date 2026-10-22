from fastapi.testclient import TestClient
from email.message import Message
from io import BytesIO
import json
import pytest

from nexora_os.backend.runtime_revision import RuntimeRevision, probe_running_revision


def test_source_revision_detects_changes_additions_and_deletions(tmp_path):
    backend = tmp_path / "backend"
    backend.mkdir()
    source = backend / "app.py"
    source.write_text("x = 1", encoding="utf-8")
    revision = RuntimeRevision(tmp_path)
    assert revision.status()["restart_required"] is False
    source.write_text("x = 2", encoding="utf-8")
    assert revision.status()["status"] == "SOURCE_CHANGED"
    source.write_text("x = 1", encoding="utf-8")
    added = backend / "tool.py"
    added.write_text("pass", encoding="utf-8")
    assert revision.status()["restart_required"] is True
    added.unlink()
    assert revision.status()["restart_required"] is False
    source.unlink()
    assert revision.status()["status"] == "UNAVAILABLE"


def test_data_and_credentials_do_not_enter_source_fingerprint(tmp_path):
    (tmp_path / "edge_agent.py").write_text("pass", encoding="utf-8")
    revision = RuntimeRevision(tmp_path)
    (tmp_path / ".env").write_text("SECRET=fixture", encoding="utf-8")
    (tmp_path / "memory.db").write_bytes(b"fixture")
    status = revision.status()
    assert status["restart_required"] is False
    assert status["execution_verified"] is False
    assert "SECRET" not in str(status) and str(tmp_path) not in str(status)


def test_version_endpoint_reports_import_snapshot_without_health_claim(tmp_path, monkeypatch):
    from nexora_os.backend import server
    (tmp_path / "edge_agent.py").write_text("pass", encoding="utf-8")
    revision = RuntimeRevision(tmp_path)
    monkeypatch.setattr(server, "runtime_revision", revision)
    response = TestClient(server.app).get("/api/runtime/version")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["status"] == "MATCHES_IMPORT_SNAPSHOT"
    (tmp_path / "edge_agent.py").write_text("changed", encoding="utf-8")
    assert TestClient(server.app).get("/api/runtime/version").json()["restart_required"] is True


@pytest.mark.parametrize("content_type,body,expected", [
    ("text/html", b"<html>login</html>", "VERSION_UNVERIFIED"),
    ("application/json", b"x" * 5000, "VERSION_UNVERIFIED"),
    ("application/json", b"[]", "VERSION_UNVERIFIED"),
    ("application/json", b"not-json", "VERSION_UNAVAILABLE"),
    ("application/json", json.dumps({"schema_version": 1, "status": "SOURCE_CHANGED", "restart_required": False}).encode(), "VERSION_UNVERIFIED"),
    ("application/json", json.dumps({"schema_version": 1, "status": "SOURCE_CHANGED", "restart_required": True}).encode(), "SOURCE_CHANGED"),
])
def test_loopback_version_probe_validates_protocol(monkeypatch, content_type, body, expected):
    from nexora_os.backend import runtime_revision
    response = BytesIO(body)
    response.headers = Message()
    response.headers["Content-Type"] = content_type
    class Opener:
        def open(self, url, timeout):
            assert url == "http://127.0.0.1:8000/api/runtime/version"
            assert timeout == 1
            return response
    monkeypatch.setattr(runtime_revision.request, "build_opener", lambda *args: Opener())
    result = probe_running_revision()
    assert result["status"] == expected
    assert "login" not in str(result)


def test_version_probe_never_follows_redirect():
    from nexora_os.backend.runtime_revision import _NoRedirect
    assert _NoRedirect().redirect_request(None, None, 302, "", {}, "https://example.com/login") is None


@pytest.mark.parametrize("port", [True, 0, 65536, "8000"])
def test_version_probe_rejects_invalid_ports(port):
    with pytest.raises(ValueError):
        probe_running_revision(port)
