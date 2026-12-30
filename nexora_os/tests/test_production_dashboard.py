"""Build the production dashboard in a temporary location. All network calls stay synthetic."""
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
from PIL import Image
import base64
import io
import subprocess


def test_built_dashboard_agents_and_vision():
    frontend = Path(__file__).resolve().parents[1] / "frontend"
    with TemporaryDirectory(prefix="aeris-ui-") as temp:
        output = Path(temp).resolve()
        subprocess.run(["node", "node_modules/vite/bin/vite.js", "build", "--outDir", temp,
                        "--logLevel", "error"], cwd=frontend, check=True, timeout=180)
        subprocess.run(["node", "--input-type=module", "-e",
                        "import {buildScan} from './scripts/build-scan.mjs'; await buildScan(process.argv[1])",
                        str(output / "assets" / "scan")], cwd=frontend, check=True, timeout=90)
        exercise_dashboard(output)


def exercise_dashboard(output):
    with sync_playwright() as api:
        browser = api.chromium.launch(channel="chrome", headless=True)
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 820})
            page.set_default_timeout(6000)
            page.add_init_script("""window.WebSocket=class {
               static OPEN=1; readyState=0; close(){} send(){}
            };""")
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            def resources(route):
                url = urlsplit(route.request.url)
                if url.hostname != "localhost":
                    return route.abort()
                path = url.path
                if path in ("/", "/agents", "/vision"):
                    return route.fulfill(path=output/"index.html")
                if path == "/api/agents":
                    return route.fulfill(json={"agents":[dict(name="Voice",role="Speech",status="stopped",type="stable")],"total":1})
                if path == "/api/desktop/preview":
                    raise AssertionError("Only simulated desktop capture is permitted")
                asset = (output/path.lstrip("/")).resolve()
                if asset.is_relative_to(output) and asset.is_file():
                    return route.fulfill(path=asset)
                return route.fulfill(json={})
            page.route("**/*",resources)
            page.goto("http://localhost/agents")
            page.locator("main section").get_by_text("Speech",exact=True).wait_for()
            page.locator("main section").get_by_text("stopped",exact=True).wait_for()
            page.goto("http://localhost/vision")
            page.evaluate("""() => {
              const original=window.fetch
              window.captures=[]
              window.fetch=(url,...args)=>url==='/api/desktop/preview'?
                new Promise(resolve=>captures.push(value=>resolve(Response.json(value)))):original(url,...args)
            }""")
            capture=page.get_by_role("button", name="Capture screen",exact=True)
            preview=page.get_by_alt_text("One-time desktop preview")
            capture.click()
            page.wait_for_function("captures.length===1")
            page.get_by_role("button",name="Dismiss preview").click()
            sample = io.BytesIO()
            Image.new("RGB",(120,72),"green").save(sample,"JPEG")
            frame = dict(width=120,height=72,image=base64.b64encode(sample.getvalue()).decode())
            page.evaluate("frame=>captures.shift()(frame)",frame)
            page.get_by_text("Preview dismissed.",exact=True).wait_for()
            assert preview.count()==0
            for result, message in [
                (dict(ok=False,error="Locked"),"Locked"),
                (dict(frame,image="broken"),"The desktop image could not be displayed."),
                (dict(frame,width=55),"The desktop image dimensions could not be verified.")]:
                capture.click()
                page.wait_for_function("captures.length===1")
                page.evaluate("frame=>captures.shift()(frame)",result)
                page.get_by_text(message,exact=True).wait_for()
                assert preview.count()==0
            capture.click()
            page.wait_for_function("captures.length===1")
            page.evaluate("frame=>captures.shift()(frame)",frame)
            preview.wait_for()
            page.get_by_text("Captured once · 120 × 72",exact=True).wait_for()
            page.get_by_role("button",name="Clear preview").click()
            assert preview.count()==0
            page.goto("http://localhost/")
            exercise_dictation(page)
            exercise_busy_microphone(page)
            assert not errors, errors
        finally:
            browser.close()


def exercise_dictation(page):
    """Simulate a provider delivering stale transcripts even after abort."""
    from playwright.sync_api import expect
    page.evaluate("""() => {
      const original=window.fetch, timer=window.setTimeout
      window.captures=[]
      window.sent=[]
      window.setTimeout=(fn,delay,...args)=>timer(fn,delay===45000 && window.hurry ? 400 : delay,...args)
      window.fetch=(url,opts)=>{
        if(typeof url==='string' && url.startsWith('/api/presence/listen?')){
          return new Promise(resolve=>captures.push({
            body:opts.body, signal:opts.signal, reply:text=>resolve(Response.json({text}))
          }))
        }
        if(typeof url==='string' && url.includes('listen-ready?'))
          return Promise.resolve(Response.json({ready:true,phase:'listening'}))
        if(url==='/api/presence/turn')sent.push(opts.body)
        return original(url,opts)
      }
    }""")
    dictate = page.get_by_role("button", name="Dictate locally")
    cancel = page.get_by_role("button", name="Cancel dictation")
    draft = page.get_by_label("Message Aeris", exact=True)
    dictate.click()
    page.wait_for_function("captures.length===1")
    expect(page.locator(".orb-status [role=status]").first).to_have_text("Listening")
    cancel.click()
    assert page.evaluate("captures[0].signal.aborted")
    dictate.click()
    page.wait_for_function("captures.length===2")
    page.evaluate("captures[0].reply('wrong capture')")
    expect(cancel).to_be_enabled()
    page.evaluate("captures[1].reply('second draft')")
    expect(draft).to_have_value("second draft")
    draft.fill("")
    page.evaluate("window.hurry=true")
    dictate.click()
    page.wait_for_function("captures.length===3")
    expect(dictate).to_be_enabled()
    assert page.evaluate("captures[2].signal.aborted")
    draft.fill("typed draft")
    page.evaluate("captures[2].reply('late transcript')")
    page.wait_for_timeout(100)
    expect(draft).to_have_value("typed draft")
    assert page.evaluate("captures.every(c=>!c.body) && !sent.length")


def exercise_busy_microphone(page):
    from playwright.sync_api import expect
    page.add_init_script("""{
      localStorage.setItem("aeris-dashboard-talk","on")
      const original=window.fetch
      window.listenCount=0
      window.commands=[]
      window.ready=false
      window.fetch=(url,opts)=>{
        if(typeof url==='string' && url.startsWith('/api/presence/listen?')){
          listenCount++
          if(listenCount===1)return Promise.resolve(Response.json({detail:'Microphone busy.'},{status:409}))
          return new Promise(resolve=>window.deliver=text=>resolve(Response.json({text})))
        }
        if(typeof url==='string' && url.includes('listen-ready?'))
          return Promise.resolve(Response.json({ready:window.ready,phase:window.ready?'listening':'starting'}))
        if(url==='/api/presence/turn')commands.push(opts.body)
        return original(url,opts)
      }
    }""")
    page.reload()
    status = page.locator(".orb-status [role=status]").first
    page.wait_for_function("listenCount===2")
    expect(status).to_contain_text("Waiting for microphone")
    expect(page.get_by_text("Microphone busy. Retrying.",exact=True)).to_be_visible()
    page.evaluate("window.ready=true")
    expect(status).to_contain_text("Listening")
    expect(page.get_by_text("Microphone busy. Retrying.",exact=True)).to_have_count(0)
    page.get_by_role("button", name="End talk", exact=True).click()
    page.evaluate("deliver('Aeris, open an app')")
    page.wait_for_timeout(500)
    assert page.evaluate("!commands.length && listenCount===2")
    expect(status).not_to_contain_text("Listening")
