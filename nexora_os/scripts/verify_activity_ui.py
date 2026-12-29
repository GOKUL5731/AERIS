from playwright.sync_api import sync_playwright
from pathlib import Path
import tempfile,httpx
base='http://127.0.0.1:8000'
out=Path(tempfile.gettempdir())/'Aeris-QA'
with sync_playwright() as pw:
 b=pw.chromium.launch(channel='msedge',headless=True,chromium_sandbox=True)
 page=b.new_page(viewport={"width":1280,"height":800})
 page.on("pageerror",lambda e:print('Error',str(e)[:150]))
 out.mkdir(exist_ok=True)
 page.route("**/api/presence/speech",lambda r:r.fulfill(status=403,json={"detail":"Muted for test"}))
 page.goto(base)
 page.wait_for_selector("canvas.os-orb",timeout=8000)
 page.wait_for_timeout(700)
 page.screenshot(path=out/'home.png')
 page.evaluate("""()=>{const orb=document.querySelector('canvas.os-orb'); window.signals=[orb.dataset.signal];new MutationObserver(()=>signals.push(orb.dataset.signal)).observe(orb,{attributes:true,attributeFilter:['data-signal']})}""")
 r=httpx.post(base+'/api/presence/turn',json={"text":"List build tools"},timeout=10)
 page.wait_for_timeout(400)
 assert r.is_success
 print([x['topic'] for x in httpx.get(base+'/api/brain/events?source=runtime').json()['events'][-8:]])
 page.wait_for_timeout(2300);print(page.evaluate('signals'))
 signals=page.evaluate('signals')
 assert {'think','plan','verify','idle'}<=set(signals) and signals[-1]=='idle'
 page.locator('input[type=file]').set_input_files({'name':'test.txt','mimeType':'text/plain','buffer':b'Aeris QA'})
 page.get_by_text('Text attached',exact=False).first.click(timeout=4500)
 page.get_by_label("Message Aeris").fill("open chrome")
 page.get_by_label("Message Aeris").press('Enter')
 page.get_by_text("Which Chrome profile",exact=False).first.wait_for(timeout=5000)
 for prompt,answer in [("cancel","I left Chrome alone"),("click on Brushes","Which open app"),("cancel","No gesture sent"),("Chrome open pannu","Which Chrome profile")]:
    composer=page.get_by_label("Message Aeris")
    composer.fill(prompt,timeout=9000)
    composer.press('Enter')
    page.wait_for_function("s=>[...document.querySelectorAll('article')].at(-1)?.innerText.includes(s)",arg=answer,timeout=6500)
 print("Passed live Chrome and mouse follow-ups")
 page.goto(base+"/brain")
 page.wait_for_timeout(2000)
 page.screenshot(path=out/'brain.png')
 print('canvas',page.locator('canvas').count())
 page.get_by_role('button',name='Zoom in').first.click(timeout=4000)
 page.get_by_role('button',name='Feedback',exact=True).first.click(timeout=4000)
 assert page.get_by_role('button',name='Feedback',exact=True).first.get_attribute('aria-pressed')=='true'
 page.set_viewport_size({"width":1440,"height":900})
 page.goto(base+"/dialog",timeout=15000)
 page.locator('a[href="/tools"]:visible').first.click(timeout=6000)
 page.wait_for_url(base+"/tools")
 print('Tools link retest passed')
 b.close()
