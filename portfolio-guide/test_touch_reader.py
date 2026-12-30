"""Exercise the reader in touch-enabled Chrome and WebKit. Avoid visitor metrics."""
from pathlib import Path
from urllib.parse import urlsplit
import sys
from playwright.sync_api import sync_playwright, expect

root = Path(__file__).resolve().parent

def check(browser, fb, width, height):
    host = 'gokul-portfolio-8a8b.web.app' if fb else 'gokul-portfolio-2026.s3.eu-north-1.amazonaws.com'
    page = browser.new_page(viewport=dict(width=width,height=height),has_touch=True,is_mobile=True)
    page.set_default_timeout(7500)
    page.set_default_navigation_timeout(30000)
    def route(r):
        u=urlsplit(r.request.url)
        if u.hostname!=host or u.path.endswith('aeris-counts.js'):
            return r.abort()
        if '--live' in sys.argv:
            return r.continue_()
        path=u.path.strip('/') or 'index.html'
        f=(root/'firebase/public' if fb else root)/path
        if not f.is_file():f=root.parents[1]/'Portfolio-Studio'/path
        if f.is_file():return r.fulfill(path=f)
        r.abort()
    page.context.route('**/*',route)
    try:
        page.goto('https://'+host+'/index.html',wait_until='domcontentloaded')
        if fb:
            page.locator('#hamburger').tap()
        entry=page.locator('#mobileMenu a[data-cv]' if fb else 'a[data-cv]:visible').first
        entry.tap()
        menu=page.locator('#cvMenu')
        expect(menu).to_be_visible()
        assert menu.evaluate("e=>getComputedStyle(e).animationName")=='cvDrop'
        assert menu.evaluate('e=>e.offsetLeft>=0 && e.offsetLeft+e.offsetWidth<=innerWidth && e.offsetTop>=0 && e.offsetTop+e.offsetHeight<=innerHeight')
        page.touchscreen.tap(5,5)
        expect(menu).to_be_hidden()
        entry.tap()
        link=menu.locator('a').first
        expect(link).to_have_attribute('target','_blank')
        expect(link).to_have_attribute('rel','noopener')
        original=page.url
        with page.context.expect_event('request',predicate=lambda r:r.is_navigation_request() and r.url=='https://'+host+'/assets/resume.pdf',timeout=10000):
            link.tap()
        expect(menu).to_be_hidden()
        expect(page.locator('#cvReader')).to_have_count(0)
        assert page.url==original
        print('PASS',browser.browser_type.name,host,width,height,flush=True)
    finally:
        page.close()

with sync_playwright() as p:
    failures=[]
    for engine in (p.chromium,p.webkit):
        with engine.launch(**(dict(channel='chrome',args=['--mute-audio']) if engine==p.chromium else {})) as browser:
            for w,h in ((320,568),(844,390)):
                for fb in (False,True):
                    try: check(browser,fb,w,h)
                    except Exception as e:
                        import traceback
                        failures.append((engine.name,w,fb,traceback.extract_tb(e.__traceback__)[1].line,str(e)[:240]))
                        print(failures[-1],flush=True)
    assert not failures,failures
