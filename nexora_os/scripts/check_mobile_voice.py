"""Browser exercise of the paired companion with synthetic sound and a mock PC."""
from pathlib import Path
from playwright.sync_api import sync_playwright
root=Path(__file__).resolve().parents[1]/'cloud/companion'
html=(root/'mobile.html').read_text(encoding='utf-8')
for marker,file in [('MEDIA','media'),('DEVICE_PANEL','panel'),('EMBER_RENDERER','renderer.generated')]:
    html=html.replace('/* '+marker+' */',(root/(file+'.html')).read_text(encoding='utf-8'))
import threading
import tempfile,sys
import io,wave
import numpy as np

def clip(seconds):
    data=io.BytesIO()
    with wave.open(data,"wb") as out:
        out.setparams((1,2,16000,0,"NONE","NONE"))
        out.writeframes((np.sin(np.arange(int(16000*seconds))*.12)*320).astype("<i2").tobytes())
    return compress(data.getvalue())
sys.path.insert(0,str(root.parents[1]))
from backend import browser_choice,live_skills,presence
from backend.mobile_voice import compress
long_clip,short_clip=clip(3),clip(.4)

from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
class AudioServer(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path!='/recorder.js':return self.send_error(404)
        self.send_response(200)
        self.send_header('Content-Type','application/javascript')
        self.end_headers()
        self.wfile.write((root/'recorder.js').read_bytes())
server=ThreadingHTTPServer(('127.0.0.1',0),AudioServer)
threading.Thread(target=server.serve_forever,daemon=True).start()
url='http://127.0.0.1:'+str(server.server_port)
published='--published-ui' in sys.argv
if published:
    if len(sys.argv)!=3 or not set(sys.argv[1:]) & {'--long-reply','--monitor-recovery','--voice-boundaries','--quota'}:
        raise SystemExit('Select one synthetic voice check for the published UI.')
    url='https://aeris-paired.antique-bagel.workers.dev'
with server,tempfile.TemporaryDirectory() as tmp,sync_playwright() as pw:
    presence.DATA=Path(tmp)
    live_skills.DB=Path(tmp)/"phone.sqlite"
    profiles=[("Default","Personal"),("Profile 8","Work"),("Profile 4","Other")]
    browser_choice.profiles=lambda:profiles
    approvals=[]
    launches=[]
    presence.confirm=lambda source,msg:approvals.append(msg) or True
    presence.launch=lambda app,folder:launches.append((app,folder)) or True
    turn=next(r.endpoint for r in presence.routes(remote=True,registered=True).routes if r.path.endswith("/turn"))
    def on_pc(payload):
        from backend.drawing_revision import phone_session
        with phone_session("a"*64):
            return turn(presence.Conversation(**payload))

    b=pw.chromium.launch(channel="msedge",headless=True,chromium_sandbox=True,args=['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream'])
    page=b.new_page(viewport={'width':390,'height':844},reduced_motion='reduce',service_workers='block')
    def wait_voice(condition,timeout=30000):
        # Poll from the driver. Playwright's in-page polling requires unsafe-eval.
        import time
        deadline=time.monotonic()+timeout/1000
        while not page.evaluate(condition):
            if time.monotonic()>=deadline:
                raise TimeoutError(condition)
            page.wait_for_timeout(40)
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    saves=[]
    receipts=[]
    prompt_audio=False
    offline=False
    recovery=None
    turns=[]
    uploads=[]
    pcm=[]
    heard=['background conversation','மீராவுக்கு ஒரு செய்தி','மீரா, குரோம், ஓபன் பண்ணு.','two','காய், கேட்பதை நிறுத்து']
    requests=[]
    def route(r):
        # Only fetch public UI resources. Pairing, speech and actions stay simulated.
        if published and r.request.method=='GET' and r.request.url in (url+'/',url+'/recorder.js'):
            return r.continue_()
        if r.request.url==url+'/cloud/speak':
            line=r.request.post_data_json['text']
            requests.append(line)
            if recovery=='speech' and line=='Interrupt answer':
                return r.fulfill(status=502,json={'detail':'Speech unavailable'})
            return r.fulfill(json={'mp3':long_clip if line=='Initial answer' else short_clip})
        path=r.request.url.removeprefix(url)
        if offline and path=='/session':return r.fulfill(json={'paired':True,'cloud':True})
        if offline and path=='/devices' and '--stalled-input' in sys.argv:
            return r.fulfill(status=503,json={'detail':'PC disconnected'})
        if path=='/cloud/reports':
            data=r.request.post_data_json
            if data['action']=='save':
                assert data['text']=='Draft: hello & welcome'
                saves.append(data['id'])
            if data['action']=='cancel':
                assert saves==[data['id']]
            return r.fulfill(json={'reports':[{'id':saves[-1],'created':1700000000000,'bytes':22,
                 'format':data.get('format','txt'),'status':'cancelled' if data['action']=='cancel' else 'queued'}]})
        if path=='/cloud/turn':
            data=r.request.post_data_json
            if data.get("requestId"):
                receipts.append(data["requestId"])
                if len(receipts)==1:return r.abort()
                return r.fulfill(json={"reply":"Cloud task received","cloud":True,"requestId":data["requestId"]})
            turns.append(data)
            if recovery in ('silent','error') and len(turns)==2:
                if recovery=='silent':
                    return r.fulfill(json={'cloud':True,'silent':True,'reply':'Private result',
                        'delivery':[{'text':'Private result','mood':'warm','language':'english'}]})
                return r.fulfill(status=503,json={'detail':'Temporary failure'})
            return r.fulfill(json={'cloud':True,'reply':'Draft: hello & welcome',
                'delivery':[{'text':'Initial answer' if len(turns)==1 else 'Interrupt answer','mood':'warm','language':'english'}]})
        if path in ('/dictate','/cloud/dictate'):
            uploads.append(path)
            if '--quiet' in sys.argv:
                pcm.append(r.request.post_data_json)
        if path=='/cloud/dictate':
            if '--quota' in sys.argv:
                if plain_limit:
                    return r.fulfill(status=429,body='<html>provider busy</html>')
                return r.fulfill(status=429,json={'detail':'Cloud AI usage limit reached.'})
            phrase=heard.pop(0) if heard else 'end call'
            if phrase=='simulate transcription outage':
                return r.fulfill(status=502,json={'detail':'Transcription unavailable'})
            return r.fulfill(json={'text':phrase})
        if path=='/':return r.fulfill(content_type='text/html',body=html)
        if path=='/recorder.js':return r.fulfill(content_type='text/javascript',body=(root/'recorder.js').read_text())
        data={'paired':True,'devices':[]}
        if path=='/speak':
            requests.append(r.request.post_data_json['text'])
            return r.fulfill(json={'mp3':long_clip if prompt_audio else short_clip})
        if path=='/turn' and r.request.post_data_json['text']=='Test voice':
            return r.fulfill(json={'reply':'PC test reply','delivery':[{'text':'PC test reply','language':'english','mood':'warm'}]})
        if path=='/turn':
            turns.append(r.request.post_data_json)
            if '--long-reply' in sys.argv:
                return r.fulfill(json={'reply':'Example','silent':True})
            if '--stalled-input' in sys.argv or '--voice-boundaries' in sys.argv:
                return r.fulfill(json={'reply':'Unexpected command'})
            # Like FastAPI, run the sync handler outside the browser event loop.
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=1) as pool:
                data=pool.submit(on_pc,turns[-1]).result()
            if data.get("input_kind")=="schedule" and turns[-1]["conversation_only"]:
                assert data["delivery"] and not data["silent"]
            elif prompt_audio and (data.get('choice') or data.get('aside')):
                assert data.get('delivery') and not data.get('silent'),data
            else:data["silent"]=True
        if path=='/dictate':data={'text':heard.pop(0) if heard else 'stop listening'}
        r.fulfill(json=data)
    page.route('**/*',route)
    page.add_init_script("""window.voiceOffsets=[];window.gains=[]
    const origStart=AudioBufferSourceNode.prototype.start,connect=GainNode.prototype.connect
    AudioBufferSourceNode.prototype.start=function(...args){
      if(this.context instanceof AudioContext)window.voiceOffsets.push(args[1]||0)
      return origStart.apply(this,args)
    }
    GainNode.prototype.connect=function(...args){
      if(args[0] instanceof DynamicsCompressorNode)window.gains.push(this.gain.value)
      return connect.apply(this,args)
    }
    navigator.mediaDevices.getUserMedia=async()=>{
      const ctx=new AudioContext(),dest=ctx.createMediaStreamDestination(),tone=ctx.createOscillator()
      const gain=ctx.createGain(),hum=ctx.createOscillator(),noise=ctx.createGain()
      gain.gain.value=window.profileTest || window.voiceOffsets.length===1 || window.interruptTest && window.voiceOffsets.length<=4 ? .08 : .009;hum.frequency.value=50;noise.gain.value=.022
      hum.connect(noise).connect(dest);hum.start();hum.stop(ctx.currentTime+2.5)
      tone.connect(gain).connect(dest);tone.start(ctx.currentTime+(window.delayTone||.12));tone.stop(ctx.currentTime+(window.delayTone||0)+(window.longSound?15:.65))
      return dest.stream
    }""")
    if '--stalled-output' in sys.argv:
        for case in ('network','decode','cancel','cloud'):
            offline=case=='cloud'
            turns.clear()
            requests.clear()
            page.goto(url+'/')
            page.locator('#pairButton').filter(has_text='Cloud' if offline else 'PC paired').wait_for(timeout=5000)
            page.evaluate("""scenario=>{
              const send=window.fetch.bind(window),schedule=window.setTimeout.bind(window)
              const decode=AudioContext.prototype.decodeAudioData
              window.setTimeout=(fn,ms,...args)=>schedule(fn,ms===30000?900:ms,...args)
              window.fetch=async(path,opts)=>{
                const response=await send(path,opts)
                if(!String(path).endsWith('/speak')||window.speechSignal)return response
                window.speechSignal=opts.signal
                if(scenario==='decode')return response
                return new Promise(resolve=>{window.releaseVoice=()=>resolve(response)})
              }
              if(scenario==='decode')AudioContext.prototype.decodeAudioData=async function(data){
                const audio=await decode.call(this,data)
                if(window.releaseVoice)return audio
                return new Promise(resolve=>{window.releaseVoice=()=>resolve(audio)})
              }
            }""",case)
            page.locator('#composer input').fill('Test voice')
            page.locator('#send').click()
            page.wait_for_function("!!window.releaseVoice",timeout=5000)
            if case=='cancel':
                page.locator('#stopMedia').click()
            page.wait_for_function("speechSignal.aborted",timeout=3000)
            page.evaluate("releaseVoice()")
            page.wait_for_timeout(500)
            assert page.evaluate('!voiceOffsets.length && document.querySelector("#stopMedia").hidden')
            assert len(requests)==1 and not errors,(requests,errors)
            page.locator('#messages .listen').last.click(timeout=2000)
            page.wait_for_function('voiceOffsets.length===1',timeout=4500)
            assert len(requests)==2 and not errors,(requests,errors)
            print('PASS stalled output',case,flush=True)
        b.close()
        server.shutdown()
        sys.exit(0)
    if '--output' in sys.argv:
        page.add_init_script("""(() => {
          const proto=AudioContext.prototype, resume=proto.resume, decode=proto.decodeAudioData
          window.retries=0
          proto.resume=function(){
            if(this===window.interruptedContext){
              window.retries++
              if(window.blocked||window.retries<2)return Promise.reject(new Error('temporarily suspended'))
            }
            return resume.call(this)
          }
          proto.decodeAudioData=async function(bytes){
            const result=await decode.call(this,bytes)
            window.interruptedContext=this
            if(window.pauseDecode){
              await this.suspend()
            }
            return result
          }
        })()""")
        for case in ('decode','playing','gesture','cancel','cloud'):
            offline=case=='cloud'
            turns.clear()
            requests.clear()
            prompt_audio=case=='playing'
            page.goto(url+'/')
            page.locator('#pairButton').filter(has_text='Cloud' if offline else 'PC paired').wait_for(timeout=5000)
            page.evaluate("""scenario=>{
              window.pauseDecode=scenario!=='playing'
              window.blocked=['gesture','cancel'].includes(scenario)
            }""",case)
            page.locator('#composer input').fill('Test voice')
            page.locator('#send').click()
            if case=='playing':
                page.wait_for_function("voiceOffsets.length===1")
                page.evaluate('async()=>{await interruptedContext.suspend()}')
            if case in ('gesture','cancel'):
                page.locator('#resumeAudio').wait_for(timeout=5000)
                assert page.evaluate('voiceOffsets.length===0')
                if case=='cancel':
                    page.locator('#stopMedia').click()
                    page.evaluate('window.blocked=false')
                    page.wait_for_timeout(600)
                    assert page.evaluate('!voiceOffsets.length && document.querySelector("#stopMedia").hidden')
                else:
                    page.evaluate('window.blocked=false')
                    page.locator('#resumeAudio').click()
            if case!='cancel':
                page.wait_for_function('retries>=2 && voiceOffsets.length===1 && interruptedContext.state==="running"',timeout=5000)
                page.locator('#stopMedia').wait_for(state='hidden',timeout=6000)
            assert requests==['Initial answer' if offline else 'PC test reply'] and not errors,(requests,errors)
            assert page.locator('#resumeAudio').is_hidden()
            print("PASS phone audio",case,"single speech request")
        b.close()
        server.shutdown()
        sys.exit(0)
    if '--quota' in sys.argv:
        offline=True
        page.on('dialog',lambda d:d.accept())
        for plain_limit in (False,True):
            uploads.clear()
            page.goto(url+'/')
            page.locator('#pairButton').filter(has_text='Cloud').wait_for(timeout=5000)
            page.locator('#call').click()
            page.locator('#status').filter(has_text='limit').wait_for(timeout=6000)
            page.wait_for_timeout(2300)
            assert uploads==['/cloud/dictate'] and not errors and not turns,(uploads,errors,turns)
            assert page.locator('#call').inner_text()=='Call'
            assert not page.evaluate("localStorage.getItem('aeris-mobile-voice')")
            print('PASS cloud limit stops recording without retry, plain response:',plain_limit,flush=True)
        b.close()
        server.shutdown()
        sys.exit(0)
    if '--recovery' in sys.argv:
        offline=True
        page.on('dialog',lambda d:d.accept())
        for recovery in ('silent','error','transcription','speech'):
            turns.clear()
            requests.clear()
            heard[:]=['Hello from my phone','simulate transcription outage' if recovery=='transcription' else 'What is the time?','end call']
            page.goto(url+'/')
            page.locator('#pairButton').filter(has_text='Cloud').wait_for(timeout=5000)
            page.locator('#call').click()
            for _ in range(80):
                page.wait_for_timeout(200)
                if not heard or errors:break
            page.wait_for_timeout(400)
            offsets=page.evaluate('voiceOffsets')
            assert not errors and not heard and len(offsets)==2 and offsets[1]>0,(errors,heard,offsets,requests)
            expected=['Initial answer','Interrupt answer'] if recovery=='speech' else ['Initial answer']
            assert requests==expected and len(turns)==(1 if recovery=='transcription' else 2),(requests,turns)
            assert page.locator('#call').inner_text()=='Call'
            assert page.locator('#composer input').input_value()==''
            assert {'silent':'Private result','error':'Check Aeris Cloud before sending it again','transcription':'Please ask again','speech':'audio was unavailable'}[recovery] in page.locator('#messages').inner_text()
            if recovery=='error':
                assert page.locator('#messages .dispatch-warning').count()==1
            print('PASS',recovery,'resumed at',offsets[1],'and ended call')
        b.close()
        server.shutdown()
        sys.exit(0)
    page.goto(url+'/')
    page.wait_for_timeout(400)
    assert not errors,errors
    if '--monitor-recovery' in sys.argv:
        prompt_audio=True
        for cancel_retry in (False,True):
            page.reload()
            heard[:]=['Mira, Test voice']
            uploads.clear()
            page.evaluate("""()=>{
              window.mics=[]
              const capture=navigator.mediaDevices.getUserMedia
              navigator.mediaDevices.getUserMedia=async options=>{
                if(mics.length)window.delayTone=5
                const stream=await capture(options)
                const track=stream.getAudioTracks()[0]
                mics.push(track)
                if(mics.length===2)setTimeout(()=>track.dispatchEvent(new Event('ended')),60)
                return stream
              }
            }""")
            page.locator('#settings').click()
            page.locator('#continuous').click()
            wait_voice("mics.length>=2 && mics[1].readyState==='ended'",timeout=7000)
            if not cancel_retry:
                wait_voice("mics.length===3",timeout=1700)
                assert "Speaking" in page.locator('#status').inner_text()
                assert page.evaluate("mics[2].readyState==='live'")
            page.locator('#stopMedia').click()
            page.wait_for_timeout(1250)
            assert page.evaluate("mics.every(t=>t.readyState==='ended') && mics.length")== (2 if cancel_retry else 3)
            assert uploads==['/dictate'] and not turns and not errors,(uploads,turns,errors)
            print("PASS interrupted microphone during speech", "cancel" if cancel_retry else "resume",flush=True)
        b.close()
        server.shutdown()
        sys.exit(0)
    if '--long-reply' in sys.argv:
        heard[:]=['Mira, Test voice','tell me more','stop listening']
        page.evaluate("""()=>{
          // Keep the 400 ms playback free of simulated barge-in. The
          // interruption suite separately injects speech during playback.
          window.delayTone=.9
          const date=Date.now,play=AudioBufferSourceNode.prototype.start
          let elapsed=0
          Date.now=()=>date()+elapsed
          AudioBufferSourceNode.prototype.start=function(...args){
            if(this.context instanceof AudioContext)elapsed+=42000
            return play.apply(this,args)
          }
        }""")
        page.locator('#settings').click()
        page.locator('#continuous').click()
        wait_voice("!localStorage.getItem('aeris-mobile-voice')",timeout=17000)
        assert not heard and not errors and requests==['PC test reply'],(heard,errors,requests)
        assert [item['text'] for item in turns]==['tell me more'],turns
        assert turns[0]['conversation_only'] and not turns[0].get('wake_detected')
        print('PASS spoken reply consumed 42 seconds, unaddressed follow-up reached conversation only')
        b.close()
        server.shutdown()
        sys.exit(0)
    if '--voice-boundaries' in sys.argv:
        mic=page.locator('#mic')
        field=page.locator('#composer input')
        def begin():
            page.locator('#settings').click()
            page.locator('#continuous').click()
            wait_voice("document.querySelector('#mic').getAttribute('aria-pressed')==='true'")
        heard[:]=['G drive is full', 'Gee what a day', 'stop listening']
        begin()
        assert mic.get_attribute('aria-label')=='Stop hands-free listening',mic.get_attribute('aria-label')
        wait_voice("!localStorage.getItem('aeris-mobile-voice')",timeout=12000)
        assert not turns and not heard,(turns,heard)
        print('PASS background single letters do not dispatch',flush=True)
        heard[:]=['Aeris, '+('long '*402)+'do not send']
        begin()
        page.locator('#status').filter(has_text='too long').wait_for(timeout=6000)
        assert not turns and not field.input_value() and not errors,(len(turns),errors)
        assert not page.evaluate("localStorage.getItem('aeris-mobile-voice')")
        print('PASS no truncated command dispatched',flush=True)
        original='x'*1998
        field.fill(original)
        heard[:]=['more text']
        mic.click()
        wait_voice("document.querySelector('#mic').getAttribute('aria-pressed')==='true'")
        assert mic.get_attribute('aria-label')=='Finish dictation'
        page.locator('#person').dispatch_event('change')
        assert field.evaluate('el=>el.readOnly'), 'UI refresh unlocked a recording draft'
        page.locator('#status').filter(has_text='too long').wait_for(timeout=6000)
        assert field.input_value()==original and not turns and not errors
        print('PASS manual dictation preserves full draft on overflow',flush=True)
        b.close()
        server.shutdown()
        sys.exit(0)
    if '--dispatch' in sys.argv:
        for mode in ('pc','cloud','auto'):
            page.evaluate("mode=>localStorage.setItem('aeris-route',mode)",mode)
            page.reload()
            page.locator('#pairButton').filter(has_text='Cloud' if mode=='cloud' else 'PC paired').wait_for(timeout=5000)
            page.evaluate("""()=>{
              const send=window.fetch.bind(window),schedule=window.setTimeout.bind(window)
              window.setTimeout=(fn,ms,...args)=>schedule(fn,ms===95000?350:ms,...args)
              window.paths=[]
              window.fetch=async(path,options)=>{
                if(!['/turn','/cloud/turn'].includes(path))return send(path,options)
                paths.push(path)
                if(window.failure==='disconnect')throw new TypeError('Failed to fetch')
                if(window.failure==='malformed')return Response.json({accepted:true})
                if(window.failure==='relay')return Response.json({detail:'PC disconnected'},{status:503})
                window.pendingSignal=options.signal
                return new Promise(resolve=>{window.release=()=>resolve(Response.json({reply:'Late reply'}))})
              }
            }""")
            field=page.locator("#composer input")
            for n,failure in enumerate(('disconnect','malformed','relay','timeout'),1):
                page.evaluate('failure=>{window.failure=failure}',failure)
                message='Test action '+str(n)
                field.fill(message)
                field.press('Enter')
                page.wait_for_function("n=>document.querySelectorAll('#messages .dispatch-warning').length===n",arg=n,timeout=2500)
                if failure=='timeout':
                    assert page.evaluate('pendingSignal.aborted')
                    page.evaluate('window.release()')
                page.wait_for_timeout(200)
                assert field.input_value()==message and field.is_editable()
                assert page.evaluate('paths')==['/cloud/turn' if mode=='cloud' else '/turn']*n
                assert 'Late reply' not in page.locator('#messages').inner_text() and not errors,errors
            print("PASS ambiguous dispatch",mode,flush=True)
        b.close()
        server.shutdown()
        sys.exit(0)
    if '--routing' in sys.argv:
        paths=[]
        sessions=[]
        held=[]
        defer_sessions=defer_turn=False
        went_offline=False
        confirmed=False
        def routing(r):
            path=r.request.url.removeprefix(url)
            if path=='/devices' and went_offline:
                return r.fulfill(status=503,json={"detail":"PC disconnected"})
            if path=='/session':
                if defer_sessions:
                    sessions.append(r)
                    return
                return r.fulfill(json={"paired":True,"cloud":went_offline})
            if path in ("/turn","/cloud/turn","/dictate","/cloud/dictate"):
                paths.append(path)
                if path=="/turn":
                    if defer_turn:
                        held.append(r)
                        return
                    return r.fulfill(status=503,headers={"X-Aeris-Dispatch":"not-sent"} if confirmed else {},
                                     json={"detail":"PC offline. Use Cloud mode or reconnect Windows."})
                return r.fulfill(json={"text":"test","reply":"Fallback succeeded","silent":True})
            return route(r)
        page.route("**/*",routing)
        page.evaluate("window.delayTone=.6")
        page.locator("#mic").click()
        page.wait_for_function("document.querySelector('#mic').getAttribute('aria-pressed')==='true'")
        went_offline=True
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        page.locator('#pairButton').filter(has_text='Cloud').wait_for(timeout=4000)
        page.wait_for_timeout(2100)
        assert not paths and not page.locator("#composer input").input_value(),paths
        print("PASS no dictation crosses from PC to cloud on disconnect")
        page.locator("#mic").click()
        page.wait_for_function("document.querySelector('#mic').getAttribute('aria-pressed')==='true'")
        defer_sessions=True
        for i in range(2):
            page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
            for _ in range(50):
                if len(sessions)>i:break
                page.wait_for_timeout(40)
        assert len(sessions)==2
        went_offline=defer_sessions=False
        sessions[1].fulfill(json={"paired":True,"cloud":False})
        page.locator('#pairButton').filter(has_text='PC paired').wait_for(timeout=4000)
        sessions[0].fulfill(json={"paired":True,"cloud":True})
        page.wait_for_timeout(2100)
        assert page.locator('#pairButton').inner_text()=='PC paired'
        assert not paths and not page.locator("#composer input").input_value(),paths
        print("PASS no cloud dictation crosses to PC and a delayed session update cannot undo reconnect")
        for mode,confirmed,expected in [("auto",False,["/turn"]),("pc",True,["/turn"]),("auto",True,["/turn","/cloud/turn"])]:
            went_offline=False
            paths.clear()
            page.evaluate("mode=>localStorage.setItem('aeris-route',mode)",mode)
            page.reload()
            page.locator('#pairButton').filter(has_text='PC paired').wait_for(timeout=4000)
            field=page.locator("#composer input")
            field.fill("Describe a rainbow")
            field.press("Enter")
            if not confirmed:
                page.locator('#messages .dispatch-warning').filter(has_text="Check Windows").wait_for(timeout=4000)
            else:
                page.locator('#messages' if len(expected)>1 else '#status').filter(has_text="Fallback succeeded" if len(expected)>1 else "PC offline").wait_for(timeout=4000)
            page.wait_for_timeout(300)
            assert paths==expected and not errors,(paths,errors)
            assert bool(field.input_value())==(len(expected)==1)
        print("PASS PC only, ambiguous response and confirmed pre-dispatch fallback")
        paths.clear()
        defer_turn=True
        page.evaluate("localStorage.setItem('aeris-route','pc')")
        page.reload()
        page.locator('#pairButton').filter(has_text='PC paired').wait_for(timeout=4000)
        field.fill("Describe a rainbow")
        field.press("Enter")
        for _ in range(60):
            if held:break
            page.wait_for_timeout(40)
        assert held
        page.evaluate("""()=>{const r=document.querySelector('#route');r.value='auto';r.dispatchEvent(new Event('change'))}""")
        held[0].fulfill(status=503,headers={"X-Aeris-Dispatch":"not-sent"},json={"detail":"PC offline. Use Cloud mode"})
        page.wait_for_function("!document.querySelector('#composer input').readOnly",timeout=3500)
        assert paths==['/turn'] and field.input_value()=="Describe a rainbow",(paths,field.input_value())
        print("PASS changing settings cannot reroute a pending PC-only message")
        b.close()
        server.shutdown()
        sys.exit(0)
    if '--stalled-input' in sys.argv:
        page.evaluate("""() => {
          const render=OfflineAudioContext.prototype.startRendering
          const send=window.fetch.bind(window),schedule=window.setTimeout.bind(window)
          window.setTimeout=(fn,delay,...args)=>schedule(fn,delay===30000?450:delay,...args)
          OfflineAudioContext.prototype.startRendering=function(){
            if(window.stall==='render'){
              window.stall=''
              return new Promise(resolve=>{window.unblock=()=>resolve(render.call(this))})
            }
            return render.call(this)
          }
          window.fetch=(path,options)=>{
            if(window.stall==='network'&&String(path).endsWith('/dictate')){
              window.stall=''
              window.pendingSignal=options.signal
              // Simulate a delayed transport that ignores cancellation.
              return new Promise(resolve=>{window.unblock=()=>resolve(Response.json({text:'Mira open calculator'}))})
            }
            return send(path,options)
          }
        }""")
        for mode in ('network','render','cancel','manual','cloud'):
            if mode=='cloud':
                offline=True
                page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
                page.locator('#pairButton').filter(has_text='Cloud').wait_for(timeout=5000)
            uploads.clear()
            heard[:]=['stop listening']
            page.evaluate("mode=>{window.stall=mode;window.unblock=null;window.pendingSignal=null}",
                          'render' if mode=='render' else 'network')
            if mode=='manual':
                page.locator('#mic').click()
            else:
                page.locator('#settings').click()
                page.locator('#continuous').click()
            page.wait_for_function("!!window.unblock",timeout=5500)
            if mode=='cancel':
                page.locator('#stopMedia').click()
            if mode!='render':
                page.wait_for_function("pendingSignal.aborted",timeout=2300)
            else:
                page.wait_for_timeout(750)
            page.evaluate("window.unblock()")
            page.wait_for_function("!localStorage.getItem('aeris-mobile-voice')",timeout=8500)
            page.wait_for_timeout(500)
            assert not turns and not errors and not page.locator('#composer input').input_value(),(mode,turns,errors)
            expected=[] if mode in ('manual','cancel') else ['/cloud/dictate' if mode=='cloud' else '/dictate']
            assert uploads==expected,(mode,uploads)
            print('PASS stalled input',mode,flush=True)
        b.close()
        server.shutdown()
        sys.exit(0)
    if '--input-recovery' in sys.argv:
        page.evaluate("""() => {
          const capture=navigator.mediaDevices.getUserMedia
          window.attempts=0
          window.tracks=[]
          navigator.mediaDevices.getUserMedia=async options=>{
            window.attempts++
            const event=window.events.shift()
            if(event==='busy'||event==='denied'||event==='abort')
              throw new DOMException('test',{busy:'NotReadableError',abort:'AbortError',denied:'NotAllowedError'}[event])
            const stream=await capture(options)
            const track=stream.getAudioTracks()[0]
            tracks.push(track)
            if(event==='ended'||event==='mute')
              setTimeout(()=>track.dispatchEvent(new Event(event)),470)
            return stream
          }
        }""")
        def start(events):
            page.evaluate("events=>{window.events=events;window.attempts=0;window.tracks=[]}",events)
            page.locator('#settings').click()
            page.locator('#continuous').click()
        def stopped():
            page.wait_for_function("!localStorage.getItem('aeris-mobile-voice')",timeout=12500)
            assert page.evaluate("tracks.every(t=>t.readyState==='ended')")
            assert not turns and not errors,(turns,errors)
        for event in ("busy","abort","ended","mute"):
            uploads.clear()
            heard[:]=["stop listening"]
            start([event,"recover"])
            stopped()
            assert page.evaluate("attempts") == 2 and uploads==["/dictate"] and not heard,(event,uploads,heard)
            print("PASS mobile input recovery",event)
        uploads.clear()
        start(["busy"]*6)
        stopped()
        assert page.evaluate("attempts")==4 and not uploads
        start(["denied"])
        stopped()
        assert page.evaluate("attempts")==1 and not uploads
        start(["busy","recover"])
        page.locator('#status').filter(has_text="Retrying").wait_for(timeout=2500)
        assert page.locator("#mic").get_attribute("aria-pressed")=="false"
        page.locator('#stopMedia').click()
        page.wait_for_timeout(1300)
        stopped()
        assert page.evaluate("attempts")==1 and not uploads
        print("PASS capped retries, permission refusal and user cancellation")
        page.evaluate("window.events=['busy']; window.attempts=0")
        page.locator('#mic').click()
        page.locator('#status').filter(has_text="busy").wait_for(timeout=2000)
        page.wait_for_timeout(1100)
        assert page.evaluate("attempts")==1 and not uploads
        for leave,back in [
            ("window.dispatchEvent(new Event('pagehide'))","window.dispatchEvent(new Event('pageshow'))"),
            ("Object.defineProperty(document,'hidden',{configurable:true,value:true});document.dispatchEvent(new Event('visibilitychange'))",
             "delete document.hidden;document.dispatchEvent(new Event('visibilitychange'))"),
        ]:
            uploads.clear()
            heard[:]=["stop listening"]
            start(["normal","normal"])
            page.wait_for_function("document.querySelector('#mic').getAttribute('aria-pressed')==='true'",timeout=3000)
            page.evaluate(leave)
            page.wait_for_timeout(1250)
            assert page.evaluate("attempts===1 && tracks[0].readyState==='ended'") and not uploads,(leave,uploads)
            page.evaluate(back)
            stopped()
            assert page.evaluate("attempts")==2 and uploads==["/dictate"] and not heard
        print("PASS manual dictation stays manual, hidden page releases microphone until return")
        b.close()
        server.shutdown()
        sys.exit(0)
    if '--quiet' in sys.argv:
        from check_command_audio import samples
        from backend.mobile_voice import recognize
        import base64
        raw=samples("Aeris.", "english")*.005
        page.evaluate("""clip=>{
          window.quiet=false
          navigator.mediaDevices.getUserMedia=async()=>{
            const ctx=new AudioContext(),dest=ctx.createMediaStreamDestination()
            const src=ctx.createBufferSource()
            src.buffer=ctx.createBuffer(1,clip.length,16000)
            if(window.quiet)src.buffer.copyToChannel(Float32Array.from(clip),0)
            src.connect(dest);src.start(ctx.currentTime+.35)
            return dest.stream
          }
        }""",raw.tolist())
        from backend import home_tv
        actions=[]
        async def tv_control(action,stop):
            actions.append(action)
            return "Mock Xstream",True
        home_tv.control=tv_control
        heard[:]=["Hey, Mira…","open Netflix on Xstream","stop listening"]
        page.locator('#settings').click()
        page.locator('#continuous').click()
        page.wait_for_timeout(2400)
        assert not uploads and not turns and not errors,(uploads,turns,errors)
        page.evaluate("window.quiet=true")
        page.locator('#settings').click()
        page.locator('#continuous').click()
        page.locator('#continuous').click()
        page.locator('#status').filter(has_text='Listening · Go ahead').wait_for(timeout=6000)
        # Advance the clock only after the second utterance has started.
        # A delayed transcript must keep the user's original wake context.
        page.wait_for_timeout(1100)
        page.evaluate("const clock=Date.now; Date.now=()=>clock()+20000")
        page.wait_for_function("!localStorage.getItem('aeris-mobile-voice')",timeout=12000)
        assert not errors and len(pcm)==3 and actions==["netflix"],(errors,uploads,turns,actions)
        peak=np.max(np.abs(np.frombuffer(base64.b64decode(pcm[0]['pcm']),dtype='<i2')))/32768
        assert .005<peak<=.41,peak
        decoded=recognize(pcm[0])
        assert decoded.strip(" .").casefold()=="aeris",decoded
        print("PASS quiet mobile capture, silence and real recognition",decoded,peak)
        b.close()
        server.shutdown()
        sys.exit(0)
    if '--setup-timeout' in sys.argv:
        page.evaluate("""() => {
          navigator.mediaDevices.getUserMedia=()=>new Promise(resolve=>{window.allowMic=()=>resolve({
            getTracks:()=>[{stop:()=>{window.released=true}}]
          })})
        }""")
        page.locator('#mic').click(timeout=3000)
        page.locator('#status').filter(has_text="Microphone setup timed out").wait_for(timeout=18000)
        page.evaluate("window.allowMic()")
        page.wait_for_function("window.released===true",timeout=2500)
        assert not turns and not uploads and not errors,(turns,uploads,errors)
        print("PASS late permission released the stream without uploading audio")
        b.close()
        server.shutdown()
        sys.exit(0)
    if '--endpoint' in sys.argv:
        heard[:]=['test dictation','stop listening']
        page.locator('#mic').click(timeout=3000)
        field=page.locator('#composer input')
        page.wait_for_function("document.querySelector('#composer input').value==='test dictation'",timeout=3600)
        assert not turns and uploads==['/dictate']
        field.fill("")
        page.evaluate("window.delayTone=11.8")
        page.locator('#settings').click()
        page.locator('#continuous').click()
        page.wait_for_function("!localStorage.getItem('aeris-mobile-voice')",timeout=16500)
        assert not heard and not errors and uploads==['/dictate','/dictate'] and not turns,(heard,errors,uploads)
        print("PASS one-tap dictation and speech crossing the old 12-second cutoff")
        from backend import home_tv
        sent=[]
        async def control(action,stop):
            sent.append(action)
            return "Mock Xstream",True
        home_tv.control=control
        heard[:]=["Mira, open Jio Hotstar on Airtel Xtream","stop listening"]
        page.evaluate("window.delayTone=0")
        page.locator('#settings').click()
        page.locator('#continuous').click()
        page.wait_for_function("!localStorage.getItem('aeris-mobile-voice')",timeout=9000)
        assert sent==["jiohotstar"] and not errors,(sent,turns,errors)
        print("PASS addressed phone command reached mock Xstream once")
        heard[:]=["Mira.","Open Netflix on Xstream","stop listening"]
        page.locator('#settings').click()
        page.locator('#continuous').click()
        page.wait_for_function("!localStorage.getItem('aeris-mobile-voice')",timeout=12000)
        assert sent==["jiohotstar","netflix"] and not errors,(sent,turns,errors)
        print("PASS separate wake and command reached Xstream once")
        b.close()
        server.shutdown()
        sys.exit(0)
    page.locator('#settings').click(timeout=3000)
    page.locator('#continuous').click(timeout=3000)
    for i in range(105):
        page.wait_for_timeout(250)
        if not heard or errors:break
    page.wait_for_timeout(400)
    print('Paired voice',len(turns),'turns',len(heard),'utterances remaining',errors,page.locator('#status').inner_text())
    assert not errors and [t['text'] for t in turns]==['குரோம், ஓபன் பண்ணு.','two']
    assert all(t['conversation_only'] for t in turns)
    assert page.evaluate("!localStorage.getItem('aeris-mobile-voice')")
    assert turns[1]["choice"].startswith("chrome-") and launches==[("chrome","Profile 8")],(turns,launches)
    assert not approvals,approvals
    field=page.locator("#composer input")
    field.fill("Open Chrome")
    field.press("Enter")
    profile=page.get_by_role("button",name="Profile 2",exact=True)
    profile.wait_for(timeout=4000)
    assert "Personal" not in page.locator("#messages").inner_text()
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
    field.fill("Profile na enna?")
    field.press("Enter")
    page.get_by_text("A Chrome profile keeps",exact=False).wait_for(timeout=4000)
    assert turns[-1]["choice_question"] and len(launches)==1
    assert profile.is_visible()
    profile.click()
    profile.wait_for(state="detached",timeout=4000)
    page.wait_for_function("document.querySelectorAll('.reply').length===5")
    assert turns[-1]["choice"]!=turns[1]["choice"] and launches==[("chrome","Profile 8")]*2
    assert not approvals,approvals
    print("Spoken and tapped profile choices reached the registered PC handler with fresh tokens")
    page.evaluate("window.profileTest=true")
    prompt_audio=True
    heard[:]=["Mira open chrome","profile two","Mira, how many profiles?","Mira, profile two.","stop listening"]
    page.locator('#settings').click()
    page.locator('#continuous').click()
    for _ in range(80):
        page.wait_for_timeout(250)
        if not heard or errors:break
    page.wait_for_function("!localStorage.getItem('aeris-mobile-voice')",timeout=4000)
    assert not heard and not errors and len(launches)==3 and launches[-1]==("chrome","Profile 8"),(errors,heard,launches)
    assert turns[-1]["text"]=="2" and turns[-1]["choice"].startswith("chrome-")
    assert turns[-2]["choice_question"] and turns[-2]["choice"]==turns[-1]["choice"]
    assert page.evaluate("voiceOffsets.some(t=>t>0)") and any("3 Chrome profiles" in t for t in requests),(requests,page.evaluate("voiceOffsets"))
    assert not approvals
    print("PASS addressed profile reply interrupts spoken prompt and launches once")
    requests.clear()
    prompt_audio=False
    page.evaluate("window.profileTest=false")
    from backend import phone_routines,live_routines,embedded_browser,site_navigation
    from unittest.mock import patch
    visits=[]
    def visit(job):
        visits.append(job.value)
        job.finish(True,"Loaded (northwind.edu).")
    with patch.object(phone_routines,"registered",return_value={"a"*64:{"name":"Test phone"}}), \
         patch.object(embedded_browser.available,"is_set",return_value=True), \
         patch.object(embedded_browser.requests,"put_nowait",visit), \
         patch.object(site_navigation,"search",return_value=["https://northwind.edu/"]), \
         patch.object(site_navigation,"product_page",side_effect=lambda url:(url,'<title>Northwind</title><a href="/login">Student Portal</a>')):
        live_routines.manage(live_routines.prepare("weekly review","open northwind student portal then add task to private review")[0])
        with patch.object(presence,"confirm",return_value=True):
            assert phone_routines.allow("weekly review","",presence)["verified"]
        heard[:]=["run my weekly review routine","மீரா, வீட்டில் ரிவியு ரூட்டின் ரண்பானே.","Mira, weekly review routine run pannu",
                  "run my weekly review routine","Did it finish?","stop listening"]
        before=len(turns)
        page.locator('#settings').click()
        page.locator('#continuous').click()
        page.wait_for_function("!localStorage.getItem('aeris-mobile-voice')",timeout=25000)
        assert not errors and not heard and visits==["https://northwind.edu/login"],(errors,heard,visits)
        assert [t["text"] for t in turns[before:]]==["Aeris, Run routine weekly review","Check routine status for weekly review"],turns[before:]
        assert all(t["conversation_only"] and t["history"]==[] for t in turns[before:])
        assert len(requests)==3 and "repeat the routine name" in requests[0] and "முடிஞ்சிடுச்சு" in requests[1] and "finished on Windows" in requests[-1],requests
        assert "private review" not in page.locator("#messages").inner_text()
        print("PASS spoken Tanglish routine, no background rerun, spoken follow-up and private outcome")
    requests.clear()
    completed=len(uploads)
    page.evaluate("window.longSound=true")
    page.locator("#settings").click(timeout=3000)
    page.locator('#continuous').click(timeout=3000)
    page.locator('#status').filter(has_text="Listening").wait_for(timeout=4000)
    assert field.is_editable()
    field.fill("Draft while listening")
    page.wait_for_timeout(2000)
    assert field.input_value()=="Draft while listening" and len(uploads)==completed
    field.fill("")
    page.locator('#status').filter(has_text="Listening").wait_for(timeout=4000)
    page.locator('#status').filter(has_text="Audio cut off").wait_for(timeout=18000)
    page.locator("#settings").click(timeout=3000)
    page.locator('#continuous').click(timeout=3000)
    assert len(uploads)==completed and not errors,(uploads,errors)
    print('No truncated mobile recording sent to PC or cloud')
    offline=True
    turns.clear()
    heard[:]=['Hello from my phone','pause pannunga','தொடரவும்','திரும்ப சொல்லு','louder','What is the time?','end call']
    page.on('dialog',lambda dialog:dialog.accept())
    page.reload()
    page.locator('#pairButton').filter(has_text='Cloud').wait_for(timeout=4000)
    page.evaluate('window.interruptTest=true')
    page.locator('#call').click()
    for i in range(100):
        page.wait_for_timeout(250)
        if not heard or errors:break
    page.wait_for_timeout(400)
    assert not errors and [t['text'] for t in turns]==['Hello from my phone','What is the time?'],(errors,turns,heard,requests)
    offsets=page.evaluate("voiceOffsets")
    assert len(offsets)==6 and offsets[1]>0 and offsets[2]==0 and offsets[3]>0 and offsets[5]>0 and requests==["Initial answer","Interrupt answer"],(offsets,requests)
    assert min(page.evaluate("gains"))>1
    assert page.locator('#voiceVolume').input_value()=='150'
    print('Quiet MP3 boosted with limiter. Interruption answered and pause, resume, Tamil replay, louder and original resumed at',offsets[5])
    assert page.locator('#call').inner_text()=='Call'
    page.get_by_text('Share',exact=True).first.click()
    assert 'hello%20%26%20welcome' in page.locator('#wa').get_attribute('href')
    assert page.locator('#outbox a').count()==3
    page.evaluate("window.print=()=>{window.printRequested=true}")
    page.locator('#printDraft').click()
    assert page.evaluate("window.printRequested===true")
    from pypdf import PdfReader
    printed=PdfReader(io.BytesIO(page.pdf(format='A4')))
    rendered=' '.join(p.extract_text() for p in printed.pages)
    assert 'hello & welcome' in rendered and 'Hello from my phone' not in rendered and 'WhatsApp' not in rendered,rendered[:180]
    print('Phone print contains only selected reply')
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
    print('Cloud call with no wake word, hang up, sharing dialog and phone width passed')
    page.locator('#outbox .row button').click()
    page.get_by_text('Save to PC',exact=True).first.click()
    page.get_by_text('Waiting for Windows',exact=True).wait_for(timeout=3000)
    page.locator('#reports .row button').click()
    page.locator('#settings').click()
    page.locator('#savedReports').click()
    page.get_by_text('Cancel save',exact=True).click()
    page.get_by_text('Cancelled',exact=True).wait_for(timeout=3000)
    page.locator('#reports .row button').click()
    assert len(saves)==1 and not errors, errors
    print('Mobile save, status, reopen and cancellation passed')
    page.locator('#composer input').fill('Save it as a PDF on my PC')
    page.locator('#send').click()
    page.locator('.reply').filter(has_text='PDF export. Waiting for Windows').wait_for(timeout=5000)
    assert len(saves)==2 and saves[0]!=saves[1]
    print('Voice-compatible PDF request queued with PC offline')
    for index in range(3):
        page.locator('#composer input').fill('Add cloud task Test lost response')
        page.locator('#send').click()
        if not index:
            page.locator('#messages .dispatch-warning').filter(has_text='Check Aeris Cloud').wait_for(timeout=5000)
            page.reload()
            page.locator('#pairButton').filter(has_text='Cloud').wait_for(timeout=4000)
        else:
            page.locator('.reply').filter(has_text='Cloud task received').nth(index-1).wait_for(timeout=5000)
    assert len(receipts)==3 and receipts[0]==receipts[1]!=receipts[2]
    print('Cloud task ID survives lost response and reload, then renews after success')
    for selected in ['cloud','pc']:
        page.locator('#settings').click()
        page.locator('#route').select_option(selected)
        page.locator('#options .row button').click()
        count=page.evaluate('voiceOffsets.length')
        page.locator('#composer input').fill('Test voice')
        page.locator('#send').click()
        page.wait_for_function('n=>voiceOffsets.length>n',arg=count,timeout=5000)
        assert requests[-1]==('PC test reply' if selected=='pc' else 'Interrupt answer'),requests
        page.wait_for_timeout(550)
    page.locator('#settings').click()
    page.locator('#speakReplies').uncheck()
    page.locator('#options .row button').click()
    count=len(requests)
    page.locator('#composer input').fill('Test voice')
    page.locator('#send').click()
    page.locator('.reply').filter(has_text='PC test reply').nth(1).wait_for(timeout=5000)
    page.wait_for_timeout(600)
    assert len(requests)==count and not errors,errors
    started=page.evaluate('voiceOffsets.length')
    page.locator('.listen').last.click()
    page.wait_for_function('n=>voiceOffsets.length>n',arg=started,timeout=3000)
    page.wait_for_timeout(450)
    assert len(requests)==count+1
    print('Automatic phone playback for typed PC and cloud replies, mute and manual replay passed')
    from unittest.mock import patch
    from backend import live_drawing
    live_drawing.ROOT=Path(tmp)
    with patch.object(live_drawing.subprocess,"Popen",side_effect=OSError("No Paint")):
        page.locator('#composer input').fill("draw cycle")
        page.locator('#send').click()
        page.get_by_alt_text("Final drawing").wait_for(timeout=8000)
        page.wait_for_function("document.querySelectorAll('.artPair img').length===2&&Array.from(document.querySelectorAll('.artPair img')).every(i=>i.naturalWidth>0)")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
        assert not approvals and not errors,(approvals,errors)
        assert tmp not in page.locator('#messages').inner_text()
        original=page.get_by_alt_text("Final drawing").get_attribute("src")
        page.locator("#composer input").fill("Make it red")
        page.locator("#send").click()
        page.get_by_alt_text("Previous drawing").wait_for(timeout=8000)
        assert page.get_by_alt_text("Previous drawing").get_attribute("src")==original
        red=page.get_by_alt_text("Final drawing").last.get_attribute("src")
        assert red!=original and turns[-1].get("drawing_ref")
        page.get_by_role("button",name="Mirror it",exact=True).click()
        page.get_by_alt_text("Final drawing").nth(2).wait_for(timeout=8000)
        assert page.get_by_alt_text("Final drawing").last.get_attribute("src")!=red
        page.get_by_role("button",name="Undo last edit",exact=True).click()
        page.get_by_alt_text("Final drawing").nth(3).wait_for(timeout=8000)
        assert page.get_by_alt_text("Final drawing").last.get_attribute("src")==red
        assert page.locator(".editArt").count()==1
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
        assert not errors and not approvals,(errors,approvals)
        print("Registered phone received drawing, recolor, mirror and exact undo")
    b.close()
    server.shutdown()


