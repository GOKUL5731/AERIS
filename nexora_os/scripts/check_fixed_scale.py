"""Verify stable page scale and message controls at normal and keyboard heights."""
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright

root=Path(__file__).resolve().parents[1]
dist=root/'frontend/dist'
phone=root/'cloud/companion'
html=(phone/'mobile.html').read_text('utf8')
for key,name in [('MEDIA','media'),('DEVICE_PANEL','panel'),('EMBER_RENDERER','renderer.generated')]:
    html=html.replace('/* '+key+' */',(phone/(name+'.html')).read_text('utf8'))

with sync_playwright() as pw:
    browser=pw.chromium.launch(channel="msedge")
    for mobile in (True,False):
        page=browser.new_page(viewport={'width':390 if mobile else 1160,'height':844},
            is_mobile=mobile,has_touch=mobile,reduced_motion="reduce")
        page.add_init_script("localStorage.setItem('aeris-auto-speak','off')")
        def route(r):
            path=urlsplit(r.request.url).path
            if mobile and path=='/':
                return r.fulfill(body=html,content_type="text/html")
            asset=(dist/(path.lstrip('/') or 'index.html')).resolve()
            if not mobile and asset.is_relative_to(dist) and asset.is_file():
                return r.fulfill(path=asset)
            return r.fulfill(json={"kind":"chat","reply":"Sample reply. "*240})
        page.route("**/*",route)
        page.goto("http://127.0.0.1:8000/")
        page.wait_for_timeout(450)
        field=page.locator("#composer input" if mobile else ".orb-home .live-panel>form textarea").first
        if mobile:
            page.evaluate("""()=>{document.querySelectorAll('dialog').forEach(d=>d.close())
            document.body.classList.add('chatting')
            document.querySelector('#messages').innerHTML='<article>'+('Test reply. '.repeat(300))+'</article>'}""")
        else:
            field.fill('hello')
            field.press("Enter")
            page.locator('.has-chat .reply-prose').wait_for(timeout=5000)
        def measure():
            return page.evaluate("""()=> {
              const q=s=>document.querySelector(s)
              const nodes=[q('.os-header,body>header'),q('.os-header button,body>header button'),
                q('.live-thread,#messages'),q('.live-thread article,#messages article'),
                q('.live-panel>form,#composer'),q('.live-panel>form textarea,#composer input'),
                q('.orb-actions button,footer button')]
              return nodes.map(n=>[n.getBoundingClientRect().width,getComputedStyle(n).fontSize])
            }""")
        page.wait_for_timeout(200)
        baseline=measure()
        field.focus()
        page.keyboard.press("Control+=")
        page.keyboard.press("Control+-")
        if mobile:
            cdp=page.context.new_cdp_session(page)
            cdp.send("Input.synthesizePinchGesture",{"x":190,"y":350,"scaleFactor":1.6,"gestureSourceType":"touch"})
        page.wait_for_timeout(250)
        assert baseline==measure(),(baseline,measure())
        guards=page.evaluate("""()=>[
          !document.dispatchEvent(new WheelEvent('wheel',{ctrlKey:true,cancelable:true})),
          document.dispatchEvent(new WheelEvent('wheel',{cancelable:true})),
          !document.dispatchEvent(new KeyboardEvent('keydown',{key:'+',ctrlKey:true,cancelable:true})),
          !document.dispatchEvent(new Event('gesturestart',{cancelable:true})),
          !document.dispatchEvent(new TouchEvent('touchmove',{cancelable:true,touches:[1,2].map(identifier=>new Touch({identifier,target:document.body}))}))
        ]""")
        assert all(guards),(mobile,guards)
        for w,h in ([(390,844),(390,520),(390,389),(320,568),(430,932),(844,390)] if mobile else
                    [(1160,780),(1160,530),(900,650),(640,440),(390,740),(320,568)]):
            page.set_viewport_size({'width':w,'height':h})
            field.focus()
            page.wait_for_timeout(100)
            facts=field.evaluate("""e=>{
             const orb=document.querySelector('.orb,.orb-center').getBoundingClientRect()
             const r=e.getBoundingClientRect(), d=document.documentElement
             const t=document.querySelector('#messages,.live-thread')
             t.scrollTop=10
             return [innerWidth,innerHeight,visualViewport.scale,d.scrollWidth,d.scrollHeight,
                     orb.width,orb.height,r.top,r.bottom,r.right,parseFloat(getComputedStyle(e).fontSize),t.scrollTop]
            }""")
            assert facts[:5]==[w,h,1,w,h] and facts[5:7]==[64,64] and 0<facts[7]<facts[8]<=h and facts[9]<=w and facts[11]>0,(mobile,w,h,facts)
            assert not mobile or facts[10]>=16
            if w==(390 if mobile else 1160):
                assert baseline==measure(),(w,h,baseline,measure())
        print("PASS","phone" if mobile else "dashboard","stable zoom, scrolling, orb size and focus across six sizes")
        page.close()
    browser.close()

