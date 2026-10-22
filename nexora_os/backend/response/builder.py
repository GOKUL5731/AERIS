"""Context retrieval for stronger responses without hardcoded verbosity."""

from __future__ import annotations

import time
from typing import Any

from ..core import DebugLogger, EventBus


class ResponseContextBuilder:
    """Builds LLM-ready response context from memory and parsed NLP state."""

    def __init__(self, bus: EventBus, memory: Any | None = None) -> None:
        self.bus = bus
        self.memory = memory
        self.log = DebugLogger("responses")
        self.log.started(memory_available=memory is not None)

    def build(self, session_id: str, user_text: str, nlp: dict[str, Any]) -> dict[str, Any]:
        started = time.perf_counter()
        conversation_context = ""
        if self.memory and hasattr(self.memory, "build_context_string"):
            conversation_context = self.memory.build_context_string(session_id, n=8)
        payload = {
            "session_id": session_id,
            "user_text": user_text,
            "language": nlp.get("language", "en"),
            "intent": nlp.get("intent", "conversation.answer"),
            "entities": nlp.get("entities", {}),
            "conversation_context": conversation_context,
            "instructions": (
                "Use the conversation context when relevant. Answer naturally, with enough detail "
                "for the user's request, and preserve Tamil-English style when the user uses it."
            ),
            "latency_ms": round((time.perf_counter() - started) * 1000, 3),
        }
        self.bus.publish("response.context.ready", payload, source="responses")
        self.log.response(intent=payload["intent"], language=payload["language"], context_chars=len(conversation_context))
        return payload


__all__ = ["ResponseContextBuilder"]
