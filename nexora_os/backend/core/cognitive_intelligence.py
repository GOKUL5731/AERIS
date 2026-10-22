from __future__ import annotations

import time
from pathlib import Path
from typing import Any


class CognitiveIntelligenceEngine:
    """Context and self-monitoring helper for the central runtime."""

    def __init__(self, root: Path, bus: Any, memory: Any, knowledge: Any, voice: Any, vision: Any) -> None:
        self.root = root
        self.bus = bus
        self.memory = memory
        self.knowledge = knowledge
        self.voice = voice
        self.vision = vision

    def build_unified_context(self, text: str, source: str, context: dict[str, Any]) -> dict[str, Any]:
        return {
            "input": text,
            "source": source,
            "created_at": time.time(),
            "conversation_history": context.get("conversation_history", ""),
            "conversation_messages": context.get("conversation_messages", []),
            "voice": self.voice.health() if hasattr(self.voice, "health") else {},
            "vision": self.vision.health() if hasattr(self.vision, "health") else {},
        }

    def self_monitor(self, text: str, result: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        ok = bool(result.get("ok", False))
        report = {
            "ok": True,
            "input_length": len(text),
            "result_ok": ok,
            "result_type": result.get("type", "unknown"),
            "needs_attention": not ok and result.get("type") != "confirmation_required",
        }
        self.bus.publish("cognition.self_monitor", report, "cognitive_intelligence")
        return report
