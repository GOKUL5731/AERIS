"""Build and exercise a website via the real home page in an isolated local workspace."""

from pathlib import Path
import hashlib
import json
import os
import socket
import sys
import tempfile
import threading
import time

from fastapi import FastAPI, WebSocket
from fastapi.staticfiles import StaticFiles
from playwright.sync_api import sync_playwright
import uvicorn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def check(base):
    os.environ["AERIS_DATA_ROOT"] = str(base)
    from backend import live_projects, live_skills, presence

    presence.DATA = base
    live_projects.ROOT = base / "sites"
    live_skills.DB = base / "notebook.db"
    app = FastAPI()
    app.include_router(presence.routes())

    @app.websocket("/{path:path}")
    async def no_push(socket: WebSocket):
        await socket.close()

    app.mount("/", StaticFiles(directory=ROOT / "frontend/dist", html=True))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = "http://127.0.0.1:" + str(sock.getsockname()[1])
        server = uvicorn.Server(
            uvicorn.Config(app, access_log=False, log_level="error")
        )
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started
            with sync_playwright() as pw:
                browser = pw.chromium.launch(
                    channel="msedge", headless=True, args=["--mute-audio"]
                )
                page = browser.new_page(viewport={"width": 1366, "height": 850})
                page.set_default_timeout(10000)
                page.goto(url)
                page.get_by_role("button", name="Speak replies").first.click()

                def click_preview(item):
                    # Use the outer window pointer for sandboxed cross-origin frames.
                    item.scroll_into_view_if_needed()
                    page.evaluate("() => new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>requestAnimationFrame(()=>done(true)))))")
                    box=item.bounding_box()
                    assert box
                    page.mouse.click(box["x"]+box["width"]/2,box["y"]+box["height"]/2)

                def send(text):
                    print("Testing",text,flush=True)
                    page.get_by_label("Message Aeris").fill(text)
                    with page.expect_response(
                        lambda r: r.url.endswith("/presence/turn"), timeout=170000
                    ) as reply:
                        page.get_by_role("button", name="Send", exact=True).click()
                    assert reply.value.ok, reply.value.status
                    return reply.value.json()

                assert send("Build a website")["choice"].startswith("site-")
                assert not live_projects.ROOT.exists()
                result = send("For a ceramics studio in Chennai")
                assert result["verified"]
                (target,) = live_projects.ROOT.glob("*/index.html")
                report = json.loads(target.with_name("verification.json").read_text())
                assert (
                    hashlib.sha256(target.read_bytes()).hexdigest()
                    == report["sha256"]
                    == result["sitePreview"]["sha256"]
                )
                assert report["passed"]
                for width in (1366, 390):
                    page.set_viewport_size({"width": width, "height": 850})
                    page.get_by_role("button", name="Preview website").click()
                    dialog = page.get_by_role("dialog", name="Local website preview")
                    dialog.get_by_role("button", name="Phone").click()
                    iframe = dialog.locator("iframe")
                    assert iframe.get_attribute("sandbox") == ""
                    assert iframe.bounding_box()["width"] <= 390
                    frame = iframe.content_frame
                    click_preview(frame.locator("summary"))
                    frame.locator("details[open] p").wait_for(state="visible")
                    dialog.get_by_role("button", name="Fit").click()
                    page.wait_for_function("""() => {
                        const iframe=document.querySelector('.site-proof iframe')
                        return iframe && Math.abs(iframe.clientWidth-iframe.parentElement.clientWidth)<2
                    }""")
                    link = frame.get_by_role("link", name="About", exact=True)
                    link.scroll_into_view_if_needed()
                    link.wait_for(state="visible")
                    print("Testing navigation at",width,flush=True)
                    click_preview(link)
                    frame.locator("#about:target").wait_for(state="visible")
                    dialog.get_by_role("button", name="Close website preview").click()
                    assert not dialog.is_visible()
                    print("Verified preview", width, flush=True)
                assert "index.html" in send("Show my projects")["reply"]
                page.reload()
                recalled = send("Show my last website")
                assert recalled["sitePreview"] == result["sitePreview"]
                page.get_by_role("button", name="Preview website").click()
                page.get_by_role("button", name="Close website preview").click()
                def edit(button,addition):
                    page.get_by_role("button", name=button,exact=True).click()
                    field=page.get_by_label("Message Aeris")
                    assert field.input_value().startswith("Change the ")
                    return send(field.input_value()+addition)

                revised=edit("Edit headline","Handmade in Chennai")
                assert revised["verified"] and "<h1>Handmade in Chennai</h1>" in revised["sitePreview"]["html"]
                themed=edit("Change theme","ember")
                assert themed["verified"] and "#ff9266" in themed["sitePreview"]["html"]
                page.get_by_role("button",name="Preview website").last.click()
                frame=page.locator(".site-proof[open] iframe").content_frame
                assert frame.locator("h1").inner_text()=="Handmade in Chennai"
                assert frame.locator("header").evaluate("e=>getComputedStyle(e).backgroundColor")=="rgb(53, 23, 21)"
                page.get_by_role("button", name="Close website preview").click()
                for previous in (revised,result):
                    with page.expect_response(lambda r:r.url.endswith("/presence/turn")) as response:
                        page.get_by_role("button",name="Undo website edit").click()
                    assert response.value.json()["sitePreview"]==previous["sitePreview"]
                assert target.read_text(encoding="utf8")==result["sitePreview"]["html"]
                print("PASS dashboard headline, theme, preview color and two undo steps",flush=True)
                with page.expect_response(lambda r:r.url.endswith("/presence/turn"),timeout=60000) as response:
                    page.get_by_role("button",name="Split into three pages").click()
                bundle=response.value.json()
                assert bundle["verified"] and bundle["sitePreview"]["bundle"],bundle["reply"]
                folder=Path(bundle["reply"].splitlines()[-1]).parent
                for width in (390,1366):
                    page.set_viewport_size({"width":width,"height":850})
                    page.get_by_role("button",name="Preview website").last.click()
                    frame=page.locator(".site-proof[open] iframe").content_frame
                    for label in ("Overview","About","Home"):
                        click_preview(frame.get_by_role("link",name=label,exact=True))
                        frame.locator('strong[aria-current="page"]').filter(has_text=label).wait_for()
                        assert frame.locator('[aria-current="page"]').inner_text()==label
                        if label=="About":
                            click_preview(frame.locator("summary"))
                            frame.locator("details[open] p").wait_for(state="visible")
                    page.get_by_role("button", name="Close website preview").click()
                print("PASS portable website and all three dashboard preview pages",flush=True)
                if "--sample" in sys.argv:
                    from shutil import copyfile
                    sample=ROOT.parent/"Aeris samples"/"Studio website.zip"
                    sample.parent.mkdir(exist_ok=True)
                    if not sample.exists():
                        copyfile(folder/"site.zip",sample)
                assert send("Undo last website edit")["sitePreview"]==result["sitePreview"]
                target.write_text("changed after review")
                changed = send("Show my last website")
                assert not changed["verified"] and "sitePreview" not in changed
                print("Reopened after refresh and rejected a changed page", flush=True)
                browser.close()
        finally:
            server.should_exit = True
            thread.join(8)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        check(Path(root))

