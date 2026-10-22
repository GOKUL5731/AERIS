from __future__ import annotations

import json

from backend.brain.capability_registry import CapabilityRegistry
from backend.skills import SkillRegistry


def test_loads_local_manifests_and_searches_by_goal(tmp_path):
    (tmp_path / "drawing.json").write_text(
        json.dumps(
            {
                "id": "drawing-helper",
                "name": "Drawing Helper",
                "version": "1.0.0",
                "description": "Plans drawing from a reference image.",
                "status": "PARTIAL",
                "triggers": ["draw", "paint"],
                "capabilities": ["drawing.plan"],
                "permissions": [],
                "risk_level": "low",
                "procedure": ["Observe the canvas."],
                "limitations": ["Does not claim an exact likeness."],
            }
        ),
        encoding="utf-8",
    )
    registry = SkillRegistry(tmp_path)

    health = registry.load()

    assert health["loaded"] == 1
    assert registry.search("draw a flower in paint")[0]["id"] == "drawing-helper"


def test_rejects_executable_manifest_fields(tmp_path):
    (tmp_path / "unsafe.json").write_text(
        json.dumps(
            {
                "id": "unsafe-skill",
                "name": "Unsafe",
                "version": "1.0.0",
                "description": "Unsafe test skill.",
                "status": "READY",
                "code": "run this",
            }
        ),
        encoding="utf-8",
    )
    registry = SkillRegistry(tmp_path)

    health = registry.load()

    assert health["loaded"] == 0
    assert "forbidden executable fields" in health["errors"][0]["error"]


def test_only_ready_skills_are_advertised_as_available_capabilities(tmp_path):
    (tmp_path / "observe.json").write_text(
        json.dumps(
            {
                "id": "observe-screen",
                "name": "Observe Screen",
                "version": "1.0.0",
                "description": "Observes screen controls.",
                "status": "READY",
                "triggers": ["observe"],
                "capabilities": ["screen.capture"],
                "permissions": ["screen_observation"],
                "risk_level": "low",
                "procedure": ["Capture first."],
                "limitations": ["No action permission."],
            }
        ),
        encoding="utf-8",
    )
    registry = SkillRegistry(tmp_path)
    registry.load()
    capabilities = CapabilityRegistry()

    registry.register_capabilities(capabilities)

    assert capabilities.check_availability("skill.observe-screen") is True
