"""An owner-drawn test surface with no native Windows controls."""
import win32gui as gui
import win32con as con
import win32api
import ctypes
import sys

ctypes.windll.user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
mode=sys.argv[1]
count=0
moved=False
dragging=False
font=gui.LOGFONT()
font.lfHeight=-32
font.lfFaceName="Arial"
face=gui.CreateFontIndirect(font)


def paint(dc):
    gui.FillRect(dc,(0,0,600,320),gui.GetStockObject(con.WHITE_BRUSH))
    old=gui.SelectObject(dc,face)
    try:
        if mode=="grid":
            for y in (35,120):
                for x in (15,350):
                    gui.DrawText(dc,"Moved" if moved and x==15 else "Show Results",-1,(x,y,x+220,y+65),con.DT_CENTER|con.DT_SINGLELINE)
            gui.DrawText(dc,"Results Ready" if count else "Waiting",-1,(20,205,560,270),con.DT_CENTER|con.DT_SINGLELINE)
            return
        for i,label in enumerate(["Moved" if moved else "Show Results","Show Results" if mode in ("duplicate","lower","stale") else "Test Window",
                                  "Results Ready" if count and mode!="unchanged" or mode=="present" else "Waiting"]):
            gui.DrawText(dc,label,-1,(20,35+i*85,560,100+i*85),con.DT_CENTER|con.DT_SINGLELINE)
    finally:
        gui.SelectObject(dc,old)


def handler(h,msg,w,l):
    global count,moved,dragging
    if msg==con.WM_APP+1:
        moved=True
        gui.InvalidateRect(h,None,True)
        gui.UpdateWindow(h)
        return 0
    if msg==con.WM_PAINT:
        dc,ps=gui.BeginPaint(h)
        paint(dc)
        gui.EndPaint(h,ps)
        return 0
    if msg==con.WM_PRINTCLIENT:
        paint(w)
        return 0
    on_source=180<(l&65535)<400 and 30<(l>>16)<100
    if msg==con.WM_LBUTTONDOWN:
        dragging=on_source
    if mode=="grid":
        complete=msg==con.WM_LBUTTONUP and 350<(l&65535)<570 and 115<(l>>16)<185
    elif mode in ("lower","stale"):
        complete=msg==con.WM_LBUTTONUP and 180<(l&65535)<400 and 115<(l>>16)<185
    elif mode in ("drag","missing_drop","correct_drop"):
        complete=dragging and msg==con.WM_LBUTTONUP and 180<(l&65535)<400 and 115<(l>>16)<185
    elif mode=="right":
        complete=msg==con.WM_RBUTTONUP and on_source
    elif mode=="double":
        complete=msg==con.WM_LBUTTONDBLCLK and on_source
    else:
        complete=msg==con.WM_LBUTTONUP and on_source
    if msg==con.WM_LBUTTONUP:
        dragging=False
    if complete:
        count+=1
        gui.SetWindowText(h,"Visual test "+str(count))
        gui.InvalidateRect(h,None,True)
        return 0
    if msg==con.WM_DESTROY:
        gui.PostQuitMessage(0)
        return 0
    return gui.DefWindowProc(h,msg,w,l)


wc=gui.WNDCLASS()
wc.hInstance=win32api.GetModuleHandle(None)
wc.lpszClassName="AerisVisualFixture"
wc.lpfnWndProc=handler
if mode=="double":
    wc.style=con.CS_DBLCLKS
gui.RegisterClass(wc)
hwnd=gui.CreateWindow(wc.lpszClassName,"Visual test 0",con.WS_OVERLAPPEDWINDOW,
                      80,80,600,350,0,0,wc.hInstance,None)
gui.ShowWindow(hwnd,con.SW_SHOW)
gui.UpdateWindow(hwnd)
# Windows can deny focus to a process launched from a background test runner.
# In an idle session activate only a blank margin of this disposable window.
def activate_fixture():
    from ctypes import wintypes
    import time
    class LastInput(ctypes.Structure):
        _fields_=[("size",wintypes.UINT),("tick",wintypes.DWORD)]
    info=LastInput()
    info.size=ctypes.sizeof(info)
    if gui.GetForegroundWindow()==hwnd or not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return
    deadline=time.monotonic()+5
    while ((ctypes.windll.kernel32.GetTickCount()-info.tick)&0xffffffff)<4000:
        if time.monotonic()>deadline:
            return
        gui.PumpWaitingMessages()
        time.sleep(.1)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return
    flags=con.SWP_NOMOVE|con.SWP_NOSIZE|con.SWP_NOACTIVATE
    start=gui.GetCursorPos()
    point=gui.ClientToScreen(hwnd,(18,155))
    def safe():
        return (gui.WindowFromPoint(point)==hwnd and gui.ClientToScreen(hwnd,(18,155))==point and
                not any(win32api.GetAsyncKeyState(k)&0x8000 for k in (1,2,4,16,17,18,27,91,92)))
    gui.SetWindowPos(hwnd,con.HWND_TOPMOST,0,0,0,0,flags)
    try:
        time.sleep(.06)
        if not safe() or gui.GetCursorPos()!=start:
            return
        win32api.SetCursorPos(point)
        if safe() and gui.GetCursorPos()==point:
            win32api.mouse_event(con.MOUSEEVENTF_LEFTDOWN,0,0,0,0)
            win32api.mouse_event(con.MOUSEEVENTF_LEFTUP,0,0,0,0)
    finally:
        if gui.GetCursorPos()==point:
            win32api.SetCursorPos(start)
        gui.SetWindowPos(hwnd,con.HWND_NOTOPMOST,0,0,0,0,flags)


import os
if os.environ.get("AERIS_INTERACTIVE_FIXTURE")=="1":
    activate_fixture()
# Add the non-activating blocker after focus so it stays above the target during OCR.
if mode=="covered":
    x,y=gui.ClientToScreen(hwnd,(0,0))
    popup=gui.CreateWindowEx(con.WS_EX_TOPMOST|con.WS_EX_NOACTIVATE,"Static","Blocker",
                             con.WS_POPUP|con.WS_BORDER,x+130,y+10,315,90,hwnd,0,wc.hInstance,None)
    gui.ShowWindow(popup,con.SW_SHOWNOACTIVATE)
if mode in ("keyboard","blank","occupied","ambiguous","readonly","protected"):
    gui.PumpWaitingMessages()
    controls=[]
    hooks={}
    def field(h,msg,w,l):
        if msg==con.WM_KEYDOWN and w==con.VK_TAB:
            step=-1 if win32api.GetKeyState(con.VK_SHIFT)<0 else 1
            gui.SetFocus(controls[(controls.index(h)+step)%len(controls)])
            return 0
        if msg==con.WM_CHAR and w==con.VK_TAB:
            return 0
        # Don't read or replace the user's clipboard in integration tests.
        if msg in (con.WM_COPY,con.WM_PASTE):
            gui.SetWindowText(hwnd,"Clipboard message "+str(msg))
            return 0
        return gui.CallWindowProc(hooks[h],h,msg,w,l)
    for i,text in enumerate(("First","Second","Private")):
        style=con.WS_VISIBLE|con.WS_CHILD|con.WS_TABSTOP|(con.ES_PASSWORD if i==2 else 0)
        if mode=="ambiguous" and i==1:
            style |= con.ES_MULTILINE
            text=""
        if i==0 and mode in ("blank","occupied","ambiguous","readonly","protected"):
            style |= con.ES_MULTILINE|con.ES_AUTOVSCROLL
            if mode=="readonly":
                style |= con.ES_READONLY
            if mode=="protected":
                style |= con.ES_PASSWORD
            if mode!="occupied":
                text=""
        edit=gui.CreateWindow("EDIT",text,style,60,25+i*60,320,36,hwnd,101+i,wc.hInstance,None)
        controls.append(edit)
        hooks[edit]=gui.SetWindowLong(edit,con.GWL_WNDPROC,field)
    gui.SetFocus(controls[0])
print(hwnd,flush=True)
gui.PumpMessages()

