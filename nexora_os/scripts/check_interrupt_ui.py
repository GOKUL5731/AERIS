"""Verify hands-free interruptions without accessing the microphone."""

from pathlib import Path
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


def check(base,waiting=False,command=False,late=False,scenario="",pause=""):
    os.environ["AERIS_DATA_ROOT"] = str(base)
    from backend import live_projects, live_skills, presence, live_listen

    presence.DATA = base
    live_projects.ROOT = base / "sites"
    live_skills.DB = base / "notebook.db"
    import asyncio
    import io
    import wave
    from fastapi import Response

    async def capture(request, check_stop, short):
        assert short
        await asyncio.sleep(0.85)
        return [1]

    phrases = iter(["Mira stop talking", "Kai, what is a profile?", "Kai stop listening"])
    inputs=iter(["ஜி, குரோம் ஓபன் பண்ணு",pause,"Kai stop listening"])
    if pause:
        phrases=iter(["Mira stop talking","Kai, pause.", "G, what is a profile?", "Kai stop listening"])
    if scenario:
        phrases=iter(["Mira stop talking","Aeris, what is a profile?", "Kai, what time is it?", "Kai stop listening"])
    synthesized=[]
    if command:
        phrases=iter(["Mira stop talking","Aeris, open Paint.", "Aeris, open Calculator and add five plus ten.", "Kai stop listening"])
    live_listen.capture = capture
    live_listen.transcribe = lambda *args: next(phrases)
    app = FastAPI()

    @app.post("/api/presence/speech")
    def audio(body:dict):
        synthesized.append(body["text"])
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setparams((1, 2, 16000, 0, "NONE", "NONE"))
            length=9600 if body["text"] in ("A separate workspace.","The answer is fifteen.") and not late else 320000
            if late and "open Paint" in body["text"]:
                length=40000
            w.writeframes(bytes(length))
        return Response(buf.getvalue(), media_type="audio/wav")

    @app.post("/api/presence/listen")
    def fake_input():
        return {"text": next(inputs,"") if pause else "ஜி, குரோம் ஓபன் பண்ணு"}

    turns = []
    token="chrome-"+"d"*32
    handler=presence.routes().routes[0].endpoint
    def explain(body):
        assert not body.history and not body.choice and body.conversation_only
        return "A separate workspace."
    presence.answer=explain

    @app.post("/api/presence/turn")
    def fake_turn(body: dict):
        turns.append(body["text"])
        if scenario:
            if len(turns)==1:
                return dict(kind="chat",reply="For example, say Aeris, what is a profile?")
            if scenario=="error":
                return Response('{"detail":"Temporary failure"}',status_code=503,media_type="application/json")
            return dict(kind="system",private=True,silent=True,reply="Private result")
        if command:
            if len(turns)==1:
                return dict(kind="chat",reply="For example, say Aeris, open Paint.")
            assert body["wake_detected"] and body["conversation_only"]
            assert body["text"]=="open Calculator and add five plus ten."
            return dict(kind="system",reply="The answer is fifteen.")
        if waiting:
            if len(turns)==1:
                return dict(kind="system",reply="Which profile?",choice=token,choices=["Study","Personal"])
            assert body["choice"]==token
            if len(turns)==2:
                return handler(presence.Conversation(**body))
            assert body["text"]=="2"
            return dict(kind="system",reply="Second profile selected.",silent=True)
        return {"reply": "Which profile?" if len(turns)==1 else "A separate workspace.", "kind": "chat"}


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
                page.add_init_script("""
                    window.offsets=[]
                    window.starts=0
                    window.stops=0
                    const proto=AudioBufferSourceNode.prototype
                    const start=proto.start, stop=proto.stop
                    proto.start=function(...a){window.starts++;window.offsets.push(a[1]||0);return start.apply(this,a)}
                    proto.stop=function(...a){window.stops++;return stop.apply(this,a)}
                """)
                page.goto(url)
                talk = page.get_by_role("button", name="Talk", exact=True).first
                talk.click()
                if pause:
                    resume=page.get_by_role("button",name="Resume speech",exact=True)
                    resume.wait_for()
                    page.wait_for_function("!localStorage.getItem('aeris-dashboard-talk')")
                    assert resume.count()==0
                    offsets=page.evaluate("window.offsets")
                    if pause=="Mira stop":
                        assert len(turns)==1 and len(offsets)==2,(turns,offsets)
                    else:
                        assert turns==["குரோம் ஓபன் பண்ணு","what is a profile?"],turns
                        assert len(offsets)==5 and offsets[2]>0 and offsets[3]==0 and offsets[4]>offsets[2],offsets
                        assert synthesized.count("Which profile?")==1,synthesized
                    print("PASS manual pause",ascii(pause),"playback offsets",offsets)
                    browser.close()
                    return
                if scenario:
                    page.wait_for_function("!localStorage.getItem('aeris-dashboard-talk') && window.starts>=3")
                    offsets=page.evaluate("window.offsets")
                    assert len(offsets)==3 and offsets[-1]>0,offsets
                    assert len(turns)==2 and turns[-1]=="what time is it?",turns
                    assert not any("Private result" in line for line in synthesized)
                    print("PASS question echo ignored, resumed after",scenario)
                    browser.close()
                    return
                if command:
                    page.wait_for_function("!localStorage.getItem('aeris-dashboard-talk') && window.starts>=3")
                    assert len(turns)==2 and turns[1]=="open Calculator and add five plus ten.",turns
                    offsets=page.evaluate("window.offsets")
                    if late:
                        assert len(offsets)==3,offsets
                    else:
                        assert len(offsets)==4 and offsets[-1]>0,offsets
                    print("PASS playback echo ignored, one addressed command, "+("late recognition" if late else "resumed previous reply"))
                    browser.close()
                    return
                page.wait_for_function("window.stops===3")
                talk.wait_for()
                assert page.evaluate("window.starts===4 && !localStorage.getItem('aeris-dashboard-talk')")
                assert turns == ["குரோம் ஓபன் பண்ணு","what is a profile?"], turns
                assert page.evaluate("window.offsets[3] > 0"),page.evaluate("window.offsets")
                if waiting:
                    page.get_by_text("A separate workspace.",exact=False).first.wait_for()
                    page.get_by_role("button",name="2 Personal").click()
                    page.get_by_text("Second profile selected.",exact=False).wait_for()
                    assert turns[-1]=="2" and len(turns)==3,turns
                    print("PASS pending profile survives question, resumes speech and accepts original choice")
                print("PASS: interrupted greeting, Tamil wake, priority answer, resumed audio offset and ended Talk")
                browser.close()
        finally:
            server.should_exit = True
            thread.join(5)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        for phrase in ("Mira, resume speaking.","Continue pannunga.","மீரா தொடரவும்","Mira stop"):
            check(Path(temp),pause=phrase)
        if "--pause-only" in sys.argv:
            sys.exit(0)
        check(Path(temp),scenario="silent")
        check(Path(temp),scenario="error")
        check(Path(temp))
        check(Path(temp),waiting=True)
        check(Path(temp),command=True)
        check(Path(temp),command=True,late=True)
