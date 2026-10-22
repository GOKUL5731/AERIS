"""Code Editor - VS Code-like code editing capabilities."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..core.event_bus import EventBus


@dataclass
class EditorState:
    """Current editor state."""
    file_path: str = ""
    content: str = ""
    language: str = ""
    cursor_line: int = 0
    cursor_column: int = 0
    selection_start: int = 0
    selection_end: int = 0
    scroll_line: int = 0
    modified: bool = False
    diagnostics: list[dict] = field(default_factory=list)


class CodeEditor:
    """Code editor with syntax highlighting, autocomplete, and diagnostics."""
    
    def __init__(self, bus: EventBus) -> None:
        self.bus = bus
        self.current_state = EditorState()
        self.open_files: dict[str, EditorState] = {}
        self.language_map = {
            ".py": "python",
            ".js": "javascript",
            ".ts": "typescript",
            ".tsx": "typescript",
            ".jsx": "javascript",
            ".rs": "rust",
            ".go": "go",
            ".java": "java",
            ".cpp": "cpp",
            ".c": "c",
            ".h": "c",
            ".html": "html",
            ".css": "css",
            ".json": "json",
            ".md": "markdown",
            ".txt": "text",
        }
    
    async def open_file(self, file_path: str, content: str) -> dict[str, Any]:
        """Open a file in the editor."""
        language = self._detect_language(file_path)
        
        state = EditorState(
            file_path=file_path,
            content=content,
            language=language,
        )
        
        self.open_files[file_path] = state
        self.current_state = state
        
        # Run diagnostics
        diagnostics = await self._run_diagnostics(file_path, content, language)
        state.diagnostics = diagnostics
        
        self.bus.publish("ide.editor_file_opened", {
            "file_path": file_path,
            "language": language,
            "diagnostics_count": len(diagnostics),
        }, "code_editor")
        
        return {
            "ok": True,
            "file_path": file_path,
            "language": language,
            "content": content,
            "diagnostics": diagnostics,
        }
    
    async def update_content(self, file_path: str, content: str, cursor_pos: dict[str, int] | None = None) -> dict[str, Any]:
        """Update file content."""
        if file_path not in self.open_files:
            return {"ok": False, "error": "File not open"}
        
        state = self.open_files[file_path]
        state.content = content
        state.modified = True
        
        if cursor_pos:
            state.cursor_line = cursor_pos.get("line", 0)
            state.cursor_column = cursor_pos.get("column", 0)
        
        # Re-run diagnostics
        diagnostics = await self._run_diagnostics(file_path, content, state.language)
        state.diagnostics = diagnostics
        
        self.bus.publish("ide.editor_content_updated", {
            "file_path": file_path,
            "modified": True,
            "diagnostics_count": len(diagnostics),
        }, "code_editor")
        
        return {
            "ok": True,
            "file_path": file_path,
            "diagnostics": diagnostics,
        }
    
    async def get_autocomplete(self, file_path: str, position: dict[str, int]) -> dict[str, Any]:
        """Get autocomplete suggestions."""
        if file_path not in self.open_files:
            return {"ok": False, "error": "File not open"}
        
        state = self.open_files[file_path]
        line = state.content.split("\n")[position.get("line", 0)]
        prefix = line[:position.get("column", 0)]
        
        # Simple autocomplete based on language
        suggestions = self._get_autocomplete_suggestions(state.language, prefix)
        
        return {
            "ok": True,
            "file_path": file_path,
            "position": position,
            "suggestions": suggestions,
        }
    
    async def format_code(self, file_path: str) -> dict[str, Any]:
        """Format code according to language standards."""
        if file_path not in self.open_files:
            return {"ok": False, "error": "File not open"}
        
        state = self.open_files[file_path]
        formatted = await self._format_content(state.content, state.language)
        
        if formatted:
            state.content = formatted
            state.modified = True
        
        return {
            "ok": True,
            "file_path": file_path,
            "formatted": formatted is not None,
            "content": formatted if formatted else state.content,
        }
    
    async def _run_diagnostics(self, file_path: str, content: str, language: str) -> list[dict]:
        """Run code diagnostics."""
        diagnostics = []
        
        # Basic syntax checking for Python
        if language == "python":
            try:
                import ast
                ast.parse(content)
            except SyntaxError as e:
                diagnostics.append({
                    "severity": "error",
                    "line": e.lineno,
                    "column": e.offset,
                    "message": str(e.msg),
                })
        
        # Check for common issues
        lines = content.split("\n")
        for i, line in enumerate(lines):
            # Check for trailing whitespace
            if line.endswith(" ") or line.endswith("\t"):
                diagnostics.append({
                    "severity": "warning",
                    "line": i + 1,
                    "column": len(line),
                    "message": "Trailing whitespace",
                })
        
        return diagnostics
    
    def _detect_language(self, file_path: str) -> str:
        """Detect language from file extension."""
        path = Path(file_path)
        ext = path.suffix.lower()
        return self.language_map.get(ext, "text")
    
    def _get_autocomplete_suggestions(self, language: str, prefix: str) -> list[dict]:
        """Get autocomplete suggestions."""
        suggestions = []
        
        if language == "python":
            python_keywords = [
                "def", "class", "import", "from", "return", "if", "else", "elif",
                "for", "while", "try", "except", "with", "as", "lambda", "yield",
                "async", "await", "True", "False", "None", "and", "or", "not",
                "in", "is", "pass", "break", "continue", "raise", "finally",
            ]
            for keyword in python_keywords:
                if keyword.startswith(prefix):
                    suggestions.append({
                        "label": keyword,
                        "kind": "keyword",
                        "detail": "Python keyword",
                    })
        
        elif language in ["javascript", "typescript"]:
            js_keywords = [
                "const", "let", "var", "function", "class", "import", "export",
                "return", "if", "else", "for", "while", "try", "catch", "finally",
                "async", "await", "true", "false", "null", "undefined",
            ]
            for keyword in js_keywords:
                if keyword.startswith(prefix):
                    suggestions.append({
                        "label": keyword,
                        "kind": "keyword",
                        "detail": f"{language.title()} keyword",
                    })
        
        return suggestions
    
    async def _format_content(self, content: str, language: str) -> str | None:
        """Format code content."""
        # Basic formatting - would use proper formatters in production
        if language == "json":
            try:
                import json
                return json.dumps(json.loads(content), indent=2)
            except Exception:
                pass
        
        return None
    
    def get_current_state(self) -> dict[str, Any]:
        """Get current editor state."""
        return {
            "file_path": self.current_state.file_path,
            "language": self.current_state.language,
            "cursor_line": self.current_state.cursor_line,
            "cursor_column": self.current_state.cursor_column,
            "modified": self.current_state.modified,
            "open_files": list(self.open_files.keys()),
        }
