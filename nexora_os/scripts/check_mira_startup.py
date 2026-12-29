"""Hidden Qt dashboard and real voice decoder, using synthetic input and no desktop actions."""
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np
import sounddevice
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from PySide6.QtCore import QTimer,QUrl
from PySide6.QtWidgets import QApplication,QMenu,QSystemTrayIcon
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebEngineCore import QWebEnginePage,QWebEngineProfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import aeris_windows as host
from backend import presence,live_language,live_skills
from scripts.check_command_audio import Stream,samples


def main(tmp):
    app=QApplication([])
    app.setQuitOnLastWindowClosed(False)
    server=FastAPI()
    presence.DATA=host.DATA=Path(tmp)
    host.desktop_unlocked=lambda:True
    sock=socket.socket()
    sock.bind(("127.0.0.1",0))
    host.URL=f"http://127.0.0.1:{sock.getsockname()[1]}"
    dist=ROOT/"frontend/dist"
    server.mount("/assets",StaticFiles(directory=dist/"assets"))
    listen=next(r.endpoint for r in presence.routes().routes if r.path.endswith("/listen"))
    audio=np.pad(samples("Mira, open Notepad.","english"),(160000,0))
    sounddevice.InputStream=lambda **kwargs:Stream(audio)
    attempts=[]
    turns=[]

    @server.get("/")
    def home():
        return FileResponse(dist/"index.html")

    @server.post("/api/presence/listen")
    async def capture(request:Request,standby:bool=False):
        attempts.append(standby)
        if len(attempts)==1:
            raise presence.HTTPException(503,"Device starting")
        if len(attempts)==2:
            return {"text":"open Notepad"}
        if len(attempts)==3:
            return await listen(request,"live","english",standby)
        return {"text":""}

    @server.post("/api/presence/turn")
    async def turn(request:Request):
        turns.append(await request.json())
        return dict(kind="system",silent=True,reply="Command received")

    api=uvicorn.Server(uvicorn.Config(server,log_level="error"))
    worker=threading.Thread(target=api.run,kwargs={"sockets":[sock]},daemon=True)
    worker.start()
    deadline=time.monotonic()+50
    while not api.started and time.monotonic()<deadline:
        time.sleep(.05)
    assert api.started
    view=QWebEngineView()
    profile=QWebEngineProfile(app)
    page=QWebEnginePage(profile,view)
    view.setPage(page)
    tray=QSystemTrayIcon()
    menu=QMenu()
    host.configure_wake(page,tray,menu,lambda:True)
    page.load(QUrl(host.URL))
    timer=QTimer()
    timer.timeout.connect(lambda:app.quit() if turns or time.monotonic()>deadline else None)
    timer.start(200)
    app.exec()
    api.should_exit=True
    assert not view.isVisible() and len(attempts)>=3 and all(attempts),attempts[:8]
    assert len(turns)==1 and turns[0]["wake_detected"] and turns[0]["conversation_only"],turns
    command=live_language.normalize_command(turns[0]["text"])
    assert live_skills.plan(command)==[live_skills.Step("open","notepad")],command
    print("PASS hidden startup, microphone retry, ambient speech ignored, Mira voice to Notepad intent")
    worker.join(3)


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as temp:
        main(temp)
