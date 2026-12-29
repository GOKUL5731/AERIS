"""Run the Paint packet loop on an isolated in-memory canvas, without OS input."""
from types import SimpleNamespace as NS
import pytest
from PIL import Image, ImageDraw
from backend import paint_layout as layout, paint_strokes as strokes
from backend.computer.structured_drawing import PAINT_COLOR_RGB


@pytest.mark.parametrize("case",[
    "child","root_after_first","overlay","title","shift","brush","covered","interrupted","preempted",
])
def test_paint_packet_boundaries(monkeypatch,case):
    import win32gui as gui,win32api as api,win32con as key,uiautomation as ui
    image=Image.new("RGB",(760,490),"white")
    items=[("blue","rectangle","base"),("red","circle","inside"),("green","triangle","right")]
    box=NS(left=-970,top=15,right=-210,bottom=505,width=lambda:760,height=lambda:490)
    canvas=NS(Name="Canvas Pencil",Exists=lambda *_:True,BoundingRectangle=box)
    root=NS(GroupControl=lambda **_:canvas)
    pos=(-500,30)
    packets=[]
    state=NS(down=False,title="Untitled - Paint",over=False)
    def target(pt):
        if state.over and case=="covered":
            return 77
        if state.over and case=="overlay":
            return 6
        return 5 if "up" in packets and case=="root_after_first" else 6
    def mouse(flag,x,y):
        nonlocal pos
        if flag==key.MOUSEEVENTF_LEFTDOWN:
            assert not state.down
            state.down=True
            packets.append("down")
        elif flag==key.MOUSEEVENTF_LEFTUP:
            assert state.down
            state.down=False
            packets.append("up")
            state.title="*Untitled - Paint"
        else:
            assert flag&key.MOUSEEVENTF_MOVE
            new=(x*3840//65536-1920,y*1080//65536)
            if state.down:
                ImageDraw.Draw(image).line([(a+970,b-15) for a,b in (pos,new)],fill=PAINT_COLOR_RGB[color],width=1)
                if not state.over:
                    state.over=True
                    if case=="title":
                        state.title="Other Untitled - Paint"
                    if case=="shift":
                        box.left+=4
                    if case=="brush":
                        canvas.Name="Canvas Brush"
            pos=new
    def stop():
        if state.over and case=="interrupted":
            raise strokes.Interrupted("cancel")
    monkeypatch.setattr(api,"mouse_event",mouse)
    monkeypatch.setattr(api,"GetAsyncKeyState",lambda _:0)
    monkeypatch.setattr(api,"GetSystemMetrics",lambda i:(-1920,0,3840,1080)[i-76])
    monkeypatch.setattr(gui,"GetWindowRect",lambda h:(-1000,0,0,700))
    monkeypatch.setattr(gui,"GetCursorPos",lambda:pos)
    monkeypatch.setattr(gui,"GetForegroundWindow",lambda:5)
    monkeypatch.setattr(gui,"GetWindowText",lambda h:state.title)
    monkeypatch.setattr(gui,"IsChild",lambda h,t:t==6)
    monkeypatch.setattr(gui,"WindowFromPoint",target)
    monkeypatch.setattr(gui,"GetAncestor",lambda h,k:5 if h==6 else h)
    monkeypatch.setattr(ui,"ControlFromHandle",lambda h:root)
    monkeypatch.setattr(ui,"ControlFromPoint",lambda x,y:root if case=="overlay" and state.over else canvas)
    monkeypatch.setattr(ui,"ControlsAreSame",lambda a,b:a is b)
    monkeypatch.setattr(strokes,"time",NS(sleep=lambda t:None))
    monkeypatch.setattr(strokes,"POINT",(0.,0.))
    completed=0
    try:
        for color,path in layout.outlines(items):
            strokes.trace(5,"Untitled - Paint",[path],stop,draft_bounds=(-970,15,-210,505),
                          draft_cursor=(-490,30) if case=="preempted" else pos)
            completed+=1
            assert layout.evidence(image,items,completed)
    except strokes.Interrupted:
        assert case not in ("child","root_after_first")
    assert not state.down
    if case in ("child","root_after_first"):
        assert completed==3 and packets==["down","up"]*3
    elif case=="preempted":
        assert completed==0 and not packets and pos==(-500,30)
    else:
        assert completed==0 and packets==["down","up"]
