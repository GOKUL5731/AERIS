"""Temporary native window for Windows UI Automation integration tests."""

import win32gui as gui
import win32con as con
import win32api
import ctypes
import sys
from ctypes import wintypes as w


clicks = 0


def handle(h, msg, w, l):
    global clicks
    if msg == con.WM_APP + 1:
        return clicks
    if msg == con.WM_COMMAND and w == 101 and "--linked" in sys.argv:
        gui.SendMessage(gui.GetDlgItem(h,121),con.BM_SETCHECK,1,0)
        return 0
    if msg == con.WM_COMMAND and w == 101 and "--rename" in sys.argv:
        gui.SetWindowText(gui.GetDlgItem(h,121),"Larger")
        return 0
    if msg == con.WM_COMMAND and w == 121 and "--linked" in sys.argv:
        clicks += 1
    if msg == con.WM_COMMAND and w == 102:
        clicks += 1
        if "--wait" in sys.argv:
            return 0
    if (msg == con.WM_COMMAND and w == 102) or msg == con.WM_APP + 2:
        gui.ShowWindow(gui.GetDlgItem(h, 103), con.SW_SHOWNA)
        return 0
    if msg == con.WM_DESTROY:
        gui.PostQuitMessage(0)
        return 0
    return gui.DefWindowProc(h, msg, w, l)


wc = gui.WNDCLASS()
wc.hInstance = win32api.GetModuleHandle(None)
wc.lpszClassName = "AerisControlTest"
wc.lpfnWndProc = handle
wc.hbrBackground = con.COLOR_WINDOW + 1
gui.RegisterClass(wc)
hwnd = gui.CreateWindow(
    wc.lpszClassName,
    "Aeris control test",
    con.WS_OVERLAPPEDWINDOW,
    40,
    40,
    320,
    320,
    0,
    0,
    wc.hInstance,
    None,
)
for i, title in enumerate(["Preview", "Apply preview", "Done", "Same", "Same"], 101):
    style = con.WS_CHILD | (con.WS_VISIBLE if i != 103 else 0) | (con.BS_AUTOCHECKBOX if i == 101 else 0)
    gui.CreateWindow("Button", title, style, 20, (i - 101) * 45 + 10, 170, 30, hwnd, i, wc.hInstance, None)


gui.CreateWindow("Static","Project name",con.WS_CHILD|con.WS_VISIBLE,198,12,95,22,hwnd,111,wc.hInstance,None)
gui.CreateWindow("Edit","",con.WS_CHILD|con.WS_VISIBLE|con.WS_BORDER|con.WS_TABSTOP,198,40,95,24,hwnd,112,wc.hInstance,None)


for i,label in enumerate(["Small","Large"]):
    flags=con.WS_CHILD|con.WS_VISIBLE|con.BS_AUTORADIOBUTTON
    gui.CreateWindow("Button",label,flags|(0 if i else con.WS_GROUP),198,90+32*i,90,24,hwnd,120+i,wc.hInstance,None)


class Tab(ctypes.Structure):
    _fields_ = [
        ("mask", w.UINT),
        ("state", w.DWORD),
        ("stateMask", w.DWORD),
        ("text", w.LPWSTR),
        ("length", ctypes.c_int),
        ("image", ctypes.c_int),
        ("data", w.LPARAM),
    ]


ctypes.windll.comctl32.InitCommonControls()
tabs = gui.CreateWindow(
    "SysTabControl32", "", con.WS_CHILD | con.WS_VISIBLE, 20, 235, 250, 40, hwnd, 110, wc.hInstance, None
)
for index, title in enumerate(["Overview", "Details"]):
    item = Tab(mask=1, text=title)
    ctypes.windll.user32.SendMessageW(w.HWND(tabs), 0x133E, index, ctypes.byref(item))
if "--wait" in sys.argv or "--transparent" in sys.argv:
    gui.SetWindowLong(hwnd,con.GWL_EXSTYLE,gui.GetWindowLong(hwnd,con.GWL_EXSTYLE) |
                     con.WS_EX_LAYERED | con.WS_EX_TRANSPARENT | con.WS_EX_NOACTIVATE)
    gui.SetLayeredWindowAttributes(hwnd,0,0,con.LWA_ALPHA)
gui.ShowWindow(hwnd, con.SW_SHOWNOACTIVATE)
print(hwnd, flush=True)
gui.PumpMessages()
