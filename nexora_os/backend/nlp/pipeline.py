"""Tamil-English command understanding with deterministic fallbacks."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Any

from ..core import DebugLogger, EventBus


TAMIL_HINTS = {"pannu", "panunga", "ah", "la", "iruka", "venum", "sollu", "enna", "eppadi"}
OPEN_KEYWORDS = {"open", "launch", "start", "pannu", "panunga", "run"}
CLOSE_KEYWORDS = {"close", "quit", "exit", "stop", "kill", "terminate", "end"}
CAMERA_KEYWORDS = {"camera", "webcam", "vision", "cam"}
VOICE_KEYWORDS = {"voice", "speak", "listen", "mic", "microphone"}
WORKFLOW_KEYWORDS = {"workflow", "automation", "automate"}
WEATHER_KEYWORDS = {"weather", "temperature", "rain", "forecast"}
APP_KEYWORDS = {"chrome", "spotify", "notepad", "calculator", "settings", "explorer",
                "firefox", "edge", "word", "excel", "powerpoint", "vscode", "code",
                "terminal", "cmd", "powershell", "paint", "vlc", "discord", "telegram",
                "whatsapp", "teams", "zoom", "slack", "obs", "brave", "opera", "gimp",
                "photoshop", "blender", "unity", "steam", "epic", "winamp", "audacity"}
VISION_KEYWORDS = {"see", "look", "camera", "screen", "image", "monitor", "vision", "screenshot"}
OCR_KEYWORDS = {"read", "written", "text", "document", "paper"}
AGENT_KEYWORDS = {"agent", "agents", "assistant"}
ACTION_KEYWORDS = {"click", "type", "write", "press", "scroll", "drag", "select",
                   "copy", "paste", "cut", "undo", "redo", "save", "delete", "rename",
                   "move", "resize", "minimize", "maximize", "switch", "tab", "navigate",
                   "go", "back", "forward", "refresh", "reload", "download", "upload",
                   "search", "find", "replace", "enter", "submit", "login", "logout",
                   "sign", "fill", "check", "uncheck", "toggle", "expand", "collapse"}
INSTALL_KEYWORDS = {"install", "setup", "download", "update", "upgrade", "uninstall", "pip", "npm", "apt", "brew"}
CODE_KEYWORDS = {"code", "script", "program", "compile", "build", "debug", "test", "deploy", "execute", "create"}
SYSTEM_KEYWORDS = {"shutdown", "restart", "sleep", "lock", "hibernate", "volume", "brightness",
                   "wifi", "bluetooth", "airplane", "battery", "task", "manager", "process",
                   "registry", "service", "driver", "firewall", "antivirus"}


@dataclass
class NLPResult:
    text: str
    language: str
    intent: str
    entities: dict[str, Any] = field(default_factory=dict)
    route: str = "planner"
    confidence: float = 0.0
    latency_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "language": self.language,
            "intent": self.intent,
            "entities": self.entities,
            "route": self.route,
            "confidence": self.confidence,
            "latency_ms": self.latency_ms,
        }


class NLPPipeline:
    """Rule-based command classifier before LLM fallback."""

    def __init__(self, bus: EventBus) -> None:
        self.bus = bus
        self.log = DebugLogger("nlp")
        self.events_processed = 0
        self.log.started()
        self.bus.publish("nlp.started", {}, source="nlp")

    def parse(self, text: str) -> NLPResult:
        started = time.perf_counter()
        normalized = self._normalize(text)
        tokens = normalized.split()
        language = self._detect_language(text, tokens)
        intent = self._detect_intent(tokens, normalized)
        entities = self._extract_entities(text, tokens)
        route = self._route(intent, entities)
        confidence = self._confidence(intent, entities, tokens)
        result = NLPResult(
            text=text,
            language=language,
            intent=intent,
            entities=entities,
            route=route,
            confidence=confidence,
            latency_ms=round((time.perf_counter() - started) * 1000, 3),
        )
        self.events_processed += 1
        payload = result.to_dict()
        self.bus.publish("nlp.parsed", payload, source="nlp")
        self.log.response(**payload)
        return result

    def health(self) -> dict[str, Any]:
        return {
            "module": "nlp",
            "alive": True,
            "latency": 0,
            "memory": 0,
            "events_processed": self.events_processed,
        }

    @staticmethod
    def _normalize(text: str) -> str:
        return re.sub(r"\s+", " ", text.lower().strip())

    @staticmethod
    def _detect_language(text: str, tokens: list[str]) -> str:
        has_tamil_script = any("\u0b80" <= char <= "\u0bff" for char in text)
        has_tamil_english = any(token in TAMIL_HINTS for token in tokens)
        has_english = any(token.isascii() and token.isalpha() for token in tokens)
        if has_tamil_script and has_english:
            return "ta-en"
        if has_tamil_script:
            return "ta"
        if has_tamil_english:
            return "ta-en"
        return "en"

    @staticmethod
    def _detect_intent(tokens: list[str], normalized: str = "") -> str:
        token_set = set(tokens)
        
        # Agent creation
        if "create" in token_set and token_set & AGENT_KEYWORDS:
            return "agent.create"
        # Workflow
        if token_set & WORKFLOW_KEYWORDS and any(t in {"create", "build", "every", "morning", "run"} for t in tokens):
            return "workflow.run"
        # Vision
        if token_set & VISION_KEYWORDS and any(t in {"what", "how", "count", "take", "capture"} for t in tokens):
            return "vision.describe"
        # OCR
        if token_set & OCR_KEYWORDS and any(t in {"what", "read", "written"} for t in tokens):
            return "vision.ocr"
        # Camera
        if token_set & CAMERA_KEYWORDS and token_set & OPEN_KEYWORDS:
            return "camera.start"
        
        # Install / setup software
        if token_set & INSTALL_KEYWORDS:
            return "system.install"
        
        # System control commands
        if token_set & SYSTEM_KEYWORDS:
            return "system.control"
        
        # Close / kill an app
        if token_set & CLOSE_KEYWORDS:
            return "app.close"
        
        # App open (expanded: any known app OR generic "open ...")
        if token_set & APP_KEYWORDS and token_set & OPEN_KEYWORDS:
            return "app.open"
        # Generic "open X" pattern
        if any(t in OPEN_KEYWORDS for t in tokens[:2]):
            return "app.open"
        
        # UI actions (click, type, scroll, etc.)
        if token_set & ACTION_KEYWORDS:
            return "computer.action"
        
        # Code / programming tasks
        if token_set & CODE_KEYWORDS and any(t in {"write", "create", "make", "build", "generate", "a"} for t in tokens):
            return "code.generate"
        
        # Weather
        if token_set & WEATHER_KEYWORDS:
            return "weather.query"
        # Voice
        if token_set & VOICE_KEYWORDS and token_set & {"test", "check", "start", "listen"}:
            return "voice.test"
        # General questions
        if any(t in {"what", "why", "how", "explain", "tell", "who", "where", "when"} for t in tokens):
            return "conversation.answer"
        
        # Default: treat as general task for LLM planning
        return "general.task"

    @staticmethod
    def _extract_entities(text: str, tokens: list[str]) -> dict[str, Any]:
        token_set = set(tokens)
        entities: dict[str, Any] = {}
        
        # Extract app name — check known apps first
        app = next((token for token in tokens if token in APP_KEYWORDS), "")
        if app:
            entities["app"] = app
        elif any(t in OPEN_KEYWORDS for t in tokens[:2]):
            # "open X" pattern — extract the app name after the open keyword
            for i, t in enumerate(tokens):
                if t in OPEN_KEYWORDS and i + 1 < len(tokens):
                    candidate = tokens[i + 1]
                    if candidate not in {"the", "a", "an", "my", "and", "then"}:
                        entities["app"] = candidate
                    break
        
        if token_set & CAMERA_KEYWORDS:
            entities["device"] = "camera"
        if token_set & VOICE_KEYWORDS:
            entities["device"] = "voice"
        weather_match = re.search(r"\bin\s+([a-zA-Z][a-zA-Z\s-]{1,50})", text, flags=re.IGNORECASE)
        if weather_match:
            entities["location"] = weather_match.group(1).strip()
        if "chennai" in token_set:
            entities["location"] = "Chennai"
        return entities

    @staticmethod
    def _route(intent: str, entities: dict[str, Any]) -> str:
        if intent.startswith("agent"):
            return "agents"
        if intent.startswith("vision"):
            return "vision"
        if intent.startswith("voice"):
            return "voice"
        if intent.startswith("workflow"):
            return "workflow"
        if intent in ("camera.start", "app.open", "app.close"):
            return "workflow"
        if intent in ("computer.action",
                       "system.install", "system.control", "code.generate", "general.task"):
            return "command_processor"
        return "planner"

    @staticmethod
    def _confidence(intent: str, entities: dict[str, Any], tokens: list[str]) -> float:
        score = 0.45
        if intent not in ("conversation.answer", "general.task"):
            score += 0.25
        if entities:
            score += 0.2
        if any(token in TAMIL_HINTS for token in tokens):
            score += 0.05
        return round(min(score, 0.95), 3)


__all__ = ["NLPPipeline", "NLPResult"]
