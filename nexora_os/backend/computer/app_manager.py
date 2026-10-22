import subprocess
import psutil
import os
import time
from typing import Optional, List, Dict, Any

class ApplicationManager:
    """Manages application discovery and lifecycle."""

    def __init__(self):
        # Known common apps for quick lookup (would be built dynamically in a full impl)
        self.known_apps = {
            "notepad": "notepad.exe",
            "calculator": "calc.exe",
            "chrome": "chrome.exe",
            "edge": "msedge.exe",
            "vscode": "code",
            "cursor": "cursor",
            "explorer": "explorer.exe",
        }

    def launch(self, app_name: str, args: str = "") -> bool:
        """Launch an application."""
        app_name_lower = app_name.lower()
        executable = self.known_apps.get(app_name_lower, app_name)
        
        try:
            cmd = f"{executable} {args}".strip()
            # We use start to let the shell find it in PATH
            if executable.endswith('.exe') or executable in self.known_apps.values():
                subprocess.Popen(cmd, shell=True)
            else:
                subprocess.Popen(f"start {cmd}", shell=True)
            time.sleep(1) # wait for process creation
            return True
        except Exception as e:
            return False

    def close(self, process_name: str) -> bool:
        """Terminate an application by process name."""
        terminated = False
        for proc in psutil.process_iter(['name']):
            try:
                if proc.info['name'] and process_name.lower() in proc.info['name'].lower():
                    proc.terminate()
                    terminated = True
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        return terminated
        
    def is_running(self, process_name: str) -> bool:
        """Check if an application is running."""
        for proc in psutil.process_iter(['name']):
            try:
                if proc.info['name'] and process_name.lower() in proc.info['name'].lower():
                    return True
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        return False
