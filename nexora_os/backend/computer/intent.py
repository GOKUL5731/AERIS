from __future__ import annotations

import json
import re
import math
from typing import Any


_APPLICATION_ALIASES = (
    ("visual studio code", "vscode"),
    ("vs code", "vscode"),
    ("google chrome", "chrome"),
    ("file explorer", "explorer"),
    ("windows explorer", "explorer"),
    ("task manager", "task manager"),
    ("windows settings", "settings"),
    ("microsoft paint", "paint"),
    ("ms paint", "paint"),
    ("coding agents", "coding_agents"),
    ("coding agent", "coding_agents"),
    ("code agents", "coding_agents"),
    ("chrome", "chrome"),
    ("edge", "edge"),
    ("canva", "canva"),
    ("cursor", "cursor"),
    ("codex", "codex"),
    ("vscode", "vscode"),
    ("notepad", "notepad"),
    ("calculator", "calculator"),
    ("explorer", "explorer"),
    ("paint", "paint"),
    ("settings", "settings"),
    ("visual studio code", "vscode"),
)


def extract_application_name(goal: str) -> str:
    """Return a stable application id from a natural-language desktop goal."""
    lowered = str(goal or "").lower()
    matches: list[tuple[int, int, str]] = []
    for phrase, app in _APPLICATION_ALIASES:
        found = re.search(rf"\b{re.escape(phrase)}\b", lowered)
        if found:
            # The earliest mention is the requested app. This keeps quoted
            # payload text from overriding "open Notepad and type ... Canva".
            matches.append((found.start(), -len(phrase), app))
    if matches:
        return min(matches)[2]

    match = re.search(
        r"\b(?:open|launch|start|focus)\s+(.+?)(?:\s+(?:and\s+)?(?:bring|focus|show|maximize|minimize|restore|close|navigate|switch|toggle|expand|collapse|click|press|select|choose|type|write|design|create|make|work|do)\b|\s+then\s+|$)",
        str(goal or ""),
        flags=re.IGNORECASE,
    )
    if not match:
        return ""
    return re.sub(r"\b(app|application|window)\b", "", match.group(1), flags=re.IGNORECASE).strip().strip(".,!?")


class ComputerIntentInterpreter:
    """Turns natural computer-use requests into executor-safe structure.

    The local model proposes intent only. It never executes and cannot approve
    protected actions. A deterministic parser remains as a fallback for offline
    mode and tests.
    """

    def __init__(self, llm: Any | None = None) -> None:
        self.llm = llm

    def interpret(self, goal: str, world: dict[str, Any] | None = None) -> dict[str, Any]:
        goal = str(goal or "").strip()
        fallback = self._fallback_interpret(goal)
        model_result = self._model_interpret(goal, world or {})
        if model_result.get("ok"):
            return self._merge_with_text_evidence(model_result, fallback)
        fallback["model_error"] = model_result.get("error") or model_result.get("message", "")
        return fallback

    def expand_content(self, request: str) -> str:
        request = str(request or "").strip()
        if not request:
            return ""
        generated = self._model_generate_content(request)
        if generated:
            return generated
        return ""

    def accept_provider_intent(self, payload: Any, goal: str) -> dict[str, Any] | None:
        if not isinstance(payload, dict):
            return None
        if payload.get("action") not in {"launch_app", "focus_window", "type_text", "launch_and_type", "ui_action"}:
            return None
        app = payload.get("app")
        if not isinstance(app, str) or not re.fullmatch(r"[\w .-]{1,80}", app.strip()):
            return None
        if app.strip().lower().removesuffix('.exe') in {"cmd", "powershell", "pwsh", "wt", "terminal", "wscript", "cscript", "regedit", "rundll32", "mshta"}:
            return None
        if re.search(r"\b(powershell|command prompt|windows terminal|script host)\b", app, re.I):
            return None
        confidence = payload.get("confidence")
        if type(confidence) not in {int, float} or not math.isfinite(confidence) or not 0 <= confidence <= 1:
            return None
        if type(payload.get("protected", False)) is not bool:
            return None
        if any(not isinstance(payload.get(key, ""), str) or len(payload.get(key, "")) > 4000
               for key in ("direct_text", "content_request")):
            return None
        normalized = self._normalize(payload, source="provider")
        if normalized["confidence"] < 0.6:
            return None
        if normalized["action"] in {"launch_app", "focus_window"} and (normalized["direct_text"] or normalized["content_request"]):
            return None
        if normalized["action"] in {"type_text", "launch_and_type"} and not (normalized["direct_text"] or normalized["content_request"]):
            return None
        return self._merge_with_text_evidence(normalized, self._fallback_interpret(goal))

    def _model_interpret(self, goal: str, world: dict[str, Any]) -> dict[str, Any]:
        if not self.llm or not getattr(self.llm, "ready", lambda: False)():
            return {"ok": False, "error": "llm_unavailable"}
        system = (
            "You convert a user's computer-use command into strict JSON for an executor. "
            "Do not invent unsupported actions. Return only JSON with keys: "
            "intent, app, action, content_request, direct_text, protected, confidence, reason. "
            "action must be one of launch_app, focus_window, type_text, launch_and_type, ui_action, unknown. "
            "Use ui_action for interface navigation, menus, settings, selection, and window closing. Choose the app from the user's request or observed windows. "
            "If the user asks to write about a topic, put the topic/request in content_request and leave direct_text empty. "
            "If the user gives exact text to type, put it in direct_text. "
            "protected is true for submit, send, buy, delete, install, pay, admin, or privacy/security changes."
        )
        prompt = json.dumps({"goal": goal, "world": world}, ensure_ascii=False)
        try:
            result = self.llm.generate(prompt, system=system, json_format=True)
            payload = result.get("json")
            if not isinstance(payload, dict):
                payload = json.loads(str(result.get("message") or "{}"))
            return self._normalize(payload, source="llm")
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def _model_generate_content(self, request: str) -> str:
        if not self.llm or not getattr(self.llm, "ready", lambda: False)():
            return ""
        system = (
            "Write concise text that can be typed into a desktop app. "
            "Return plain text only. No markdown. One short paragraph unless the user asks otherwise."
        )
        try:
            result = self.llm.generate(request, system=system)
            if result.get("ok") is True:
                text = str(result.get("message") or "").strip()
                return text.strip().strip("\"'").strip()[:1200]
        except Exception:
            return ""
        return ""

    def _fallback_interpret(self, goal: str) -> dict[str, Any]:
        lowered = goal.lower()
        app = self._extract_app(goal)
        content_request = ""
        direct_text = ""
        text_match = re.search(r"\b(?:type|write)\s+(.+)$", goal, flags=re.IGNORECASE)
        if text_match:
            supplied = text_match.group(1).strip()
            quoted = len(supplied) >= 2 and supplied[0] in {'"', "'"} and supplied[-1] == supplied[0]
            raw = supplied[1:-1] if quoted else supplied
            if not quoted and self._is_content_request(raw):
                content_request = raw
            else:
                direct_text = raw
        if app and (direct_text or content_request):
            action = "launch_and_type"
        elif app and "focus" in lowered:
            action = "focus_window"
        elif app:
            action = "launch_app"
        elif direct_text or content_request:
            action = "type_text"
        else:
            action = "unknown"
        return self._normalize(
            {
                "intent": goal,
                "app": app,
                "action": action,
                "content_request": content_request,
                "direct_text": direct_text,
                "protected": False,
                "confidence": 0.55 if action != "unknown" else 0.1,
                "reason": "deterministic_fallback",
            },
            source="fallback",
        )

    def _normalize(self, payload: dict[str, Any], source: str) -> dict[str, Any]:
        action = str(payload.get("action") or "unknown").strip()
        if action not in {"launch_app", "focus_window", "type_text", "launch_and_type", "ui_action", "unknown"}:
            action = "unknown"
        confidence = payload.get("confidence", 0)
        try:
            confidence = float(confidence)
        except (TypeError, ValueError):
            confidence = 0.0
        return {
            "ok": True,
            "source": source,
            "intent": str(payload.get("intent") or ""),
            "app": str(payload.get("app") or "").strip(),
            "action": action,
            "content_request": str(payload.get("content_request") or "").strip(),
            "direct_text": str(payload.get("direct_text") or "").strip(),
            "protected": bool(payload.get("protected")),
            "confidence": max(0.0, min(1.0, confidence)),
            "reason": str(payload.get("reason") or ""),
        }

    @staticmethod
    def _merge_with_text_evidence(model_result: dict[str, Any], fallback: dict[str, Any]) -> dict[str, Any]:
        merged = dict(model_result)
        confidence = float(merged.get("confidence") or 0.0)
        if confidence < 0.35 and fallback.get("action") != "unknown":
            merged = {**fallback, "source": "fallback_after_low_confidence_llm", "llm_intent": model_result}
        else:
            if not merged.get("app") and fallback.get("app"):
                merged["app"] = fallback["app"]
                merged["reason"] = f"{merged.get('reason', '')} app recovered from user text".strip()
            if not merged.get("direct_text") and not merged.get("content_request"):
                if fallback.get("content_request"):
                    merged["content_request"] = fallback["content_request"]
                if fallback.get("direct_text"):
                    merged["direct_text"] = fallback["direct_text"]
            if merged.get("action") in {"launch_app", "unknown"} and fallback.get("action") == "launch_and_type":
                merged["action"] = "launch_and_type"
        merged["ok"] = True
        if fallback.get("direct_text"):
            merged["direct_text"] = fallback["direct_text"]
            merged["content_request"] = ""
        return merged

    @staticmethod
    def _is_content_request(raw: str) -> bool:
        return re.match(
            r"^(about|description\s+of|discription\s+of|paragraph\s+(about|on)|short\s+note\s+(about|on)|essay\s+(about|on))\b",
            raw.strip(),
            flags=re.IGNORECASE,
        ) is not None

    @staticmethod
    def _extract_app(goal: str) -> str:
        return extract_application_name(goal)

