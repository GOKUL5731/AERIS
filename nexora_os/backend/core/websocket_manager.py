from __future__ import annotations

from typing import Any


class WebSocketManager:
    def __init__(self, bus: Any | None = None) -> None:
        self.bus = bus
        self.connections: set[Any] = set()

    async def connect(self, websocket: Any) -> None:
        self.connections.add(websocket)

    def disconnect(self, websocket: Any) -> None:
        self.connections.discard(websocket)

    async def broadcast(self, payload: Any) -> None:
        stale: list[Any] = []
        for websocket in list(self.connections):
            try:
                await websocket.send_json(payload)
            except Exception:
                stale.append(websocket)
        for websocket in stale:
            self.disconnect(websocket)

    def health(self) -> dict[str, Any]:
        return {"connections": len(self.connections)}
