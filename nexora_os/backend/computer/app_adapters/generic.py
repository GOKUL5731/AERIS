from __future__ import annotations

import abc
from typing import Any

class ApplicationAdapter(abc.ABC):
    """
    Interface for integrating external AI applications (Codex, Cursor, Antigravity)
    and standard Windows applications.
    """
    
    @abc.abstractmethod
    def discover(self) -> dict[str, Any]:
        """Detects if the application is installed and available."""
        pass

    @abc.abstractmethod
    async def launch(self, workspace_path: str = "") -> dict[str, Any]:
        """Launches the application, optionally attached to a workspace."""
        pass

    @abc.abstractmethod
    async def attach(self, window_id: str) -> bool:
        """Attaches to an existing running window of this application."""
        pass

    @abc.abstractmethod
    async def send_prompt(self, prompt: str) -> dict[str, Any]:
        """Sends an AI prompt or instruction to the application's interface."""
        pass

    @abc.abstractmethod
    async def observe_output(self) -> dict[str, Any]:
        """Reads the current state, output, or diffs from the application."""
        pass

    async def observe(self) -> dict[str, Any]:
        return await self.observe_output()

    async def focus(self) -> dict[str, Any]:
        return {"ok": False, "status": "UNAVAILABLE", "error": "focus_not_implemented"}

    async def enumerate_controls(self) -> dict[str, Any]:
        return {"ok": False, "status": "UNAVAILABLE", "error": "enumerate_controls_not_implemented"}

    async def find_element(self, query: dict[str, Any]) -> dict[str, Any]:
        return {"ok": False, "status": "UNAVAILABLE", "error": "find_element_not_implemented", "query": query}

    async def click(self, target: dict[str, Any]) -> dict[str, Any]:
        return {"ok": False, "status": "UNAVAILABLE", "error": "click_not_implemented", "target": target}

    async def type_text(self, text: str, target: dict[str, Any] | None = None) -> dict[str, Any]:
        return {"ok": False, "status": "UNAVAILABLE", "error": "type_text_not_implemented", "target": target or {}}

    async def select(self, target: dict[str, Any], value: str) -> dict[str, Any]:
        return {"ok": False, "status": "UNAVAILABLE", "error": "select_not_implemented", "target": target, "value": value}

    async def upload_file(self, target: dict[str, Any], path: str) -> dict[str, Any]:
        return {"ok": False, "status": "UNAVAILABLE", "error": "upload_file_not_implemented", "target": target, "path": path}

    async def keyboard_shortcut(self, keys: list[str]) -> dict[str, Any]:
        return {"ok": False, "status": "UNAVAILABLE", "error": "keyboard_shortcut_not_implemented", "keys": keys}

    async def read_state(self) -> dict[str, Any]:
        return await self.observe_output()

    async def verify(self, expected: dict[str, Any]) -> dict[str, Any]:
        return {"verified": False, "status": "UNAVAILABLE", "error": "verify_not_implemented", "expected": expected}

    async def recover(self, failure: dict[str, Any]) -> dict[str, Any]:
        return {"ok": False, "status": "UNAVAILABLE", "error": "recover_not_implemented", "failure": failure}

    @abc.abstractmethod
    def detect_waiting(self) -> bool:
        """Detects if the agent/application is waiting for user input."""
        pass

    @abc.abstractmethod
    def detect_completion(self) -> bool:
        """Detects if the agent/application has finished its current task."""
        pass

    @abc.abstractmethod
    async def close(self) -> bool:
        """Closes the application."""
        pass
