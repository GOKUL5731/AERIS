"""Touch navigation in mobile browser engines. Playback is stubbed to isolate layout."""
from pathlib import Path
from urllib.parse import urlsplit
import sys, json
from playwright.sync_api import sync_playwright, expect
base=Path(__file__).resolve().parent
url='https://gokul-portfolio-2026.s3.eu-north-1.amazonaws.com/index.html'
def check(browser):
    page=browser.new_page(viewport=dict(width=375,height=667),is_mobile=True,has_touch=True)
    page.set_default_timeout(5000)
    page.add_init_script("""HTMLMediaElement.prototype.play=async function(){window.audioRequest=this.src}""")
    def route(r):
        u=urlsplit(r.request.url)
        if u.hostname!=urlsplit(url).hostname or u.path.endswith('aeris-counts.js'):return r.abort()
        if '--live' in sys.argv:return r.continue_()
        f=base/u.path.strip('/')
        if not f.is_file():f=base.parents[1]/'Portfolio-Studio'/u.path.strip('/')
        if f.is_file():return r.fulfill(path=f)
        r.abort()
    page.route('**/*',route)
    page.goto(url,wait_until='domcontentloaded',timeout=30000)
    data=json.loads(page.locator('#data').text_content())
    field=page.locator('#content input')
    rows=page.locator('#projectMatches button')
    content=page.locator('#content')
    close=page.locator('#close')
    for w,h in [(375,667),(667,320),(320,480)]:
        page.set_viewport_size(dict(width=w,height=h))
        for key,d in data.items():
            page.locator('#find').tap()
            expect(field).to_be_in_viewport()
            expect(rows).to_have_count(len(data))
            rows.filter(has_text=d['title']).first.tap()
            expect(page.locator('#dialogtitle')).to_have_text(d['title'])
            assert content.evaluate('e=>e.scrollTop<2 && e.scrollWidth<=e.clientWidth+1'),key
            content.locator('#projectTab1').tap()
            expect(content.locator('.caseEvaluation')).to_be_visible()
            expect(content.locator('.caseEvaluation')).to_contain_text(d['detail'])
            content.locator('#projectTab0').tap()
            expect(content.locator('.caseOverview')).to_be_visible()
            content.locator('.hearProject').tap()
            expect(page.locator('dialog #tourPlay')).to_be_in_viewport()
            assert page.evaluate('window.audioRequest').endswith('/'+key+'.mp3'),key
            link=content.locator('.actions a').last
            link.scroll_into_view_if_needed()
            expect(link).to_be_in_viewport()
            assert link.evaluate("""a=>{
                const r=a.getBoundingClientRect()
                return a.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))
            }"""),(w,key,'link covered')
            close.tap()
            expect(content).to_be_hidden()
        print('PASS',browser.browser_type.name,w,h,len(data),'cards via touch')
    page.close()

with sync_playwright() as p:
    for engine in [p.webkit,p.chromium]:
        with engine.launch(**({'channel':'chrome'} if engine==p.chromium else {})) as browser:check(browser)
