from __future__ import annotations

from typing import Any


class ShutdownManager:
    def __init__(self, bus: Any | None = None) -> None:
        self.bus = bus

    async def execute_shutdown_sequence(self, runtime: Any) -> dict[str, Any]:
        if hasattr(runtime, "scheduler"):
            await runtime.scheduler.stop()
        if hasattr(runtime, "async_runtime") and runtime.async_runtime.started:
            await runtime.async_runtime.shutdown()
        result = {"ok": True, "stopped": True}
        if self.bus:
            self.bus.publish("shutdown.completed", result, "shutdown_manager")
        return result
