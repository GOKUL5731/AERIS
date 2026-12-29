"""Run the compiled dashboard with offline microphone and readiness responses."""
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect

dist=Path(__file__).resolve().parents[1]/"frontend/dist"

def check(browser,native,mode):
    page=browser.new_page(reduced_motion="reduce")
    page.route_web_socket("**/*",lambda ws:None)
    page.add_init_script("window.aerisVoiceHost='on'" if native else
                         "localStorage.setItem('aeris-dashboard-talk','on')")
    if mode=="capture":
        # Accelerate only the first capture deadline. Keep the real retry delay.
        page.add_init_script("""{
          const schedule=window.setTimeout.bind(window)
          let first=true
          window.setTimeout=(fn,delay,...args)=>{
            if(first&&delay===120000){first=false;delay=1450}
            return schedule(fn,delay,...args)
          }
        }""")
    captures=[]
    probes=[]
    held=[]
    turns=[]
    def respond(route):
        request=route.request
        path=urlsplit(request.url).path
        if path.endswith("/listen"):
            captures.append(request.headers["x-aeris-capture"])
            held.append(route)
            return
        if path.endswith("/listen-ready"):
            probes.append(request.url.split("capture=")[-1])
            if len(probes)==2 and mode!="capture":
                if mode=="stall":
                    held.append(route)
                    return
                return route.abort()
            return route.fulfill(json={"ready":True,"phase":"listening"})
        if path.endswith("/turn"):
            turns.append(request.post_data_json)
        file=(dist/(path.lstrip("/") or "index.html")).resolve()
        if request.method=="GET" and file.is_relative_to(dist) and file.is_file():
            return route.fulfill(path=file)
        return route.fulfill(json={})
    page.route("**/*",respond)
    page.goto("http://127.0.0.1:8000")
    status=page.locator(".orb-status [role=status]").first
    expect(status).to_contain_text("Listening")
    if mode=="capture":
        expect(status).to_contain_text("Waiting for microphone")
        expect(status).to_contain_text("Listening",timeout=7500)
        assert len(captures)==2 and captures[0]!=captures[1]
        held[0].fulfill(json={"text":"Mira open Calculator"})
        held[1].fulfill(json={"text":"Mira stop listening"})
    else:
        expect(status).to_contain_text("Checking microphone",timeout=4000)
        expect(status).to_contain_text("Listening",timeout=4000)
        assert len(captures)==1 and len(probes)>=3 and set(probes)==set(captures)
        if mode=="stall":
            held[1].fulfill(json={"ready":False,"phase":"transcribing"})
            expect(status).to_contain_text("Listening")
        held[0].fulfill(json={"text":"Mira stop listening"})
    page.wait_for_timeout(1400)
    assert len(captures)==(2 if mode=="capture" else 1) and not turns and "Listening" not in status.inner_text()
    page.close()
    print("PASS",native,mode,flush=True)

if __name__=="__main__":
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="msedge",headless=True,chromium_sandbox=True)
        for native in (True,False):
            for mode in ("disconnect","stall","capture"):
                check(browser,native,mode)
        browser.close()
