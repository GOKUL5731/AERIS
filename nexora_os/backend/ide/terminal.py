"""Terminal - VS Code-like integrated terminal."""

from __future__ import annotations

import asyncio
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..core.event_bus import EventBus


@dataclass
class TerminalSession:
    """Terminal session state."""
    session_id: str
    working_directory: str
    shell: str = "cmd"  # cmd, powershell, bash
    history: list[str] = field(default_factory=list)
    environment: dict[str, str] = field(default_factory=dict)
    active: bool = True


class Terminal:
    """Integrated terminal with command execution."""
    
    def __init__(self, bus: EventBus) -> None:
        self.bus = bus
        self.sessions: dict[str, TerminalSession] = {}
        self.active_session: TerminalSession | None = None
    
    async def create_session(self, working_directory: str, shell: str = "cmd") -> dict[str, Any]:
        """Create a new terminal session."""
        import uuid
        session_id = str(uuid.uuid4())
        
        session = TerminalSession(
            session_id=session_id,
            working_directory=working_directory,
            shell=shell,
        )
        
        self.sessions[session_id] = session
        self.active_session = session
        
        self.bus.publish("ide.terminal_session_created", {
            "session_id": session_id,
            "working_directory": working_directory,
            "shell": shell,
        }, "terminal")
        
        return {
            "ok": True,
            "session_id": session_id,
            "working_directory": working_directory,
            "shell": shell,
        }
    
    async def execute(self, command: str, working_directory: str, session_id: str = "") -> dict[str, Any]:
        """Execute a command in the terminal."""
        if session_id and session_id in self.sessions:
            session = self.sessions[session_id]
        else:
            session = self.active_session
        
        if not session:
            return {"ok": False, "error": "No active terminal session"}
        
        # Add to history
        session.history.append(command)
        
        # Execute command
        try:
            if session.shell == "powershell":
                result = await self._execute_powershell(command, working_directory)
            elif session.shell == "bash":
                result = await self._execute_bash(command, working_directory)
            else:  # cmd
                result = await self._execute_cmd(command, working_directory)
            
            self.bus.publish("ide.terminal_command_executed", {
                "session_id": session.session_id,
                "command": command,
                "exit_code": result.get("exit_code", -1),
            }, "terminal")
            
            return result
        
        except Exception as e:
            return {
                "ok": False,
                "error": str(e),
                "command": command,
            }
    
    async def _execute_cmd(self, command: str, working_directory: str) -> dict[str, Any]:
        """Execute CMD command."""
        process = await asyncio.create_subprocess_shell(
            command,
            cwd=working_directory,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            shell=True,
        )
        
        stdout, stderr = await process.communicate()
        
        return {
            "ok": True,
            "command": command,
            "exit_code": process.returncode,
            "stdout": stdout.decode("utf-8", errors="ignore"),
            "stderr": stderr.decode("utf-8", errors="ignore"),
        }
    
    async def _execute_powershell(self, command: str, working_directory: str) -> dict[str, Any]:
        """Execute PowerShell command."""
        process = await asyncio.create_subprocess_shell(
            f"powershell -Command \"{command}\"",
            cwd=working_directory,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            shell=True,
        )
        
        stdout, stderr = await process.communicate()
        
        return {
            "ok": True,
            "command": command,
            "exit_code": process.returncode,
            "stdout": stdout.decode("utf-8", errors="ignore"),
            "stderr": stderr.decode("utf-8", errors="ignore"),
        }
    
    async def _execute_bash(self, command: str, working_directory: str) -> dict[str, Any]:
        """Execute Bash command (Git Bash or WSL)."""
        process = await asyncio.create_subprocess_shell(
            command,
            cwd=working_directory,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            shell=True,
            executable="bash" if Path("/bin/bash").exists() else None,
        )
        
        stdout, stderr = await process.communicate()
        
        return {
            "ok": True,
            "command": command,
            "exit_code": process.returncode,
            "stdout": stdout.decode("utf-8", errors="ignore"),
            "stderr": stderr.decode("utf-8", errors="ignore"),
        }
    
    async def get_session_info(self, session_id: str = "") -> dict[str, Any]:
        """Get terminal session information."""
        if session_id and session_id in self.sessions:
            session = self.sessions[session_id]
        else:
            session = self.active_session
        
        if not session:
            return {"ok": False, "error": "No active terminal session"}
        
        return {
            "ok": True,
            "session_id": session.session_id,
            "working_directory": session.working_directory,
            "shell": session.shell,
            "history_count": len(session.history),
            "active": session.active,
        }
    
    async def change_directory(self, path: str, session_id: str = "") -> dict[str, Any]:
        """Change working directory."""
        if session_id and session_id in self.sessions:
            session = self.sessions[session_id]
        else:
            session = self.active_session
        
        if not session:
            return {"ok": False, "error": "No active terminal session"}
        
        new_path = Path(session.working_directory) / path
        if not new_path.exists():
            return {"ok": False, "error": f"Directory not found: {path}"}
        
        session.working_directory = str(new_path.resolve())
        
        return {
            "ok": True,
            "working_directory": session.working_directory,
        }
