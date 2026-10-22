from __future__ import annotations

import re
from typing import Any

from .capability_graph import CapabilityGraph


class CapabilityGapDetector:
    """Detects missing high-level capabilities without silently installing tools."""

    RULES: list[tuple[str, re.Pattern[str]]] = [
        ("video_editing", re.compile(r"\b(video|clip|movie|mp4|mov|mkv|subtitle)\b", re.I)),
        ("audio_editing", re.compile(r"\b(audio|voice|podcast|mix|noise|volume)\b", re.I)),
        ("image_editing", re.compile(r"\b(image|photo|picture|crop|resize|design|draw)\b", re.I)),
        ("document_editing", re.compile(r"\b(document|docx|pdf|report|resume|format)\b", re.I)),
        ("presentation_editing", re.compile(r"\b(presentation|slides?|pptx|deck)\b", re.I)),
        ("code_editing", re.compile(r"\b(code|repo|project|debug|build|test)\b", re.I)),
    ]

    def __init__(self, graph: CapabilityGraph | None = None) -> None:
        self.graph = graph or CapabilityGraph()

    def detect(self, goal: str, installed_names: list[str] | None = None) -> dict[str, Any]:
        text = str(goal or "")
        matches = [capability for capability, pattern in self.RULES if pattern.search(text)]
        if not matches:
            return {"ok": True, "capability": None, "gap": False, "message": "No high-level capability gap detected."}
        if len(matches) > 1:
            return {"ok": True, "capability": None, "gap": False,
                    "needs_clarification": True, "candidates": matches,
                    "message": "Which part of this task should I prepare first?"}
        capability = matches[0]
        resolved = self.graph.resolve(capability, installed_names)
        if resolved["available"]:
            return {"ok": True, "capability": capability, "gap": False, "resolution": resolved}
        return {
            "ok": True,
            "capability": capability,
            "gap": True,
            "resolution": resolved,
            "approval_required": True,
            "message": "Capability provider is missing. AERIS should propose trusted options and wait for explicit approval before installing anything.",
        }
