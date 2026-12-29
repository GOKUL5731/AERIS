"""Verify pairing UI using a synthetic Windows fixture and isolated mobile browser."""
import os
from pathlib import Path
import subprocess
import sys
import psutil
import ctypes
import win32gui as gui
import win32con as con
from playwright.sync_api import sync_playwright,expect

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from backend import window_share
from backend.desktop_context import target_for

directory=root/"cloud/companion"
html=(directory/"mobile.html").read_text(encoding="utf8")
for key,name in [("MEDIA","media"),("DEVICE_PANEL","panel"),("EMBER_RENDERER","renderer.generated")]:
    html=html.replace("/* "+key+" */",(directory/(name+".html")).read_text(encoding="utf8"))

ctypes.windll.user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
child=subprocess.Popen([sys.executable,"-I",str(root/"tests/visual_fixture.py"),"success"],
    env=dict(os.environ,AERIS_INTERACTIVE_FIXTURE="1"),stdout=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
hwnd=None
try:
    hwnd=int(child.stdout.readline())
    target=target_for(hwnd)
    assert target and gui.GetClassName(hwnd)=="AerisVisualFixture"
    assert target.pid==child.pid or psutil.Process(target.pid).ppid()==child.pid
    assert gui.GetForegroundWindow()==hwnd, "Fixture did not receive focus. No capture attempted."
    selected=window_share.window_for(target)
    assert selected
    session=window_share.Session()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="msedge",headless=True)
        page=browser.new_page(viewport={"width":390,"height":844},reduced_motion="reduce")
        page.set_default_timeout(9500)
        errors=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        states=[]
        def intercept(route):
            req=route.request
            origin="https://example.test"
            if req.url==origin+"/":
                return route.fulfill(content_type="text/html",body=html)
            if req.url==origin+"/screen":
                message=req.post_data_json
                if message["action"]=="frame":
                    session.visible(("test",message["id"]))
                reply=session.request("test",message,lambda:None)
                states.append(reply["state"])
                return route.fulfill(json=reply)
            if req.url.startswith(origin+"/"):
                return route.fulfill(json={"paired":True,"devices":[]})
            return route.abort()
        page.route("**/*",intercept)
        page.goto("https://example.test/")
        page.locator("#pairButton").filter(has_text="PC paired").wait_for()
        page.locator("#computer").click()
        page.get_by_role("button",name="Screen",exact=True).click()
        page.get_by_role("button",name="Request window").click()
        expect(page.locator("#pcStatus")).to_contain_text("Code")
        owner,code,_,_=session.status()
        assert code in page.locator("#pcStatus").inner_text()
        assert states==["waiting"]
        assert session.approve(owner,selected)
        page.wait_for_function("document.querySelector('#sharedWindow').naturalWidth>100")
        assert states[-1]=="live" and not errors,(states,errors)
        assert page.locator("#pc").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
        gui.ShowWindow(hwnd,con.SW_MINIMIZE)
        expect(page.locator("#sharedWindow")).to_be_hidden()
        assert session.status()[0] is None
        page.get_by_role("button",name="Request window").click()
        expect(page.locator("#pcStatus")).to_contain_text("Code")
        page.get_by_role("button",name="Stop viewing").click()
        page.wait_for_timeout(250)
        assert not session.status()[0] and not errors
        assert page.locator("#sharedWindow").get_attribute("src") is None
        print("PASS window-only capture, mobile rendering, minimize, cancellation and frame clearing",states)
        browser.close()
finally:
    if hwnd and gui.IsWindow(hwnd):
        gui.PostMessage(hwnd,con.WM_CLOSE,0,0)
    child.wait(timeout=5)
