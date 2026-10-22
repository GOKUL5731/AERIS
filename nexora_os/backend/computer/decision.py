from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(slots=True)
class CandidateAction:
    action: str
    connector: str
    params: dict[str, Any]
    reliability: float
    expected_success: float
    reversibility: float
    verification_quality: float
    risk: float
    cost: float
    latency: float
    reason: str = ""
    expected_result: str = ""
    permission_level: int = 2

    @property
    def score(self) -> float:
        return (
            self.reliability
            + self.expected_success
            + self.reversibility
            + self.verification_quality
            - self.risk
            - self.cost
            - self.latency
        )

    def to_dict(self) -> dict[str, Any]:
        row = asdict(self)
        row["score"] = round(self.score, 4)
        return row


class DecisionEngine:
    """Scores candidate computer actions so the LLM is not choosing blindly."""

    def rank(self, candidates: list[CandidateAction]) -> list[CandidateAction]:
        return sorted(candidates, key=lambda candidate: candidate.score, reverse=True)

    def choose(self, candidates: list[CandidateAction]) -> CandidateAction | None:
        ranked = self.rank(candidates)
        return ranked[0] if ranked else None
