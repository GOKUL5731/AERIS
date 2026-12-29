"""Tests for Cognitive Core foundational loop and persistence."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def assert_true(value, message: str) -> None:
    if not value:
        raise AssertionError(message)


def test_cognitive_memory_and_knowledge() -> None:
    from backend.core import EventBus
    from backend.knowledge import KnowledgeEngine
    from backend.memory import CognitiveMemory

    bus = EventBus()
    with tempfile.TemporaryDirectory() as temp_dir:
        db_root = Path(temp_dir)
        memory = CognitiveMemory(db_root / "memory.db", bus)
        knowledge = KnowledgeEngine(db_root / "knowledge.db", bus)
        memory.store(
            memory_type="semantic",
            session_id="u1",
            title="Python basics",
            content="Python is an interpreted language.",
            metadata={"source": "test"},
            confidence=0.8,
        )
        concept_id = knowledge.store_concept(
            topic="Python",
            concept="Interpreter",
            summary="Python executes via interpreter runtime.",
            source="unit_test",
            confidence=0.7,
            provenance="manual",
        )
        recent = memory.recent(session_id="u1")
        topics = knowledge.search_topic("Python")
        memory.close()
        knowledge.close()
    assert_true(bool(recent), "memory should return stored entries")
    assert_true(concept_id in {row["id"] for row in topics}, "knowledge should store and return concept")


def test_cognitive_core_process_loop() -> None:
    from backend.core.cognitive_core import CognitiveCoreRuntime

    with tempfile.TemporaryDirectory() as temp_dir:
        runtime = CognitiveCoreRuntime(Path(temp_dir))
        result = runtime.process("session-a", "learn python")
        shutdown = runtime.shutdown()
    assert_true("perceive" in result and "learn" in result, "cognitive loop should include full stages")
    assert_true(result["learn"]["knowledge_captured"], "learn command should persist knowledge capture")
    assert_true(shutdown["ok"], "shutdown should complete")


def test_cognitive_core_multimodal_cycle() -> None:
    from backend.core.cognitive_core import CognitiveCoreRuntime

    with tempfile.TemporaryDirectory() as temp_dir:
        runtime = CognitiveCoreRuntime(Path(temp_dir))
        runtime.voice_loop.activate = lambda: {"ok": True, "state": "listening"}  # type: ignore[method-assign]
        runtime.voice_loop.step = lambda respond_with_tts=False: {  # type: ignore[method-assign]
            "ok": True,
            "state": "listening",
            "speech_detected": True,
            "recognized_text": "what do you see",
            "nlp": {"intent": "vision.describe"},
            "tts": {"ok": True, "skipped": True},
        }
        runtime.voice_loop.on_audio_level = lambda rms: {"ok": True, "interrupted": True, "rms": rms}  # type: ignore[method-assign]
        runtime.vision.analyze_current_view = lambda **kwargs: {  # type: ignore[method-assign]
            "ok": True,
            "intent_hint": kwargs.get("intent_hint", ""),
            "used_current_visual_data": True,
            "scene": {"object_count": 1, "text_line_count": 0},
        }
        cycle = runtime.run_multimodal_cycle("session-v", interruption_rms=190.0)
        shutdown = runtime.shutdown()
    assert_true(cycle["ok"], "multimodal cycle should succeed")
    assert_true(cycle["mode"] == "processed", "multimodal cycle should process recognized voice text")
    assert_true(cycle["processing"]["execute"]["mode"] == "vision", "vision intent should route to vision execution")
    assert_true(cycle["interruption"]["interrupted"], "interruption state should be reported")
    assert_true(shutdown["voice_loop"]["state"] == "stopped", "voice loop should stop during shutdown")


def main() -> None:
    tests = [test_cognitive_memory_and_knowledge, test_cognitive_core_process_loop, test_cognitive_core_multimodal_cycle]
    passed = 0
    for test in tests:
        test()
        passed += 1
        print(f"PASS {test.__name__}", flush=True)
    print(f"\nCognitive tests: {passed}/{len(tests)} passed", flush=True)


if __name__ == "__main__":
    main()
