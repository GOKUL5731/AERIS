from __future__ import annotations

from nexora_os.backend.learning import ExperienceEpisode, ExperienceStore


def test_experience_store_records_sanitized_success(tmp_path) -> None:
    store = ExperienceStore(tmp_path / "experience.db")

    result = store.record(
        ExperienceEpisode(
            goal="type password=super-secret into safe sandbox",
            category="SUCCESS",
            state_before={"window": "Sandbox", "password": "super-secret"},
            action={"type": "CLICK_POINTER", "target": {"name": "Save"}, "token": "abc"},
            expected_result="Save button activates",
            observed_result={"dialog": "Saved"},
            verification={"verified": True, "authorization": "Bearer abc"},
            reward=1.0,
            state_after={"window": "Sandbox", "status": "Saved"},
            metadata={"app_version": "test"},
        )
    )

    assert result["ok"] is True
    episode = result["episode"]
    assert episode["category"] == "SUCCESS"
    assert episode["goal"] == "type password=[REDACTED] into safe sandbox"
    assert episode["state_before"]["password"] == "[REDACTED]"
    assert episode["action"]["token"] == "[REDACTED]"
    assert episode["verification"]["authorization"] == "[REDACTED]"


def test_experience_store_persists_failures_for_replay(tmp_path) -> None:
    path = tmp_path / "experience.db"
    store = ExperienceStore(path)
    store.record(
        {
            "goal": "click save in randomized sandbox",
            "category": "FAILURE",
            "state_before": {"controls": [{"name": "Save"}, {"name": "Delete"}]},
            "action": {"type": "CLICK_POINTER", "target": "Delete"},
            "expected_result": "Save activates",
            "observed_result": {"activated": "Delete"},
            "verification": {"verified": False},
            "reward": -0.5,
            "error_type": "WRONG_TARGET",
            "quality": "VERIFIED_HIGH",
        }
    )

    reloaded = ExperienceStore(path)
    failures = reloaded.list(category="FAILURE")

    assert len(failures) == 1
    assert failures[0]["error_type"] == "WRONG_TARGET"
    assert reloaded.status()["categories"]["FAILURE"] == 1
