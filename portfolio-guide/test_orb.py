"""Tour captions follow real media state, without counting visits."""
from pathlib import Path
from urllib.parse import urlsplit
import sys
from playwright.sync_api import sync_playwright,expect
base=Path(__file__).resolve().parent
live='--live' in sys.argv
url='https://gokul-portfolio-2026.s3.eu-north-1.amazonaws.com/index.html'
def route(r):
    u=urlsplit(r.request.url)
    if u.hostname!=urlsplit(url).hostname or u.path.endswith('aeris-counts.js'):return r.abort()
    if live:return r.continue_()
    f=base/u.path.strip('/')
    if not f.is_file():f=base.parents[1]/'Portfolio-Studio'/u.path.strip('/')
    if f.is_file() and f.suffix=='.mp3' and 'range' in r.request.headers:
        data=f.read_bytes()
        start=int(r.request.headers['range'].split('=')[1].split('-')[0])
        return r.fulfill(status=206,body=data[start:],content_type='audio/mpeg',headers={
            'Accept-Ranges':'bytes','Content-Range':f'bytes {start}-{len(data)-1}/{len(data)}'})
    if f.is_file():return r.fulfill(path=f)
    r.abort()
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel='chrome',headless=True,args=['--mute-audio','--autoplay-policy=no-user-gesture-required'])
    page=browser.new_page(reduced_motion='reduce')
    page.route('**/*',route)
    page.add_init_script("""const original=HTMLMediaElement.prototype.play
    HTMLMediaElement.prototype.play=function(){
        if(this.src.includes('/narration-v3/'))window.tourPlayer=this
        return original.call(this)
    }""")
    page.goto(url,wait_until='domcontentloaded')
    orb=page.locator('#aToggle')
    cue=page.locator('#aLiveCaption')
    tray=page.locator('#tourTray')
    expect(cue).to_be_visible(timeout=12000)
    expect(tray).to_be_hidden()
    page.evaluate("tourPlayer.playbackRate=0.5")
    for at,words in [(1.88,'your guide'),(2.5,'Gokul studies'),(5.35,'He builds'),
                     (7.9,'search meetings'),(10.9,'Let’s start'),(5.5,'He builds')]:
        page.evaluate("at=>{tourPlayer.currentTime=at}",at)
        expect(cue).to_be_visible()
        expect(cue).to_contain_text(words,timeout=1000)
    page.evaluate("tourPlayer.playbackRate=1")
    for w,h in [(320,568),(375,667),(390,844),(844,390),(1280,720),(1920,1080)]:
        page.set_viewport_size(dict(width=w,height=h))
        page.wait_for_timeout(90)
        assert page.evaluate("""()=>{
          const panel=document.querySelector('#aGuide').getBoundingClientRect()
          return panel.left>=0 && panel.right<=innerWidth && panel.bottom<=innerHeight &&
           ['.titleblock h1','.worklink'].every(s=>{
             const r=document.querySelector(s).getBoundingClientRect()
             return panel.top>=r.bottom || panel.left>=r.right || panel.right<=r.left
           })
        }"""),(w,h)
    orb.click()
    page.locator('#tourMute').click()
    expect(cue).to_be_hidden()
    expect(tray).to_be_hidden()
    orb.click()
    page.locator('#tourMute').click()
    expect(cue).to_be_visible()
    orb.click()
    page.locator('#tourPlay').click()
    expect(cue).to_be_hidden()
    expect(tray).to_be_hidden()
    orb.click()
    page.locator('#tourPlay').click()
    expect(cue).to_be_visible()
    page.evaluate("tourPlayer.currentTime=tourPlayer.duration-.1")
    page.wait_for_function('tourPlayer.ended',polling=25)
    assert cue.is_hidden()
    expect(cue).to_be_visible(timeout=9000)
    orb.click()
    page.locator('#tourEnd').click()
    expect(tray).to_be_hidden()
    expect(cue).to_be_hidden()
    expect(orb).to_be_visible()
    orb.click()
    expect(page.locator('#aInput')).to_be_visible()
    print('PASS 6 layouts, captions, seek, mute, pause, resume, chapter end, next clip, stop, chat')
    browser.close()
