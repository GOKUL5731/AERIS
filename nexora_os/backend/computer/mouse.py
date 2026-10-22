import pyautogui
import time
from typing import Tuple, Optional

class MouseController:
    """Safe mouse controller using PyAutoGUI."""
    
    def __init__(self):
        # Disable fail-safe for headless testing
        pyautogui.FAILSAFE = False
        pyautogui.PAUSE = 0.1

    def move(self, x: int, y: int, duration: float = 0.2):
        pyautogui.moveTo(x, y, duration=duration)

    def click(self, button: str = 'left'):
        pyautogui.click(button=button)
        
    def double_click(self):
        pyautogui.doubleClick()

    def right_click(self):
        pyautogui.rightClick()
        
    def drag(self, x: int, y: int, duration: float = 0.5):
        pyautogui.dragTo(x, y, duration=duration)

    def scroll(self, clicks: int):
        pyautogui.scroll(clicks)
        
    def get_position(self) -> Tuple[int, int]:
        return pyautogui.position()
