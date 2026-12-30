from pathlib import Path
import sys
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
root=Path(__file__).resolve().parent
live='--live' in sys.argv
with sync_playwright() as p:
    browser=p.chromium.launch(channel='chrome',headless=True)
    for url,directory,button in [
        ('https://gokul-portfolio-2026.s3.eu-north-1.amazonaws.com/index.html',root,'#aToggle'),
        ('https://gokul-portfolio-8a8b.web.app/',root/'firebase/public','#toggle')]:
        for optout in ('gpc','dnt',None):
            page=browser.new_page(reduced_motion='reduce')
            if optout=='gpc':page.add_init_script("Object.defineProperty(navigator,'globalPrivacyControl',{value:true})")
            if optout=='dnt':page.add_init_script("Object.defineProperty(navigator,'doNotTrack',{value:'1'})")
            page.add_init_script("""window.testVisibility='hidden'
                Object.defineProperty(document,'visibilityState',{get(){return window.testVisibility}})
                window.testState=state=>{window.testVisibility=state;document.dispatchEvent(new Event('visibilitychange'))}""")
            events=[]
            def route(r):
                req=r.request
                if 'aeris-portfolio-counts.' in req.url:
                    assert req.method=='POST' and not req.post_data and not req.headers.get('referer') and not req.headers.get('cookie')
                    assert req.headers.get('origin')=='https://'+urlsplit(url).netloc
                    events.append(req.url.split('/')[-1])
                    return r.fulfill(status=204)
                if live and req.url.startswith(url.split('/index.html')[0]):return r.continue_()
                if req.url==url:return r.fulfill(path=directory/'index.html')
                if req.url.endswith('/aeris-counts.js'):return r.fulfill(path=directory/'aeris-counts.js')
                return r.abort()
            page.route('**/*',route)
            page.goto(url)
            page.get_by_text('Aeris counts page views',exact=False).wait_for(state='attached')
            page.wait_for_timeout(180)
            assert not events,events
            page.evaluate("""()=>{
                testState('visible')
                testState('hidden')
                window.dispatchEvent(new PageTransitionEvent('pagehide',{persisted:true}))
                window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true}))
                testState('visible')
            }""")
            page.wait_for_timeout(350)
            assert events==([] if optout else ['view']),events
            if not live and button=='#toggle':page.evaluate("document.body.insertAdjacentHTML('beforeend','<button id=aeris-guide>Test</button>')")
            if not live and button=='#toggle':locator=page.locator('#aeris-guide')
            else:locator=page.locator(button)
            locator.click()
            page.evaluate("""() => {
                const a=document.querySelector('a[href^="mailto:"]')
                a.addEventListener('click',e=>e.preventDefault())
                a.click();a.click()
                window.dispatchEvent(new PageTransitionEvent('pagehide'))
            }""")
            page.wait_for_timeout(500)
            assert sorted(events)==([] if optout else ['contact','end','guide','view']),events
            page.reload(wait_until='domcontentloaded')
            page.get_by_text('Aeris counts page views',exact=False).wait_for(state='attached')
            page.evaluate("testState('visible')")
            page.wait_for_timeout(450)
            assert sorted(events)==([] if optout else ['contact','end','guide','view','view']),events
            print('PASS',url,optout,events)
            page.close()
    browser.close()
