from nexora_os.backend.neural.training import TrainingOrchestrator


def test_temporal_holdout_has_no_shared_goals():
    samples = [({"goal": goal}, "click") for goal in ["a", "b", "c", "d", "e", "f", "a", "g"]]
    train, test = TrainingOrchestrator._split(samples)
    assert {p["goal"] for p, _ in train}.isdisjoint({p["goal"] for p, _ in test})
    assert test == samples[6:]


def test_leakage_fields_cannot_enter_candidate_features():
    payload = TrainingOrchestrator._payload({
        "goal": "click Save", "quality": "VERIFIED", "reward": 1,
        "state_before": {"application": "editor", "result": {"verified": True}},
        "action": {"type": "click", "target": "Save", "verification": {"verified": True}, "reward": 1},
    }, include_candidate=True)
    assert payload["candidate_action"] == {"type": "click", "target": "Save"}
    assert payload["state_before"] == {"application": "editor"}
    assert "quality" not in payload


def test_no_promotion_without_independent_safety_and_controller_evaluation():
    trainer = TrainingOrchestrator(None, None)
    assert not trainer._can_promote("action_policy", {"accuracy": 1, "samples": 100,
        "baseline_accuracy": 0.5, "unsafe_action_proposal_rate": 0})


def test_failed_actions_are_not_imitation_targets(monkeypatch):
    trainer = TrainingOrchestrator(None, None)
    monkeypatch.setattr(trainer, "_train_multiclass", lambda name, model, samples, promote: samples)
    result = trainer.train_action_policy([
        {"goal": "a", "action": {"type": "bad"}, "verification": {"verified": False}},
        {"goal": "b", "action": {"type": "good"}, "verification": {"verified": True}},
    ])
    assert [label for _, label in result] == ["good"]


def test_small_dataset_never_evaluates_on_training_data():
    trainer = TrainingOrchestrator(None, None)
    result = trainer.train_action_policy([
        {"goal": "a", "action": {"type": "click"}, "verification": {"verified": True}},
    ])
    assert result["status"] == "INSUFFICIENT_HOLDOUT"
