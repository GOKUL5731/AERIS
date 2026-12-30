"""Exercise the built Home UI while a mock native standby capture stays open."""
from pathlib import Path
import io
import wave
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

dist = Path(__file__).resolve().parents[1] / "frontend/dist"
with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="msedge", headless=True, args=["--mute-audio"])
    page = browser.new_page(reduced_motion="reduce")
    page.add_init_script("""
        window.aerisVoiceHost='on'
        const now = Date.now
        window.shiftMs=0
        Date.now=()=>now()+window.shiftMs
    """)
    captures = []
    turns = []
    speech=io.BytesIO()
    with wave.open(speech,"wb") as sound:
        sound.setparams((1,2,16000,0,"NONE","NONE"))
        sound.writeframes(bytes(16000*2))
    page.add_init_script("localStorage.setItem('aeris-auto-speak','on')")
    def handle(route):
        req = route.request
        path = urlsplit(req.url).path
        if path.endswith("/listen-ready"):
            return route.fulfill(json={"ready":True,"phase":"listening"})
        if path.endswith("/listen"):
            captures.append(route)
            if len(captures) == 1:
                return route.fulfill(json={"text":"Aeris"})
            return
        if path.endswith("/turn"):
            turns.append(req.post_data_json["text"])
            return route.fulfill(json={"reply":"OK","kind":"chat","silent":len(turns)!=1})
        if path.endswith("/speech"):
            return route.fulfill(content_type="audio/wav",body=speech.getvalue())
        if path.endswith("/interrupt"):
            return route.fulfill(json={"action":"none"})
        file = (dist/(path.lstrip("/") or "index.html")).resolve()
        if file.is_relative_to(dist) and file.is_file():
            return route.fulfill(path=file)
        route.fulfill(json={})

    page.route("**/*",handle)
    page.goto("http://127.0.0.1:8000")
    status = page.locator(".orb-status [role=status]").first
    expect(status).to_have_text("Listening")
    assert len(captures)==2
    page.evaluate("window.shiftMs+=10000")
    expect(status).to_have_text("Listening · Say Aeris",timeout=3200)
    assert len(captures)==2
    captures[-1].fulfill(json={"text":"background speech"})
    page.wait_for_timeout(650)
    assert len(captures)==3 and not turns,turns
    captures[-1].fulfill(json={"text":"Mira, tell me a story."})
    expect(status).to_have_text("Speaking")
    page.evaluate("window.shiftMs+=42000")
    expect(status).to_have_text("Listening")
    assert turns==["tell me a story."] and len(captures)==4,turns
    page.evaluate("window.shiftMs+=31000")
    expect(status).to_have_text("Listening · Say Aeris",timeout=3200)
    # Recognition can finish late. Use the time speech started to accept it.
    captures[-1].fulfill(json={"text":"make it shorter","speech_age_ms":5000})
    page.wait_for_timeout(750)
    assert turns==["tell me a story.","make it shorter"],turns
    expect(status).to_have_text("Listening")
    captures[-1].fulfill(json={"text":"Aeris, "+"example "*260+" do not send"})
    expect(page.get_by_text("Voice message too long.",exact=False)).to_be_visible()
    expect(status).to_have_text("Listening · Say Aeris")
    assert turns==["tell me a story.","make it shorter"]
    captures[-1].fulfill(json={"text":"Aeris, stop listening."})
    page.wait_for_function("window.aerisVoiceHost==='stopped'")
    # Manual capture needs a readiness token too. No active microphone
    # should be advertised before the first block reaches the backend.
    phases=[]
    def readiness(route):
        phases.append(route.request.url.split('capture=')[-1])
        route.fulfill(json={"ready":len(phases)==2,"phase":"transcribing" if len(phases)>2 else "starting"})
    page.route("**/listen-ready?*",readiness)
    page.get_by_role("button",name="Dictate locally").click()
    expect(status).to_have_text("Starting microphone…",timeout=2000)
    expect(status).to_have_text("Listening")
    expect(status).to_have_text("Transcribing…")
    token=captures[-1].request.headers.get("x-aeris-capture")
    assert token and phases==[token]*3,phases
    captures[-1].fulfill(json={"text":"draft only"})
    expect(page.get_by_label("Message Aeris",exact=True)).to_have_value("draft only")
    assert len(turns)==2
    page.unroute_all(behavior="wait")
    browser.close()
    print("PASS wake timeout, ignored background speech, follow-up deadline and late transcript")
