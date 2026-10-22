"""AI Assistant - AI-powered coding assistant."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..core.event_bus import EventBus


@dataclass
class AIContext:
    """Context for AI assistance."""
    workspace_path: str = ""
    active_file: str = ""
    open_files: list[str] = None
    cursor_position: dict[str, int] = None
    selected_text: str = ""
    project_type: str = ""
    
    def __post_init__(self):
        if self.open_files is None:
            self.open_files = []
        if self.cursor_position is None:
            self.cursor_position = {}


class AIAssistant:
    """AI-powered coding assistant integrated with the IDE."""
    
    def __init__(self, bus: EventBus) -> None:
        self.bus = bus
        self.conversation_history: list[dict] = []
        self.code_templates: dict[str, Any] = {}
        self._load_templates()
    
    async def assist(self, prompt: str, context: dict[str, Any] | None = None) -> dict[str, Any]:
        """Get AI assistance for coding tasks."""
        context_data = context or {}
        ai_context = AIContext(**context_data)
        
        # Determine the type of assistance needed
        assistance_type = self._classify_request(prompt)
        
        if assistance_type == "generate_code":
            result = await self._generate_code(prompt, ai_context)
        elif assistance_type == "explain_code":
            result = await self._explain_code(prompt, ai_context)
        elif assistance_type == "debug_code":
            result = await self._debug_code(prompt, ai_context)
        elif assistance_type == "refactor_code":
            result = await self._refactor_code(prompt, ai_context)
        elif assistance_type == "create_project":
            result = await self._create_project(prompt, ai_context)
        else:
            result = await self._general_assist(prompt, ai_context)
        
        # Add to conversation history
        self.conversation_history.append({
            "role": "user",
            "content": prompt,
            "context": context_data,
        })
        self.conversation_history.append({
            "role": "assistant",
            "content": result.get("response", ""),
        })
        
        self.bus.publish("ide.ai_assist_completed", {
            "prompt": prompt,
            "assistance_type": assistance_type,
            "result": result,
        }, "ai_assistant")
        
        return {
            "ok": True,
            "assistance_type": assistance_type,
            **result,
        }
    
    def _classify_request(self, prompt: str) -> str:
        """Classify the type of assistance needed."""
        prompt_lower = prompt.lower()
        
        if any(word in prompt_lower for word in ["generate", "create", "write", "build", "make"]):
            if "project" in prompt_lower:
                return "create_project"
            return "generate_code"
        
        if any(word in prompt_lower for word in ["explain", "what does", "how does", "describe"]):
            return "explain_code"
        
        if any(word in prompt_lower for word in ["debug", "fix", "error", "issue", "problem"]):
            return "debug_code"
        
        if any(word in prompt_lower for word in ["refactor", "improve", "optimize", "clean"]):
            return "refactor_code"
        
        return "general_assist"
    
    async def _generate_code(self, prompt: str, context: AIContext) -> dict[str, Any]:
        """Generate code based on prompt."""
        # Try to use templates first
        template_key = self._find_template_key(prompt)
        if template_key and template_key in self.code_templates:
            template = self.code_templates[template_key]
            return {
                "response": f"Generated code using template: {template_key}",
                "code": template.get("code", ""),
                "language": template.get("language", "python"),
                "description": template.get("description", ""),
            }
        
        # Generate code based on project type
        if context.project_type == "python":
            code = self._generate_python_code(prompt)
            language = "python"
        elif context.project_type in ["javascript", "typescript"]:
            code = self._generate_js_code(prompt)
            language = context.project_type
        else:
            code = f"# Generated code for: {prompt}\n# TODO: Implement based on requirements"
            language = "text"
        
        return {
            "response": f"Generated {language} code for your request",
            "code": code,
            "language": language,
            "description": "Code generated based on your prompt",
        }
    
    async def _explain_code(self, prompt: str, context: AIContext) -> dict[str, Any]:
        """Explain code."""
        if context.active_file:
            file_path = Path(context.active_file)
            if file_path.exists():
                code = file_path.read_text(encoding="utf-8")
                explanation = self._generate_explanation(code, context.project_type)
                return {
                    "response": explanation,
                    "code": code,
                    "language": file_path.suffix[1:],
                }
        
        return {
            "response": "Please provide the code you want me to explain, or open a file first.",
        }
    
    async def _debug_code(self, prompt: str, context: AIContext) -> dict[str, Any]:
        """Debug code and provide fixes."""
        suggestions = [
            "Check for syntax errors in the code",
            "Verify all imports are available",
            "Ensure all variables are defined before use",
            "Check for logical errors in conditionals",
            "Review function arguments and return values",
        ]
        
        return {
            "response": f"Debugging suggestions for: {prompt}",
            "suggestions": suggestions,
            "fixes": [],
        }
    
    async def _refactor_code(self, prompt: str, context: AIContext) -> dict[str, Any]:
        """Refactor code for better quality."""
        return {
            "response": "Code refactoring suggestions",
            "suggestions": [
                "Extract repeated code into functions",
                "Use meaningful variable names",
                "Add type hints where appropriate",
                "Add docstrings to functions",
                "Reduce code complexity",
            ],
        }
    
    async def _create_project(self, prompt: str, context: AIContext) -> dict[str, Any]:
        """Create a new project structure."""
        # Parse project requirements from prompt
        project_type = self._infer_project_type(prompt)
        project_name = self._infer_project_name(prompt)
        
        structure = self._generate_project_structure(project_type, project_name)
        
        return {
            "response": f"Project structure for {project_name} ({project_type})",
            "project_type": project_type,
            "project_name": project_name,
            "structure": structure,
        }
    
    async def _general_assist(self, prompt: str, context: AIContext) -> dict[str, Any]:
        """General AI assistance."""
        return {
            "response": f"I understand you need help with: {prompt}. Please provide more specific details about what you'd like me to do.",
            "suggestions": [
                "Generate code for a specific function",
                "Explain a piece of code",
                "Debug an error",
                "Refactor existing code",
                "Create a new project",
            ],
        }
    
    def _generate_python_code(self, prompt: str) -> str:
        """Generate Python code."""
        code = f'''# Generated code for: {prompt}

def main():
    """Main function."""
    pass

if __name__ == "__main__":
    main()
'''
        return code
    
    def _generate_js_code(self, prompt: str) -> str:
        """Generate JavaScript/TypeScript code."""
        code = f'''// Generated code for: {prompt}

function main() {{
    // TODO: Implement
}}

main();
'''
        return code
    
    def _generate_explanation(self, code: str, project_type: str) -> str:
        """Generate code explanation."""
        lines = code.split("\n")
        line_count = len(lines)
        
        explanation = f"This code contains {line_count} lines. "
        
        if project_type == "python":
            if "def " in code:
                explanation += "It defines functions. "
            if "class " in code:
                explanation += "It includes class definitions. "
            if "import " in code:
                explanation += "It imports external modules. "
        elif project_type in ["javascript", "typescript"]:
            if "function " in code:
                explanation += "It defines functions. "
            if "class " in code:
                explanation += "It includes class definitions. "
            if "import " in code or "require(" in code:
                explanation += "It imports external modules. "
        
        return explanation
    
    def _infer_project_type(self, prompt: str) -> str:
        """Infer project type from prompt."""
        prompt_lower = prompt.lower()
        
        if "python" in prompt_lower or "py" in prompt_lower:
            return "python"
        elif "react" in prompt_lower or "vue" in prompt_lower or "node" in prompt_lower:
            return "node"
        elif "rust" in prompt_lower:
            return "rust"
        elif "go" in prompt_lower:
            return "go"
        elif "java" in prompt_lower:
            return "java"
        
        return "python"  # Default
    
    def _infer_project_name(self, prompt: str) -> str:
        """Infer project name from prompt."""
        words = prompt.split()
        for word in words:
            if word.isalpha() and len(word) > 3:
                return word.lower()
        return "my_project"
    
    def _generate_project_structure(self, project_type: str, project_name: str) -> dict:
        """Generate project structure."""
        structures = {
            "python": {
                "src": ["__init__.py", "main.py"],
                "tests": ["test_main.py"],
                "requirements.txt": "",
                "README.md": f"# {project_name}",
            },
            "node": {
                "src": ["index.js"],
                "public": ["index.html"],
                "package.json": "",
                "README.md": f"# {project_name}",
            },
            "rust": {
                "src": ["main.rs"],
                "Cargo.toml": "",
                "README.md": f"# {project_name}",
            },
        }
        
        return structures.get(project_type, structures["python"])
    
    def _find_template_key(self, prompt: str) -> str | None:
        """Find matching code template."""
        prompt_lower = prompt.lower()
        
        for key in self.code_templates.keys():
            if key in prompt_lower:
                return key
        
        return None
    
    def _load_templates(self) -> None:
        """Load code templates."""
        self.code_templates = {
            "api": {
                "code": '''from fastapi import FastAPI

app = FastAPI()

@app.get("/")
def read_root():
    return {"message": "Hello World"}
''',
                "language": "python",
                "description": "FastAPI API template",
            },
            "class": {
                "code": '''class MyClass:
    """Example class."""
    
    def __init__(self, value: str):
        self.value = value
    
    def get_value(self) -> str:
        return self.value
''',
                "language": "python",
                "description": "Python class template",
            },
            "function": {
                "code": '''def my_function(param1: str, param2: int = 0) -> str:
    """Example function."""
    return f"{param1}: {param2}"
''',
                "language": "python",
                "description": "Python function template",
            },
        }
    
    def get_conversation_history(self) -> list[dict]:
        """Get conversation history."""
        return self.conversation_history
    
    def clear_conversation(self) -> None:
        """Clear conversation history."""
        self.conversation_history = []
