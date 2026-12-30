from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
import sys,re
base=Path(__file__).resolve().parent
live='--live' in sys.argv
journey='--journey' in sys.argv
def full_tour(page,root,caption,fb):
    def button(label):return root.get_by_role('button',name=label,exact=True)
    page.wait_for_function('window.clips.length===1 && window.player.currentTime>0.25')
    original=caption.text_content()
    if fb:
        root.locator('#hide').click()
        root.locator('#toggle').click()
    else:
        expect(root.locator('#aLiveCaption')).to_be_visible()
        root.locator('#aToggle').click()
        button('Pause').click()
        expect(root.locator('#aLiveCaption')).to_be_hidden()
        root.locator('#aToggle').click()
    expect(button('Resume')).to_be_visible(timeout=1500)
    assert caption.text_content()==original,'Lost caption on pause'
    position=page.evaluate('player.currentTime')
    assert page.evaluate('player.paused')
    page.wait_for_timeout(250)
    assert page.evaluate('player.currentTime')==position
    button('Resume').click()
    page.wait_for_function('!player.paused')
    assert page.evaluate('player.currentTime')>=position-0.1,'Restarted chapter instead of resuming'
    page.evaluate("window.speed=8;player.playbackRate=speed")
    final=button('LinkedIn') if fb else root.locator('#tourPlay')
    if fb:expect(final).to_be_visible(timeout=85000)
    else:expect(final).to_have_text('Replay',timeout=85000)
    ids=page.locator('#projects [data-pcat]' if fb else 'article.project').evaluate_all(
        "cs=>cs.map(c=>c.dataset.modal||c.id).map(id=>id==='ai-assistant'?'aeris':id)")
    clips=page.evaluate('clips')
    assert page.evaluate('completed')==clips,(clips,page.evaluate('completed'))
    assert clips[0]=='intro' and sorted(clips[1:])==sorted(ids+([] if fb else ['about','skills','experience','contact'])),clips
    print('PASS full tour',fb,clips,flush=True)
def check(browser,fb,width):
    url="https://gokul-portfolio-8a8b.web.app/" if fb else "https://gokul-portfolio-2026.s3.eu-north-1.amazonaws.com/index.html"
    page=browser.new_page(viewport={"width":width,"height":840},reduced_motion="reduce" if width<600 else "no-preference")
    page.set_default_timeout(13000)
    errors=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    blocked=width==390 and not journey
    if journey:
        page.add_init_script("""window.clips=[];window.completed=[];window.speed=1
        const play=HTMLMediaElement.prototype.play
        HTMLMediaElement.prototype.play=function(){
          if(this.src.includes('/narration-v3/')){
            if(window.player!==this)this.addEventListener('ended',()=>completed.push(this.src.split('/').pop().split('.')[0]))
            window.player=this
            this.defaultPlaybackRate=this.playbackRate=speed
            const key=this.src.split('/').pop().split('.')[0]
            if(clips.at(-1)!==key)clips.push(key)
          }
          return play.call(this)
        }""")
    if blocked and '--retry' in sys.argv:
        page.add_init_script("""const play=HTMLMediaElement.prototype.play
        HTMLMediaElement.prototype.play=function(){
          if(!navigator.userActivation.hasBeenActive)return Promise.reject(new DOMException('blocked','NotAllowedError'))
          window.welcomePlayer=this
          return play.call(this)
        }""")
    elif blocked:
        page.add_init_script("HTMLMediaElement.prototype.play=()=>Promise.reject(new DOMException('blocked','NotAllowedError'))")
    elif not live and '--audio' not in sys.argv and not journey:
        page.add_init_script("HTMLMediaElement.prototype.play=async function(){setTimeout(()=>this.dispatchEvent(new Event('ended')),1000)}")
    def route(r):
        u=urlsplit(r.request.url)
        if u.hostname=='aeris-portfolio-counts.antique-bagel.workers.dev':return r.abort()
        if live and u.hostname=='aeris-paired.antique-bagel.workers.dev':return r.continue_()
        if u.hostname!=urlsplit(url).hostname:return r.abort()
        if live:return r.continue_()
        path=u.path.strip('/') or 'index.html'
        f=(base/'firebase/public' if fb else base)/path
        if not f.is_file():f=base.parents[1]/'Portfolio-Studio'/path
        if not f.is_file():return r.abort()
        return r.fulfill(path=f)
    page.route('**/*',route)
    try:
        page.goto(url,wait_until='domcontentloaded')
        root=page.locator('#aeris-guide' if fb else '#aGuide')
        caption=root.locator('p' if fb else '#tourCaption')
        if fb:expect(caption).to_be_visible()
        else:expect(caption).to_be_hidden()
        expect(caption).to_contain_text('Gokul')
        if journey:
            full_tour(page,root,caption,fb)
            assert not errors,errors
            return
        assert caption.text_content().startswith('Hi, I’m Aeris, your guide.')
        assert 'Thanjavur' not in caption.text_content()
        if blocked:
            expect(root.get_by_text('Sound on',exact=True)).not_to_be_visible()
            expect(root.locator('#audio' if fb else '#tourMute')).to_be_hidden()
            if '--retry' in sys.argv:
                page.keyboard.press('Tab')
                page.wait_for_function('window.welcomePlayer?.currentTime>0.2')
                if not fb:root.locator('#aToggle').click()
                expect(root.get_by_text('Mute',exact=True)).to_be_visible()
                print('PASS audio recovery',url,flush=True)
                return
        expect(caption).to_contain_text('Control Windows' if fb else 'Gokul built me',timeout=38000)
        if not fb:
            root.locator('#aToggle').click()
            if blocked:root.locator('#aToggle').click()
        if (live or '--audio' in sys.argv) and not blocked:
            expect(root.get_by_text('Mute',exact=True)).to_be_visible()
        print('Auto advance',fb,width,caption.inner_text()[:45].encode('ascii','replace'),flush=True)
        root.get_by_role('button',name='Pause',exact=True).click()
        if fb:root.get_by_role('button',name='End tour',exact=True).click()
        else:
            root.locator('#aToggle').click()
            page.locator('#tourEnd').click()
        cards=page.locator('#projects [data-pcat]' if fb else 'article.project')
        assert cards.count()==(7 if fb else 9)
        for c in cards.all():
            name=c.locator('h3').inner_text()
            if fb:assert len(c.locator('.project-evidence').inner_text())>30
            else:
                label=c.locator('.measurement').inner_text()
                assert label and page.evaluate("id=>JSON.parse(document.getElementById('data').textContent)[id].measured",c.get_attribute('id')).startswith(label)
            c.locator('button[data-modal]' if fb else '.actions button').evaluate("b=>b.click()")
            modal=page.locator('#proj-modal' if fb else 'dialog[open]').first
            expect(modal).to_be_visible()
            if 'AERIS' in name.upper():
                text=modal.inner_text()
                assert '213' in text and 'Windows' in text and 'receipt' not in text.lower(),text[:500]
            page.locator('#proj-modal-close' if fb else '#close').evaluate("b=>b.click()")
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        assert not errors,errors
        print('PASS',url,width,flush=True)
    finally:
        if errors:print(errors[:3],flush=True)
        page.close()
with sync_playwright() as p:
    browser=p.chromium.launch(channel='chrome',headless=True,args=['--autoplay-policy=no-user-gesture-required','--mute-audio'])
    errors=[]
    for w in ([390] if journey or '--retry' in sys.argv else [390,1280]):
        for fb in (False,True):
            try:check(browser,fb,w)
            except Exception as e:errors.append((w,fb,str(e)[:450]))
    browser.close()
    if errors:raise AssertionError(errors)

