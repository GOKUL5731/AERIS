"""One-window visual fallback. No OCR content or screen pixels leave this process."""
import asyncio
import ctypes
import json
from pathlib import Path
import sys
import time


def normalize(text):
    return " ".join(text.casefold().split())


def spatial_matches(lines,label,expected):
    """Offer positions only when all exact matches are separated on one axis."""
    if not normalize(label) or (expected and any(normalize(expected) in normalize(t) for t,_ in lines)):
        return None
    boxes=[b for t,b in lines if normalize(t)==normalize(label)]
    if not 2<=len(boxes)<=5:
        return None
    for axis,names in ((1,("Top","Bottom")),(0,("Left","Right"))):
        ordered=sorted(boxes,key=lambda b:b[axis])
        if all(a[axis+2]<b[axis] for a,b in zip(ordered,ordered[1:])):
            choices=[names[0]]+[("Middle" if len(boxes)==3 else f"{i+1} from {names[0].lower()}")
                                for i in range(1,len(boxes)-1)]+[names[1]]
            return choices,ordered
    # A grid can have shared rows and columns. Require a clear horizontal
    # and vertical gap, and exactly one hit in each occupied quadrant.
    if len(boxes) in (3,4):
        gaps=[]
        for axis in (0,1):
            order=sorted(boxes,key=lambda b:b[axis])
            cuts=[]
            edge=order[0][axis+2]
            for box in order[1:]:
                if edge<box[axis]:
                    cuts.append(edge)
                edge=max(edge,box[axis+2])
            if len(cuts)!=1:
                return None
            gaps.append(cuts[0])
        positions={(b[1]>gaps[1],b[0]>gaps[0]):b for b in boxes}
        if len(positions)==len(boxes):
            keys=sorted(positions)
            return ([("Bottom" if down else "Top")+(" right" if right else " left")
                     for down,right in keys],[positions[k] for k in keys])
    return None


def fingerprint(image,boxes):
    import hashlib
    digest=hashlib.sha256(str((image.size,boxes)).encode())
    digest.update(image.tobytes())
    return digest.hexdigest()


def unique_line(lines, label, expected):
    target = normalize(label)
    result = normalize(expected)
    if not target or not result or target == result:
        return None
    hits = []
    for text, box in lines:
        name = normalize(text)
        if result in name:
            return None
        if target == name:
            hits.append(box)
    return hits[0] if len(hits)==1 else None


async def recognize(image, engine):
    from winrt.windows.graphics.imaging import SoftwareBitmap, BitmapPixelFormat
    from winrt.windows.storage.streams import Buffer
    raw = image.convert("RGBA").tobytes("raw","BGRA")
    buf = Buffer(len(raw))
    buf.length = len(raw)
    memoryview(buf)[:] = raw
    bmp = SoftwareBitmap.create_copy_from_buffer(buf,BitmapPixelFormat.BGRA8,*image.size)
    try:
        result = await engine.recognize_async(bmp)
        lines = []
        for line in result.lines:
            boxes = [word.bounding_rect for word in line.words]
            if boxes:
                bounds = (int(min(b.x for b in boxes)),int(min(b.y for b in boxes)),
                          int(max(b.x+b.width for b in boxes)),int(max(b.y+b.height for b in boxes)))
                lines.append((line.text, bounds))
        return lines
    finally:
        bmp.close()


class Changed(Exception):
    pass


async def perform(data):
    import psutil
    import win32gui as gui
    import win32process
    import win32con as con
    from PIL import ImageGrab
    from winrt.windows.media.ocr import OcrEngine

    if data["verb"] not in {"locate","click_once","verify_text"} and (data["verb"] not in ("click","press") or not data["expected"]):
        return False,"Visual control requires an expected result."
    hwnd,pid = data["hwnd"],data["pid"]
    if data.get("spatial") and "expires" in data["spatial"]:
        data["deadline"]=min(data["deadline"],data["spatial"]["expires"])
    root = gui.GetAncestor(hwnd,2)
    def client_area():
        _,_,w,h = gui.GetClientRect(hwnd)
        return (*gui.ClientToScreen(hwnd,(0,0)),*gui.ClientToScreen(hwnd,(w,h)))
    area = client_area()
    engine = OcrEngine.try_create_from_user_profile_languages()
    if not engine:
        return False,"No local Windows text recognizer is available."
    width,height = area[2]-area[0],area[3]-area[1]
    if min(width,height)<30 or max(width,height)>OcrEngine.max_image_dimension or width*height>10000000:
        return False,"Resize the app to fit the Windows text recognizer."

    def guard():
        if (time.monotonic()>=data["deadline"] or not gui.IsWindow(hwnd) or
            win32process.GetWindowThreadProcessId(hwnd)[1]!=pid or
            psutil.Process(pid).create_time()!=data["born"] or
            client_area()!=area or gui.GetAncestor(hwnd,2)!=root or
            gui.IsIconic(root) or not gui.IsWindowEnabled(hwnd) or not gui.IsWindowVisible(hwnd)):
            raise Changed()
        try:
            if json.loads(Path(data["stop_file"]).read_text(encoding="utf8"))["active"] is not False:
                raise Changed()
        except FileNotFoundError:
            pass

    screen = False

    def uncovered():
        guard()
        if gui.GetForegroundWindow()!=root:
            raise Changed()
        above = gui.GetWindow(root,con.GW_HWNDPREV)
        while above:
            if gui.IsWindowVisible(above) and not gui.IsIconic(above):
                left,top,right,bottom = gui.GetWindowRect(above)
                if max(left,area[0])<min(right,area[2]) and max(top,area[1])<min(bottom,area[3]):
                    cloaked = ctypes.c_int()
                    ctypes.windll.dwmapi.DwmGetWindowAttribute(ctypes.c_void_p(above),14,ctypes.byref(cloaked),4)
                    if not cloaked.value:
                        raise Changed()
            above = gui.GetWindow(above,con.GW_HWNDPREV)
        for x in (area[0]+1,area[2]-2):
            for y in (area[1]+1,area[3]-2):
                hit_window=gui.WindowFromPoint((x,y))
                if not hit_window or gui.GetAncestor(hit_window,2)!=root:
                    raise Changed()

    def visible_region():
        # Hardware-rendered applications can return a blank PrintWindow image.
        # Copy only their unobstructed client rectangle, never the entire desktop.
        from PIL import Image
        import win32ui
        uncovered()
        handle = gui.GetDC(0)
        try:
            dc = win32ui.CreateDCFromHandle(handle)
            output = dc.CreateCompatibleDC()
            bitmap = win32ui.CreateBitmap()
            try:
                bitmap.CreateCompatibleBitmap(dc,width,height)
                output.SelectObject(bitmap)
                output.BitBlt((0,0),(width,height),dc,area[:2],con.SRCCOPY)
                result = Image.frombytes("RGB",(width,height),bitmap.GetBitmapBits(True),"raw","BGRX")
            finally:
                output.DeleteDC()
                if bitmap.GetHandle():
                    gui.DeleteObject(bitmap.GetHandle())
        finally:
            gui.ReleaseDC(0,handle)
        uncovered()
        return result

    def capture():
        guard()
        image = visible_region() if screen else ImageGrab.grab(window=hwnd)
        if image.size!=(width,height):
            raise Changed()
        guard()
        return image

    def hit(box):
        left,top,right,bottom = box
        point = (area[0]+(left+right)//2,area[1]+(top+bottom)//2)
        child = gui.WindowFromPoint(point)
        if (not child or (child!=hwnd and not gui.IsChild(hwnd,child)) or
            win32process.GetWindowThreadProcessId(child)[1]!=pid or
            not gui.IsWindowEnabled(child) or not gui.IsWindowVisible(child)):
            raise Changed()
        x,y = gui.ScreenToClient(child,point)
        _,_,w,h = gui.GetClientRect(child)
        if not (0<=x<w and 0<=y<h):
            raise Changed()
        return child,x+(y<<16)

    guard()
    if gui.GetForegroundWindow()!=root:
        if data.get("after_pointer"):
            return False,"Focus changed after the gesture."
        try:
            gui.SetForegroundWindow(root)
        except gui.error:
            pass
        await asyncio.sleep(.18)
    if gui.GetForegroundWindow()!=root:
        return False,"Bring the app to the front and retry."
    first = capture()
    lines = await recognize(first,engine)
    if not lines:
        screen = True
        await asyncio.sleep(.25)
        first = capture()
        lines = await recognize(first,engine)
    guard()
    if data["verb"]=="verify_text":
        if data.get("after_pointer"):
            for _ in range(8):
                if gui.GetForegroundWindow()!=root:
                    raise Changed()
                if any(normalize(name)==normalize(data["label"]) for name,_ in lines):
                    break
                await asyncio.sleep(.22)
                first=capture()
                lines=await recognize(first,engine)
                guard()
            if gui.GetForegroundWindow()!=root:
                raise Changed()
        matches = [box for name,box in lines if normalize(name)==normalize(data["label"])]
        if not matches or (data.get("after_pointer") and len(matches) != 1):
            return False,"The exact text was not found in the window image."
        latest = capture()
        if not any(first.crop(box).tobytes()==latest.crop(box).tobytes() for box in matches):
            raise Changed()
        return True,f"Verified “{data['label']}” in the app window image."
    selection=data.get("spatial")
    if selection:
        group=spatial_matches(lines,data["label"],data["expected"])
        if (not group or selection["name"] not in group[0] or
                fingerprint(first,group[1])!=selection["stamp"]):
            return False,"The visible choices changed. No gesture sent. Please ask again."
    def locate(rows,label):
        if selection:
            found=spatial_matches(rows,label,data["expected"])
            if found!=group:
                raise Changed()
            return group[1][group[0].index(selection["name"])]
        if data["verb"] not in {"locate","click_once"}:
            return unique_line(rows,data["label"],data["expected"])
        expected = normalize(data["expected"])
        if expected and any(expected in normalize(name) for name,_ in rows):
            return None
        matches=[box for name,box in rows if normalize(name)==normalize(label)]
        return matches[0] if len(matches)==1 else None
    def missing(label,slot):
        wanted=normalize(label)
        expected=normalize(data["expected"])
        if data.get("allow_positions") and not data.get("destination") and not selection:
            group=spatial_matches(lines,label,expected)
            if group:
                if gui.GetForegroundWindow()!=root or capture().tobytes()!=first.tobytes():
                    raise Changed()
                return False,{"positions":group[0],"stamp":fingerprint(first,group[1])}
        if (data.get("alternatives") and wanted and not any(
            normalize(name)==wanted or (expected and expected in normalize(name)) for name,_ in lines)):
            # No click has been sent. Return only nearby text, never the full window.
            from difflib import SequenceMatcher
            from collections import Counter
            counts=Counter(normalize(name) for name,_ in lines)
            nearby=[name for name,_ in lines if len(name)<=80 and counts[normalize(name)]==1 and
                    (wanted in normalize(name).split() or SequenceMatcher(None,wanted,normalize(name)).ratio()>=.62)]
            if nearby or not data.get("destination"):
                return False,{"nearby":nearby[:12],"slot":slot}
        if slot:
            return False,"I couldn't find one distinct drop target. No drag sent."
        return False,"No single exact visual label, or the result is already visible. No click sent."
    box=locate(lines,data["label"])
    if not box:
        return missing(data["label"],0)
    boxes=[(data["label"],box)]
    if data["verb"]=="locate" and data.get("destination"):
        destination=locate(lines,data["destination"])
        if not destination:
            return missing(data["destination"],1)
        if destination==box:
            return False,"I couldn't find one distinct drop target. No drag sent."
        boxes.append((data["destination"],destination))
    hits=[hit(b) for _,b in boxes]
    second = capture()
    if selection and second.tobytes()!=first.tobytes():
        raise Changed()
    rows=await recognize(second,engine)
    for label,b in boxes:
        if locate(rows,label)!=b or first.crop(b).tobytes()!=second.crop(b).tobytes():
            raise Changed()
    latest = capture()
    if (latest.tobytes()!=second.tobytes() or [hit(b) for _,b in boxes]!=hits or
        gui.GetForegroundWindow()!=root):
        raise Changed()
    guard()
    if data["verb"]=="locate":
        # Client-relative fractions keep OCR coordinates independent of DPI virtualization.
        points=[[(left+right)/(2*width),(top+bottom)/(2*height)]
                for _,(left,top,right,bottom) in boxes]
        return True,points if len(points)>1 else points[0]
    child,point = hits[0]
    # A targeted message cannot land on another app if focus moves.
    if data.get("recovery"):
        import runpy
        commit = runpy.run_path(str(Path(__file__).with_name("dispatch_guard.py")))["commit"]
        if not commit(data):
            raise Changed()
        guard()
        if (gui.GetForegroundWindow()!=root or not gui.IsWindow(child)
                or win32process.GetWindowThreadProcessId(child)[1]!=pid
                or capture().tobytes()!=latest.tobytes() or [hit(b) for _,b in boxes]!=hits):
            raise Changed()
        guard()
    if data.get("track_effect") and data.get("expected") and data["verb"] in ("click","press"):
        print("AERIS_CHECK_EFFECT",file=sys.stderr,flush=True)
    gui.SendMessageTimeout(child,con.WM_LBUTTONDOWN,con.MK_LBUTTON,point,con.SMTO_ABORTIFHUNG,450)
    if gui.IsWindow(child) and win32process.GetWindowThreadProcessId(child)[1]==pid:
        gui.SendMessageTimeout(child,con.WM_LBUTTONUP,0,point,con.SMTO_ABORTIFHUNG,450)
    if data["verb"]=="click_once":
        return False,"Sent one visual click. I couldn't verify the result. You can ask me to verify visible text in this app."
    for _ in range(6):
        await asyncio.sleep(.22)
        lines = await recognize(capture(),engine)
        guard()
        if sum(normalize(name)==normalize(data["expected"]) for name,_ in lines)==1:
            return True,"Verified the new text in the app window after a visual click."
    return False,"Sent one visual click. The expected text was not verified. Check the app before retrying."


async def subtitle_strip(width, height):
    from PIL import Image
    from winrt.windows.media.ocr import OcrEngine

    if not (0 < width <= 1280 and 0 < height <= 280):
        return []
    raw = sys.stdin.buffer.read(width * height + 1)
    if len(raw) != width * height:
        return []
    engine = OcrEngine.try_create_from_user_profile_languages()
    if not engine:
        return []
    image = Image.frombytes("L", (width, height), raw)
    return await asyncio.wait_for(recognize(image, engine), timeout=1.3)


if __name__=="__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--subtitle":
        print(json.dumps(asyncio.run(subtitle_strip(int(sys.argv[2]), int(sys.argv[3])))))
        sys.exit(0)
    ctypes.windll.user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    try:
        outcome = asyncio.run(perform(json.load(sys.stdin)))
    except Changed:
        outcome = False,"Visual control stopped because the window changed, was covered or the request expired. Check the app."
    except Exception:
        outcome = False,"Visual control could not verify the result. Check the app before retrying."
    print(json.dumps(outcome))

