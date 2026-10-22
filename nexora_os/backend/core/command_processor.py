from __future__ import annotations
from typing import Any, Dict
import time
import json
import re
import logging

log = logging.getLogger("aeris.command_processor")

PLANNER_SYSTEM = """You are AERIS, an autonomous AI operating system running on Windows.
You receive a user command and must produce a JSON array of sequential actions to accomplish it.

## Available Actions

### UI Automation
- {"type": "ui.launch", "application": "app_name"}
- {"type": "ui.type", "text": "text_to_type"}
- {"type": "ui.type", "text": "long text here", "paste": true}
- {"type": "ui.press", "key": "enter"}  (any pyautogui key: enter, tab, escape, backspace, delete, up, down, left, right, f1-f12, etc.)
- {"type": "ui.hotkey", "keys": ["ctrl", "c"]}  (keyboard shortcuts)
- {"type": "ui.click", "application": "app", "target_name": "button name"}
- {"type": "ui.scroll", "direction": "down", "amount": 5}
- {"type": "ui.mouse_move", "x": 500, "y": 300}

### App Control
- {"type": "app.close", "application": "app_name"}

### System
- {"type": "sys.shell", "command": "any shell command"}
- {"type": "sys.install", "package": "package_name", "manager": "pip|npm|winget|choco"}
- {"type": "sys.run_code", "code": "python code string", "dependencies": ["pkg1"], "language": "python"}
- {"type": "sys.wait", "seconds": 2}

## Rules
1. Output ONLY a valid JSON array of actions. No explanation.
2. For web searches: launch chrome, wait, type the search query, press enter.
3. For typing into apps: launch the app first, wait for it to open, then type.
4. If something needs to be installed first, use sys.install before using it.
5. If the task requires writing a custom script, use sys.run_code with the full code.
6. Keep plans minimal - don't add unnecessary steps.
7. For long text, use {"paste": true} to paste instead of typing character by character.

## Examples

User: "Open Chrome and search for Python documentation"
[{"type": "ui.launch", "application": "chrome"}, {"type": "sys.wait", "seconds": 2}, {"type": "ui.type", "text": "Python documentation"}, {"type": "ui.press", "key": "enter"}]

User: "Close notepad"
[{"type": "app.close", "application": "notepad"}]

User: "Take a screenshot and save it to desktop"
[{"type": "sys.run_code", "code": "import pyautogui; import os; img = pyautogui.screenshot(); img.save(os.path.expanduser('~/Desktop/screenshot.png')); print('Saved to Desktop/screenshot.png')", "dependencies": ["pyautogui", "Pillow"]}]

User: "Install flask and create a hello world server"
[{"type": "sys.install", "package": "flask", "manager": "pip"}, {"type": "sys.run_code", "code": "with open('hello_server.py', 'w') as f:\\n    f.write('from flask import Flask\\napp = Flask(__name__)\\n@app.route(\\\"/\\\")\\ndef hello():\\n    return \\\"Hello World from AERIS!\\\"\\nif __name__ == \\\"__main__\\\":\\n    app.run(port=5050)')\\nprint('Created hello_server.py')"}]

User: "What's the weather in Chennai?"
[{"type": "sys.run_code", "code": "import urllib.request, json\\ndata = json.loads(urllib.request.urlopen('https://wttr.in/Chennai?format=j1').read())\\ncurrent = data['current_condition'][0]\\nprint(f\\\"Chennai: {current['temp_C']}°C, {current['weatherDesc'][0]['value']}\\\")", "dependencies": []}]
"""


class CommandProcessor:
    """Receives user text, normalizes, detects intent, creates task, routes task via LLM planning."""
    
    def __init__(self, nlp, app_manager, window_manager, action_executor, llm=None):
        self.nlp = nlp
        self.app_manager = app_manager
        self.window_manager = window_manager
        self.action_executor = action_executor
        self.llm = llm
        
    def _generate_llm_plan(self, text: str) -> list[Dict[str, Any]]:
        """Ask the LLM to produce a structured action plan."""
        if not self.llm:
            return []
            
        try:
            res = self.llm.chat([{"role": "user", "content": text}], system=PLANNER_SYSTEM)
            if not res or not res.get("ok"):
                log.warning(f"LLM plan generation failed: {res}")
                return []
                
            content = res.get("message", "")
            # Extract JSON array from response
            match = re.search(r'\[.*\]', content, re.DOTALL)
            if match:
                plan = json.loads(match.group(0))
                if isinstance(plan, list):
                    log.info(f"LLM generated plan with {len(plan)} steps")
                    return plan
        except json.JSONDecodeError as e:
            log.error(f"LLM returned invalid JSON: {e}")
        except Exception as e:
            log.error(f"LLM planning error: {e}")
        return []

    def process(self, text: str, session_id: str) -> Dict[str, Any]:
        text = text.strip()
        
        # 1. NORMALIZE & INTENT
        nlp_res = self.nlp.parse(text)
        intent = nlp_res.intent
        entities = nlp_res.entities
        
        # Determine Complexity
        complexity = "simple"
        if " and " in text.lower() or ", " in text or " then " in text.lower():
            complexity = "multi_step"
            
        task = {
            "id": f"task_{int(time.time()*1000)}",
            "text": text,
            "intent": intent,
            "entities": entities,
            "complexity": complexity,
            "status": "created"
        }
        
        # ── Fast Path: simple app.open with no LLM needed ──
        if complexity == "simple" and intent == "app.open" and entities.get("app"):
            app_name = entities["app"]
            result = self.action_executor.execute_action({
                "type": "ui.launch",
                "application": app_name,
                "verification": "process_exists"
            })
            task["status"] = "success" if result["status"] == "ok" else "failed"
            task["execution"] = [result]
            return task

        # ── Fast Path: simple app.close ──
        if complexity == "simple" and intent == "app.close" and entities.get("app"):
            app_name = entities["app"]
            result = self.action_executor.execute_action({
                "type": "app.close",
                "application": app_name
            })
            task["status"] = "success" if result["status"] == "ok" else "failed"
            task["execution"] = [result]
            return task

        # ── LLM Autonomous Planning Path ──
        # For everything else: multi-step commands, general tasks, code generation,
        # installs, system control, web searches, etc.
        if self.llm:
            plan = self._generate_llm_plan(text)
            if plan:
                task["plan"] = plan
                exec_results = []
                for i, step in enumerate(plan):
                    log.info(f"Executing step {i+1}/{len(plan)}: {step.get('type')}")
                    res = self.action_executor.execute_action(step)
                    exec_results.append(res)
                    if res.get("status") not in ("ok",):
                        log.warning(f"Step {i+1} failed: {res.get('reason', 'unknown')}")
                        task["status"] = "failed"
                        task["execution"] = exec_results
                        task["failed_at_step"] = i + 1
                        return task
                task["status"] = "success"
                task["execution"] = exec_results
                return task

        # ── Fallback: naive multi-step for app.open without LLM ──
        if complexity == "multi_step" and intent == "app.open" and entities.get("app"):
            app_name = entities["app"]
            steps = [{"type": "ui.launch", "application": app_name, "verification": "window_exists"}]
            
            lower = text.lower()
            if "type" in lower or "write" in lower:
                parts = lower.replace("type", "write").split("write")
                if len(parts) > 1:
                    to_type = parts[1].strip().strip("'\"")
                    steps.append({"type": "ui.type", "text": to_type})
            
            exec_results = []
            for step in steps:
                res = self.action_executor.execute_action(step)
                exec_results.append(res)
                if res["status"] != "ok":
                    task["status"] = "failed"
                    task["execution"] = exec_results
                    return task
                    
            task["status"] = "success"
            task["execution"] = exec_results
            return task

        return {"status": "unhandled", "intent": intent, "reason": "No LLM available and command not on fast path"}
