from __future__ import annotations

import subprocess
import shutil
import sys
import webbrowser
from typing import Any

from .desktop import DesktopConnector
from .filesystem import FilesystemConnector


STATUS_AVAILABLE = "AVAILABLE"
STATUS_UNAVAILABLE = "UNAVAILABLE"


class ConnectorManager:
    """Small runtime registry for connector instances."""

    def __init__(self) -> None:
        self._connectors: dict[str, Any] = {}

    def register(self, name: str, connector: Any) -> None:
        self._connectors[name] = connector

    def get(self, name: str) -> Any | None:
        return self._connectors.get(name)

    def names(self) -> list[str]:
        return sorted(self._connectors)

    def list_available(self) -> list[str]:
        return [name for name, status in self.health_all().items() if status in {"AVAILABLE", "DEGRADED"}]

    def health_all(self) -> dict[str, str]:
        health: dict[str, str] = {}
        for name, connector in self._connectors.items():
            try:
                health[name] = str(connector.health())
            except Exception as exc:  # pragma: no cover - defensive status surface
                health[name] = f"FAILED: {exc}"
        return health

    async def execute(self, name: str, action: str, params: dict[str, Any]) -> dict[str, Any]:
        connector = self.get(name)
        if connector is None:
            return {"ok": False, "error": f"Connector '{name}' is not registered"}
        execute = getattr(connector, "execute", None)
        if not callable(execute):
            return {"ok": False, "error": f"Connector '{name}' cannot execute actions"}
        result = execute(action, params or {})
        if hasattr(result, "__await__"):
            result = await result
        return result if isinstance(result, dict) else {"ok": bool(result)}


class BrowserConnector:
    def health(self) -> str:
        return STATUS_AVAILABLE

    def get_capabilities(self) -> list[str]:
        return ["open_url"]

    def connect(self) -> dict[str, Any]:
        return {"ok": True, "status": self.health()}

    def disconnect(self) -> dict[str, Any]:
        return {"ok": True}

    def execute(self, action: str, params: dict[str, Any]) -> dict[str, Any]:
        if action not in {"open", "open_url", "navigate"}:
            return {"ok": False, "error": f"Unsupported browser action: {action}"}
        url = str(params.get("url") or params.get("query") or "").strip()
        if not url:
            return {"ok": False, "error": "URL is required"}
        if "://" not in url:
            url = f"https://{url}"
        opened = webbrowser.open(url)
        return {"ok": bool(opened), "url": url, "status": "DISPATCHED" if opened else "FAILED",
                "verification": {"verified": False, "method": "external_browser_dispatch_only"},
                "message": "Navigation requested; page load is not verified." if opened else "Browser dispatch failed."}


class TerminalConnector:
    _ALLOWED = {"echo", "python --version", "python -V", "node --version", "npm --version"}

    def health(self) -> str:
        return STATUS_AVAILABLE

    def get_capabilities(self) -> list[str]:
        return ["run_allowed_command"]

    def connect(self) -> dict[str, Any]:
        return {"ok": True, "status": self.health()}

    def disconnect(self) -> dict[str, Any]:
        return {"ok": True}

    def execute(self, action: str, params: dict[str, Any]) -> dict[str, Any]:
        if action not in {"run", "run_allowed_command"}:
            return {"ok": False, "error": f"Unsupported terminal action: {action}"}
        command = str(params.get("command") or "").strip()
        if command not in self._ALLOWED and not command.startswith("echo "):
            return {"ok": False, "error": "Command is not in the terminal connector allowlist"}
        if command == "echo" or command.startswith("echo "):
            return {"ok": True, "returncode": 0, "stdout": command[5:] + "\n" if command != "echo" else "\n",
                    "stderr": "", "verification": {"verified": True, "method": "literal_echo"}}
        versions = {
            "python --version": [sys.executable, "--version"],
            "python -V": [sys.executable, "-V"],
            "node --version": [shutil.which("node"), "--version"],
            "npm --version": [shutil.which("npm"), "--version"],
        }
        arguments = versions[command]
        if not arguments[0]:
            return {"ok": False, "error": "Requested existing executable was not found"}
        completed = subprocess.run(arguments, shell=False, capture_output=True, text=True, timeout=10)
        return {
            "ok": completed.returncode == 0,
            "returncode": completed.returncode,
            "stdout": completed.stdout,
            "stderr": completed.stderr,
            "verification": {"verified": completed.returncode == 0, "method": "process_exit_and_output"},
        }


class AndroidConnector:
    def health(self) -> str:
        return STATUS_UNAVAILABLE

    def get_capabilities(self) -> list[str]:
        return []

    def execute(self, action: str, params: dict[str, Any]) -> dict[str, Any]:
        return {"ok": False, "error": "Android connector is not configured on this host"}


class VSCodeConnector:
    def health(self) -> str:
        return STATUS_UNAVAILABLE

    def get_capabilities(self) -> list[str]:
        return ["status"]

    def execute(self, action: str, params: dict[str, Any]) -> dict[str, Any]:
        return {"ok": False, "error": "VS Code connector execution is not configured"}


class WebConnector:
    def health(self) -> str:
        return STATUS_AVAILABLE

    def get_capabilities(self) -> list[str]:
        return ["status"]

    def execute(self, action: str, params: dict[str, Any]) -> dict[str, Any]:
        return {"ok": False, "error": "Web connector has no live HTTP execution backend configured"}


__all__ = [
    "ConnectorManager",
    "DesktopConnector",
    "FilesystemConnector",
    "BrowserConnector",
    "TerminalConnector",
    "AndroidConnector",
    "VSCodeConnector",
    "WebConnector",
]
