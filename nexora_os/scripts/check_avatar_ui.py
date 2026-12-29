"""Exercise both character variants without touching the foreground player."""
import os
import queue
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def floating():
    import uvicorn
    from playwright.sync_api import sync_playwright, expect
    from aeris_desktop import desktop_app

    controls = queue.SimpleQueue()
    with socket.socket() as sock, sync_playwright() as browser_api:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        api = desktop_app(port, controls, floating=True, token=b"fixture")
        server = uvicorn.Server(uvicorn.Config(api, log_level="error"))
        thread = threading.Thread(target=server.run, kwargs=dict(sockets=[sock]), daemon=True)
        thread.start()
        browser = browser_api.chromium.launch(channel="msedge", args=["--mute-audio","--use-angle=swiftshader","--enable-unsafe-swiftshader"])
        try:
            page = browser.new_page(viewport=dict(width=420, height=680),
                                    extra_http_headers={"x-aeris-session":"fixture"})
            page.route("**/api/desk/observe**", lambda r: r.fulfill(json={}))
            if "--studio" in sys.argv:
                page.route("**/aeris-mira.vrm*",lambda r:r.fulfill(
                    path=Path(__file__).resolve().parents[1]/"art/characters/studio.vrm",
                    content_type="model/gltf-binary"))
            import io, wave
            silent=io.BytesIO()
            with wave.open(silent, "wb") as audio:
                audio.setparams((1,2,16000,0,"NONE",""))
                audio.writeframes(bytes(3200))
            page.route("**/api/presence/speech**", lambda r: r.fulfill(body=silent.getvalue(),content_type="audio/wav"))

            page.goto(f"http://127.0.0.1:{port}/")
            page.add_style_tag(content='.desk-bar,.desk-quick,.desk-name{opacity:0!important}')
            body = page.locator(".desk-body")
            errors=[]
            page.on("console",lambda msg:errors.append(msg.text[:1200]) if "SHADER" in msg.text or "VALIDATE_STATUS" in msg.text else None)
            page.on("pageerror", lambda e: print(str(e)[:240]))
            out=Path(tempfile.gettempdir())/"Aeris-QA"
            out.mkdir(exist_ok=True)
            if "--profiles" in sys.argv:
                from backend import browser_choice, presence, live_skills
                choices=[("Default","Personal"),("Profile 8","Work"),("Profile 4","Study")]
                with patch.object(browser_choice,"profiles",lambda:list(choices)), patch.object(
                        presence,"launch",return_value=True) as launch, patch.object(
                        live_skills,"DB",Path.home()/"dialog.db"), patch.object(presence,"DATA",Path.home()):
                    page.set_viewport_size(dict(width=250,height=420))
                    page.get_by_title("Quick chat").click()
                    box=page.locator(".desk-quick input")
                    box.fill("open chrome")
                    box.press("Enter")
                    options=page.locator(".desk-options")
                    work=options.get_by_role("button",name="Work")
                    expect(work).to_be_visible(timeout=15000)
                    choices.reverse()
                    work.click()
                    expect(options).to_contain_text("list changed",timeout=10000)
                    launch.assert_not_called()
                    expect(options.locator("button").first).to_contain_text("Study")
                    work.click()
                    expect(page.locator(".desk-bubble")).to_contain_text("Chrome window",timeout=15000)
                    launch.assert_called_once_with("chrome","Profile 8")
                    assert browser_choice.preference()=="Profile 8"
                    print("Compact chat refreshed the reordered list and remembered the verified selection")
                return
            if "--samples" in sys.argv:
                page.set_viewport_size(dict(width=900,height=1840))
                page.add_style_tag(content=".live-float .live-person{position:fixed!important;inset:0!important}")
            for name in ("Mira","Kai"):
                if name=="Kai":
                    page.get_by_title("Switch character").click()
                outfit="rpm-original" if name=="Kai" else "vrm-original"
                canvas=page.locator(f'canvas[data-character="{name}"][data-outfit="{outfit}"]')
                expect(canvas).to_be_visible(timeout=20000)
                if name=='Mira':
                    expect(canvas).to_have_attribute('data-portrait','original-mira')
                else:
                    expect(canvas).to_have_attribute('data-portrait','original-kai')
                assert not errors,errors[:1]
                if "--samples" in sys.argv:
                    page.mouse.move(450,920)
                    page.wait_for_timeout(2300)
                    dest=Path(__file__).resolve().parents[1]/"docs/artifacts/companion"
                    if "--studio" in sys.argv:
                        dest=dest/"studio"
                    dest.mkdir(parents=True,exist_ok=True)
                    page.screenshot(path=dest/(name+"-portrait.png"),clip=dict(x=180,y=25,width=540,height=550),omit_background=True)
                    page.screenshot(path=dest/(name+"-full.png"),clip=dict(x=80,y=0,width=740,height=1750),omit_background=True)
                    print(name,"portrait saved")
                    continue
                page.mouse.move(210,335)
                page.wait_for_timeout(1200)
                canvas.screenshot(path=out/(name+".png"),omit_background=True)
                body.click()
                box=page.locator(".desk-quick input")
                for cmd in ("wave","nod","point left","point right","celebrate"):
                    box.fill(cmd)
                    box.press("Enter")
                    expect(canvas).to_have_attribute("data-activity",cmd)
                    if cmd=="wave":
                        page.wait_for_timeout(450)
                        canvas.screenshot(path=out/(name+"-wave.png"),omit_background=True)
                box.press("Escape")
                expect(canvas).to_have_attribute("data-activity","Ready")
                for pose in ("sit","walk","run","stand"):
                    page.evaluate("motion=>window.dispatchEvent(new CustomEvent('aeris-motion',{detail:{motion,direction:1}}))",pose)
                    expect(canvas).to_have_attribute("data-motion",pose)
                    page.wait_for_timeout(2000 if pose=='sit' else 800)
                    if pose!="stand":
                        canvas.screenshot(path=out/(name+"-"+pose+".png"),omit_background=True)
                print(name,"outfit, gestures, sitting, walking and running passed")
            if "--samples" in sys.argv:
                return
            from backend import presence
            def learn(_):
                presence.signal("learning")
                time.sleep(3.5)
                presence.signal("verification","verified")
                return "Done"

            body.click()
            with patch.object(presence,"answer",learn):
                box.fill("hello")
                box.press("Enter")
                expect(canvas).to_have_attribute("data-activity","learning")
                canvas.screenshot(path=out/"Kai-learning.png",omit_background=True)
                expect(canvas).to_have_attribute("data-activity","success")
                canvas.screenshot(path=out/"Kai-success.png",omit_background=True)
            expect(canvas).to_have_attribute("data-activity","Ready")
            while not controls.empty():
                controls.get()
            for command,op in (("make yourself bigger","larger"),("smaller","smaller"),("normal size","normal"),("Kai, run","run")):
                box.fill(command)
                box.press("Enter")
                if op!="run":
                    expect(box).to_have_value("")
                event=controls.get(timeout=3)
                if event=="dismiss":
                    event=controls.get(timeout=3)
                assert event==op,(command,event)
            for name in ("Mira","Kai"):
                page.get_by_title("Switch character").click()
                expect(page.locator(f'canvas[data-character="{name}"]')).to_be_visible(timeout=10000)
            page.wait_for_timeout(1000)
            canvas.screenshot(path=out/"Kai-return.png",omit_background=True)
            assert not errors,errors[:1]
            print("Task reactions, native resize, run commands and character remount passed")
        finally:
            browser.close()
            server.should_exit = True
            thread.join(4)


if __name__=="__main__":
    from unittest.mock import patch
    with tempfile.TemporaryDirectory() as directory, patch.object(Path,"home",return_value=Path(directory)):
        floating()
