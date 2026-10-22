from __future__ import annotations

import re
from collections import Counter
from typing import Any


class ProcedureRetriever:
    """Rank verified, redacted procedure evidence without granting execution."""

    def __init__(self, experience_store: Any) -> None:
        self.experience_store = experience_store

    def suggest(self, goal: str, observation: dict[str, Any], limit: int = 5) -> dict[str, Any]:
        terms = self._terms(goal) | self._terms(str(observation.get("application", "")))
        candidates: list[tuple[float, dict[str, Any]]] = []
        for episode in self.experience_store.list(quality="VERIFIED", limit=200):
            if episode.get("verification", {}).get("verified") is not True:
                continue
            if episode.get("category") not in {"SUCCESS", "RECOVERED", "DEMONSTRATION"}:
                continue
            episode_terms = self._terms(episode.get("goal", "")) | self._terms(str(episode.get("state_before", {}).get("application", "")))
            overlap = len(terms & episode_terms)
            if not overlap:
                continue
            action = episode.get("action", {})
            candidates.append((overlap + max(0.0, float(episode.get("reward", 0))), {
                "episode_id": episode["id"], "method": action.get("method") or action.get("type") or action.get("action"),
                "application": episode.get("state_before", {}).get("application", ""),
                "goal": episode.get("goal"), "verification": episode.get("verification"),
            }))
        ranked = [entry for _, entry in sorted(candidates, key=lambda item: item[0], reverse=True)[:max(1, min(limit, 10))]]
        methods = Counter(item["method"] for item in ranked if item.get("method"))
        return {
            "status": "READY" if ranked else "NO_VERIFIED_PROCEDURE",
            "suggestions": ranked,
            "method_ranking": [{"method": method, "evidence_count": count} for method, count in methods.most_common()],
            "execution_authority": "none",
            "required_before_use": ["fresh target-window observation", "visible-control or DOM confirmation", "safety policy check", "postcondition verification"],
        }

    @staticmethod
    def _terms(value: str) -> set[str]:
        return {term for term in re.findall(r"[a-z0-9_]+", value.lower()) if len(term) > 2}
