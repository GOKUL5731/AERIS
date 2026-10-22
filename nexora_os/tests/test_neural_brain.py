from __future__ import annotations

from fastapi.testclient import TestClient

from nexora_os.backend.api.app import app
from nexora_os.backend.learning import ExperienceStore
from nexora_os.backend.neural import NeuralBrain


def test_neural_brain_seeds_evaluates_and_predicts_in_shadow(tmp_path) -> None:
    store = ExperienceStore(tmp_path / "experience.db")
    brain = NeuralBrain(tmp_path / "models", store)

    seeded = brain.seed_curriculum()
    trained = brain.train(promote=True)
    status = brain.status()
    prediction = brain.predict(
        "Click Save in sandbox",
        {"application": "AERIS Learning Sandbox", "controls": ["Save", "Delete"]},
        [{"action": "mouse_click", "target": "Save"}],
    )

    assert seeded["ok"] is True
    assert trained["ok"] is False
    assert trained["status"] == "INSUFFICIENT_REAL_DATA"
    assert trained["verified_episodes"] == 0
    assert status["registry"]["production"] == {}
    assert prediction["ok"] is True
    assert prediction["mode"] == "shadow"
    assert prediction["executed"] is False
    assert prediction["predictions"]["action_policy"]["ok"] == (
        "action_policy" in status["registry"]["production"]
    )


def test_neural_brain_records_sanitized_experience(tmp_path) -> None:
    store = ExperienceStore(tmp_path / "experience.db")
    brain = NeuralBrain(tmp_path / "models", store)

    result = brain.record_experience(
        {
            "goal": "remember token=private",
            "category": "DEMONSTRATION",
            "state_before": {"token": "private"},
            "action": {"action": "focus_window"},
            "expected_result": "Window focused",
            "observed_result": {"focused": True},
            "verification": {"verified": True},
            "reward": 0.4,
        }
    )

    assert result["ok"] is True
    assert result["episode"]["goal"] == "remember token=[REDACTED]"
    assert result["episode"]["state_before"]["token"] == "[REDACTED]"


def test_neural_api_contract() -> None:
    with TestClient(app) as client:
        seed = client.post("/neural/curriculum/seed")
        assert seed.status_code == 200
        assert seed.json()["ok"] is True

        train = client.post("/neural/train", json={"promote": True})
        assert train.status_code == 200
        assert train.json()["ok"] is False
        # A developer's persisted verified episodes may already satisfy the
        # data-volume gate. Promotion must still remain denied in both cases.
        assert train.json()["status"] in {"INSUFFICIENT_REAL_DATA", "SHADOW_ONLY"}

        status = client.get("/neural/status")
        assert status.status_code == 200
        if train.json()["status"] == "INSUFFICIENT_REAL_DATA":
            assert train.json()["reports"] == {}
        else:
            assert train.json()["reports"]

        predict = client.post(
            "/neural/predict",
            json={
                "goal": "Click Save in sandbox",
                "state": {"application": "AERIS Learning Sandbox"},
                "candidates": [{"action": "mouse_click", "target": "Save"}],
            },
        )
        assert predict.status_code == 200
        assert predict.json()["executed"] is False


def test_neural_rollback_reports_absent_archive(tmp_path) -> None:
    brain = NeuralBrain(tmp_path / "models", ExperienceStore(tmp_path / "experience.db"))

    result = brain.rollback("action_policy")

    assert result["ok"] is False
    assert result["error"] == "no_archived_model"
