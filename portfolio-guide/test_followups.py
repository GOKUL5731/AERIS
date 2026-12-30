"""Exercise visitor-facing commands from the real form, with analytics blocked."""
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
import re,sys
base=Path(__file__).resolve().parent
live='--live' in sys.argv
def run(browser,fb,width):
    url='https://gokul-portfolio-8a8b.web.app/' if fb else 'https://gokul-portfolio-2026.s3.eu-north-1.amazonaws.com/index.html'
    page=browser.new_page(viewport={'width':width,'height':820},reduced_motion='reduce')
    page.set_default_timeout(6000)
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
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
    page.add_init_script("HTMLMediaElement.prototype.play=()=>Promise.reject(new DOMException('blocked','NotAllowedError'))")
    page.goto(url,wait_until='domcontentloaded')
    root=page.locator('#aeris-guide' if fb else '#aGuide')
    field=root.locator('input')
    answer=root.locator('p' if fb else '#aReply')
    def ask(text):
        if not field.is_visible() and not fb:
            if page.locator('#askHost').is_visible():page.locator('#askHost').click()
            else:
                page.locator('#aToggle').click()
                if not field.is_visible():
                    if not page.locator('#askHost').is_visible():page.locator('#aToggle').click()
                    page.locator('#askHost').click()
        field.fill(text)
        field.press('Enter')
    try:
        expect(root.locator('p' if fb else '#tourCaption')).to_contain_text('your guide')
        expect(root.get_by_text('Sound on',exact=True)).not_to_be_visible()
        ask('Aeris, show me the systems projects')
        selected=page.locator('[data-pf="systems"].active' if fb else '[data-filter="systems"][aria-pressed="true"]')
        expect(selected).to_have_count(1,timeout=2400)
        names=page.locator('#projects [data-pcat]:visible h3' if fb else 'article.project:visible h3').all_text_contents()
        names=[n.split(' — ')[0] for n in names]
        assert len(names)>=2,names
        for command,n in [('show the second result',1),('go back one project',0),('next project',1),('what are its results?',1)]:
            ask(command)
            expect(answer).to_contain_text(names[n],ignore_case=True,timeout=2400)
            expect(selected).to_have_count(1)
        ask('open its case study')
        expect(page.locator('.modal-proj-title' if fb else '#dialogtitle')).to_contain_text(names[1],ignore_case=True)
        page.locator('#proj-modal-close' if fb else '#close').click()
        ask('show the 90th project')
        expect(answer).to_contain_text(str(len(names)))
        ask('show the last project')
        expect(answer).to_contain_text(names[-1],ignore_case=True)
        ask('show me Aeris')
        expect(answer).to_contain_text('213')
        ask('Aeris, what about AnalyticsQL?')
        expect(answer).to_contain_text('1,145')
        ask('What was it built with?')
        expect(answer).to_contain_text('PyQt6',timeout=1800)
        ask('Compare AnalyticsQL')
        expect(answer).to_contain_text('Which other project')
        root.get_by_role('button',name='AERIS',exact=True).last.click()
        expect(answer).to_contain_text('Windows')
        expect(answer).to_contain_text('SQL')
        ask('Compare Aeris and AnalyticsQL')
        for word in ['Windows','SQL','AERIS','AnalyticsQL']:
            expect(answer).to_contain_text(word,ignore_case=True,timeout=1800)
        ask('Compare their benchmark results')
        for word in ['213','1,145']:
            expect(answer).to_contain_text(word,timeout=1800)
        ask('Which projects use SQLite?')
        expect(answer).to_contain_text('AnalyticsQL')
        expect(answer).not_to_contain_text('AERIS')
        projects=page.evaluate("PROJECT_DATA" if fb else "JSON.parse(document.getElementById('data').textContent)")
        for key,record in projects.items():
            if fb:
                tags=page.locator(f'[data-pcat][data-modal="{key}"] :is(.pc-stack,.fp-stack) span').all_text_contents()
                assert tags==record['tech'],(key,tags,record['tech'])
            ask('Which technologies power '+record['title']+'?')
            for word in [record['title'],*record['tech']]:
                expect(answer).to_contain_text(word,timeout=1800)
            ask('Show its metrics')
            expect(answer).to_contain_text(record.get('metric') or record['measured'],timeout=1800)
        if fb and not live:
            requests=[]
            def respond(r):
                if r.request.method=='POST':requests.append(r.request.post_data_json)
                r.fulfill(json={'reply':'Test answer for the public question.'},headers={'Access-Control-Allow-Origin':url.rstrip('/'),'Access-Control-Allow-Headers':'Content-Type'})
            page.route('**/portfolio/ask',respond)
            ask('Why would I use Nexora OS?')
            expect(answer).to_contain_text('Test answer',timeout=3000)
            assert requests[-1]['last']=='Nexora OS',requests
            ask('open AnalyticsQL')
            assert len(requests)==1
        assert not errors,errors
        print('PASS',url,width,names,flush=True)
    finally:page.close()
with sync_playwright() as pw:
    b=pw.chromium.launch(channel='chrome',headless=True,args=['--mute-audio'])
    failures=[]
    for w in ([390] if '--baseline' in sys.argv else [390,1280]):
        for fb in (False,True):
            try:run(b,fb,w)
            except Exception as e:failures.append((w,fb,str(e)[:320]))
    b.close()
    if failures:raise AssertionError(failures)

