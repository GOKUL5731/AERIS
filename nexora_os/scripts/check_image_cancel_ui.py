"""Exercise the compiled dashboard and real image cancellation route against a delayed provider."""
import io
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

from fastapi import FastAPI,WebSocket
from fastapi.staticfiles import StaticFiles
from PIL import Image
from playwright.sync_api import sync_playwright,expect
import uvicorn

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from backend import generated_art as art,presence


def check(directory):
    from win32com.shell import shell
    selected=[]
    shell.SHOpenFolderAndSelectItems=lambda pidl,children,flags:selected.append(Path(shell.SHGetPathFromIDList(pidl).decode("mbcs")))
    art.ROOT=presence.DATA=directory
    release=threading.Event()
    prompts=[]
    def delayed(prompt):
        prompts.append(prompt)
        assert release.wait(15)
        buf=io.BytesIO()
        Image.linear_gradient("L").save(buf,"PNG")
        return buf.getvalue()
    art.request_image=delayed
    app=FastAPI()
    app.include_router(presence.routes())
    @app.websocket("/{path:path}")
    async def no_push(socket:WebSocket):
        await socket.close()
    app.mount("/",StaticFiles(directory=ROOT/"frontend/dist",html=True))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        url="http://127.0.0.1:"+str(sock.getsockname()[1])
        server=uvicorn.Server(uvicorn.Config(app,access_log=False,log_level="error"))
        thread=threading.Thread(target=server.run,kwargs={"sockets":[sock]},daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:break
                time.sleep(.05)
            assert server.started
            with sync_playwright() as pw:
                browser=pw.chromium.launch(channel="msedge",headless=True)
                page=browser.new_page(viewport={"width":1366,"height":800})
                page.set_default_timeout(7000)
                page.add_init_script("localStorage.setItem('aeris-auto-speak','off')")
                page.goto(url)
                field=page.get_by_label("Message Aeris")
                field.fill("Generate a 4K image of the ocean")
                field.press("Enter")
                button=page.get_by_role("button",name="Cancel image")
                expect(button).to_be_visible()
                with page.expect_response(lambda r:r.url.endswith("/cancel-image")) as response:
                    button.click()
                assert response.value.json()=={"cancelled":True}
                expect(page.get_by_text("Image cancelled.",exact=False)).to_be_visible()
                expect(field).to_be_editable()
                expect(button).to_have_count(0)
                field.fill("System health")
                field.press("Enter")
                expect(page.get_by_text("GiB free",exact=False)).to_be_visible()
                release.set()
                art._pool.submit(lambda:None).result(timeout=3)
                assert not list(directory.rglob("*.png"))
                field.fill("Generate a 4K image of the ocean")
                field.press("Enter")
                page.get_by_role("button",name="Enlarge Generated image").click()
                expect(page.get_by_role("dialog",name="Generated image")).to_be_visible()
                page.get_by_role("dialog",name="Generated image").get_by_text("Close").click()
                for label in ["Show 4K in folder","Show original in folder"]:
                    with page.expect_response(lambda r:r.url.endswith("/reveal")) as reply:
                        page.get_by_role("button",name=label).click()
                    assert reply.value.json()=={"selected":True}
                assert len(selected)==2 and len(list(directory.glob("*.png")))==2
                with Image.open(selected[0]) as full,Image.open(selected[1]) as source:
                    assert full.size==(3840,2160) and source.size==(256,256)
                print("PASS dashboard cancel, independent Windows task, no late files, zoom and both Explorer targets")
                # Seed a design conversation without sending any chat to a model.
                def seed(route):
                    if route.request.post_data_json["text"] in ("Design a silver folding bike","Add a bell"):
                        route.fulfill(json={"kind":"chat","reply":"Simulated reply with unrelated suggestions.","silent":True})
                    else:
                        route.continue_()
                page.route("**/api/presence/turn",seed)
                def send(text):
                    field.fill(text)
                    with page.expect_response(lambda r:r.url.endswith("/turn")) as reply:
                        field.press("Enter")
                    expect(field).to_have_value("")
                    return reply.value.json()
                send("Design a silver folding bike")
                send("Add a bell")
                count=len(prompts)
                brief=send("Show me how it looks")["suggestion"]
                assert "silver folding bike" in brief and "bell" in brief
                revision=send("Replace silver with bronze")["suggestion"]
                assert "bronze folding bike" in revision and "silver" not in revision
                expect(page.locator(".live-suggestion span")).to_have_text(revision)
                assert len(prompts)==count
                with page.expect_response(lambda r:r.url.endswith("/turn")) as done:
                    page.locator(".live-suggestion").get_by_role("button",name="Yes",exact=True).click()
                assert done.value.json()["verified"] and len(prompts)==count+1
                assert "bronze folding bike" in prompts[-1] and "bell" in prompts[-1] and "Simulated" not in prompts[-1]
                expect(page.get_by_role("button",name="Enlarge Generated image")).to_be_visible()
                print("PASS dashboard design history, review, revision and single approved render")
                browser.close()
        finally:
            release.set()
            server.should_exit=True
            thread.join(5)


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp))
