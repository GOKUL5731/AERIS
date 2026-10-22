"""Project Manager - Manage projects and workspaces."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..core.event_bus import EventBus


@dataclass
class Project:
    """Project metadata."""
    name: str
    path: str
    type: str  # python, node, rust, go, java, etc.
    language: str
    framework: str = ""
    created_at: str = ""
    last_modified: str = ""
    git_enabled: bool = False
    dependencies: list[str] = None
    
    def __post_init__(self):
        if self.dependencies is None:
            self.dependencies = []


class ProjectManager:
    """Manage projects within the IDE workspace."""
    
    def __init__(self, workspace_root: Path, bus: EventBus) -> None:
        self.workspace_root = workspace_root
        self.bus = bus
        self.projects: dict[str, Project] = {}
        self.config_file = workspace_root / ".ide" / "projects.json"
        self.config_file.parent.mkdir(parents=True, exist_ok=True)
        self._load_projects()
    
    async def initialize_workspace(self, workspace: Path) -> dict[str, Any]:
        """Initialize a new workspace."""
        workspace.mkdir(parents=True, exist_ok=True)
        
        # Create .ide directory
        ide_dir = workspace / ".ide"
        ide_dir.mkdir(exist_ok=True)
        
        # Create initial project structure
        (workspace / "src").mkdir(exist_ok=True)
        (workspace / "tests").mkdir(exist_ok=True)
        (workspace / "docs").mkdir(exist_ok=True)
        
        return {
            "ok": True,
            "workspace_path": str(workspace),
            "message": "Workspace initialized",
        }
    
    async def create_project(self, name: str, project_type: str, template: str = "") -> dict[str, Any]:
        """Create a new project."""
        project_path = self.workspace_root / name
        project_path.mkdir(parents=True, exist_ok=True)
        
        # Detect language from project type
        language_map = {
            "python": "python",
            "node": "javascript",
            "react": "javascript",
            "vue": "javascript",
            "rust": "rust",
            "go": "go",
            "java": "java",
        }
        language = language_map.get(project_type, "unknown")
        
        # Create project structure based on type
        await self._create_project_structure(project_path, project_type, template)
        
        # Create project metadata
        project = Project(
            name=name,
            path=str(project_path),
            type=project_type,
            language=language,
            created_at=self._now(),
            last_modified=self._now(),
        )
        
        self.projects[name] = project
        self._save_projects()
        
        self.bus.publish("ide.project_created", {
            "name": name,
            "type": project_type,
            "path": str(project_path),
        }, "project_manager")
        
        return {
            "ok": True,
            "project": project.__dict__,
            "message": f"Project '{name}' created successfully",
        }
    
    async def _create_project_structure(self, path: Path, project_type: str, template: str) -> None:
        """Create project structure based on type."""
        if project_type == "python":
            (path / "src").mkdir(exist_ok=True)
            (path / "tests").mkdir(exist_ok=True)
            (path / "requirements.txt").write_text("", encoding="utf-8")
            (path / "README.md").write_text(f"# {path.name}\n", encoding="utf-8")
            (path / "src" / "__init__.py").write_text("", encoding="utf-8")
            (path / "src" / "main.py").write_text(
                '"""Main module."""\n\ndef main():\n    print("Hello, World!")\n\nif __name__ == "__main__":\n    main()\n',
                encoding="utf-8"
            )
        elif project_type in ["node", "react", "vue"]:
            (path / "src").mkdir(exist_ok=True)
            (path / "public").mkdir(exist_ok=True)
            (path / "package.json").write_text(
                json.dumps({
                    "name": path.name,
                    "version": "1.0.0",
                    "description": "",
                    "main": "index.js",
                    "scripts": {
                        "start": "node index.js",
                        "test": "echo \\"Error: no test specified\\" && exit 1"
                    },
                }, indent=2),
                encoding="utf-8"
            )
            (path / "README.md").write_text(f"# {path.name}\n", encoding="utf-8")
        elif project_type == "rust":
            (path / "src").mkdir(exist_ok=True)
            (path / "src" / "main.rs").write_text(
                'fn main() {\n    println!("Hello, World!");\n}\n',
                encoding="utf-8"
            )
            (path / "Cargo.toml").write_text(
                f'[package]\nname = "{path.name}"\nversion = "0.1.0"\nedition = "2021"\n\n[dependencies]\n',
                encoding="utf-8"
            )
        elif project_type == "go":
            (path / "go.mod").write_text(
                f'module {path.name}\n\ngo 1.21\n',
                encoding="utf-8"
            )
            (path / "main.go").write_text(
                'package main\n\nimport "fmt"\n\nfunc main() {\n    fmt.Println("Hello, World!")\n}\n',
                encoding="utf-8"
            )
    
    async def detect_project_type(self, path: str) -> str:
        """Detect project type from files."""
        project_path = Path(path)
        
        # Check for Python
        if (project_path / "requirements.txt").exists() or (project_path / "setup.py").exists() or (project_path / "pyproject.toml").exists():
            return "python"
        
        # Check for Node.js
        if (project_path / "package.json").exists():
            return "node"
        
        # Check for Rust
        if (project_path / "Cargo.toml").exists():
            return "rust"
        
        # Check for Go
        if (project_path / "go.mod").exists():
            return "go"
        
        # Check for Java
        if (project_path / "pom.xml").exists() or (project_path / "build.gradle").exists():
            return "java"
        
        return "unknown"
    
    async def list_projects(self) -> dict[str, Any]:
        """List all projects."""
        return {
            "ok": True,
            "projects": [p.__dict__ for p in self.projects.values()],
        }
    
    async def delete_project(self, name: str) -> dict[str, Any]:
        """Delete a project."""
        if name not in self.projects:
            return {"ok": False, "error": f"Project '{name}' not found"}
        
        project = self.projects[name]
        project_path = Path(project.path)
        
        # Delete project directory
        if project_path.exists():
            import shutil
            shutil.rmtree(project_path)
        
        del self.projects[name]
        self._save_projects()
        
        self.bus.publish("ide.project_deleted", {"name": name}, "project_manager")
        
        return {
            "ok": True,
            "message": f"Project '{name}' deleted successfully",
        }
    
    def _load_projects(self) -> None:
        """Load projects from config file."""
        if self.config_file.exists():
            try:
                data = json.loads(self.config_file.read_text(encoding="utf-8"))
                for name, proj_data in data.items():
                    self.projects[name] = Project(**proj_data)
            except Exception:
                pass
    
    def _save_projects(self) -> None:
        """Save projects to config file."""
        data = {name: proj.__dict__ for name, proj in self.projects.items()}
        self.config_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
    
    @staticmethod
    def _now() -> str:
        """Get current timestamp."""
        from datetime import datetime
        return datetime.now().isoformat()
