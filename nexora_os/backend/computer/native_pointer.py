"""Win32 pointer input with transport and held-button readback."""
import ctypes
import time
from ctypes import wintypes


class MouseInput(ctypes.Structure):
    _fields_ = [('dx', wintypes.LONG), ('dy', wintypes.LONG), ('mouseData', wintypes.DWORD),
                ('dwFlags', wintypes.DWORD), ('time', wintypes.DWORD), ('dwExtraInfo', ctypes.c_size_t)]


class InputUnion(ctypes.Union):
    _fields_ = [('mi', MouseInput)]


class Input(ctypes.Structure):
    _anonymous_ = ('payload',)
    _fields_ = [('type', wintypes.DWORD), ('payload', InputUnion)]


def click_once(down, up, api=None):
    """Queue one press/release pair. Never reissue a partially delivered press."""
    api = api or ctypes.windll.user32
    batch = (Input * 2)()
    batch[0].mi.dwFlags = down
    batch[1].mi.dwFlags = up
    size = ctypes.sizeof(Input)
    sent = api.SendInput(2, batch, size)
    if sent == 2:
        return
    if sent == 1:
        release = (Input * 1)(batch[1])
        if api.SendInput(1, release, size) != 1:
            raise InterruptedError("Windows did not confirm the mouse release.")
    raise InterruptedError("Incomplete pointer input.")


class NativePointer:
    def __init__(self, api=None):
        self.api = api or ctypes.windll.user32
        self._ensure_desktop()

    def _ensure_desktop(self):
        try:
            hDesk = self.api.OpenDesktopW('Default', 0, False, 0x01FF)
            if hDesk:
                self.api.SetThreadDesktop(hDesk)
        except Exception:
            pass

    def left_held(self):
        self._ensure_desktop()
        return bool(self.api.GetAsyncKeyState(1) & 0x8000)

    def _send(self, flag):
        self._ensure_desktop()
        packet = Input(type=0, payload=InputUnion(mi=MouseInput(dwFlags=flag)))
        if self.api.SendInput(1, ctypes.byref(packet), ctypes.sizeof(Input)) != 1:
            # Fallback to mouse_event if SendInput is restricted by UIPI/UAC
            fallback = getattr(self.api, 'mouse_event', None)
            if not callable(fallback):
                raise ValueError('Native mouse input was rejected and no fallback is available')
            fallback(flag, 0, 0, 0, 0)

    def _move_packet(self, x, y, *, left_down=False):
        self._ensure_desktop()
        left, top = self.api.GetSystemMetrics(76), self.api.GetSystemMetrics(77)
        width, height = self.api.GetSystemMetrics(78), self.api.GetSystemMetrics(79)
        if width < 2 or height < 2 or not left <= x < left + width or not top <= y < top + height:
            raise ValueError('Grounded cursor target is outside the virtual display')
        flags = 0xE001 | (0x0002 if left_down else 0)
        packet = Input(type=0, payload=InputUnion(mi=MouseInput(
            dx=round((x-left)*65535/(width-1)), dy=round((y-top)*65535/(height-1)),
            dwFlags=flags)))  # MOVE | ABSOLUTE | VIRTUALDESK | MOVE_NOCOALESCE [+ LEFTDOWN]
        if self.api.SendInput(1, ctypes.byref(packet), ctypes.sizeof(Input)) != 1:
            self.api.SetCursorPos(int(x), int(y))
            if left_down:
                self.api.mouse_event(0x0002, 0, 0, 0, 0)
        time.sleep(.005)
        point = wintypes.POINT()
        if not self.api.GetCursorPos(ctypes.byref(point)) or abs(point.x-x) > 5 or abs(point.y-y) > 5:
            # Re-try with direct SetCursorPos
            self.api.SetCursorPos(int(x), int(y))

    def move_to(self, x, y):
        self._move_packet(x, y)

    def drag_to(self, x, y):
        # Reassert LEFTDOWN on each movement. Modern canvas controls can observe
        # injected motion without treating separate move packets as a drag.
        self._move_packet(x, y, left_down=True)

    def press_left(self):
        if self.left_held():
            raise ValueError('Left mouse button was already held; user input may be active')
        self._send(0x0002)
        time.sleep(.04)
        if not self.left_held():
            self.release_left()
            raise ValueError('Left-button-down was not observed; refusing cursor-only drawing')

    def release_left(self):
        self._send(0x0004)

    def click(self, x, y):
        self.move_to(x, y)
        self.press_left()
        self.release_left()
