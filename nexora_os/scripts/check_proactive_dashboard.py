"""Headless idle help, conversational reply and dismissal. No app or microphone access."""
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
dist=Path(__file__).resolve().parents[1]/"frontend/dist"
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel="msedge",headless=True,args=["--autoplay-policy=no-user-gesture-required"])
    page=browser.new_page(reduced_motion="reduce")
    turns=[]
    errors=[]
    page.on("pageerror",lambda error:errors.append(str(error)))
    ref="1"*32
    def handler(route):
        req=route.request
        path=urlsplit(req.url).path
        if path.endswith("/field-suggestion"):
            return route.fulfill(json=dict(label="Country",host="example.org",ref=ref,required=True))
        if path.endswith("/turn"):
            turns.append(req.post_data_json)
            return route.fulfill(json=dict(kind="system",private=True,verified=True,silent=True,reply="Confirmed"))
        file=(dist/(path.lstrip("/") or "index.html")).resolve()
        if file.is_relative_to(dist) and file.is_file():
            return route.fulfill(path=file)
        route.fulfill(json={})
    page.route("**/*",handler)
    page.goto("http://127.0.0.1:8000/")
    offer=page.locator(".live-suggestion").filter(has_text="Country")
    offer.wait_for(timeout=8500)
    assert not turns and "example.org" in offer.inner_text()
    box=page.get_by_label("Message Aeris",exact=True)
    for i,reply in enumerate(["yes","use India"],1):
        box.fill(reply)
        box.press("Enter")
        for _ in range(40):
            page.wait_for_timeout(100)
            if len(turns)==i and box.input_value()=="":
                break
        assert len(turns)==i and turns[-1]["field_ref"]==ref and turns[-1]["text"]==reply,turns
    page.wait_for_timeout(3500)
    assert not offer.count() and len(turns)==2
    page.reload()
    offer.get_by_text("Not now").click(timeout=8000)
    page.wait_for_timeout(3500)
    assert not offer.count() and len(turns)==2 and not errors,errors
    print("Dashboard offered help without a command, retained the field for two turns and respected dismissal")
    import io,wave
    audio=io.BytesIO()
    with wave.open(audio,"wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(16000)
        output.writeframes(bytes(4800))
    voice_page=browser.new_page(reduced_motion="reduce")
    voice_page.add_init_script("localStorage.setItem('aeris-dashboard-talk','on')")
    asked=[]
    heard=["yes","use Canada"]
    def simulate(route):
        req=route.request
        path=urlsplit(req.url).path
        if path.endswith("/speech"):
            asked.append(req.post_data_json["text"])
            return route.fulfill(body=audio.getvalue(),content_type="audio/wav")
        if path.endswith("/listen"):
            words=heard.pop(0) if asked and heard else ""
            return route.fulfill(json={"text":words})
        handler(route)
    voice_page.route("**/*",simulate)
    voice_page.goto("http://127.0.0.1:8000/")
    for _ in range(120):
        voice_page.wait_for_timeout(100)
        if len(turns)>=4:
            break
    assert asked and 'Country' in asked[0],asked
    assert [(t["text"],t.get("field_ref")) for t in turns[2:]]==[("yes",ref),("use Canada",ref)],(asked,heard,turns[2:])
    print("Proactive speech request and simulated hands-free replies passed")
    voice_page.close()
    page.close()
    turns.clear()
    asked.clear()
    heard[:]=["show me","fill it with Peru"]
    companion=browser.new_page(reduced_motion="reduce",viewport=dict(width=420,height=590))
    companion.add_init_script("window.aerisVoiceHost='on'")
    activity=[]
    def floating(route):
        path=urlsplit(route.request.url).path
        if path=="/":
            source=(dist/"companion.html").read_text(encoding="utf-8-sig")
            return route.fulfill(body=source.replace("<body>",'<body data-desktop="woman" data-mode="float" data-auto="1">'),content_type="text/html")
        if path=="/api/desk/observe":
            activity.append(route.request.url)
            return route.fulfill(json={})
        simulate(route)
    companion.route("**/*",floating)
    companion.goto("http://127.0.0.1:8000/")
    for _ in range(130):
        companion.wait_for_timeout(100)
        if len(turns)>=2:
            break
    assert asked and "Country" in asked[0],asked
    assert [(t["text"],t.get("field_ref")) for t in turns]==[("show me",ref),("fill it with Peru",ref)],turns
    assert any("busy=false" in u for u in activity),activity
    print("Floating companion offered help with hands-free listening enabled and routed both replies")
    browser.close()
