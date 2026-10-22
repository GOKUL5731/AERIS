from __future__ import annotations

import asyncio

from nexora_os.backend.learning import ExperienceStore, ResearchStore
from nexora_os.backend.learning import ProcedureRetriever, ScenarioCatalog
from nexora_os.backend.neural import NeuralBrain
from nexora_os.backend.providers.base import ProviderResponse
from nexora_os.backend.providers.evaluation import ModelEvaluator


def test_research_goal_starts_blocked_without_owner_approval(tmp_path) -> None:
    store = ResearchStore(tmp_path / "research.db")
    goal = store.create("Learn a new UI pattern", required_capability="browser", owner_approved=False)

    assert goal["state"] == "BLOCKED"
    source = store.add_source(goal["id"], {"url": "https://example.com/doc", "license": "MIT"})
    assert source["ok"] is True
    assert source["goal"]["sources"][0]["untrusted"] is True


def test_neural_status_quarantines_legacy_promoted_checkpoint(tmp_path) -> None:
    brain = NeuralBrain(tmp_path / "models", ExperienceStore(tmp_path / "experience.db"))
    candidate = brain.registry.save_candidate("action_policy", {"kind": "legacy"}, {"metrics": {"accuracy": 1.0}})
    assert brain.registry.promote(candidate["path"])["ok"] is True

    status = brain.status()

    assert status["registry"]["production"] == {}
    assert status["quarantine"]["ok"] is True


def test_reasoning_probe_reports_unconfigured_without_sending_request() -> None:
    class ProviderManager:
        async def health(self, provider, refresh=False):
            return {"configured": False}

    result = asyncio.run(ModelEvaluator(ProviderManager()).probe_reasoning("GROQ"))

    assert result["state"] == "UNCONFIGURED"
    assert result["inference_verified"] is False


def test_reasoning_probe_requires_exact_response() -> None:
    class ProviderManager:
        async def health(self, provider, refresh=False):
            return {"configured": True}

        async def generate(self, request, preferred_provider=""):
            return ProviderResponse("GROQ", "free-model", output="AERIS_PROBE_OK")

    result = asyncio.run(ModelEvaluator(ProviderManager()).probe_reasoning("GROQ"))

    assert result["state"] == "VERIFIED"
    assert result["inference_verified"] is True


def test_scenario_catalog_keeps_consequential_work_pending_confirmation() -> None:
    scenarios = ScenarioCatalog().status()
    send = next(item for item in scenarios["scenarios"] if item["id"] == "external-send")

    assert scenarios["automatic_personal_desktop_execution"] is False
    assert send["owner_approval_required"] is True
    assert "send remains pending confirmation" in send["verification"]


def test_procedure_retriever_returns_only_verified_matching_evidence(tmp_path) -> None:
    store = ExperienceStore(tmp_path / "experience.db")
    store.record({
        "goal": "focus browser profile chooser", "category": "SUCCESS", "quality": "VERIFIED",
        "state_before": {"application": "Google Chrome"},
        "action": {"method": "uia", "type": "activate_control"},
        "expected_result": "profile focused", "observed_result": {"focused": True},
        "verification": {"verified": True}, "reward": 1,
    })
    store.record({
        "goal": "delete account", "category": "FAILURE", "quality": "VERIFIED",
        "state_before": {"application": "Google Chrome"}, "action": {"method": "pointer_drag"},
        "expected_result": "", "observed_result": {}, "verification": {"verified": False}, "reward": -1,
    })

    result = ProcedureRetriever(store).suggest("focus Chrome profile", {"application": "Google Chrome"})

    assert result["status"] == "READY"
    assert result["suggestions"][0]["method"] == "uia"
    assert result["execution_authority"] == "none"
