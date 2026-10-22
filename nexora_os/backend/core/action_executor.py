import time
import subprocess
import tempfile
import os
import sys
from typing import Dict, Any

class ActionExecutor:
    """Executes structured actions, observes, and verifies."""
    
    def __init__(self, app_manager, window_manager, mouse_ctrl, kb_ctrl):
        self.app_manager = app_manager
        self.window_manager = window_manager
        self.mouse = mouse_ctrl
        self.keyboard = kb_ctrl
        
        from backend.computer.verification import ObservationEngine, VerificationEngine
        self.observer = ObservationEngine(self.app_manager, self.window_manager)
        self.verifier = VerificationEngine(self.observer)

    def execute_action(self, action: Dict[str, Any]) -> Dict[str, Any]:
        atype = action.get("type")
        
        try:
            if atype == "ui.launch":
                return self._do_launch(action)
            elif atype == "ui.type":
                return self._do_type(action)
            elif atype == "ui.click":
                return self._do_click(action)
            elif atype == "ui.press":
                return self._do_press(action)
            elif atype == "ui.hotkey":
                return self._do_hotkey(action)
            elif atype == "ui.scroll":
                return self._do_scroll(action)
            elif atype == "ui.mouse_move":
                return self._do_mouse_move(action)
            elif atype == "app.close":
                return self._do_close(action)
            elif atype == "sys.run_code":
                return self._do_run_code(action)
            elif atype == "sys.shell":
                return self._do_shell(action)
            elif atype == "sys.install":
                return self._do_install(action)
            elif atype == "sys.wait":
                return self._do_wait(action)
            else:
                return {"status": "failed", "reason": f"Unknown action type: {atype}"}
        except Exception as e:
            return {"status": "failed", "reason": f"Action {atype} error: {str(e)}"}

    # ── UI Actions ──────────────────────────────────────────────

    def _do_launch(self, action: Dict[str, Any]) -> Dict[str, Any]:
        app_name = action.get("application")
        launched = self.app_manager.launch(app_name)
        if not launched:
            return {"status": "failed", "reason": f"Could not launch {app_name}"}
        
        time.sleep(2.0)
        observation = self.observer.observe(app_name)
        if "verification" not in action:
            action["verification"] = "process_exists"
        ver_result = self.verifier.verify(action, observation)
        
        if ver_result["passed"]:
            self.window_manager.focus(app_name)
            return {"status": "ok", "message": f"{app_name} launched and verified", "verification": ver_result}
        else:
            return {"status": "failed", "reason": ver_result["reason"]}

    def _do_type(self, action: Dict[str, Any]) -> Dict[str, Any]:
        text = action.get("text", "")
        interval = action.get("interval", 0.03)
        use_paste = action.get("paste", False)
        
        if use_paste or len(text) > 100:
            self.keyboard.paste(text)
        else:
            self.keyboard.type_text(text, interval=interval)
        return {"status": "ok", "message": f"Typed text ({len(text)} chars)"}

    def _do_click(self, action: Dict[str, Any]) -> Dict[str, Any]:
        app_name = action.get("application")
        target_name = action.get("target_name")
        
        # If x,y coordinates provided, click directly
        if "x" in action and "y" in action:
            self.mouse.click(action["x"], action["y"])
            return {"status": "ok", "message": f"Clicked at ({action['x']}, {action['y']})"}
        
        from backend.computer.ui_automation import UIAutomationController
        ui_ctrl = UIAutomationController()
        win = ui_ctrl.find_window(app_name)
        if not win:
            return {"status": "failed", "reason": f"Could not find window for {app_name}"}
        
        el = ui_ctrl.get_element_by_name(win, target_name)
        if not el:
            return {"status": "failed", "reason": f"Could not find element {target_name}"}
            
        if ui_ctrl.click(el):
            return {"status": "ok", "message": f"Clicked {target_name}"}
        else:
            return {"status": "failed", "reason": f"Failed to click {target_name}"}

    def _do_press(self, action: Dict[str, Any]) -> Dict[str, Any]:
        key = action.get("key")
        self.keyboard.press(key)
        return {"status": "ok", "message": f"Pressed key: {key}"}

    def _do_hotkey(self, action: Dict[str, Any]) -> Dict[str, Any]:
        keys = action.get("keys", [])
        self.keyboard.hotkey(*keys)
        return {"status": "ok", "message": f"Pressed hotkey: {'+'.join(keys)}"}

    def _do_scroll(self, action: Dict[str, Any]) -> Dict[str, Any]:
        amount = action.get("amount", 3)
        direction = action.get("direction", "down")
        clicks = -amount if direction == "down" else amount
        import pyautogui
        pyautogui.scroll(clicks)
        return {"status": "ok", "message": f"Scrolled {direction} by {amount}"}

    def _do_mouse_move(self, action: Dict[str, Any]) -> Dict[str, Any]:
        x = action.get("x", 0)
        y = action.get("y", 0)
        self.mouse.move(x, y)
        return {"status": "ok", "message": f"Moved mouse to ({x}, {y})"}

    # ── App Control ─────────────────────────────────────────────

    def _do_close(self, action: Dict[str, Any]) -> Dict[str, Any]:
        app_name = action.get("application", "")
        try:
            # Try graceful close via window manager
            closed = self.window_manager.close(app_name)
            if closed:
                return {"status": "ok", "message": f"Closed {app_name}"}
            # Fallback: taskkill
            result = subprocess.run(
                ["taskkill", "/IM", f"{app_name}.exe", "/F"],
                capture_output=True, text=True, timeout=10
            )
            if result.returncode == 0:
                return {"status": "ok", "message": f"Force-closed {app_name}"}
            return {"status": "failed", "reason": f"Could not close {app_name}: {result.stderr}"}
        except Exception as e:
            return {"status": "failed", "reason": str(e)}

    # ── System Actions ──────────────────────────────────────────

    def _do_run_code(self, action: Dict[str, Any]) -> Dict[str, Any]:
        code = action.get("code", "")
        deps = action.get("dependencies", [])
        language = action.get("language", "python")
        
        # Install dependencies first
        for dep in deps:
            subprocess.run([sys.executable, "-m", "pip", "install", dep],
                         capture_output=True, timeout=120)
        
        suffix = ".py" if language == "python" else ".js" if language == "javascript" else ".py"
        interpreter = sys.executable if language == "python" else "node"
        
        with tempfile.NamedTemporaryFile(mode='w', suffix=suffix, delete=False, encoding='utf-8') as f:
            f.write(code)
            temp_path = f.name
        
        try:
            result = subprocess.run(
                [interpreter, temp_path],
                capture_output=True, text=True, timeout=120, cwd=os.path.expanduser("~")
            )
            return {
                "status": "ok" if result.returncode == 0 else "failed",
                "message": "Code executed" if result.returncode == 0 else "Code failed",
                "stdout": result.stdout[:2000] if result.stdout else "",
                "stderr": result.stderr[:2000] if result.stderr else "",
                "returncode": result.returncode
            }
        finally:
            try:
                os.unlink(temp_path)
            except:
                pass

    def _do_shell(self, action: Dict[str, Any]) -> Dict[str, Any]:
        command = action.get("command", "")
        timeout = action.get("timeout", 30)
        
        result = subprocess.run(
            command, shell=True, capture_output=True, text=True,
            timeout=timeout, cwd=os.path.expanduser("~")
        )
        return {
            "status": "ok" if result.returncode == 0 else "failed",
            "message": f"Shell command {'completed' if result.returncode == 0 else 'failed'}",
            "stdout": result.stdout[:2000] if result.stdout else "",
            "stderr": result.stderr[:2000] if result.stderr else "",
            "returncode": result.returncode
        }

    def _do_install(self, action: Dict[str, Any]) -> Dict[str, Any]:
        package = action.get("package", "")
        manager = action.get("manager", "pip")
        
        if manager == "pip":
            cmd = [sys.executable, "-m", "pip", "install", package]
        elif manager == "npm":
            cmd = ["npm", "install", "-g", package]
        elif manager == "winget":
            cmd = ["winget", "install", "--accept-package-agreements", "--accept-source-agreements", package]
        elif manager == "choco":
            cmd = ["choco", "install", package, "-y"]
        else:
            cmd = [manager, "install", package]
        
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
            return {
                "status": "ok" if result.returncode == 0 else "failed",
                "message": f"{'Installed' if result.returncode == 0 else 'Failed to install'} {package} via {manager}",
                "stdout": result.stdout[:2000] if result.stdout else "",
                "stderr": result.stderr[:1000] if result.stderr else "",
            }
        except subprocess.TimeoutExpired:
            return {"status": "failed", "reason": f"Installation of {package} timed out"}

    def _do_wait(self, action: Dict[str, Any]) -> Dict[str, Any]:
        seconds = action.get("seconds", 1)
        time.sleep(min(seconds, 30))  # Cap at 30s safety
        return {"status": "ok", "message": f"Waited {seconds}s"}
