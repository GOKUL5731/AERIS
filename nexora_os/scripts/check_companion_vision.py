"""Exercise the floating companion with synthetic frames and simulated recognition."""
import sys
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from backend import presence

dist=ROOT/"frontend/dist"
app=FastAPI()
app.include_router(presence.routes())
with sync_playwright() as pw, TestClient(app) as client:
    browser=pw.chromium.launch(channel="msedge",args=["--mute-audio","--use-angle=swiftshader","--enable-unsafe-swiftshader"])
    page=browser.new_page(viewport=dict(width=252,height=402))
    page.add_init_script("""
      window.aerisVoiceHost='waiting'
      window.aerisCameraHost='on'
      localStorage.setItem('aeris-auto-speak','off')
      const canvas=document.createElement('canvas')
      canvas.width=640;canvas.height=480
      const c=canvas.getContext('2d')
      window.paint=color=>{
        c.fillStyle='white';c.fillRect(0,0,640,480);c.fillStyle=color
        c.beginPath();c.arc(320,240,120,0,Math.PI*2);c.fill()
      }
      paint('red')
      navigator.mediaDevices.getUserMedia=async()=>{
        const stream=canvas.captureStream(10)
        setInterval(()=>stream.getVideoTracks()[0].requestFrame(),150)
        setTimeout(()=>paint('red'),200)
        return stream
      }
    """)
    heard=["room chatter","G force is acceleration","G, what do you see?"]
    scenes=[]
    chat=[]
    def route(r):
        req=r.request
        path=urlsplit(req.url).path
        if path=="/":
            html=(dist/"companion.html").read_text().replace("<body>",'<body data-desktop="woman" data-mode="float">')
            return r.fulfill(body=html,content_type="text/html")
        if req.method=="GET":
            file=(dist/path.lstrip("/")).resolve()
            if file.is_relative_to(dist) and file.is_file():
                return r.fulfill(path=file)
        if path.endswith('/signals'):
            return r.fulfill(json=dict(count=0,hands=[],face=None))
        if path.endswith('/listen'):
            return r.fulfill(json=dict(text=heard.pop(0) if heard else ""))
        if path.endswith('/scene'):
            response=client.post(path+"?"+urlsplit(req.url).query,content=req.post_data_buffer,headers={"x-aeris":"live"})
            scenes.append(response.json())
            print(scenes[-1],flush=True)
            return r.fulfill(json=scenes[-1],status=response.status_code)
        if path.endswith('/turn'):
            chat.append(req.post_data_json['text'])
            return r.fulfill(json=dict(kind="chat",reply="Done",silent=True))
        return r.fulfill(json={})
    page.route("**/*",route)
    page.on("pageerror",lambda e:print("UI error",str(e)[:180],flush=True))
    page.goto("http://127.0.0.1:8000/")
    page.wait_for_timeout(2500)
    print("Camera ready state",page.evaluate("document.querySelector('.live-preview video')?.readyState"),flush=True)
    page.wait_for_function("document.querySelector('.live-preview video')?.readyState>=2",timeout=10000)
    page.evaluate("window.aerisVoiceHost='on';window.dispatchEvent(new Event('aeris-voice-host'))")
    def wait_for(rows):
        for _ in range(120):
            page.wait_for_timeout(100)
            if len(rows) or chat:return
        raise AssertionError((heard,scenes,chat))
    wait_for(scenes)
    assert not chat and 'red' in scenes[0]["reply"].lower()
    scenes.clear()
    page.evaluate("paint('blue')")
    page.wait_for_timeout(600)
    heard.append("What color is it?")
    wait_for(scenes)
    assert not chat and 'blue' in scenes[0]["reply"].lower()
    heard.append("How many hours in a day?")
    wait_for(chat)
    assert chat==["How many hours in a day?"]
    print("PASS fresh frames, follow-up and normal conversation")
    browser.close()

