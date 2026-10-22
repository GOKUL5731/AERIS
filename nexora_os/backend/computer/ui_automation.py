import uiautomation as auto
import time
from typing import Dict, Any, List, Optional

class UIAutomationController:
    """Controls Windows UI using Microsoft UI Automation."""

    def __init__(self):
        auto.SetGlobalSearchTimeout(2.0)

    def find_window(self, title_pattern: str) -> Optional[auto.WindowControl]:
        try:
            # Walk top level windows
            for win in auto.GetRootControl().GetChildren():
                if win.ControlType == auto.ControlType.WindowControl:
                    if title_pattern.lower() in win.Name.lower():
                        return win
            return None
        except Exception:
            return None

    def get_element_by_name(self, root: auto.Control, name: str, control_type: Optional[int] = None) -> Optional[auto.Control]:
        if not root:
            return None
        try:
            if control_type:
                return root.Control(Name=name, ControlType=control_type, searchDepth=5)
            else:
                return root.Control(Name=name, searchDepth=5)
        except LookupError:
            return None

    def click(self, control: auto.Control) -> bool:
        if not control:
            return False
        try:
            control.Click(simulateMove=False)
            return True
        except Exception:
            return False

    def get_tree(self, root: auto.Control, depth: int = 2) -> List[Dict[str, Any]]:
        """Extract a semantic tree of the UI for the LLM."""
        if not root or depth < 0:
            return []
        
        elements = []
        try:
            for child in root.GetChildren():
                # Only include elements with names
                if child.Name:
                    info = {
                        "name": child.Name,
                        "role": child.ControlTypeName,
                        "enabled": child.IsEnabled,
                        "children": self.get_tree(child, depth - 1)
                    }
                    elements.append(info)
                else:
                    elements.extend(self.get_tree(child, depth))
        except Exception:
            pass
        return elements
