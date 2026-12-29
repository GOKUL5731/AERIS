"""Constrained outlines drawn only on a new, verified, unsaved Paint canvas."""
import math
import re
import time
from backend import paint_strokes
from backend.task_intent import request_line


def parse(text):
    line=request_line(text).casefold()
    if not re.search(r"\b(?:ms |microsoft |windows )?paint\b",line) or not re.search(r"\b(?:rectangle|circle|square|triangle)\b",line):
        return
    if not re.match(r"(?:open|start|launch|draw|sketch|create|in|use|make)\b",line):
        return
    if not re.search(r"\b(?:new|fresh|blank|unsaved|without saving|don't save|do not save)\b",line):
        return
    line=re.sub(r"\b(?:leave|keep) (?:it|the canvas|paint|the drawing|the window) (?:open and |open )?unsaved\b|\b(?:without saving|do not save|don't save|leave it open|keep it open|left open (?:and )?unsaved)\b"," ",line)
    line=re.sub(r"\s+in (?:ms |microsoft )?paint[ .]*$","",line)
    line=re.sub(r"\b(?:and |then )?(?:leave|keep) it open\s+and\s*$","",line)
    line=re.sub(r"\s+and\s*$","",line)
    if re.search(r"\b(?:save|send|close|existing|current|replace|if|unless|not|never|don't|filled|fill|delete|export|upload|paste|without)\b",line):
        return []
    shape=r"(?:a |an )?(red|blue|green|orange|black|purple|yellow) (rectangle|circle|square|triangle)"
    prefix=r"(?:(?:open|launch|start|create|make|use|in|ms|microsoft|windows|paint|a|on|new|fresh|blank|canvas|window|with|and|then|draw|sketch|the|following|shapes|outline|of|to)\b[ ,:;.]+)+"
    lead=re.match(prefix,line)
    if not lead:
        return []
    line=line[lead.end():].strip(" ,.;")
    parts=re.split(r"[,;.]\s*(?:and )?(?:then )?|\s+(?:and |with )(?:then )?",line)
    items=[]
    for part in parts:
        part=re.sub(r" (?:to|on) its (left|right)$",r" to the \1 of it",part)
        match=re.fullmatch(r"(?:draw |sketch |add |place )?"+shape+
                           r"(?: (inside|within|(?:to|on) the (?:right|left)|beside|next to)"
                           r"(?: (?:of )?(it|the first shape|the [a-z]+(?: [a-z]+)?))?)?",part)
        if not match:
            return []
        color,form,where,reference=match.groups()
        if not items and where or len(items)>=3:
            return []
        # The layout engine positions shapes relative to the base only.
        if reference and reference!="the first shape":
            matches=[i for i,(shade,kind,_) in enumerate(items)
                     if reference in ("it",f"the {kind}",f"the {shade} {kind}")]
            if matches!=[0]:
                return []
        position="inside" if where in ("inside","within") else "left" if where and "left" in where else "right" if items else "base"
        if any(prior[2]==position for prior in items):
            return []
        items.append((color,form,position))
    return items


def outlines(items):
    sides=[p for _,_,p in items if p in ("left","right")]
    scale=1/(1+len(sides))
    center=500 if len(sides)!=1 else 250 if "right" in sides else 750
    for color,form,position in items:
        x=center+{"left":-1,"right":1}.get(position,0)*scale*1000
        r=scale*(90 if position=="inside" else 410)
        if form=="circle":
            points=[(x+r*math.cos(i*math.pi/40),500+r*math.sin(i*math.pi/40)) for i in range(81)]
        elif form=="triangle":
            points=[(x,500-r),(x+r,500+r),(x-r,500+r),(x,500-r)]
        else:
            h=r*.72 if form=="rectangle" else r
            points=[(x-r,500-h),(x+r,500-h),(x+r,500+h),(x-r,500+h),(x-r,500-h)]
        yield color,points


def drawing_area(w,h,items):
    sides=sum(position in ("left","right") for _,_,position in items)
    half=math.ceil(min(w,h)*(.48 if sides==2 else .47))
    return w//2-half,h//2-half,w//2+half,h//2+half


def evidence(image,items,completed=None):
    """Verify a prefix of the full layout without rescaling its geometry."""
    from PIL import ImageDraw
    from backend.computer.structured_drawing import PAINT_COLOR_RGB
    w,h=image.size
    completed=len(items) if completed is None else completed
    if not 0<completed<=len(items) or min(w,h)<300:
        return False
    left,top,right,bottom=drawing_area(w,h,items)
    background=image.crop((left,top,right,bottom))
    erase=ImageDraw.Draw(background)
    pixels=image.load()
    def project(x,y):
        return round(w/2+(x-500)*min(w,h)/1000),round(h/2+(y-500)*min(w,h)/1000)
    def near(x,y,rgb):
        px,py=project(x,y)
        for dx in (0,1,-1,2,-2,3,-3):
            for dy in (0,1,-1,2,-2,3,-3):
                r,g,b=pixels[px+dx,py+dy][:3]
                if abs(r-rgb[0])<42 and abs(g-rgb[1])<42 and abs(b-rgb[2])<42:
                    return True
        return False
    for color,path in list(outlines(items))[:completed]:
        for a,b in zip(path,path[1:]):
            samples=max(1,math.ceil(math.dist(a,b)*min(w,h)/2000))
            for i in range(samples):
                t=i/samples
                if not near(a[0]+t*(b[0]-a[0]),a[1]+t*(b[1]-a[1]),PAINT_COLOR_RGB[color]):
                    return False
        # Outside the pencil tolerance the originally white work area must
        # still be white. A fill or unrelated marks cannot prove an outline.
        points=[(x-left,y-top) for x,y in map(lambda p:project(*p),path)]
        erase.line(points,fill="white",width=11,joint="curve")
        for x,y in points:
            erase.ellipse((x-5,y-5,x+5,y+5),fill="white")
    return min(lo for lo,_ in background.getextrema())>=250


def draw(items,stop):
    import win32gui as gui
    import win32api as api
    import win32con as key
    import uiautomation as ui
    from PIL import ImageGrab
    from backend import presence
    before,_=presence.app_windows("paint")
    stop()
    hwnd=presence.launch("paint")
    if type(hwnd)!=int or hwnd in before:
        return False,"No verified new Paint window. Nothing drawn."
    halt=paint_strokes.Interrupted
    try:
        with ui.UIAutomationInitializerInThread():
            root=ui.ControlFromHandle(hwnd)
            pid=root.ProcessId
            canvas=root.GroupControl(AutomationId="image")
            if not canvas.Exists(3,.1):
                raise halt("Paint canvas unavailable")
            title=gui.GetWindowText(hwnd)
            if not re.fullmatch(r"Untitled\s*[-–]\s*Paint",title,re.I):
                raise halt("I couldn't confirm a new untitled document")
            def bounds():
                r=canvas.BoundingRectangle
                return r.left,r.top,r.right,r.bottom
            box=bounds()
            x,y,u,v=box
            if min(u-x,v-y)<300 or (u-x)*(v-y)>16000000:
                raise halt("The canvas size isn't supported")
            cursor=gui.GetCursorPos()
            def guard():
                stop()
                for _ in range(12):
                    stop()
                    if root.ProcessId!=pid or gui.GetForegroundWindow()!=hwnd:
                        raise halt("Paint lost focus or changed process")
                    if gui.GetCursorPos()!=cursor or any(api.GetAsyncKeyState(k)&0x8000 for k in (
                            key.VK_LBUTTON,key.VK_RBUTTON,key.VK_MBUTTON,key.VK_CONTROL,key.VK_SHIFT,key.VK_MENU,key.VK_ESCAPE)):
                        raise halt("Interrupted by mouse or keyboard input")
                    if bounds()!=box or gui.GetWindowText(hwnd).removeprefix("*").lstrip()!=title:
                        raise halt("Paint document or canvas changed")
                    # Paint can briefly expose a second top-level control after
                    # a stroke. Never send input while the target is ambiguous.
                    if presence.app_windows("paint")[0]-before=={hwnd}:
                        return
                    time.sleep(.05)
                raise halt("I couldn't identify a single new Paint window")
            def snapshot():
                guard()
                if any(gui.GetAncestor(gui.WindowFromPoint((a,b)),2)!=hwnd for a in range(x+3,u,24) for b in range(y+3,v,24)):
                    raise halt("Canvas is covered")
                image=ImageGrab.grab(bbox=box,all_screens=True).convert("RGB")
                guard()
                return image
            def blank():
                frame=snapshot()
                w,h=frame.size
                def white(region):
                    return min(lo for lo,hi in frame.crop(region).getextrema())>=250
                if white((3,3,w-3,h-3)):
                    return
                # Modern Paint overlays sliders and scroll bars on the viewport.
                # Only accept this with empty undo history and a white square
                # enclosing every possible stroke for this layout.
                undo=[c for c,_ in ui.WalkControl(root,maxDepth=14)
                      if c.ControlTypeName=="ButtonControl" and c.Name=="Undo"]
                if len(undo)!=1 or undo[0].IsEnabled:
                    raise halt("I couldn't confirm a blank white canvas")
                area=drawing_area(w,h,items)
                for _ in range(10):
                    if white(area) and not undo[0].IsEnabled:
                        return
                    time.sleep(.1)
                    frame=snapshot()
                raise halt("The drawing area isn't blank or Paint is still loading")
            blank()
            for index,(color,path) in enumerate(outlines(items)):
                presence.desktop_progress(f"Drawing shape {index+1} of {len(items)}")
                guard()
                options=[color] if color!="blue" else ["blue","indigo"]
                palette=[c for c,_ in ui.WalkControl(root,maxDepth=14) if c.ControlTypeName=="ListItemControl" and c.Name.lower() in options and c.IsEnabled and not c.IsOffscreen]
                if len(palette)!=1:
                    raise halt("Paint palette unavailable or ambiguous")
                guard()
                selection=palette[0].GetSelectionItemPattern()
                if selection is not None:
                    selection.Select()
                else:
                    palette[0].GetPattern(ui.PatternId.InvokePattern).Invoke()
                pencil=root.ButtonControl(AutomationId="PencilTool")
                if not pencil.Exists(1,.1):
                    raise halt("Pencil tool unavailable")
                guard()
                if "pencil" not in canvas.Name.lower():
                    invoke=pencil.GetInvokePattern()
                    if invoke is not None:
                        invoke.Invoke()
                    else:
                        pencil.GetTogglePattern().Toggle()
                # Wait for Paint to commit the selection. Never toggle twice.
                selected="color 1: "+palette[0].Name.lower()
                for _ in range(10):
                    time.sleep(.08)
                    guard()
                    if "pencil" in canvas.Name.lower() and any(
                            c.Name.lower()==selected for c,_ in ui.WalkControl(root,maxDepth=14)):
                        break
                else:
                    raise halt("Tool or colour could not be confirmed")
                if index==0:
                    blank()
                elif not evidence(snapshot(),items,index):
                    raise halt(f"The drawing changed before shape {index+1}")
                guard()
                paint_strokes.trace(hwnd,title,[path],stop,draft_bounds=box,draft_cursor=cursor)
                presence.desktop_progress(f"Checking shape {index+1} of {len(items)}")
                endpoint=path[-1]
                cursor=(round((x+u)/2+(endpoint[0]-500)*min(u-x,v-y)/1000),
                        round((y+v)/2+(endpoint[1]-500)*min(u-x,v-y)/1000))
                # Allow a delayed compositor update. Never replay a stroke
                # or send the next one while its outcome is uncertain.
                for _ in range(7):
                    time.sleep(.1)
                    frame=snapshot()
                    if evidence(frame,items,index+1):
                        break
                else:
                    raise halt(f"I couldn't verify shape {index+1} ({color} {items[index][1]})")
            return True,"Verified the requested outlines on the new Paint canvas. I left it open without saving."
    except halt as exc:
        return False,f"{exc}. I stopped without saving. Check the new canvas for partial work."
