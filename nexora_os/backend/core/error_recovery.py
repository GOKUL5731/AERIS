from __future__ import annotations

from typing import Any


class ErrorRecoveryManager:
    def __init__(self, bus: Any | None = None, modules: Any | None = None) -> None:
        self.bus = bus
        self.modules = modules
        self.errors: list[dict[str, Any]] = []

    def record(self, source: str, error: Exception | str) -> dict[str, Any]:
        row = {"source": source, "error": str(error)}
        self.errors.append(row)
        if self.bus:
            self.bus.publish("recovery.error_recorded", row, "error_recovery")
        return row

    def health(self) -> dict[str, Any]:
        return {"errors": len(self.errors), "last_error": self.errors[-1] if self.errors else None}
