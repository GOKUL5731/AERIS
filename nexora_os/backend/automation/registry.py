from __future__ import annotations

from typing import Any


class ConnectorRegistry:
    """Read-only connector manifest used by API and runtime health surfaces."""

    def __init__(self, connector_manager: Any) -> None:
        self.connector_manager = connector_manager

    def manifest(self) -> dict[str, dict[str, Any]]:
        manifest: dict[str, dict[str, Any]] = {}
        for name in self._names():
            connector = self.connector_manager.get(name)
            if connector is None:
                continue
            health = self._safe_call(connector, "health", "UNKNOWN")
            capabilities = self._safe_call(connector, "get_capabilities", [])
            manifest[name] = {
                "health": health,
                "capabilities": capabilities if isinstance(capabilities, list) else [],
            }
        return manifest

    def available_connectors(self) -> list[str]:
        return [
            name
            for name, info in self.manifest().items()
            if str(info.get("health", "")).upper() in {"AVAILABLE", "DEGRADED"}
        ]

    def capabilities(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for name, info in self.manifest().items():
            for capability in info.get("capabilities", []):
                rows.append({"connector": name, "capability": capability, "health": info.get("health")})
        return rows

    def _names(self) -> list[str]:
        names_fn = getattr(self.connector_manager, "names", None)
        if callable(names_fn):
            return list(names_fn())
        connectors = getattr(self.connector_manager, "_connectors", {})
        return sorted(connectors) if isinstance(connectors, dict) else []

    @staticmethod
    def _safe_call(connector: Any, method: str, fallback: Any) -> Any:
        fn = getattr(connector, method, None)
        if not callable(fn):
            return fallback
        try:
            return fn()
        except Exception as exc:  # pragma: no cover - defensive manifest
            return f"FAILED: {exc}" if method == "health" else fallback
