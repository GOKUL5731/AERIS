from __future__ import annotations

from typing import Any


class Scheduler:
    def __init__(self, bus: Any | None = None) -> None:
        self.bus = bus
        self.started = False

    async def start(self) -> None:
        self.started = True
        if self.bus:
            self.bus.publish("core_scheduler.started", {}, "scheduler")

    async def stop(self) -> None:
        self.started = False
        if self.bus:
            self.bus.publish("core_scheduler.stopped", {}, "scheduler")

    def health(self) -> dict[str, Any]:
        return {"started": self.started}
