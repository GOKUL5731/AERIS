from __future__ import annotations

from typing import Any


APP_CAPABILITY_GRAPH: dict[str, dict[str, Any]] = {
    "chrome": {
        "status": "PARTIAL",
        "capabilities": ["launch", "focus", "window_observe", "keyboard_input"],
        "missing": ["dom_inspect", "semantic_form_fill", "download_verify"],
    },
    "edge": {
        "status": "PARTIAL",
        "capabilities": ["launch", "focus", "window_observe", "keyboard_input"],
        "missing": ["dom_inspect", "semantic_form_fill", "download_verify"],
    },
    "firefox": {
        "status": "PARTIAL",
        "capabilities": ["launch", "focus", "window_observe", "keyboard_input"],
        "missing": ["dom_inspect", "semantic_form_fill"],
    },
    "notepad": {
        "status": "PARTIAL",
        "capabilities": ["launch", "focus", "type_text", "window_observe"],
        "missing": ["content_readback"],
    },
    "calculator": {
        "status": "PARTIAL",
        "capabilities": ["launch", "focus", "keyboard_input", "window_observe"],
        "missing": ["result_readback"],
    },
    "vscode": {
        "status": "PARTIAL",
        "capabilities": ["launch", "open_workspace", "process_observe"],
        "missing": ["editor_uia", "terminal_output_readback"],
    },
    "cursor": {
        "status": "PARTIAL",
        "capabilities": ["discover", "launch", "attach_process"],
        "missing": ["send_prompt", "observe_output"],
    },
    "codex": {
        "status": "PARTIAL",
        "capabilities": ["discover", "launch", "attach_process"],
        "missing": ["send_prompt", "observe_output"],
    },
    "antigravity": {
        "status": "PARTIAL",
        "capabilities": ["discover", "launch", "attach_process"],
        "missing": ["send_prompt", "observe_output"],
    },
    "excel": {"status": "UNAVAILABLE", "capabilities": [], "missing": ["office_adapter"]},
    "word": {"status": "UNAVAILABLE", "capabilities": [], "missing": ["office_adapter"]},
    "powerpoint": {"status": "UNAVAILABLE", "capabilities": [], "missing": ["office_adapter"]},
    "canva": {"status": "UNAVAILABLE", "capabilities": [], "missing": ["browser_dom_or_vision_adapter"]},
}


def application_capabilities(name: str = "") -> dict[str, Any]:
    if name:
        key = name.strip().lower()
        return {"application": key, **APP_CAPABILITY_GRAPH.get(key, {"status": "UNKNOWN", "capabilities": [], "missing": ["not_profiled"]})}
    return {"applications": APP_CAPABILITY_GRAPH, "count": len(APP_CAPABILITY_GRAPH)}
