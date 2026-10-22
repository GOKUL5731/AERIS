import ctypes
import pytest
from nexora_os.backend.computer.native_pointer import Input, NativePointer


class FakeWindows:
    def __init__(self, rejected=False, drop_down=False):
        self.held = False
        self.rejected = rejected
        self.drop_down = drop_down
        self.x = self.y = 0
        self.flags = []

    def SendInput(self, count, packet, size):
        flag = ctypes.cast(packet, ctypes.POINTER(Input)).contents.mi.dwFlags
        self.flags.append(flag)
        if self.rejected:
            return 0
        if flag == 4:
            self.held = False
        elif flag & 2:
            self.held = not self.drop_down
        if flag & 1:
            movement = ctypes.cast(packet, ctypes.POINTER(Input)).contents.mi
            self.x = round(movement.dx*1919/65535)
            self.y = round(movement.dy*1199/65535)
        return 1

    def GetSystemMetrics(self, index):
        return {76:0, 77:0, 78:1920, 79:1200}[index]

    def GetAsyncKeyState(self, key):
        return 0x8000 if self.held else 0

    def SetCursorPos(self, x, y):
        self.x, self.y = x, y
        return 1

    def GetCursorPos(self, point):
        point._obj.x, point._obj.y = self.x, self.y
        return 1


def test_native_button_is_held_until_explicit_release():
    api = FakeWindows()
    pointer = NativePointer(api)
    pointer.move_to(200, 300)
    pointer.press_left()
    pointer.drag_to(250, 350)
    assert pointer.left_held()
    pointer.release_left()
    assert not pointer.left_held()
    assert api.flags == [0xE001, 2, 0xE003, 4]


@pytest.mark.parametrize('api', [FakeWindows(rejected=True), FakeWindows(drop_down=True)])
def test_rejected_or_unobserved_press_cannot_draw(api):
    with pytest.raises(ValueError):
        NativePointer(api).press_left()


def test_user_held_button_is_not_overridden():
    api = FakeWindows()
    api.held = True
    with pytest.raises(ValueError):
        NativePointer(api).press_left()
    assert api.flags == []
