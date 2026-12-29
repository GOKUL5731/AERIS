"""Use the running Windows speech endpoint with isolated UI and no microphone."""
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect

dist=Path(__file__).resolve().parents[1]/"frontend/dist"
url="http://127.0.0.1:8000"
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel="msedge",headless=True,chromium_sandbox=True)
    page=browser.new_page(reduced_motion="reduce")
    page.set_default_timeout(15000)
    page.add_init_script("""
      window.starts=[]
      const start=AudioBufferSourceNode.prototype.start
      AudioBufferSourceNode.prototype.start=function(...args){
        const result=start.apply(this,args)
        starts.push([this.context.state,this.buffer.duration,this.buffer.getChannelData(0).some(v=>Math.abs(v)>.05)])
        return result
      }
    """)
    requests=[]
    errors=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    def route(r):
        req=r.request
        path=urlsplit(req.url).path
        if req.method=="GET":
            f=(dist/(path.lstrip("/") or "index.html")).resolve()
            if f.is_relative_to(dist) and f.is_file():return r.fulfill(path=f)
        if path=="/api/presence/turn":
            return r.fulfill(json={"reply":"Hello, how can I help?","kind":"chat","delivery":[
                {"text":"Hello, how can I help?","mood":"warm","language":"english"}]})
        if req.url==url+"/api/presence/speech":
            response=r.fetch()
            requests.append([response.status,response.headers.get("x-voice")])
            return r.fulfill(response=response)
        r.fulfill(json={})
    page.route("**/*",route)
    page.goto(url)
    field=page.get_by_label("Message Aeris",exact=True)
    field.fill("Hello")
    field.press("Enter")
    page.wait_for_function("starts.length===1",timeout=18000)
    page.get_by_label("Replay reply",exact=True).last.click()
    page.wait_for_function("starts.length===2")
    page.get_by_label("Speak replies",exact=True).last.click()
    field.fill("Hello again")
    field.press("Enter")
    expect(field).to_have_value("")
    page.wait_for_timeout(400)
    starts=page.evaluate("starts")
    assert len(starts)==2 and all(state=="running" and length>.2 and audible for state,length,audible in starts),starts
    assert requests==[[200,"neural"]] and not errors,(requests,errors)
    print("PASS Windows neural audio, actual playback, immediate replay, mute",starts)
    browser.close()
