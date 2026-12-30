"""Exercise the built floating window with simulated device failures, without physical capture."""
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect

dist = Path(__file__).resolve().parents[1]/"frontend/dist"
with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="msedge", args=["--mute-audio","--enable-unsafe-swiftshader"])
    page = browser.new_page(viewport=dict(width=252,height=402))
    errors = []
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.add_init_script("""
      window.aerisVoiceHost='on'
      window.aerisCameraHost='on'
      window.calls=0
      window.fail='NotReadableError'
      const canvas=document.createElement('canvas')
      canvas.width=320;canvas.height=240
      const c=canvas.getContext('2d')
      setInterval(()=>c.fillRect(0,0,320,240),100)
      navigator.mediaDevices.getUserMedia=async()=>{
        calls++
        if(fail)throw new DOMException('simulated',fail)
        window.track=canvas.captureStream(10).getVideoTracks()[0]
        return new MediaStream([track])
      }
    """)
    busy = True
    attempts = []
    def route(r):
        path = urlsplit(r.request.url).path
        if path=="/":
            html=(dist/"companion.html").read_text().replace("<body>",'<body data-desktop="woman" data-mode="float">')
            return r.fulfill(body=html,content_type="text/html")
        if path.endswith("/listen"):
            attempts.append(r.request.url)
            return r.fulfill(status=409 if busy else 200,json={"text":""})
        if path.endswith("/signals"):
            return r.fulfill(json=dict(count=0,hands=[],face=None))
        file=(dist/path.lstrip("/")).resolve()
        if file.is_relative_to(dist) and file.is_file():
            return r.fulfill(path=file)
        return r.fulfill(json={})
    page.route("**/*",route)
    page.goto("http://127.0.0.1:8000/")
    sensors=page.locator(".desk-sensors")
    expect(sensors).to_contain_text("Camera busy")
    expect(sensors.get_by_role("button",name="Stop camera")).to_have_text("Stop")
    page.evaluate("fail=''")
    expect(sensors).to_contain_text("Microphone busy")
    microphone=sensors.get_by_role("button",name="Pause microphone")
    expect(microphone).to_have_text("Pause")
    microphone.click()
    expect(sensors.get_by_role("button",name="Enable microphone")).to_have_text("Off")
    count=len(attempts)
    page.wait_for_timeout(1700)
    assert len(attempts)==count and page.evaluate("aerisVoiceHost")=="stopped"
    page.evaluate("aerisVoiceHost='on';dispatchEvent(new Event('aeris-voice-host'))")
    expect(sensors).to_contain_text("Microphone busy")
    print("PASS pause stops retries, native re-enable resumes them",flush=True)
    busy=False
    camera=sensors.get_by_role("button",name="Stop camera")
    expect(camera).to_have_text("Cam",timeout=10000)
    expect(sensors.get_by_role("status")).to_have_count(0)
    print("PASS camera and mic busy, automatic recovery",flush=True)
    page.evaluate("track.dispatchEvent(new Event('ended'))")
    expect(sensors).to_contain_text("Camera feed")
    assert page.evaluate("track.readyState")=="ended"
    camera.click()
    count=page.evaluate("calls")
    page.wait_for_timeout(6500)
    assert page.evaluate("calls")==count and page.evaluate("aerisCameraHost")== "stopped"
    expect(sensors.get_by_role("status")).to_have_count(0)
    print("PASS ended stream released, stop cancels pending restart",flush=True)
    page.evaluate("fail='NotAllowedError';aerisCameraHost='on';dispatchEvent(new Event('aeris-camera-host'))")
    expect(sensors).to_contain_text("permission denied")
    expect(sensors.get_by_role("button",name="Enable camera")).to_have_text("Fix")
    page.wait_for_timeout(2600)
    assert page.evaluate("calls")==count+1 and not errors,errors
    print("PASS denied permission stays off without a retry loop")
    browser.close()
