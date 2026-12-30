"""Exercise Chrome's own media gate. Do not change device or browser volume."""
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
import sys

base=Path(__file__).resolve().parent
live='--live' in sys.argv

def test(browser,fb):
    url='https://gokul-portfolio-8a8b.web.app/' if fb else 'https://gokul-portfolio-2026.s3.eu-north-1.amazonaws.com/index.html'
    page=browser.new_page(viewport=dict(width=390,height=850),has_touch=True,reduced_motion='reduce')
    def route(r):
        u=urlsplit(r.request.url)
        if u.hostname!=urlsplit(url).hostname:return r.abort()
        if live:return r.continue_()
        path=u.path.strip('/') or 'index.html'
        f=(base/'firebase/public' if fb else base)/path
        if not f.is_file():f=base.parents[1]/'Portfolio-Studio'/path
        if not f.is_file():return r.abort()
        r.fulfill(path=f)
    page.route('**/*',route)
    page.add_init_script("""const play=HTMLMediaElement.prototype.play
    window.attempts=[]
    HTMLMediaElement.prototype.play=function(){
      if(!this.src.includes('narration-v3'))return play.call(this)
      window.media=this
      const promise=play.call(this)
      promise.then(()=>attempts.push('playing'),e=>attempts.push(e.name))
      return promise
    }""")
    try:
        page.goto(url,wait_until='domcontentloaded')
        root=page.locator('#aeris-guide' if fb else '#aGuide')
        caption=root.locator('p' if fb else '#tourCaption')
        expect(caption).to_contain_text('your guide')
        page.wait_for_function('attempts.length>0',timeout=6000)
        print(url,page.evaluate('attempts'),flush=True)
        assert page.evaluate('attempts[0]')=='NotAllowedError'
        if fb:caption.tap()
        else:
            expect(root.locator('#aLiveCaption')).to_be_hidden()
            expect(caption).to_be_hidden()
            root.locator('#aToggle').tap()
        page.wait_for_function('attempts.includes("playing") && media.currentTime>0.25 && !media.muted && media.volume===1',timeout=5000)
        assert page.evaluate('media.src.includes("/intro.mp3")')
        if not fb:
            expect(root.locator('#aLiveCaption')).to_be_visible()
            root.locator('#aToggle').tap()
        root.get_by_role('button',name='Pause',exact=True).click()
        assert page.evaluate('media.paused')
        if fb:caption.tap()
        else:
            expect(root.locator('#aLiveCaption')).to_be_hidden()
            root.locator('#aToggle').tap()
            expect(root.locator('#tourPlay')).to_have_text('Resume')
        assert page.evaluate('media.paused')
        print('PASS tap, playback and pause',url,flush=True)
    finally:page.close()

with sync_playwright() as p:
    browser=p.chromium.launch(channel='chrome',headless=True,args=['--autoplay-policy=user-gesture-required','--mute-audio'])
    failures=[]
    for fb in (False,True):
        try:test(browser,fb)
        except Exception as exc:failures.append((fb,str(exc)[:200]))
    browser.close()
    assert not failures,failures
