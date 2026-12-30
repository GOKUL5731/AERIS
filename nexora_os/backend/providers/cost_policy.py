from __future__ import annotations

from dataclasses import dataclass
import os


@dataclass(slots=True)
class CostDecision:
    allowed: bool
    status: str
    reason: str


class CostPolicy:
    @classmethod
    def from_environment(cls):
        return cls(
            allow_paid_usage=os.environ.get("AERIS_ALLOW_PAID_USAGE", "false").lower() in {"1", "true", "yes"},
            zero_cost_only=os.environ.get("AERIS_ZERO_COST_ONLY", "true").lower() not in {"0", "false", "no"},
        )

    def __init__(self, allow_paid_usage: bool = False, zero_cost_only: bool = True) -> None:
        self.allow_paid_usage = allow_paid_usage
        self.zero_cost_only = zero_cost_only

    def check(self, free_tier_status: str) -> CostDecision:
        status = (free_tier_status or "UNKNOWN").upper()
        if status in {"LOCAL_ZERO_COST", "ZERO_COST_ELIGIBLE", "FREE_VERIFIED"}:
            return CostDecision(True, status, "candidate is zero-cost eligible")
        if self.zero_cost_only:
            return CostDecision(False, "COST_UNVERIFIED" if status in {"UNKNOWN", "VERIFY_ON_SETUP"} else status, "ZERO_COST_ONLY blocks unverified or paid routes")
        if self.allow_paid_usage:
            return CostDecision(True, status, "paid usage allowed by policy")
        return CostDecision(False, status, "paid usage is disabled")
