"""Draw inside one freshly created Paint document. Never type or send global hotkeys."""
import ctypes
import math
import secrets
import subprocess
import time
from threading import Event
from PIL import Image
from backend import live_drawing as art

DRAWING = Event()
# Normalized coordinates of the commanded stroke, never raw user pointer history.
POINT = (0.,0.)


class Interrupted(Exception):
    pass


def outlines(subject, planner=None):
    return simplify(art.render(subject,planner,outline=True))


def simplify(paths):
    result=[]
    for path in paths:
        # Keep silhouettes, omit sub-pixel details and repeated gradient bands.
        if len(path)==107 or len(path)<2:
            continue
        if any(not (0<=x<=1000 and 0<=y<=1000) for x,y in path):
            path=[(min(1000,max(0,x)),min(1000,max(0,y))) for x,y in path]
        if max(math.dist(path[0],p) for p in path)<18:
            continue
        simplified=[path[0]]
        for pt in path[1:-1]:
            if math.dist(pt,simplified[-1])>=16:
                simplified.append(pt)
        simplified.append(path[-1])
        result.append(simplified)
    if not result or len(result)>72 or sum(map(len,result))>2200:
        raise ValueError("Drawing outside stroke budget")
    return result


def trace(hwnd,stem,paths,stop,*,draft_bounds=None,draft_cursor=None):
    global POINT
    import win32api as api
    import win32gui as gui
    import win32con as key
    import uiautomation as ui
    root=ui.ControlFromHandle(hwnd)
    canvas=root.GroupControl(AutomationId="image")
    save=root.ButtonControl(Name="Save") if draft_bounds is None else None
    if not canvas.Exists(2,.15) or (save is not None and not save.Exists(1,.1)):
        raise Interrupted("Paint canvas or Save control unavailable")
    box=canvas.BoundingRectangle
    bounds=(box.left,box.top,box.right,box.bottom)
    if draft_bounds is not None and bounds!=draft_bounds:
        raise Interrupted("The new canvas changed")
    if draft_bounds is None and (abs(box.width()-box.height())>2 or box.width()<220 or box.width()>900):
        raise Interrupted("The full square canvas must be visible")
    tool=next((t for t in ("pencil","brush") if t in canvas.Name.lower()),None)
    if not tool or draft_bounds is not None and tool!="pencil":
        raise Interrupted("Select the Brush or Pencil tool in Paint")
    place=gui.GetWindowRect(hwnd)
    expected=gui.GetCursorPos() if draft_cursor is None else draft_cursor
    left,top,width,height=[api.GetSystemMetrics(i) for i in (76,77,78,79)]
    def pointer(pos):
        # Absolute mouse packets provide ink history to modern Paint. SetCursorPos
        # alone can turn a curved path into a single straight chord.
        x=int((pos[0]-left+.5)*65536/width)
        y=int((pos[1]-top+.5)*65536/height)
        api.mouse_event(key.MOUSEEVENTF_MOVE | key.MOUSEEVENTF_ABSOLUTE | 0x4000 | 0x2000,x,y)
    def in_window(pt):
        hit=gui.WindowFromPoint(pt)
        return hit==hwnd or bool(hit and gui.IsChild(hwnd,hit))
    def guard(pt=None):
        stop()
        title=gui.GetWindowText(hwnd)
        if draft_bounds is not None and title.removeprefix("*").lstrip()!=stem:
            raise Interrupted("The Paint document changed")
        if (gui.GetForegroundWindow()!=hwnd or gui.GetWindowRect(hwnd)!=place or
                stem not in title or gui.GetCursorPos()!=expected or
                any(api.GetAsyncKeyState(k)&0x8000 for k in
                    (key.VK_ESCAPE,key.VK_CONTROL,key.VK_SHIFT,key.VK_MENU,key.VK_RBUTTON,key.VK_MBUTTON))):
            raise Interrupted("Interrupted by input or a window change")
        if pt:
            # WinUI can return the top-level HWND even over the drawing surface.
            # Neither a matching owner nor a child HWND proves the point is inkable.
            if not in_window(pt) or not ui.ControlsAreSame(canvas,ui.ControlFromPoint(*pt)):
                raise Interrupted("The Paint canvas is covered or changed")
            rect=canvas.BoundingRectangle
            if (rect.left,rect.top,rect.right,rect.bottom)!=bounds or tool not in canvas.Name.lower():
                raise Interrupted("Canvas moved or the drawing tool changed")
            stop()
            if gui.GetForegroundWindow()!=hwnd or gui.GetCursorPos()!=expected:
                raise Interrupted("Interrupted by input or a window change")
    def point(pt):
        if draft_bounds is not None:
            size=min(box.width(),box.height())
            return (round(box.left+box.width()/2+(pt[0]-500)*size/1000),
                    round(box.top+box.height()/2+(pt[1]-500)*size/1000))
        return (round(box.left+box.width()*(.04+pt[0]*.00092)),
                round(box.top+box.height()*(.04+pt[1]*.00092)))
    guard()
    for path in paths:
        for pt in path:
            if not in_window(point(pt)):
                raise Interrupted("The Paint canvas is covered")
    for path in paths:
        guard()
        if api.GetAsyncKeyState(key.VK_LBUTTON)&0x8000:
            raise Interrupted("Mouse already in use")
        rect=canvas.BoundingRectangle
        if (rect.left,rect.top,rect.right,rect.bottom)!=bounds:
            raise Interrupted("Canvas moved")
        down=False
        try:
            for i,source in enumerate(path):
                pt=point(source)
                guard(pt)
                pointer(pt)
                POINT=(source[0]/500-1,1-source[1]/500)
                expected=pt
                time.sleep(.025 if not i else .008)
                guard(pt)
                if not i:
                    if api.GetAsyncKeyState(key.VK_LBUTTON)&0x8000:
                        raise Interrupted("Mouse already in use")
                    api.mouse_event(key.MOUSEEVENTF_LEFTDOWN,0,0)
                    down=True
                    time.sleep(.018)
        finally:
            if down:
                api.mouse_event(key.MOUSEEVENTF_LEFTUP,0,0)
        time.sleep(.018)
    guard()
    if save is not None:
        save.GetInvokePattern().Invoke()


def draw(subject,stop,planner,reference=None):
    from backend.presence import app_windows,executable
    import uiautomation as ui
    import win32gui
    source="Built-in bicycle geometry" if art.is_bicycle(subject) else "Built-in geometry"
    def make_plan(prompt):
        nonlocal source
        source="AI shape plan from your prompt"
        return planner(prompt)
    if reference:
        ref,raw,_=reference
        source="Your selected image · Local edge tracing"
        paths=simplify(raw)
    else:
        ref=None
        paths=outlines(subject,make_plan)
    stop()
    art.ROOT.mkdir(exist_ok=True,parents=True)
    file=art.ROOT/("Aeris-lines-"+secrets.token_hex(5)+".png")
    with file.open("xb") as f:
        Image.new("RGB",(480,480),"white").save(f,format="PNG")
    old=ctypes.windll.user32.SetThreadDpiAwarenessContext(-4)
    try:
        stop()
        subprocess.Popen([str(executable("paint")),str(file)],shell=False)
        deadline=time.monotonic()+8
        window=None
        while not window and time.monotonic()<deadline:
            stop()
            window=next((h for h in app_windows("paint")[0] if file.stem in win32gui.GetWindowText(h)),None)
            time.sleep(.15)
        if not window:
            raise Interrupted("Could not verify the new Paint document")
        if win32gui.GetForegroundWindow()!=window:
            try:
                win32gui.SetForegroundWindow(window)
            except Exception:
                pass
        deadline=time.monotonic()+12
        while win32gui.GetForegroundWindow()!=window:
            stop()
            if time.monotonic()>=deadline:
                raise Interrupted("Paint did not receive focus")
            time.sleep(.12)
        time.sleep(.5)
        with ui.UIAutomationInitializerInThread():
            DRAWING.set()
            trace(window,file.stem,paths,stop)
            DRAWING.clear()
        for _ in range(20):
            time.sleep(.15)
            try:
                with Image.open(file) as check:
                    if check.size!=(480,480):
                        break
                    pixels=check.convert("L")
                    # Verify ink close to expected stroke vertices across the drawing.
                    samples=[(round(19.2+.4416*x),round(19.2+.4416*y)) for path in paths for x,y in path]
                    hits=sum(pixels.crop((x-5,y-5,x+6,y+6)).getextrema()[0]<245 for x,y in samples)
                    if hits>=.75*len(samples) and pixels.getextrema()[1]==255:
                        return True,art.DrawingResult(
                            f"Drew {len(paths)} strokes in Paint and verified the saved lines.\n{file}",
                            check,paths,source,True,ref)
            except OSError:
                continue
        raise Interrupted("Could not verify the saved strokes")
    except Interrupted as exc:
        return False,f"{exc}. Stopped. Check the new Paint document.\n{file}"
    except Exception as exc:
        from fastapi import HTTPException
        if isinstance(exc,HTTPException):
            raise
        return False,f"Stopped at a Paint control ({type(exc).__name__}). Check the document.\n{file}"
    finally:
        DRAWING.clear()
        if old:
            ctypes.windll.user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(old))

