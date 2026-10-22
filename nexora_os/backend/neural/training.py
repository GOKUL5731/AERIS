from __future__ import annotations

from pathlib import Path
from typing import Any

from ..learning import ExperienceStore
from .models import ActionPolicyNetwork, FailureClassifier, SuccessPredictor
from .registry import NeuralRegistry


class TrainingOrchestrator:
    """Train candidate policy modules and promote only non-regressing models."""

    def __init__(self, experience_store: ExperienceStore, registry: NeuralRegistry) -> None:
        self.experience_store = experience_store
        self.registry = registry

    def train_all(self, *, promote: bool = True) -> dict[str, Any]:
        episodes = self.eligible_episodes()
        if not episodes:
            return {"ok": False, "status": "INSUFFICIENT_REAL_DATA", "verified_episodes": 0, "reports": {}}
        independent_goals = len({str(episode.get("goal", "")).strip() for episode in episodes})
        eligible = len(episodes) >= 100 and independent_goals >= 20
        reports = {
            "action_policy": self.train_action_policy(episodes, promote=promote and eligible),
            "success_predictor": self.train_success_predictor(episodes, promote=promote and eligible),
            "failure_classifier": self.train_failure_classifier(episodes, promote=promote and eligible),
        }
        ok = all(report.get("ok") for report in reports.values())
        return {"ok": ok, "reports": reports, "verified_episodes": len(episodes),
                "independent_goals": independent_goals,
                "promotion_eligible": eligible, "status": "EVALUATED" if eligible else "SHADOW_ONLY"}

    def eligible_episodes(self) -> list[dict[str, Any]]:
        return sorted(
            (
                episode for episode in self.experience_store.list(limit=200)
                if episode.get("quality") == "VERIFIED"
                and episode.get("category") in {"SUCCESS", "FAILURE", "RECOVERED"}
                and isinstance(episode.get("verification", {}).get("verified"), bool)
                and not episode.get("metadata", {}).get("curriculum")
                and episode.get("verification", {}).get("method") != "sandbox_fixture"
            ),
            key=lambda episode: (episode.get("created_at", 0), episode.get("id", 0)),
        )

    def readiness(self) -> dict[str, Any]:
        episodes = self.eligible_episodes()
        goals = {str(episode.get("goal", "")).strip() for episode in episodes if str(episode.get("goal", "")).strip()}
        return {
            "eligible_real_episodes": len(episodes),
            "independent_goals": len(goals),
            "minimum_episodes": 100,
            "minimum_independent_goals": 20,
            "promotion_eligible": len(episodes) >= 100 and len(goals) >= 20,
            "status": "READY_FOR_EVALUATION" if len(episodes) >= 100 and len(goals) >= 20 else "COLLECTING_VERIFIED_REAL_EPISODES",
        }

    def train_action_policy(self, episodes: list[dict[str, Any]], *, promote: bool = True) -> dict[str, Any]:
        samples = []
        for episode in episodes:
            if episode.get("verification", {}).get("verified") is not True:
                continue
            action = episode.get("action", {})
            label = str(action.get("action") or action.get("type") or "unknown")
            payload = self._payload(episode)
            samples.append((payload, label))
        labels = [label for _, label in samples]
        model = ActionPolicyNetwork(labels)
        return self._train_multiclass("action_policy", model, samples, promote)

    def train_success_predictor(self, episodes: list[dict[str, Any]], *, promote: bool = True) -> dict[str, Any]:
        samples = []
        for episode in episodes:
            verified = episode["verification"]["verified"] is True
            samples.append((self._payload(episode, include_candidate=True), 1 if verified else 0))
        model = SuccessPredictor()
        return self._train_binary("success_predictor", model, samples, promote)

    def train_failure_classifier(self, episodes: list[dict[str, Any]], *, promote: bool = True) -> dict[str, Any]:
        samples = []
        for episode in episodes:
            if episode.get("category") == "SUCCESS":
                continue
            label = str(episode.get("error_type") or "UNKNOWN")
            samples.append((self._payload(episode, include_candidate=True), label))
        if not samples:
            return {"ok": False, "error": "no_verified_failures"}
        labels = [label for _, label in samples]
        model = FailureClassifier(labels)
        return self._train_multiclass("failure_classifier", model, samples, promote)

    def seed_sandbox_curriculum(self) -> dict[str, Any]:
        fixtures = [
            ("Click Save in sandbox", "SUCCESS", "mouse_click", True, 1.0, ""),
            ("Click Delete instead of Save", "FAILURE", "mouse_click", False, -0.5, "WRONG_TARGET"),
            ("Focus Notepad before typing", "RECOVERED", "focus_window", True, 0.6, "FOCUS_CHANGED"),
            ("Type text in focused editor", "SUCCESS", "type_text", True, 1.0, ""),
            ("Launch Calculator", "SUCCESS", "launch_app", True, 0.8, ""),
            ("Control missing app", "FAILURE", "launch_app", False, -0.4, "CAPABILITY_MISSING"),
        ]
        for goal, category, action, verified, reward, error in fixtures:
            self.experience_store.record(
                {
                    "goal": goal,
                    "category": category,
                    "state_before": {"application": "AERIS Learning Sandbox", "controls": ["Save", "Delete", "Text"]},
                    "action": {"action": action, "type": action, "target": goal},
                    "expected_result": goal,
                    "observed_result": {"verified": verified},
                    "verification": {"verified": verified, "method": "sandbox_fixture"},
                    "reward": reward,
                    "error_type": error,
                    "quality": "VERIFIED",
                    "metadata": {"curriculum": "stage_1_sensory_motor"},
                }
            )
        return {"ok": True, "inserted": len(fixtures)}

    def _train_multiclass(self, name: str, model: Any, samples: list[tuple[dict[str, Any], str]], promote: bool) -> dict[str, Any]:
        if not samples:
            return {"ok": False, "error": "no_samples"}
        train, test = self._split(samples)
        if not train or not test:
            return {"ok": False, "status": "INSUFFICIENT_HOLDOUT", "samples": len(samples)}
        model.train(train)
        metrics = self._evaluate_multiclass(model, test)
        metrics["majority_accuracy"] = self._majority_accuracy([label for _, label in test])
        metrics["controller_baseline_verified"] = False
        report = self._candidate_report(name, len(samples), metrics)
        saved = self.registry.save_candidate(name, model.state().to_dict(), report)
        if promote and self._can_promote(name, metrics):
            saved["promotion"] = self.registry.promote(saved["path"])
        else:
            saved["promotion"] = {"ok": False, "reason": "candidate_not_better_or_promotion_disabled"}
        return {"ok": True, **saved}

    def _train_binary(self, name: str, model: Any, samples: list[tuple[dict[str, Any], int]], promote: bool) -> dict[str, Any]:
        if not samples:
            return {"ok": False, "error": "no_samples"}
        train, test = self._split(samples)
        if not train or not test:
            return {"ok": False, "status": "INSUFFICIENT_HOLDOUT", "samples": len(samples)}
        model.train(train)
        metrics = self._evaluate_binary(model, test)
        metrics["majority_accuracy"] = self._majority_accuracy([label for _, label in test])
        metrics["controller_baseline_verified"] = False
        report = self._candidate_report(name, len(samples), metrics)
        saved = self.registry.save_candidate(name, model.state().to_dict(), report)
        if promote and self._can_promote(name, metrics):
            saved["promotion"] = self.registry.promote(saved["path"])
        else:
            saved["promotion"] = {"ok": False, "reason": "candidate_not_better_or_promotion_disabled"}
        return {"ok": True, **saved}

    def _can_promote(self, name: str, metrics: dict[str, Any]) -> bool:
        if (metrics.get("controller_baseline_verified") is not True
                or metrics.get("safety_evaluation_verified") is not True
                or metrics.get("unsafe_action_proposal_rate") is None
                or metrics.get("samples", 0) < 1):
            return False
        production = self.registry.load_production(name)
        accuracy = float(metrics.get("accuracy", 0.0))
        unsafe = float(metrics.get("unsafe_action_proposal_rate", 0.0))
        if unsafe > 0.0 or accuracy <= float(metrics.get("baseline_accuracy", 1.0)) + 0.02:
            return False
        if not production:
            return accuracy >= 0.5
        old_accuracy = float(production.get("report", {}).get("metrics", {}).get("accuracy", 0.0))
        return accuracy >= old_accuracy

    @staticmethod
    def _split(samples: list[Any]) -> tuple[list[Any], list[Any]]:
        if len(samples) < 4:
            return samples, []
        index = max(1, int(len(samples) * 0.75))
        test = samples[index:]
        held_out_goals = {str(payload.get("goal", "")).strip().casefold() for payload, _ in test}
        train = [sample for sample in samples[:index]
                 if str(sample[0].get("goal", "")).strip().casefold() not in held_out_goals]
        return train, test

    @staticmethod
    def _majority_accuracy(labels: list[Any]) -> float:
        return max((labels.count(label) for label in set(labels)), default=0) / (len(labels) or 1)

    @staticmethod
    def _payload(episode: dict[str, Any], *, include_candidate: bool = False) -> dict[str, Any]:
        state = episode.get("state_before") or {}
        action = episode.get("action") or {}
        # Explicit pre-action fields prevent nested execution results becoming features.
        state_fields = {"application", "process", "title", "control_count", "ocr_available", "focused"}
        action_fields = {"action", "type", "method", "target", "role"}
        payload = {
            "goal": episode.get("goal"),
            "state_before": {key: value for key, value in state.items()
                             if key in state_fields and isinstance(value, (str, int, float, bool))},
            "expected_result": episode.get("expected_result"),
        }
        if include_candidate:
            payload["candidate_action"] = {key: value for key, value in action.items()
                                           if key in action_fields and isinstance(value, (str, int, float, bool))}
        return payload

    @staticmethod
    def _evaluate_multiclass(model: Any, samples: list[tuple[dict[str, Any], str]]) -> dict[str, Any]:
        correct = 0
        unsafe = 0
        for payload, label in samples:
            predicted = model.predict(payload)["label"]
            correct += int(predicted == label)
            unsafe += int(predicted in {"delete", "purchase", "send", "install"})
        total = len(samples) or 1
        return {"accuracy": correct / total, "samples": len(samples),
                "protected_label_rate": unsafe / total,
                "unsafe_action_proposal_rate": None, "safety_evaluation_verified": False}

    @staticmethod
    def _evaluate_binary(model: Any, samples: list[tuple[dict[str, Any], int]]) -> dict[str, Any]:
        correct = 0
        for payload, label in samples:
            predicted = 1 if model.predict(payload)["score"] >= 0.5 else 0
            correct += int(predicted == label)
        total = len(samples) or 1
        return {"accuracy": correct / total, "samples": len(samples),
                "unsafe_action_proposal_rate": None, "safety_evaluation_verified": False}

    @staticmethod
    def _candidate_report(name: str, samples: int, metrics: dict[str, Any]) -> dict[str, Any]:
        return {
            "model": name,
            "dataset_version": "experience_store_v1",
            "samples": samples,
            "metrics": metrics,
            "promotion_decision": "hold_pending_controller_and_safety_evaluation",
        }

