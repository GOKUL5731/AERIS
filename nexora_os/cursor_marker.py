from __future__ import annotations

import ctypes
import tkinter as tk
from pathlib import Path

if __package__:
    from .edge_runtime import ResourceBusy, desktop_lease
else:
    from edge_runtime import ResourceBusy, desktop_lease


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


def cursor_position() -> tuple[int, int]:
    point = POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(point))
    return int(point.x), int(point.y)


def main() -> None:
    user32 = ctypes.windll.user32
    try:
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except AttributeError:
        pass
    root = tk.Tk()
    root.withdraw()
    root.title("AERIS Cursor Indicator")
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    # The marker is an overlay only. It must never become the foreground
    # window while the executor is observing or driving another application.
    root.attributes("-disabled", True)
    root.attributes("-transparentcolor", "#ff00ff")
    root.configure(bg="#ff00ff")
    label = tk.Label(
        root,
        text="A",
        bg="#ff00ff",
        fg="#8ffff7",
        font=("Segoe UI", 14, "bold"),
        padx=2,
        pady=0,
    )
    label.pack()
    root.update_idletasks()
    user32.GetAncestor.restype = ctypes.c_void_p
    hwnd = user32.GetAncestor(root.winfo_id(), 2) or root.winfo_id()
    # Keep the indicator out of focus, hit testing, and the taskbar.
    style = user32.GetWindowLongW(hwnd, -20)
    user32.SetWindowLongW(hwnd, -20, style | 0x08000000 | 0x00000020 | 0x00000080)
    user32.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE
    directory = Path(__file__).parent / "data" / "edge_runtime"

    def tick() -> None:
        controlling = False
        try:
            with desktop_lease(directory):
                pass
        except ResourceBusy:
            controlling = True
        if controlling:
            x, y = cursor_position()
            root.geometry(f"{root.winfo_reqwidth()}x{root.winfo_reqheight()}+{x + 6}+{y + 18}")
            root.update_idletasks()
            user32.ShowWindow(hwnd, 4)
            # Keep the overlay visible without activating it or changing the
            # user's foreground application.
            user32.SetWindowPos(hwnd, -1, x + 6, y + 18, 0, 0, 0x0001 | 0x0010 | 0x0040)
        else:
            user32.ShowWindow(hwnd, 0)
        root.after(80, tick)

    tick()
    root.mainloop()


if __name__ == "__main__":
    main()
