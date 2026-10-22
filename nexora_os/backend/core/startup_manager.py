from __future__ import annotations

from typing import Any


class StartupManager:
    def __init__(self, bus: Any | None = None, modules: Any | None = None) -> None:
        self.bus = bus
        self.modules = modules

    async def execute_boot_sequence(self, runtime: Any) -> dict[str, Any]:
        if hasattr(runtime, "async_runtime") and not runtime.async_runtime.started:
            await runtime.async_runtime.start()
        if hasattr(runtime, "scheduler"):
            await runtime.scheduler.start()
        result = {"ok": True, "started": True}
        if self.bus:
            self.bus.publish("startup.completed", result, "startup_manager")
        return result
