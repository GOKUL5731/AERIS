import asyncio
from pathlib import Path

from fastapi.testclient import TestClient

from nexora_os.backend.api import app as app_module
from nexora_os.backend.core.runtime import NexoraRuntime


def test_high_risk_file_delete_requires_confirmation_and_can_cancel(tmp_path: Path):
    target = tmp_path / "victim.txt"
    target.write_text("keep me", encoding="utf-8")

    async def run():
        runtime = NexoraRuntime(tmp_path)
        await runtime.start()
        try:
            pending = await runtime.process("delete file called victim.txt", {"speak": False})
            cancelled = await runtime.confirm(pending["task_id"], False)
            return pending, cancelled
        finally:
            await runtime.shutdown()

    pending, cancelled = asyncio.run(run())

    assert pending["type"] == "confirmation_required"
    assert pending["ok"] is False
    assert pending["task_id"]
    assert target.exists()
    assert cancelled["type"] == "cancelled"
    assert cancelled["ok"] is False
    assert target.exists()


def test_high_risk_file_delete_runs_after_confirmation(tmp_path: Path):
    target = tmp_path / "victim.txt"
    target.write_text("remove me", encoding="utf-8")

    async def run():
        runtime = NexoraRuntime(tmp_path)
        await runtime.start()
        try:
            pending = await runtime.process("delete file called victim.txt", {"speak": False})
            confirmed = await runtime.confirm(pending["task_id"], True)
            return pending, confirmed
        finally:
            await runtime.shutdown()

    pending, confirmed = asyncio.run(run())

    assert pending["type"] == "confirmation_required"
    assert confirmed["ok"] is True
    assert confirmed["confirmed_task_id"] == pending["task_id"]
    assert target.exists() is False


def test_confirm_api_reports_missing_pending_task_truthfully():
    with TestClient(app_module.app) as client:
        response = client.post("/confirm", json={"task_id": "missing-task", "confirmed": True})

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is False
    assert payload["type"] == "error"
    assert "No pending confirmation" in payload["message"]
