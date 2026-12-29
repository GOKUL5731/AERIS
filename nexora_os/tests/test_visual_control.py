import os
import subprocess
import sys
from pathlib import Path

import pytest

from backend import app_controls, app_work, live_apps, presence, desktop_context
from backend.visual_worker import unique_line


def test_exact():
    line=("Show Results",(1,2,3,4))
    assert unique_line([line],"show results","done")==line[1]
    assert unique_line([line,line],"show results","done") is None
    assert unique_line([line],"show","done") is None
    assert unique_line([line,("Done",())],"show results","done") is None


def test_only_on_missing(monkeypatch):
    def forbidden(*args):
        pytest.fail("Unexpected visual request")
    for reason in ("No unique enabled control","The application timed out","Sent the button request"):
        monkeypatch.setattr(app_controls,"request_worker",lambda *_:(False,reason))
        assert app_controls.run_step({},lambda:None,"the local dashboard",forbidden)==(False,reason)
    monkeypatch.setattr(app_controls,"request_worker",lambda *_:(False,"no_accessible_button"))
    data=dict(verb="click",label="Login",expected="Password")
    for source in ("the local dashboard","mobile"):
        assert not app_controls.run_step(data,lambda:None,source,forbidden)[0]


@pytest.mark.skipif(sys.platform!="win32",reason="Windows OCR integration")
@pytest.mark.parametrize("mode",["success","duplicate","present","decline","unchanged","changed","covered"])
@pytest.mark.skipif(os.getenv("AERIS_INTERACTIVE_FIXTURE")!="1",reason="Use check-live.py --mode interactive for visual input")
def test_drawn_button(mode,tmp_path,monkeypatch):
    import win32gui as gui
    import win32con as con
    import ctypes
    child=subprocess.Popen([sys.executable,"-I",str(Path(__file__).with_name("visual_fixture.py")),mode],
                           stdout=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
    hwnd=None
    try:
        hwnd=int(child.stdout.readline())
        target=desktop_context.target_for(hwnd)
        assert target and gui.GetClassName(hwnd)=="AerisVisualFixture"
        monkeypatch.setattr(live_apps,"windows",lambda:[target])
        monkeypatch.setattr(presence,"DATA",tmp_path)
        prompts=[]
        def approve(_,question):
            prompts.append(question)
            return mode!="decline" or len(prompts)==1
        monkeypatch.setattr(presence,"confirm",approve)
        import time
        deadline=time.monotonic()+2
        while gui.GetForegroundWindow()!=hwnd and time.monotonic()<deadline:
            try:
                gui.SetForegroundWindow(hwnd)
            except gui.error:
                time.sleep(.12)
        assert gui.GetForegroundWindow()==hwnd, "Windows did not grant test-window focus. No gesture sent."
        if mode=="success":
            read=presence.routes().routes[0].endpoint(presence.Conversation(text="Use python to verify Show Results is visible"))
            assert "Verified" in read["reply"] and "image" in prompts[-1],read
            assert gui.GetWindowText(hwnd)=="Visual test 0"
            prompts.clear()
        text="Use python to click Show Results and verify Results Ready appears"
        if mode=="changed":
            import asyncio,psutil,time
            from backend import visual_worker
            original=visual_worker.recognize
            async def while_moving(image,engine):
                lines=await original(image,engine)
                gui.SendMessage(hwnd,con.WM_APP+1,0,0)
                return lines
            monkeypatch.setattr(visual_worker,"recognize",while_moving)
            context=ctypes.windll.user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
            try:
                ok,reply=asyncio.run(visual_worker.perform(dict(verb="click",label="Show Results",
                    expected="Results Ready",hwnd=hwnd,pid=target.pid,born=psutil.Process(target.pid).create_time(),
                    deadline=time.monotonic()+10,stop_file=str(tmp_path/"stop.json"))))
                assert not ok,reply
            except visual_worker.Changed:
                pass
            finally:
                ctypes.windll.user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(context))
            assert gui.GetWindowText(hwnd)=="Visual test 0"
            return
        result=presence.routes().routes[0].endpoint(presence.Conversation(text=text))
        assert len(prompts)==2 and "image" in prompts[-1],result
        reply=result["reply"]
        assert gui.GetWindowText(hwnd)=="Visual test "+str(int(mode in ("success","unchanged"))),reply
        if mode=="success":
            assert "Verified" in reply
        elif mode=="unchanged":
            assert "not verified" in reply
        elif mode=="covered":
            assert "covered" in reply or "No click sent" in reply
        elif mode=="decline":
            assert "declined" in reply
        else:
            assert "No click sent" in reply
    finally:
        if hwnd and gui.IsWindow(hwnd):
            gui.PostMessage(hwnd,con.WM_CLOSE,0,0)
        child.wait(timeout=5)



def test_spatial_positions():
    from backend.visual_worker import spatial_matches,fingerprint
    from PIL import Image
    boxes=[(5,10,45,35),(90,10,130,35),(160,10,200,35)]
    labels=[("Start",b) for b in reversed(boxes)]
    assert spatial_matches(labels,"start","Ready")==(["Left","Middle","Right"],boxes)
    assert not spatial_matches(labels+[("Already Ready",boxes[0])],"start","Ready")
    assert not spatial_matches([("A",boxes[0]),("a",(12,9,50,32))],"a","")
    assert not spatial_matches(labels*2,"Start","")
    grid=[("Start",(x,y,x+20,y+20)) for y in (80,10) for x in (90,10)]
    choices,ordered=spatial_matches(grid,"Start","")
    assert choices==["Top left","Top right","Bottom left","Bottom right"]
    assert ordered[-1]==(90,80,110,100)
    assert not spatial_matches(grid+[grid[0]],"Start","")
    img=Image.new("RGB",(210,90))
    prior=fingerprint(img,boxes)
    img.putpixel((0,0),(1,1,1))
    assert fingerprint(img,boxes)!=prior


def test_position_cannot_switch_to_native():
    from backend.live_pointer import locate_control
    calls=[]
    def worker(data,stop):
        calls.append(data)
        return True,(10,10)
    ok,result=locate_control({"hwnd":42},"Start","",lambda:None,worker,None,(80,80),
                             {"name":"Top","stamp":"old"})
    assert not ok and len(calls)==1 and "changed" in result
