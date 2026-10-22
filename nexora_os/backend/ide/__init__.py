from __future__ import annotations

import asyncio
import json
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any

from ..core.event_bus import EventBus


class IDEProjectManager:
    def __init__(self, workspace_root: Path, bus: EventBus) -> None:
        self.workspace_root = workspace_root
        self.bus = bus
        self.workspace_root.mkdir(parents=True, exist_ok=True)

    async def create_project(self, name: str, project_type: str = "python", template: str = "") -> dict[str, Any]:
        safe_name = "".join(ch for ch in name.strip() if ch.isalnum() or ch in {"-", "_"}).strip("-_")
        if not safe_name:
            return {"ok": False, "error": "Project name is required"}
        project_path = (self.workspace_root / safe_name).resolve()
        if not str(project_path).startswith(str(self.workspace_root.resolve())):
            return {"ok": False, "error": "Project path escapes workspace"}
        project_path.mkdir(parents=True, exist_ok=True)
        manifest = {"name": safe_name, "type": project_type, "template": template, "created_at": time.time()}
        (project_path / "aeris-project.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        self.bus.publish("ide.project_created", {"name": safe_name, "path": str(project_path)}, "ide")
        return {"ok": True, "name": safe_name, "path": str(project_path), "project": manifest}

    async def list_projects(self) -> dict[str, Any]:
        projects: list[dict[str, Any]] = []
        for child in sorted(self.workspace_root.iterdir()) if self.workspace_root.exists() else []:
            if child.is_dir():
                manifest_path = child / "aeris-project.json"
                manifest: dict[str, Any] = {}
                if manifest_path.exists():
                    try:
                        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                    except json.JSONDecodeError:
                        manifest = {}
                projects.append({"name": child.name, "path": str(child), **manifest})
        return {"ok": True, "projects": projects}

    async def delete_project(self, name: str) -> dict[str, Any]:
        return {"ok": False, "error": "Project deletion is not enabled by the local IDE manager"}


class IDEManager:
    """Workspace-scoped IDE backend for the Lab UI."""

    def __init__(self, workspace_root: Path, bus: EventBus) -> None:
        self.workspace_root = workspace_root
        self.bus = bus
        self.workspace_root.mkdir(parents=True, exist_ok=True)
        self.sessions: dict[str, dict[str, Any]] = {}
        self.project_manager = IDEProjectManager(workspace_root, bus)

    def _resolve(self, raw_path: str) -> Path:
        requested = Path(raw_path) if raw_path else self.workspace_root
        path = requested if requested.is_absolute() else self.workspace_root / requested
        resolved = path.resolve()
        resolved.relative_to(self.workspace_root.resolve())
        return resolved

    async def create_session(self, workspace_path: str) -> dict[str, Any]:
        try:
            workspace = self._resolve(workspace_path)
        except Exception:
            return {"ok": False, "error": "Workspace path escapes IDE root"}
        workspace.mkdir(parents=True, exist_ok=True)
        session_id = uuid.uuid4().hex
        self.sessions[session_id] = {"session_id": session_id, "workspace_path": str(workspace), "open_files": [], "created_at": time.time()}
        return {"ok": True, "session_id": session_id, "workspace_path": str(workspace)}

    async def open_file(self, file_path: str, session_id: str = "") -> dict[str, Any]:
        try:
            path = self._resolve(file_path)
        except Exception:
            return {"ok": False, "error": "File path escapes IDE root"}
        if not path.exists() or not path.is_file():
            return {"ok": False, "error": "File not found"}
        content = path.read_text(encoding="utf-8", errors="replace")
        if session_id in self.sessions and str(path) not in self.sessions[session_id]["open_files"]:
            self.sessions[session_id]["open_files"].append(str(path))
        return {"ok": True, "file_path": str(path), "content": content}

    async def save_file(self, file_path: str, content: str, session_id: str = "") -> dict[str, Any]:
        try:
            path = self._resolve(file_path)
        except Exception:
            return {"ok": False, "error": "File path escapes IDE root"}
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        read_back = path.read_text(encoding="utf-8")
        return {"ok": read_back == content, "file_path": str(path), "bytes": len(content.encode("utf-8"))}

    async def execute_command(self, command: str, session_id: str = "") -> dict[str, Any]:
        allowed_prefixes = ("python --version", "python -V", "node --version", "npm --version", "dir", "ls")
        if not command.strip().startswith(allowed_prefixes):
            return {"ok": False, "error": "IDE command is not in the local allowlist"}
        cwd = self.workspace_root
        if session_id in self.sessions:
            cwd = Path(self.sessions[session_id]["workspace_path"])
        completed = await asyncio.to_thread(
            subprocess.run,
            command,
            cwd=str(cwd),
            shell=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
        return {"ok": completed.returncode == 0, "returncode": completed.returncode, "stdout": completed.stdout, "stderr": completed.stderr}

    async def ai_assist(self, prompt: str, context: Any = None, session_id: str = "") -> dict[str, Any]:
        return {
            "ok": False,
            "assistance_type": "unavailable",
            "error": "IDE AI assistance is not wired to a live model in this manager.",
            "prompt": prompt,
        }

    async def build_project(self, session_id: str = "") -> dict[str, Any]:
        return {"ok": False, "error": "No IDE build pipeline is configured for this workspace"}

    async def get_session_state(self, session_id: str = "") -> dict[str, Any]:
        if session_id:
            session = self.sessions.get(session_id)
            return {"ok": bool(session), "session": session}
        return {"ok": True, "sessions": list(self.sessions.values())}


__all__ = ["IDEManager", "IDEProjectManager"]
