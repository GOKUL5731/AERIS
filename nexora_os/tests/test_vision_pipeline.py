"""Tests for current-frame vision analysis pipeline."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def assert_true(value, message: str) -> None:
    if not value:
        raise AssertionError(message)


class _StubFrame:
    shape = (480, 640, 3)

    def mean(self) -> float:
        return 112.4


def test_vision_pipeline_with_provided_frame() -> None:
    from backend.core import EventBus
    from backend.vision.pipeline import VisionPipeline

    class DeterministicVision(VisionPipeline):
        def _detect_objects(self, frame):  # type: ignore[override]
            return {"status": "ok", "provider": "stub", "items": [{"label": "person", "confidence": 0.7}]}

        def _run_ocr(self, frame):  # type: ignore[override]
            return {"status": "ok", "provider": "stub", "text": "Hello G", "lines": ["Hello G"]}

    bus = EventBus()
    vision = DeterministicVision(bus)
    result = vision.analyze_current_view(frame=_StubFrame(), intent_hint="vision.describe")
    assert_true(result["ok"], "vision analysis should succeed")
    assert_true(result["capture_source"] == "provided_frame", "provided frame should be used directly")
    assert_true(result["used_current_visual_data"], "pipeline must report current visual data usage")
    assert_true(result["scene"]["object_count"] == 1, "object count should reflect detection adapter")


def test_vision_pipeline_adapter_disable_paths() -> None:
    from backend.core import EventBus
    from backend.vision.pipeline import VisionPipeline

    bus = EventBus()
    vision = VisionPipeline(bus)
    result = vision.analyze_current_view(
        frame=_StubFrame(),
        intent_hint="vision.ocr",
        enable_object_detection=False,
        enable_ocr=False,
    )
    assert_true(result["objects"]["status"] == "disabled", "object adapter should be disabled when requested")
    assert_true(result["ocr"]["status"] == "disabled", "ocr adapter should be disabled when requested")


def main() -> None:
    tests = [test_vision_pipeline_with_provided_frame, test_vision_pipeline_adapter_disable_paths]
    passed = 0
    for test in tests:
        test()
        passed += 1
        print(f"PASS {test.__name__}", flush=True)
    print(f"\nVision tests: {passed}/{len(tests)} passed", flush=True)


if __name__ == "__main__":
    main()
