from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
import sys,tempfile
base=Path(__file__).resolve().parent
url='https://gokul-portfolio-2026.s3.eu-north-1.amazonaws.com/index.html'
def check(browser,touch,contrast):
    page=browser.new_page(has_touch=touch,forced_colors='active' if contrast else 'none',reduced_motion='reduce')
    def route(r):
        u=urlsplit(r.request.url)
        if u.hostname!=urlsplit(url).hostname or u.path.endswith('aeris-counts.js'):return r.abort()
        if '--live' in sys.argv:return r.continue_()
        f=base/u.path.strip('/')
        if not f.is_file():f=base.parents[1]/'Portfolio-Studio'/u.path.strip('/')
        if f.is_file():return r.fulfill(path=f)
        r.abort()
    page.route('**/*',route)
    page.goto(url,wait_until='domcontentloaded',timeout=40000)
    def cursor(selector):
        return page.locator(selector).first.evaluate('e=>getComputedStyle(e).cursor')
    if touch or contrast:
        assert not any('data:image' in cursor(s) for s in ['body','#find','.osOrb'])
        print('PASS fallback',touch,contrast)
    else:
        cursors=[cursor(s) for s in ['body','#find','.osOrb']]
        page.locator('#find').click()
        cursors.append(cursor('#content input'))
        assert cursor('#projectMatches button')==cursors[1]
        assert len(set(cursors))==4 and all('data:image/png' in c for c in cursors),str(cursors)[:120]
        images=page.evaluate("""async cursors=>{
           const previews=document.createElement('div')
           const dialog=document.querySelector('dialog[open]')
           dialog.append(previews)
           previews.style='display:flex;align-items:center;gap:15px;background:#111;padding:10px;width:230px'
           return Promise.all(cursors.map(async css=>{
             const i=new Image()
             i.src=css.split('"')[1];previews.append(i)
             await i.decode()
             return i.naturalWidth
           }))
        }""",cursors)
        assert images==[33,41,45,27],images
        page.locator('dialog[open]>div').last.screenshot(path=str(Path(tempfile.gettempdir())/'aeris-cursor-check.png'))
        for size,cursor_css in zip(images,cursors):
            assert f') {size//2} {size//2},' in cursor_css, cursor_css[-45:]
        print('PASS 4 cursor types and orb image decoding')
    page.close()
with sync_playwright() as p:
    with p.chromium.launch(channel='chrome',args=['--mute-audio']) as b:
        for touch,contrast in [(False,False),(True,False),(False,True)]:check(b,touch,contrast)
