from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
import sys,tempfile
base=Path(__file__).resolve().parent
live='--live' in sys.argv
def check(browser,fb,width):
    url='https://gokul-portfolio-8a8b.web.app/' if fb else 'https://gokul-portfolio-2026.s3.eu-north-1.amazonaws.com/index.html'
    page=browser.new_page(viewport={'width':width,'height':820},device_scale_factor=min(1,800/width),reduced_motion='reduce')
    page.set_default_timeout(6500)
    page.set_default_navigation_timeout(30000)
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.add_init_script("""window.playCalls=[]
        const play=HTMLMediaElement.prototype.play
        HTMLMediaElement.prototype.play=function(){
            window.lastPlayer=this
            playCalls.push(this.src)
            return play.call(this)
        }""")
    def route(r):
        u=urlsplit(r.request.url)
        if u.hostname!=urlsplit(url).hostname or u.path.endswith('aeris-counts.js'):return r.abort()
        if live:return r.continue_()
        path=u.path.strip('/') or 'index.html'
        f=(base/'firebase/public' if fb else base)/path
        if not f.is_file():f=base.parents[1]/'Portfolio-Studio'/path
        if f.is_file():return r.fulfill(path=f)
        r.abort()
    page.context.route('**/*',route)
    try:
        page.goto(url,wait_until='domcontentloaded')
        reader=page.locator('#cvReader')
        page.wait_for_function('window.lastPlayer?.currentTime > 0.15 && !lastPlayer.paused')
        expect(reader).to_have_count(0)
        if fb and width<600 and not page.locator('#nav-resume-btn').is_visible():page.locator('#hamburger').click()
        entry=page.locator('a[data-cv]:visible').first
        menu=page.locator('#cvMenu')
        entry.click()
        expect(menu).to_be_visible()
        assert page.evaluate('lastPlayer.paused'), 'tour still playing behind menu'
        at=page.evaluate('lastPlayer.currentTime')
        page.wait_for_timeout(300)
        assert page.evaluate('lastPlayer.currentTime')==at, 'tour advanced behind menu'
        expect(reader).to_be_hidden()
        assert menu.evaluate("e=>getComputedStyle(e).animationName")=='none'
        expect(menu.locator('a')).to_have_text(['Open Resume','Download Resume'])
        page.keyboard.press('ArrowDown')
        expect(menu.locator('a[download]')).to_be_focused()
        page.keyboard.press('Escape')
        expect(menu).to_be_hidden()
        expect(entry).to_be_focused()
        entry.press('ArrowUp')
        with page.expect_download() as direct:
            page.keyboard.press('Enter')
        expect(menu).to_be_hidden()
        expect(reader).to_have_count(0)
        if fb and not entry.count():page.locator('#hamburger').click()
        entry.click()
        pdf=(base/'firebase/public' if fb else base.parents[1]/'Portfolio-Studio')/'assets/resume.pdf'
        assert direct.value.path().read_bytes()==pdf.read_bytes()
        def new_pdf(action):
            original=page.url
            with page.context.expect_page(timeout=12000) as tab:
                action()
            child=tab.value
            try:
                expect(child).to_have_url('https://'+urlsplit(url).hostname+'/assets/resume.pdf',timeout=12000)
                assert child.evaluate('window.opener===null')
                assert page.url==original
                expect(menu).to_be_hidden()
                expect(reader).to_have_count(0)
            finally:child.close()
        new_pdf(menu.locator('a').first.click)
        if fb:
            input=page.locator('#aeris-guide input')
        else:
            page.locator('#aToggle').click()
            if not page.locator('#aInput').is_visible():page.locator('#askHost').click()
            input=page.locator('#aInput')
        input.fill('Can I see your résumé?' if width<600 else 'Show me the resume')
        new_pdf(lambda:input.press('Enter'))
        expect(input).to_have_value('',timeout=1000)
        input.fill("How do I get the CV?")
        input.press('Enter')
        options=page.locator('#aeris-guide nav' if fb else '#aChoices')
        new_pdf(options.get_by_role('button',name='Open Resume',exact=True).click)
        with page.expect_download() as guided:
            options.get_by_role('button',name='Download Resume',exact=True).click()
        assert guided.value.path().read_bytes()==pdf.read_bytes()
        # Record each requested link without saving additional files or opening extra tabs.
        page.evaluate("""() => {
            window.pdfActions=[]
            window.addEventListener('click',e=>{
                const link=e.target.closest('a[href="assets/resume.pdf"]')
                if(!link)return
                e.preventDefault()
                pdfActions.push(link.hasAttribute('download')?'download':'open')
            },true)
        }""")
        cases=[
            ("Please don't open the resume",[]),
            ("Do not download his CV",[]),
            ("Where is the resume?",[]),
            ("How can I download the resume?",[]),
            ("I can't open your resume",[]),
            ("The CV download failed",[]),
            ("Don't open or download the resume",[]),
            ("Open or download the resume?",[]),
            ("Open the resume without downloading it",['open']),
            ("Show the CV, don't download it",['open']),
            ("Don't open the resume, just download it",['download']),
            ("Save a copy of Gokul’s curriculum vitae",['download']),
            ("Download the resume without opening a tab",['download']),
            ("Can you open my résumé in a new tab?",['open']),
        ]
        mismatches=[]
        for prompt,wanted in cases:
            input.fill(prompt)
            input.press('Enter')
            actual=page.evaluate('pdfActions.splice(0)')
            if actual!=wanted:mismatches.append((prompt,wanted,actual))
        assert not mismatches,mismatches
        page.evaluate('playCalls.length=0')
        input.fill('Could you resume the tour please?' if width==390 else 'Please resume playback')
        input.press('Enter')
        expect(reader).to_be_hidden()
        page.wait_for_function('playCalls.some(url=>url.includes(".mp3"))',timeout=2500)
        if live:
            page.wait_for_function('!lastPlayer.paused && lastPlayer.currentTime>0.1 && lastPlayer.readyState>=2')
        assert not errors,errors
        print('PASS',url,width,'menu, pause, download, new PDF tab, playback, guidance buttons,',len(cases),'intent checks',flush=True)
    finally:page.close()
with sync_playwright() as p:
    b=p.chromium.launch(channel='chrome',headless=True,args=['--mute-audio','--autoplay-policy=no-user-gesture-required'])
    failures=[]
    for w in [390,1280]:
        for fb in [False,True]:
            try:check(b,fb,w)
            except Exception as err:
                import traceback
                traceback.print_exc()
                failures.append((w,fb,str(err)[:310]))
    b.close()
    assert not failures,failures
