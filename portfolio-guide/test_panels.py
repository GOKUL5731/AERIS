from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
import sys,tempfile,json
base=Path(__file__).resolve().parent
url='https://gokul-portfolio-2026.s3.eu-north-1.amazonaws.com/index.html'
live='--live' in sys.argv
def check(browser,w,h):
    page=browser.new_page(viewport=dict(width=w,height=h),reduced_motion='reduce',has_touch=w<600)
    page.set_default_timeout(4500)
    errors=[]
    page.add_init_script("""const play=HTMLMediaElement.prototype.play
        HTMLMediaElement.prototype.play=function(){
            if(this.src.includes('/narration-v3/'))window.caseAudio=this
            return play.call(this)
        }""")
    page.on('pageerror',lambda e:errors.append(str(e)))
    def route(r):
        u=urlsplit(r.request.url)
        if u.hostname!=urlsplit(url).hostname or u.path.endswith('aeris-counts.js'):return r.abort()
        if live:return r.continue_()
        path=u.path.strip('/') or 'index.html'
        f=base/path
        if not f.is_file():f=base.parents[1]/'Portfolio-Studio'/path
        if f.is_file():return r.fulfill(path=f)
        r.abort()
    page.route('**/*',route)
    try:
        page.goto(url,wait_until='domcontentloaded',timeout=30000)
        data=json.loads(page.locator('#data').text_content())
        page.locator('#find').click()
        results=page.locator('#projectMatches')
        field=page.locator('#content input')
        dialog=page.locator('dialog:has(#content)')
        content=page.locator('#content')
        def capture(name):
            page.wait_for_timeout(260)
            dialog.screenshot(path=str(Path(tempfile.gettempdir())/f'panel-{name}-{w}.png'))
        expect(results.locator('button')).to_have_count(9)
        capture('search')
        top=field.bounding_box()['y']
        assert results.evaluate("e=>getComputedStyle(e).scrollbarWidth==='none' && e.scrollWidth<=e.clientWidth+1")
        field.fill('qqq999xyz')
        expect(results).to_contain_text('No matches')
        assert abs(field.bounding_box()['y']-top)<2
        field.fill('python')
        assert 0<results.locator('button').count()<9
        field.fill('')
        page.keyboard.press('ArrowUp')
        expect(results.locator('button').last).to_be_focused()
        page.keyboard.press('Enter')
        expect(page.locator('#dialogtitle')).to_have_text('Click2Fix')
        page.keyboard.press('Escape')
        for key,d in data.items():
            page.keyboard.press('Control+k')
            results.locator('button').filter(has_text=d['title']).first.click()
            expect(page.locator('#dialogtitle')).to_have_text(d['title'])
            if key in ['aios-x','aeris','acos','meeting-memory']:capture(key)
            assert content.evaluate("e=>e.scrollWidth<=e.clientWidth+1 && getComputedStyle(e).scrollbarWidth==='none'"),key
            assert dialog.evaluate("e=>e.scrollHeight<=e.clientHeight+1"),key
            expect(content.locator('.stack span')).to_have_text(d['tech'])
            expect(content.locator('.caseOverview')).to_be_visible()
            expect(content.locator('.caseOverview')).to_contain_text(d['idea'])
            expect(content.locator('.caseEvaluation')).to_be_hidden()
            content.locator('#projectTab1').click()
            expect(content.locator('.caseEvaluation')).to_be_visible()
            expect(content.locator('.caseEvaluation')).to_contain_text(d['detail'])
            page.keyboard.press('ArrowLeft')
            expect(content.locator('.caseOverview')).to_be_visible()
            expect(content.locator('.hearProject')).to_be_visible()
            if key=='aios-x' or w==1536:
                content.locator('.hearProject').click()
                expect(dialog.locator('#tourTray')).to_be_visible()
                expect(dialog.locator('#tourPlay')).to_be_in_viewport()
                page.wait_for_function('key=>window.caseAudio?.src.endsWith("/"+key+".mp3") && caseAudio.currentTime>0.1 && !caseAudio.paused',arg=key,timeout=15000)
            assert content.locator('li').count()==len([x for x in d['highlights'] if x!=d['measured']])
            links=content.locator('.actions a')
            expect(links.first).to_have_attribute('href',d['github'])
            links.last.scroll_into_view_if_needed()
            expect(links.last).to_be_in_viewport()
            expect(page.locator('#close')).to_be_in_viewport()
            page.locator('#close').click()
            expect(dialog).to_be_hidden()
            assert page.evaluate('!window.caseAudio || caseAudio.paused')
        # Ctrl+K replaces content inside the same open dialog.
        for pause in (False, True):
            page.keyboard.press('Control+k')
            results.locator('button').filter(has_text='AIOS X').click()
            content.locator('.hearProject').click()
            page.wait_for_function('window.caseAudio?.currentTime>0.1 && !caseAudio.paused',timeout=15000)
            if pause:
                dialog.locator('#tourPlay').click()
                assert page.evaluate('caseAudio.paused')
            page.keyboard.press('Control+k')
            expect(field).to_be_visible()
            assert page.evaluate('caseAudio.paused'), 'Previous project still playing during search'
            expect(dialog.locator('#tourTray')).to_have_count(0)
            results.locator('button').filter(has_text='BioKey').click()
            expect(page.locator('#dialogtitle')).to_have_text('BioKey')
            expect(dialog.locator('#tourTray')).to_have_count(0)
            assert page.evaluate('caseAudio.paused')
            content.locator('.hearProject').click()
            page.wait_for_function('caseAudio.src.endsWith("/biokey.mp3") && caseAudio.currentTime>0.1 && !caseAudio.paused',timeout=15000)
            page.keyboard.press('Escape')
            expect(dialog).to_be_hidden()
            page.wait_for_function('caseAudio.paused && !document.querySelector("dialog #tourTray")')
        assert not errors,errors
        print('PASS',w,h,'search, filters, keys, 9 details, links, overflow, close, active and paused switches,',9 if w==1536 else 2,'narrated projects',flush=True)
    finally:page.close()
with sync_playwright() as p:
    with p.chromium.launch(channel='chrome',args=['--mute-audio']) as b:
        for size in [(1536,864),(390,780),(320,568),(844,390)]:
            check(b,*size)
