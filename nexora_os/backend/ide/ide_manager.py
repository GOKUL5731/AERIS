"""IDE Manager - Main orchestrator for VS Code-like development environment."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from ..core.event_bus import EventBus


@dataclass
class IDESession:
    """Active IDE session state."""
    session_id: str
    workspace_path: str
    active_project: str = ""
    open_files: list[str] = field(default_factory=list)
    active_file: str = ""
    cursor_position: dict[str, int] = field(default_factory=dict)
    split_layout: str = "horizontal"  # horizontal, vertical, tabs
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    last_activity: str = field(default_factory=lambda: datetime.now().isoformat())


class IDEManager:
    """Main IDE manager orchestrating all IDE components."""
    
    def __init__(self, workspace_root: Path, bus: EventBus) -> None:
        self.workspace_root = workspace_root
        self.bus = bus
        self.session: IDESession | None = None
        self._sessions: dict[str, IDESession] = {}
        # Lazy initialize submodules to avoid circular imports
        self._project_manager = None
        self._code_editor = None
        self._terminal = None
        self._ai_assistant = None
    
    @property
    def project_manager(self):
        """Lazy load project manager."""
        if self._project_manager is None:
            from .project_manager import ProjectManager
            self._project_manager = ProjectManager(self.workspace_root, self.bus)
        return self._project_manager
    
    @property
    def code_editor(self):
        """Lazy load code editor."""
        if self._code_editor is None:
            from .code_editor import CodeEditor
            self._code_editor = CodeEditor(self.bus)
        return self._code_editor
    
    @property
    def terminal(self):
        """Lazy load terminal."""
        if self._terminal is None:
            from .terminal import Terminal
            self._terminal = Terminal(self.bus)
        return self._terminal
    
    @property
    def ai_assistant(self):
        """Lazy load AI assistant."""
        if self._ai_assistant is None:
            from .ai_assistant import AIAssistant
            self._ai_assistant = AIAssistant(self.bus)
        return self._ai_assistant
    
    async def create_session(self, workspace_path: str) -> dict[str, Any]:
        """Create a new IDE session."""
        session_id = str(uuid.uuid4())
        session = IDESession(
            session_id=session_id,
            workspace_path=workspace_path,
        )
        self._sessions[session_id] = session
        self.session = session
        
        # Initialize workspace
        workspace = Path(workspace_path)
        workspace.mkdir(parents=True, exist_ok=True)
        
        # Initialize project manager for this workspace
        await self.project_manager.initialize_workspace(workspace)
        
        self.bus.publish("ide.session_created", {
            "session_id": session_id,
            "workspace_path": workspace_path,
        }, "ide_manager")
        
        return {
            "ok": True,
            "session_id": session_id,
            "workspace_path": workspace_path,
            "message": "IDE session created successfully",
        }
    
    async def open_file(self, file_path: str, session_id: str = "") -> dict[str, Any]:
        """Open a file in the code editor."""
        session = self._get_session(session_id)
        if not session:
            return {"ok": False, "error": "Session not found"}
        
        file = Path(file_path)
        if not file.exists():
            return {"ok": False, "error": f"File not found: {file_path}"}
        
        # Read file content
        content = file.read_text(encoding="utf-8")
        
        # Add to open files if not already open
        if file_path not in session.open_files:
            session.open_files.append(file_path)
        
        session.active_file = file_path
        session.last_activity = datetime.now().isoformat()
        
        # Open in code editor
        editor_result = await self.code_editor.open_file(file_path, content)
        
        self.bus.publish("ide.file_opened", {
            "session_id": session.session_id,
            "file_path": file_path,
        }, "ide_manager")
        
        return {
            "ok": True,
            "file_path": file_path,
            "content": content,
            "editor_result": editor_result,
            "open_files": session.open_files,
        }
    
    async def save_file(self, file_path: str, content: str, session_id: str = "") -> dict[str, Any]:
        """Save a file."""
        session = self._get_session(session_id)
        if not session:
            return {"ok": False, "error": "Session not found"}
        
        file = Path(file_path)
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content, encoding="utf-8")
        
        session.last_activity = datetime.now().isoformat()
        
        self.bus.publish("ide.file_saved", {
            "session_id": session.session_id,
            "file_path": file_path,
        }, "ide_manager")
        
        return {
            "ok": True,
            "file_path": file_path,
            "message": "File saved successfully",
        }
    
    async def execute_command(self, command: str, session_id: str = "") -> dict[str, Any]:
        """Execute a command in the terminal."""
        session = self._get_session(session_id)
        if not session:
            return {"ok": False, "error": "Session not found"}
        
        result = await self.terminal.execute(command, session.workspace_path)
        
        session.last_activity = datetime.now().isoformat()
        
        return result
    
    async def ai_assist(self, prompt: str, context: dict[str, Any] | None = None, session_id: str = "") -> dict[str, Any]:
        """Get AI assistance for coding tasks."""
        session = self._get_session(session_id)
        if not session:
            return {"ok": False, "error": "Session not found"}
        
        context = context or {}
        context["workspace_path"] = session.workspace_path
        context["active_file"] = session.active_file
        context["open_files"] = session.open_files
        
        result = await self.ai_assistant.assist(prompt, context)
        
        session.last_activity = datetime.now().isoformat()
        
        return result
    
    async def build_project(self, session_id: str = "") -> dict[str, Any]:
        """Build the current project."""
        session = self._get_session(session_id)
        if not session:
            return {"ok": False, "error": "Session not found"}
        
        # Detect project type and run appropriate build command
        project_type = await self.project_manager.detect_project_type(session.workspace_path)
        
        build_commands = {
            "python": ["python", "-m", "build"],
            "node": ["npm", "run", "build"],
            "rust": ["cargo", "build"],
            "go": ["go", "build"],
            "java": ["mvn", "compile"],
        }
        
        command = build_commands.get(project_type, ["echo", "No build command configured"])
        
        result = await self.terminal.execute(" ".join(command), session.workspace_path)
        
        return {
            "ok": result.get("ok", False),
            "project_type": project_type,
            "command": command,
            "result": result,
        }
    
    async def get_session_state(self, session_id: str = "") -> dict[str, Any]:
        """Get current session state."""
        session = self._get_session(session_id)
        if not session:
            return {"ok": False, "error": "Session not found"}
        
        return {
            "ok": True,
            "session": {
                "session_id": session.session_id,
                "workspace_path": session.workspace_path,
                "active_project": session.active_project,
                "open_files": session.open_files,
                "active_file": session.active_file,
                "cursor_position": session.cursor_position,
                "split_layout": session.split_layout,
                "created_at": session.created_at,
                "last_activity": session.last_activity,
            },
        }
    
    def _get_session(self, session_id: str) -> IDESession | None:
        """Get session by ID or current session."""
        if session_id:
            return self._sessions.get(session_id)
        return self.session
