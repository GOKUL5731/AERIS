"""Smoke tests for active debug stabilization modules."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def assert_true(value, message: str) -> None:
    if not value:
        raise AssertionError(message)


def test_event_bus_and_conversation_memory() -> None:
    from backend.core import EventBus
    from backend.memory.conversation import ConversationMemory

    bus = EventBus(history_limit=10)
    events = []
    bus.subscribe("conversation.*", events.append)
    with tempfile.TemporaryDirectory() as temp_dir:
        db = Path(temp_dir) / "test_conversation.db"
        memory = ConversationMemory(db, bus, max_turns=3)
        memory.clear_session("unit")
        memory.add_turn("unit", "user", "chrome open pannu", "ta-en")
        memory.add_turn("unit", "assistant", "Opening Chrome.", "en")
        context = memory.build_context_string("unit", n=2)
        memory.close()

    assert_true("chrome open pannu" in context, "conversation context should include recent user turn")
    assert_true(events, "conversation memory should publish events")
    assert_true(bus.stats()["published_count"] >= 3, "event bus should count published events")


def test_nlp_examples() -> None:
    from backend.core import EventBus
    from backend.nlp import NLPPipeline

    nlp = NLPPipeline(EventBus())
    cases = {
        "chrome open pannu": ("app.open", "workflow", "chrome"),
        "camera ah start pannu": ("camera.start", "workflow", None),
        "what is weather in Chennai": ("weather.query", "planner", None),
        "jarvis spotify open": ("app.open", "workflow", "spotify"),
        "create agent for my project": ("agent.create", "agents", None),
        "every morning run workflow": ("workflow.run", "workflow", None),
    }
    for text, expected in cases.items():
        result = nlp.parse(text)
        assert_true(result.intent == expected[0], f"{text} intent should be {expected[0]}")
        assert_true(result.route == expected[1], f"{text} route should be {expected[1]}")
        if expected[2]:
            assert_true(result.entities.get("app") == expected[2], f"{text} should extract app")


def test_stable_agents_lifecycle() -> None:
    from backend.agents import StableAgentRuntime
    from backend.core import EventBus
    from backend.nlp import NLPPipeline
    from backend.voice import VoiceRuntime

    bus = EventBus()
    runtime = StableAgentRuntime(bus, NLPPipeline(bus), VoiceRuntime(bus))
    started = runtime.start()
    assert_true(set(started["agents"]) == {"planner", "workflow", "voice"}, "only three stable agents should start")
    result = runtime.run("camera ah start pannu")
    assert_true(result["planner"]["route"] == "workflow", "planner should route camera start to workflow")
    health = runtime.health()
    assert_true(len(health) == 3, "health should report three agents")
    stopped = runtime.shutdown()
    assert_true(all(not item["alive"] for item in stopped["agents"].values()), "agents should shutdown cleanly")


def main() -> None:
    tests = [
        test_event_bus_and_conversation_memory,
        test_nlp_examples,
        test_stable_agents_lifecycle,
    ]
    passed = 0
    for test in tests:
        test()
        passed += 1
        print(f"PASS {test.__name__}", flush=True)
    print(f"\nStabilization tests: {passed}/{len(tests)} passed", flush=True)


if __name__ == "__main__":
    main()
