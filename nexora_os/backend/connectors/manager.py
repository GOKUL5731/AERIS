"""Connector manager with capability, permission, and health boundaries."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..core import DebugLogger, EventBus


PERMISSION_ORDER = {"read": 1, "write": 2, "execute": 3, "admin": 4}


@dataclass
class ConnectorSpec:
    connector_id: str
    name: str
    capabilities: list[str]
    default_permission: str
    auth_required: bool = False


@dataclass
class ConnectorState:
    spec: ConnectorSpec
    connected: bool = False
    health: str = "ready"
    last_error: str = ""
    updated_at: float = field(default_factory=time.time)


class ConnectorManager:
    """Manages connector lifecycle, authorization, and action execution."""

    def __init__(self, bus: EventBus) -> None:
        self.bus = bus
        self.log = DebugLogger("connectors")
        self._connectors: dict[str, ConnectorState] = {}
        self._permissions: dict[str, str] = {}
        self._register_defaults()
        self.log.started(connectors=len(self._connectors))
        self.bus.publish("connectors.started", {"connectors": len(self._connectors)}, source="connectors")

    def connect(self, connector_id: str) -> dict[str, Any]:
        connector = self._connectors.get(connector_id)
        if not connector:
            return {"ok": False, "error": f"Unknown connector: {connector_id}"}
        connector.connected = True
        connector.health = "connected"
        connector.updated_at = time.time()
        payload = {"ok": True, "connector_id": connector_id, "health": connector.health}
        self.bus.publish("connectors.connected", payload, source="connectors")
        return payload

    def list_connectors(self) -> list[dict[str, Any]]:
        return [
            {
                "connector_id": connector.spec.connector_id,
                "name": connector.spec.name,
                "capabilities": list(connector.spec.capabilities),
                "default_permission": connector.spec.default_permission,
                "auth_required": connector.spec.auth_required,
                "connected": connector.connected,
                "health": connector.health,
                "last_error": connector.last_error,
            }
            for connector in self._connectors.values()
        ]

    def authorize(self, connector_id: str, permission: str) -> dict[str, Any]:
        if permission not in PERMISSION_ORDER:
            return {"ok": False, "error": f"Unknown permission: {permission}"}
        connector = self._connectors.get(connector_id)
        if not connector:
            return {"ok": False, "error": f"Unknown connector: {connector_id}"}
        if permission == "admin":
            return {"ok": False, "error": "Admin permission cannot be auto-granted."}
        self._permissions[connector_id] = permission
        payload = {"ok": True, "connector_id": connector_id, "permission": permission}
        self.bus.publish("connectors.authorized", payload, source="connectors")
        return payload

    def execute_action(self, connector_id: str, action: str, params: dict[str, Any], required_permission: str = "read") -> dict[str, Any]:
        connector = self._connectors.get(connector_id)
        if not connector:
            return {"ok": False, "error": f"Unknown connector: {connector_id}"}
        granted = self._permissions.get(connector_id, connector.spec.default_permission)
        if not self._has_permission(granted, required_permission):
            return {
                "ok": False,
                "error": f"Permission denied for {connector_id}: requires {required_permission}, has {granted}",
            }
        result = self._run_connector_action(connector_id, action, params)
        result["connector_id"] = connector_id
        result["action"] = action
        self.bus.publish("connectors.action.executed", result, source="connectors")
        return result

    def _run_connector_action(self, connector_id: str, action: str, params: dict[str, Any]) -> dict[str, Any]:
        try:
            if connector_id == "filesystem":
                return self._filesystem_action(action, params)
            if connector_id == "terminal":
                return self._terminal_action(action, params)
            if connector_id == "browser":
                return self._browser_action(action, params)
            if connector_id == "phone_bridge":
                return self._phone_bridge_action(action, params)
            return {"ok": False, "error": f"No action handler for connector {connector_id}"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    @staticmethod
    def _filesystem_action(action: str, params: dict[str, Any]) -> dict[str, Any]:
        if action == "open_project":
            path = Path(str(params.get("path", ".")))
            return {"ok": True, "project_path": str(path), "exists": path.exists()}
        if action == "list_directory":
            path = Path(str(params.get("path", ".")))
            if not path.exists() or not path.is_dir():
                return {"ok": False, "error": f"Directory not found: {path}"}
            items = [item.name for item in list(path.iterdir())[:25]]
            return {"ok": True, "path": str(path), "items": items}
        return {"ok": False, "error": f"Unsupported filesystem action: {action}"}

    @staticmethod
    def _terminal_action(action: str, params: dict[str, Any]) -> dict[str, Any]:
        if action != "run_command":
            return {"ok": False, "error": f"Unsupported terminal action: {action}"}
        command = str(params.get("command", "")).strip()
        if not command:
            return {"ok": False, "error": "Command is required"}
        return {"ok": True, "mode": "dry_run", "command": command, "output": "Command accepted for controlled execution."}

    @staticmethod
    def _browser_action(action: str, params: dict[str, Any]) -> dict[str, Any]:
        if action != "open_url":
            return {"ok": False, "error": f"Unsupported browser action: {action}"}
        url = str(params.get("url", "")).strip()
        if not (url.startswith("http://") or url.startswith("https://")):
            return {"ok": False, "error": "Only http/https URLs are allowed"}
        return {"ok": True, "url": url, "status": "queued"}

    @staticmethod
    def _phone_bridge_action(action: str, params: dict[str, Any]) -> dict[str, Any]:
        if action == "pair":
            device = str(params.get("device", "iPhone companion"))
            return {"ok": True, "status": "paired", "device": device}
        return {"ok": False, "error": f"Unsupported phone_bridge action: {action}"}

    def _register_defaults(self) -> None:
        defaults = [
            ConnectorSpec("filesystem", "Filesystem Connector", ["open_project", "list_directory"], "read"),
            ConnectorSpec("terminal", "Terminal Connector", ["run_command"], "execute"),
            ConnectorSpec("browser", "Browser Connector", ["open_url"], "execute"),
            ConnectorSpec("phone_bridge", "Phone Bridge Connector", ["pair"], "read", auth_required=True),
        ]
        for spec in defaults:
            self._connectors[spec.connector_id] = ConnectorState(spec=spec)

    @staticmethod
    def _has_permission(granted: str, required: str) -> bool:
        return PERMISSION_ORDER.get(granted, 0) >= PERMISSION_ORDER.get(required, 0)


__all__ = ["ConnectorManager", "ConnectorSpec"]
