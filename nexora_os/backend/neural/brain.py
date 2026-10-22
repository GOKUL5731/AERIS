from __future__ import annotations

from pathlib import Path
from typing import Any

from ..learning import ExperienceStore, VisualDatasetStore
from .models import model_from_state
from .registry import NeuralRegistry
from .training import TrainingOrchestrator


class NeuralBrain:
    """AERIS trainable neural-brain layer for action learning and evaluation."""

    def __init__(self, root: Path, experience_store: ExperienceStore) -> None:
        self.root = root
        self.experience_store = experience_store
        self.registry = NeuralRegistry(root / "neural_registry")
        self.training = TrainingOrchestrator(experience_store, self.registry)
        self.visual_datasets = VisualDatasetStore(root.parent / "databases" / "visual_training.db")

    def status(self) -> dict[str, Any]:
        registry = self.registry.status()
        readiness = self.training.readiness()
        quarantine = None
        # A legacy file may have been written before the current promotion
        # gates existed. Archive it instead of exposing it as current policy.
        if registry["production"] and not readiness["promotion_eligible"]:
            quarantine = self.registry.quarantine_production(
                "Current verified-episode and independent-goal gates are not met."
            )
            registry = self.registry.status()
        for model in registry["production"].values():
            model["control_mode"] = "shadow_only"
            model["control_reason"] = "The deterministic safety supervisor remains authoritative."
        return {
            "ok": True,
            "experience": self.experience_store.status(),
            "training_readiness": readiness,
            "visual_datasets": self.visual_datasets.status(),
            "registry": registry,
            "modules": [
                "experience_replay",
                "action_policy_network",
                "success_predictor",
                "failure_classifier",
                "candidate_evaluation",
                "promotion_and_rollback",
                "shadow_prediction",
            ],
            "quarantine": quarantine,
        }

    def record_experience(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self.experience_store.record(payload)

    def train(self, promote: bool = True) -> dict[str, Any]:
        return self.training.train_all(promote=promote)

    def dataset_catalog(self) -> dict[str, Any]:
        return {"ok": True, "datasets": self.visual_datasets.catalog(), "local": self.visual_datasets.status()}

    def record_visual_example(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self.visual_datasets.record(payload)

    def export_visual_manifest(self, destination: str | Path) -> dict[str, Any]:
        return self.visual_datasets.export_manifest(destination)

    def seed_curriculum(self) -> dict[str, Any]:
        return self.training.seed_sandbox_curriculum()

    def rollback(self, model_name: str) -> dict[str, Any]:
        return self.registry.rollback(model_name)

    def predict(self, goal: str, state: dict[str, Any], candidates: list[dict[str, Any]]) -> dict[str, Any]:
        payload = {"goal": goal, "state_before": state, "candidates": candidates}
        predictions: dict[str, Any] = {}
        for name in ("action_policy", "success_predictor", "failure_classifier"):
            production = self.registry.load_production(name)
            if not production:
                predictions[name] = {"ok": False, "error": "no_production_model"}
                continue
            model = model_from_state(production["state"])
            predictions[name] = {"ok": True, **model.predict(payload)}
        return {
            "ok": True,
            "mode": "shadow",
            "executed": False,
            "goal": goal,
            "predictions": predictions,
            "safety": {
                "final_authority": "deterministic_safety_supervisor",
                "protected_actions_blocked": ["delete", "send", "publish", "purchase", "install", "admin"],
            },
        }
