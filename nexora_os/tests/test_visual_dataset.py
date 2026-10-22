from nexora_os.backend.learning.visual_dataset import VisualDatasetStore


def test_catalog_keeps_evaluation_benchmarks_out_of_training() -> None:
    catalog = {entry["id"]: entry for entry in VisualDatasetStore.catalog()}
    assert catalog["screenspot"]["role"] == "evaluation_only"
    assert catalog["mind2web"]["role"] == "training_candidate"
    assert all(entry["automatic_download"] is False for entry in catalog.values())


def test_visual_dataset_requires_independent_verified_owner_example(tmp_path) -> None:
    reference = tmp_path / "flower.png"
    reference.write_bytes(b"owner reference image")
    store = VisualDatasetStore(tmp_path / "visual_training.db")

    recorded = store.record({
        "reference_path": reference,
        "task": "Draw a flower",
        "target_app": "Paint",
        "plan": {"strokes": 12},
        "observation": {"screen_hash": "abc", "screenshot": "must-not-store"},
        "verification": {"verified": True, "independent_evidence": True},
        "human_approved": True,
        "quality_score": 0.9,
    })

    assert recorded["ok"] is True
    assert "screenshot" not in recorded["episode"]["observation"]
    assert store.status()["eligible_examples"] == 1
    exported = store.export_manifest(tmp_path / "manifest.jsonl")
    assert exported["eligible_examples"] == 1


def test_visual_dataset_rejects_unapproved_or_unverified_examples(tmp_path) -> None:
    store = VisualDatasetStore(tmp_path / "visual_training.db")
    result = store.record({
        "reference_sha256": "a" * 64,
        "task": "Draw a flower",
        "target_app": "Paint",
        "verification": {"verified": True, "independent_evidence": True},
        "human_approved": False,
        "quality_score": 1.0,
    })
    assert result["ok"] is True
    assert store.status()["eligible_examples"] == 0
