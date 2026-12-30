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


def test_external_pointer_motion_stops_before_click():
    api = FakeWindows()
    mouse = NativePointer(api)
    mouse.move_to(300, 120)
    api.x += 1
    with pytest.raises(ValueError, match="unexpectedly"):
        mouse.press_left()
    assert api.flags == [0xE001] and api.x == 301


def test_rejected_move_never_repositions_cursor():
    api = FakeWindows(rejected=True)
    with pytest.raises(ValueError, match="rejected"):
        NativePointer(api).click(55, 77)
    assert api.flags == [0xE001] and (api.x, api.y) == (0, 0)


def test_mouse_lost_drag_never_presses_again():
    api = FakeWindows()
    pointer = NativePointer(api)
    pointer.move_to(90, 110)
    pointer.press_left()
    api.held = False
    with pytest.raises(ValueError, match="button state"):
        pointer.drag_to(100, 110)
    assert api.flags == [0xE001, 2]


def test_target_covered_after_movement():
    api = FakeWindows()
    mouse = NativePointer(api)
    def guard(position):
        if api.flags:
            raise ValueError("Covered")
    mouse.target_check = guard
    with pytest.raises(ValueError, match="Covered"):
        mouse.click(20, 30)
    assert api.flags == [0xE001]


@pytest.mark.parametrize("pos", [(-1920, -120), (-1919, 17), (-810, 70), (0, 0), (1919, 1079)])
def test_pixel_center_lands_on_requested_monitor(pos):
    class MultiScreen(FakeWindows):
        def GetSystemMetrics(self, index):
            return {76:-1920, 77:-120, 78:3840, 79:1200}[index]

        def SendInput(self, count, packet, size):
            movement = ctypes.cast(packet, ctypes.POINTER(Input)).contents.mi
            self.x = -1920 + movement.dx * 3840 // 65536
            self.y = -120 + movement.dy * 1200 // 65536
            return 1

    api = MultiScreen()
    NativePointer(api).move_to(*pos)
    assert (api.x, api.y) == pos
