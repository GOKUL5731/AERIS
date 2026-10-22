from __future__ import annotations

from typing import Any

from ..core.event_bus import EventBus


class MCPManager:
    """Truthful local MCP manager placeholder.

    The runtime can start, stop, and report MCP status even when no MCP server
    configuration is present. It does not fabricate tools.
    """

    def __init__(self, bus: EventBus) -> None:
        self.bus = bus
        self.started = False
        self._tools: list[dict[str, Any]] = []

    async def start(self) -> None:
        self.started = True
        self.bus.publish("mcp.started", {"configured": False, "tools": 0}, "mcp")

    async def stop(self) -> None:
        self.started = False
        self.bus.publish("mcp.stopped", {}, "mcp")

    def health(self) -> dict[str, Any]:
        return {
            "ok": True,
            "started": self.started,
            "configured": False,
            "message": "No MCP servers are configured for this local runtime.",
            "tools": len(self._tools),
        }

    def get_all_tools(self) -> list[dict[str, Any]]:
        return list(self._tools)


__all__ = ["MCPManager"]
