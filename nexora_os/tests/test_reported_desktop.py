"""No personal windows, screenshots, real mouse, or network access."""
from types import SimpleNamespace as NS
import pytest
from backend import presence,paint_layout,live_skills,live_workbench,order_puzzle,embedded_browser,page_actions


@pytest.fixture
def turn(tmp_path,monkeypatch):
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(live_skills,"DB",tmp_path/"test.sqlite")
    monkeypatch.setattr(presence,"answer",lambda *_:pytest.fail("chat fallback"))
    monkeypatch.setattr(presence,"launch",lambda *_:pytest.fail("unexpected launch"))
    monkeypatch.setattr(presence,"confirm",lambda *_:False)
    rows=[dict(name="planner",role="Plan",status="running",type="stable"),
          dict(name="Weather",role="Forecasts",status="stopped",type="dynamic")]
    endpoint=next(r.endpoint for r in presence.routes(agent_rows=lambda:rows).routes if r.path.endswith("/turn"))
    return lambda text,**kw:endpoint(presence.Conversation(text=text,**kw))


def test_registry(turn):
    for text in ["List agents","List registered agents with their roles and statuses",
                 "Could you list all the registered Aeris agents, including their roles and current status?"]:
        result=turn(text)
        assert result["verified"] and result["input_kind"]=="agent"
        assert "planner — Plan (running)" in result["reply"] and "Weather — Forecasts (stopped)" in result["reply"]
    assert "Weather" not in turn("Which agents are running?")["reply"]
    assert "planner" not in turn("List saved agents")["reply"]


def test_all_orders(turn):
    for text in ["Five talks A-E, A before C, C immediately before B, D after B, E not first. List all valid orders.",
                 "There are five talks A, B, C, D, and E. A must be before C. C is immediately before B. D comes after B. E cannot be first. What are all valid orders?"]:
        answer=turn(text,conversation_only=True)
        assert answer["verified"] and answer["reply"].splitlines()==["- A-C-B-D-E","- A-C-B-E-D","- A-E-C-B-D"]
    assert order_puzzle.solve("Three jobs X-Z: Z first, X after Y. List all orders.")["reply"]=="- Z-Y-X"
    assert order_puzzle.solve("Three jobs X-Z: Z first, X first. List all orders.")["reply"]=="0 valid orders"
    assert not order_puzzle.solve("Three jobs X-Z: Z first, X after T. List all orders.")["verified"]


@pytest.mark.parametrize("text",[
    "Open Paint with a new blank canvas. Draw a blue rectangle, a red circle inside it, and a green triangle to the right. Leave it open and unsaved.",
    "Open a new blank canvas in Paint with blue rectangle, red circle inside, green triangle to the right, left open unsaved.",
    "In a fresh Paint window, sketch a blue rectangle and then add a red circle within the blue rectangle, then place a green triangle to the right of the first shape.",
])
def test_paint(turn,monkeypatch,text):
    from PIL import Image,ImageDraw
    requested=paint_layout.parse(text)
    assert requested==[("blue","rectangle","base"),("red","circle","inside"),("green","triangle","right")]
    canvas=Image.new("RGB",(1200,800),"white")
    pen=ImageDraw.Draw(canvas)
    pen.rectangle((236,282,564,518),outline=(63,72,204),width=2)
    pen.ellipse((364,364,436,436),outline=(237,28,36),width=2)
    assert not paint_layout.evidence(canvas,requested)
    pen.line([(800,236),(964,564),(636,564),(800,236)],fill=(34,177,76),width=2)
    assert paint_layout.evidence(canvas,requested)
    calls=[]
    monkeypatch.setattr(paint_layout,"draw",lambda shapes,*_:calls.append(shapes) or (False,"Canvas changed"))
    monkeypatch.setattr(presence,"confirm",lambda *_:pytest.fail("duplicate Paint approval"))
    result=turn(text)
    assert not result["verified"] and result["reply"]=="Canvas changed" and calls==[requested]


def test_paint_relationships():
    base="On a blank canvas draw a purple triangle"
    start="Open Paint. "+base
    assert paint_layout.parse(start+" and a yellow square to its left")==[
        ("purple","triangle","base"),("yellow","square","left")]
    nested=start+", a black triangle inside the purple triangle, a red circle beside "
    for ref in ("the triangle","the black triangle","it","the blue triangle"):
        assert paint_layout.parse(nested+ref)==[]
    assert paint_layout.parse(nested+"the purple triangle")[-1]==("red","circle","right")


def test_no_reuse(monkeypatch):
    monkeypatch.setattr(presence,"app_windows",lambda app:({11},11))
    monkeypatch.setattr(presence,"launch",lambda *_:11)
    assert not paint_layout.draw([("red","circle","base")],lambda:None)[0]


def test_owned_paint_tooltip_is_not_a_second_document(monkeypatch):
    import win32gui as gui,win32process,psutil
    monkeypatch.setattr(gui,"EnumWindows",lambda visit,arg:[visit(i,arg) for i in (1,2,3)])
    monkeypatch.setattr(gui,"IsWindowVisible",lambda _:True)
    monkeypatch.setattr(gui,"GetWindowText",lambda h:"Untitled - Paint" if h==1 else "PopupHost")
    monkeypatch.setattr(gui,"GetClassName",lambda h:"MSPaintApp" if h==1 else "Microsoft.UI.Content.PopupWindowSiteBridge")
    monkeypatch.setattr(gui,"GetWindow",lambda h,_:1 if h==2 else 0)
    monkeypatch.setattr(gui,"GetForegroundWindow",lambda:1)
    monkeypatch.setattr(win32process,"GetWindowThreadProcessId",lambda h:(1,23))
    monkeypatch.setattr(psutil,"Process",lambda _:NS(name=lambda:"mspaint.exe"))
    assert presence.app_windows("paint")==({1,3},1)


def test_outline_requires_more_than_sparse_markers_or_fill():
    from PIL import Image
    from backend.computer.structured_drawing import PAINT_COLOR_RGB
    items=[("red","rectangle","base")]
    frame=Image.new("RGB",(1000,1000),"white")
    for color,path in paint_layout.outlines(items):
        for a,b in zip(path,path[1:]):
            for t in (0,.25,.5,.75):
                frame.putpixel(tuple(round(x+(y-x)*t) for x,y in zip(a,b)),PAINT_COLOR_RGB[color])
    assert not paint_layout.evidence(frame,items)
    frame.paste(PAINT_COLOR_RGB["red"],(0,0,1000,1000))
    assert not paint_layout.evidence(frame,items)


@pytest.mark.parametrize("case",["complete","covered","dirty","lost focus","failed readback","modern","undo","ink","delayed","second missing",
                                 "erased","extra ink","slow palette","stale palette","dirty title"])
def test_paint_sequence_without_global_input(monkeypatch,case):
    import uiautomation as ui,win32gui as gui,win32api as api
    from PIL import ImageGrab,Image,ImageDraw
    from contextlib import nullcontext
    from backend import paint_strokes
    from backend.computer.structured_drawing import PAINT_COLOR_RGB
    steps=[]
    state=NS(opened=False,foreground=11,cursor=(50,50))
    image=Image.new("RGB",(800,600),"white")
    if case=="dirty":
        image.putpixel((30,30),(0,0,0))
    modern=case in ("modern","undo","ink")
    if modern:
        image.putpixel((30,300),(19,19,19))
        if case=="ink":
            image.putpixel((400,300),(0,0,0))
    def launch(name):
        assert name=="paint"
        state.opened=True
        state.foreground=12
        return 12
    def trace(hwnd,stem,paths,stop,*,draft_bounds,draft_cursor=None):
        assert hwnd==12 and stem=="Untitled - Paint" and draft_bounds==(0,0,800,600)
        pts=[(round(400+(x-500)*600/1000),round(300+(y-500)*600/1000)) for x,y in paths[0]]
        color=sel.Name.split(": ")[1]
        steps.append(color)
        if case!="failed readback" and not (case=="second missing" and len(steps)==2):
            ImageDraw.Draw(image).line(pts,fill=PAINT_COLOR_RGB[color],width=2)
        state.cursor=pts[-1]
        if case=="lost focus":
            state.foreground=11
    sel=NS(Name="Color 1: black",ControlTypeName="ButtonControl")
    canvas=NS(Name="Pencil",Exists=lambda *_:True,BoundingRectangle=NS(left=0,top=0,right=800,bottom=600))
    state.pending=0
    def select(c):
        if c=="red":
            if case=="erased":
                image.paste("white",(0,0,*image.size))
            if case=="extra ink":
                image.putpixel((400,300),(0,0,0))
            if case in ("slow palette","stale palette"):
                state.pending=3 if case=="slow palette" else 100
                return
        sel.Name="Color 1: "+c
    def controls(*a,**kw):
        if state.pending:
            state.pending-=1
            if not state.pending:
                sel.Name="Color 1: red"
        return [(c,1) for c in [sel,*palette]]
    palette=[NS(Name=color,ControlTypeName="ListItemControl",IsEnabled=True,IsOffscreen=False,
                GetSelectionItemPattern=lambda c=color:NS(Select=lambda:select(c)))
             for color in ("red","blue","green")]
    if modern:
        canvas.Name="Brush"
        for item in palette:
            choose=item.GetSelectionItemPattern().Select
            item.GetSelectionItemPattern=lambda:None
            item.GetPattern=lambda pattern,fn=choose:NS(Invoke=fn)
        palette.append(NS(Name="Undo",ControlTypeName="ButtonControl",IsEnabled=case=="undo"))
    def tool(AutomationId):
        assert AutomationId=="PencilTool"
        if modern:
            return NS(Exists=lambda *_:True,GetInvokePattern=lambda:None,
                      GetTogglePattern=lambda:NS(Toggle=lambda:setattr(canvas,"Name","Pencil")))
        return NS(Exists=lambda *_:True,GetInvokePattern=lambda:NS(Invoke=lambda:None))
    root=NS(ProcessId=1,GroupControl=lambda **kw:canvas,ButtonControl=tool)
    monkeypatch.setattr(presence,"app_windows",lambda app:({11,12} if state.opened else {11},state.foreground))
    monkeypatch.setattr(presence,"launch",launch)
    monkeypatch.setattr(paint_strokes,"trace",trace)
    monkeypatch.setattr(paint_layout,"time",NS(sleep=lambda *_:None))
    observed=set()
    def grab(**kw):
        if case=="delayed" and steps and len(steps) not in observed:
            observed.add(len(steps))
            return Image.new("RGB",image.size,"white")
        return image.copy()
    monkeypatch.setattr(ImageGrab,"grab",grab)
    monkeypatch.setattr(ui,"UIAutomationInitializerInThread",nullcontext)
    monkeypatch.setattr(ui,"ControlFromHandle",lambda hwnd:root)
    monkeypatch.setattr(ui,"WalkControl",controls)
    monkeypatch.setattr(gui,"GetWindowText",lambda h:"* Untitled - Paint" if steps and case=="dirty title" else "Untitled - Paint")
    monkeypatch.setattr(gui,"WindowFromPoint",lambda pt:11 if case=="covered" else 12)
    monkeypatch.setattr(gui,"GetAncestor",lambda hwnd,_:hwnd)
    monkeypatch.setattr(gui,"GetCursorPos",lambda:state.cursor)
    monkeypatch.setattr(gui,"GetForegroundWindow",lambda:state.foreground)
    monkeypatch.setattr(api,"GetAsyncKeyState",lambda *_:0)
    items=paint_layout.parse("Open Paint. On a new blank canvas draw a blue rectangle with a red circle inside it and a green triangle to the right. Leave it open and unsaved.")
    ok,message=paint_layout.draw(items,lambda:None)
    assert ok==(case in ("complete","modern","delayed","dirty title","slow palette")),message
    expected=0 if case in ("covered","dirty","undo","ink") else 1 if case in ("lost focus","failed readback","erased","extra ink","stale palette") else 2 if case=="second missing" else 3
    assert steps==["blue","red","green"][:expected]


@pytest.mark.parametrize("stuck",[True,False])
def test_wait_for_dialog(monkeypatch,stuck):
    import ctypes,time,win32gui
    import aeris_windows
    monkeypatch.setattr(aeris_windows,"desktop_unlocked",lambda:True)
    from PIL import ImageGrab,Image
    events=[]
    now=[0]
    monkeypatch.setattr(time,"monotonic",lambda:now[0])
    monkeypatch.setattr(time,"sleep",lambda n:now.__setitem__(0,now[0]+n))
    monkeypatch.setattr(win32gui,"FindWindow",lambda *_:stuck or now[0]<.2)
    monkeypatch.setattr(ctypes.windll.dwmapi,"DwmFlush",lambda:events.append("flush") or 0)
    monkeypatch.setattr(ImageGrab,"grab",lambda:events.append("frame") or Image.new("RGB",(10,10)))
    if stuck:
        with pytest.raises(ValueError):
            live_workbench.approved_frame(lambda:None)
        assert not events
    else:
        assert live_workbench.approved_frame(lambda:None).size==(10,10)
        assert events==["flush","frame"] and now[0]>=.45


@pytest.mark.parametrize("session,grabs",[([False],0),([True,False],0),([True,True,False],1)])
def test_screen_session_changes(turn,monkeypatch,session,grabs):
    import ctypes,win32gui,aeris_windows
    from PIL import ImageGrab,Image
    frames=[]
    monkeypatch.setattr(aeris_windows,"desktop_unlocked",lambda:session.pop(0))
    monkeypatch.setattr(win32gui,"FindWindow",lambda *_:0)
    monkeypatch.setattr(ctypes.windll.dwmapi,"DwmFlush",lambda:0)
    monkeypatch.setattr(ImageGrab,"grab",lambda:frames.append(1) or Image.new("RGB",(50,50)))
    result=turn("Describe my screen")
    assert result["private"] and result["silent"] and not result["verified"]
    assert "secure prompt" in result["reply"] and len(frames)==grabs


def test_article_dates(turn,monkeypatch):
    url="https://en.wikipedia.org/wiki/Grace_Hopper"
    calls=[]
    def execute(task,*args):
        calls.append(task)
        return True,"test"
    monkeypatch.setattr(embedded_browser,"execute",execute)
    for prompt in ["Open Wikipedia's Grace Hopper article","Open the Grace Hopper Wikipedia page",
                   "Please navigate to the Wikipedia article on Grace Hopper in the browser"]:
        assert turn(prompt)["verified"] and calls[-1]==("wikipedia",url)
    assert turn("Could you open "+url+" and report her birth and death dates?")["verified"]
    assert calls[-1][0]=="article_facts" and calls[-1][1][0]==url
    assert turn("Read the current page and tell me when she was born and died")["verified"]
    assert calls[-1][0]=="facts"
    rows=[("Born","December 9, 1906 New York City"),("Died","January 1, 1992 Virginia")]
    assert page_actions.facts("birth and death dates",rows)==(True,"- Born — December 9, 1906\n- Died — January 1, 1992")
    assert not page_actions.facts("birth and death dates",rows[:1])[0]
