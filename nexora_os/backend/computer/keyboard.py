import pyautogui
import time
from typing import List

class KeyboardController:
    """Safe keyboard controller using PyAutoGUI."""
    
    def __init__(self):
        pyautogui.FAILSAFE = False
        pyautogui.PAUSE = 0.1

    def type_text(self, text: str, interval: float = 0.05):
        pyautogui.write(text, interval=interval)
        
    def press(self, key: str):
        pyautogui.press(key)

    def hotkey(self, *keys: str):
        pyautogui.hotkey(*keys)

    def paste(self, text: str):
        import pyperclip
        pyperclip.copy(text)
        self.hotkey('ctrl', 'v')
