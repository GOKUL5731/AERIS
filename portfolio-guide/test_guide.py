from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect
import sys
base=Path(__file__).resolve().parent
studio=base.parents[1]/"Portfolio-Studio"
live="--live" in sys.argv
def check(browser,fb,width):
    url="https://gokul-portfolio-8a8b.web.app/" if fb else "https://gokul-portfolio-2026.s3.eu-north-1.amazonaws.com/index.html"
    page=browser.new_page(viewport={"width":width,"height":820}, reduced_motion="reduce" if width<600 else "no-preference")
    page.set_default_timeout(12000)
    page.on("console",lambda msg:print(msg.text[:180],flush=True) if msg.type=="error" and "ERR_FAILED" not in msg.text else None)
    page.on("response",lambda r:print(r.status,r.url,r.headers.get('etag'),flush=True) if r.url.endswith('.js') else None)
    errors=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    def serve(route):
        u=urlsplit(route.request.url)
        if u.hostname!=urlsplit(url).hostname:return route.abort()
        path=u.path.strip("/") or "index.html"
        if live:return route.continue_()
        file=base/"firebase/public"/path if fb else base/path
        if not file.is_file():file=studio/path
        if not file.is_file():return route.abort()
        route.fulfill(path=file)
    page.route("**/*",serve)
    page.goto(url,wait_until='domcontentloaded')
    root=page.locator("#aeris-guide" if fb else "#aGuide")
    def click(label):root.get_by_role("button",name=label,exact=True).click()
    def ask(text):
        field=root.locator('input')
        field.fill(text);field.press('Enter')
    reply=root.locator("p" if fb else "#aReply")
    try:
        page.wait_for_function("() => document.querySelector('#aToggle')?.onclick || document.querySelector('#aeris-guide')?.shadowRoot")
        root.locator('#toggle' if fb else '#aToggle').click()
        click('Auto tour')
        if width==390 and not live:expect(reply).to_have_text(__import__('re').compile('^2 '),timeout=13000)
        click('Pause');click('Resume');click('Next →');click('End tour')
        if not fb:root.locator('#aToggle').click()
        ask('Show systems projects')
        click('Browse results')
        initial=reply.inner_text()
        ask('next')
        assert initial!=reply.inner_text()
        ask('open details')
        expect(page.locator('#proj-modal' if fb else 'dialog[open]')).to_be_visible()
        page.locator('#proj-modal-close' if fb else '#close').click()
        ask('show education')
        expect(page.locator('[data-tab=education].active' if fb else '.careerTabs button').last).to_be_visible()
        ask('contact')
        expect(root.get_by_text('LinkedIn',exact=True)).to_be_visible()
        ask('show skills')
        expect(reply).to_contain_text('Python')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        assert not errors,errors
        print('PASS',url,width,flush=True)
    finally:
        if errors:print(errors[:3])
        page.close()
with sync_playwright() as p:
    browser=p.chromium.launch(channel="chrome",headless=True)
    for width in (1280,390):
        for fb in (False,True):check(browser,fb,width)
    browser.close()
