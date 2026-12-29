"""Exercise real local TTS output and the browser playback hook with no microphone."""
from pathlib import Path
import io,sys,tempfile,wave,subprocess
import numpy as np
from playwright.sync_api import sync_playwright,expect

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from backend.live_voice import Speech,render

def wav(data,rate):
    out=io.BytesIO()
    with wave.open(out,"wb") as stream:
        stream.setparams((1,2,rate,0,"NONE","NONE"))
        stream.writeframes(data.astype("<i2").tobytes())
    return out.getvalue()

def check():
    with tempfile.TemporaryDirectory() as tmp,sync_playwright() as pw:
        bundle=Path(tmp)/"motion.js"
        frontend=root/'frontend'
        subprocess.run([str(frontend/'node_modules/.bin/esbuild.cmd'),'test-speech-motion.tsx',
            '--bundle','--outfile='+str(bundle)],cwd=frontend,check=True)
        browser=pw.chromium.launch(channel='msedge',args=['--mute-audio'])
        page=browser.new_page()
        rate=24000
        tone=(np.sin(np.arange(rate*5)*2*np.pi*330/rate)*5600)
        audio={'long':wav(tone,rate),'short':wav(tone[:rate],rate),'quiet':wav(np.zeros(rate),rate)}
        def route(r):
            if r.request.url.endswith('/api/presence/speech'):
                return r.fulfill(body=audio[r.request.post_data_json['text']],content_type='audio/wav')
            r.fulfill(body='<div id="test"></div>',content_type='text/html')
        page.route('**/*',route)
        page.goto('http://localhost/')
        page.add_script_tag(path=bundle)
        page.wait_for_function('!!window.readMotion')
        for who in ['woman','man']:
            for language,text in [('english','Shall we open your browser now?'),('auto','வணக்கம், எப்படி இருக்கீங்க?'),('tanglish','Vanakkam, Chrome open pannalama?')]:
                raw,engine=render(Speech(person=who,text=text,language=language),False)
                with wave.open(io.BytesIO(raw)) as f:
                    hz=f.getframerate()
                    samples=np.frombuffer(f.readframes(f.getnframes()),dtype='<i2')
                result=page.evaluate("""([pcm,hz])=>{
                    const motion=window.speechMotion(Float32Array.from(pcm,x=>x/32768),hz)
                    const frames=Array.from({length:Math.floor(pcm.length/hz*100)},(_,i)=>motion(i/100))
                    const active=frames.filter(f=>f.jaw>.15)
                    return [active.length,Math.max(...active.map(v=>v.round)),frames.at(-1).jaw,
                        frames.every(f=>f.jaw>=0&&f.jaw<=1&&f.round>=0&&f.round<=1)]
                }""",[samples.tolist(),hz])
                assert result[0]>20 and result[1]>.1 and result[2]==0 and result[3],result
                print(who,language,engine,result,flush=True)
        def click(label):page.get_by_role('button',name=label,exact=True).click()
        for command in ['start','replace']:
            click(command)
            expect(page.locator('output')).to_have_text('Speaking')
            page.wait_for_function('window.readMotion().every(v=>v>.1)')
        click('stop')
        expect(page.locator('output')).to_have_text('Ready')
        assert page.evaluate('window.readMotion()')==[0,0]
        click('silence')
        expect(page.locator('output')).to_have_text('Speaking')
        page.wait_for_timeout(300)
        assert page.evaluate('window.readMotion()')==[0,0]
        expect(page.locator('output')).to_have_text('Ready')
        print('PASS playback replacement, interruption, silence and natural end')
        browser.close()
if __name__=='__main__':check()
