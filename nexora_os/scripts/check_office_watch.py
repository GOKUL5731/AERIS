"""Exercise document automation in an isolated dashboard, Downloads folder and notebook."""
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

from fastapi import FastAPI,WebSocket
from fastapi.staticfiles import StaticFiles
from playwright.sync_api import sync_playwright,expect
import uvicorn

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from backend import presence


def check(directory):
    from backend import live_skills, live_watch as watch, build_watch
    from docx import Document
    from pptx import Presentation
    presence.DATA=directory
    live_skills.DB=directory/"items.db"
    watch.DOWNLOADS=directory/"Downloads"
    watch.DOWNLOADS.mkdir()
    watch.OUTPUT=directory/"Reports"
    watch.AUTO_SETTING=directory/"auto"
    watch.BACKGROUND_PAUSED=directory/"paused"
    approvals=[]
    presence.confirm=lambda source,label:approvals.append(label) or True
    build_watch.run=lambda *_:None
    monitor=watch.Monitor()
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
                def send(text):
                    field.fill(text)
                    with page.expect_response(lambda r:r.url.endswith('/turn')) as reply:
                        field.press('Enter')
                    return reply.value.json()
                for kind in ("Word","PowerPoint"):
                    assert "Enabled" in send("Summarize new "+kind+" downloads")["reply"]
                assert len(approvals)==2
                worker=threading.Thread(target=monitor.run,args=(None,lambda:None,.25),daemon=True)
                worker.start()
                doc=Document()
                doc.add_paragraph("Deadline is 12 March 2027.")
                doc.save(watch.DOWNLOADS/"meeting.docx")
                deck=Presentation()
                deck.slides.add_slide(deck.slide_layouts[0]).shapes.title.text="The budget was approved on Friday."
                deck.save(watch.DOWNLOADS/"plan.pptx")
                messages=[monitor.messages.get(timeout=30) for _ in range(2)]
                assert all("saved" in message for message in messages),messages
                doc.add_paragraph("Venue changed to Room 81.")
                doc.save(watch.DOWNLOADS/"meeting revised.docx")
                deck.slides.add_slide(deck.slide_layouts[0]).shapes.title.text="Venue changed to Room 81."
                deck.save(watch.DOWNLOADS/"plan revised.pptx")
                assert all("saved" in monitor.messages.get(timeout=30) for _ in range(2))
                for kind,marker in [("Word","[Paragraph 1] Deadline"),("PowerPoint","[Slide 1] The budget")]:
                    result=send("Show my latest "+kind+" summary")
                    assert result["verified"] and result["report_ref"]
                    expect(page.get_by_text(marker,exact=False)).to_be_visible()
                    await_button=page.get_by_role("button",name="Ask original "+kind)
                    await_button.click()
                    expect(field).to_have_value("Ask original "+kind+" ")
                    section="paragraph" if kind=="Word" else "slide"
                    original=send(field.input_value()+section+" 1")
                    assert original["verified"] and marker in original["reply"]
                    expect(page.get_by_text("Original "+kind+" ·",exact=False)).to_be_visible()
                    with page.expect_response(lambda r:r.url.endswith('/turn')) as response:
                        page.get_by_role("button",name="Compare originals").click()
                    diff=response.value.json()
                    assert diff["verified"] and "Added ["+section.title()+" 2]" in diff["reply"],diff
                    expect(page.get_by_text("Room 81",exact=False).last).to_be_visible()
                    assert "Disabled" in send("Stop "+kind+" automation")["reply"]
                assert not watch.history()["active"] and len(list(watch.OUTPUT.glob("*.txt")))==4
                from backend import live_workbench
                selected=iter([watch.DOWNLOADS/"meeting.docx",watch.DOWNLOADS/"plan.pptx"])
                live_workbench.picker=lambda _:next(selected)
                direct=send("Compare two documents")
                assert direct["verified"] and direct["private"] and direct["input_kind"]=="comparison"
                assert "[Paragraph 1]" in direct["reply"] and "[Slide 1]" in direct["reply"]
                expect(page.get_by_text("Earlier [Paragraph 1]",exact=False).last).to_be_visible()
                assert len(approvals)==2
                print("PASS direct mixed-format comparison with simulated selection")
                print("PASS isolated dashboard, live monitor, four verified reports, comparisons, notifications and cancellation")
                monitor.quit.set()
                worker.join(2)
                browser.close()
        finally:
            monitor.quit.set()
            server.should_exit=True
            thread.join(5)


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp))
