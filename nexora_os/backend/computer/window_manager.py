import pygetwindow as gw
import psutil
import time
from typing import List, Optional, Dict, Any

class WindowManager:
    """Manages windows for the desktop."""
    
    def get_all_windows(self) -> List[Dict[str, Any]]:
        windows = []
        for win in gw.getAllWindows():
            if win.title:
                windows.append({
                    "id": win._hWnd,
                    "title": win.title,
                    "visible": win.visible,
                    "minimized": win.isMinimized,
                    "maximized": win.isMaximized,
                    "active": win.isActive,
                    "rect": (win.left, win.top, win.width, win.height)
                })
        return windows

    def focus(self, title: str) -> bool:
        title_lower = title.lower()
        windows = []
        for win in gw.getAllWindows():
            if win.title and title_lower in win.title.lower():
                windows.append(win)
                
        if windows:
            try:
                win = windows[0]
                if win.isMinimized:
                    win.restore()
                win.activate()
                return True
            except Exception as e:
                return False
        return False

    def close(self, title: str) -> bool:
        windows = gw.getWindowsWithTitle(title)
        if windows:
            windows[0].close()
            return True
        return False
        
    def maximize(self, title: str) -> bool:
        windows = gw.getWindowsWithTitle(title)
        if windows:
            windows[0].maximize()
            return True
        return False
        
    def minimize(self, title: str) -> bool:
        windows = gw.getWindowsWithTitle(title)
        if windows:
            windows[0].minimize()
            return True
        return False
