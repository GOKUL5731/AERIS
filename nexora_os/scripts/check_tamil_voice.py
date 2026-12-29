from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from playwright.sync_api import sync_playwright
root=Path(__file__).resolve().parents[1]/'cloud/companion/mobile-dist'
class Handler(SimpleHTTPRequestHandler):
    def __init__(self,*a):super().__init__(*a,directory=str(root))
    def log_message(self,*a):pass
    def end_headers(self):
        self.send_header("Content-Security-Policy","default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'; worker-src 'self'")
        super().end_headers()
    extensions_map={'.mjs':'text/javascript','.js':'text/javascript','.wasm':'application/wasm'}

server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
Thread(target=server.serve_forever,daemon=True).start()
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel='msedge')
    page=browser.new_page()
    page.on('console',lambda msg:print(msg.text[:300]))
    page.goto(f'http://127.0.0.1:{server.server_port}/')
    for q in [{'install':True},{'profile':'woman','text':'வணக்கம்! எப்படி இருக்கீங்க?'},{'profile':'man','text':'Vanakkam! Eppadi irukkeenga?'}]:
        result=page.evaluate("""q=>new Promise((resolve,reject)=>{
          const start=performance.now()
          const w=window.voice??=new Worker('/assets/tamil/voice.js',{type:'module'})
          w.onerror=e=>reject(e.message)
          w.onmessage=({data})=>{
            if(data.progress)return
            if(data.error)return reject(data.error)
            const a=data.pcm
            resolve({ms:Math.round(performance.now()-start),duration:a?.length/24000,rms:a&&Math.sqrt(a.reduce((s,x)=>s+x*x,0)/a.length)})
          }
          w.postMessage(q)
          setTimeout(()=>reject('timeout'),30000)
        })""",q)
        print(result,flush=True)
        if 'profile' in q:
            assert .5<result['duration']<8 and .002<result['rms']<.6
        else:
            page.evaluate('voice.terminate();window.voice=null')
    page=browser.new_page(viewport={'width':390,'height':844})
    html=(root.parent/'mobile.html').read_text(encoding='utf8')
    for name,file in [('MEDIA','media'),('DEVICE_PANEL','panel'),('EMBER_RENDERER','renderer.generated')]:
        html=html.replace('/* '+name+' */',(root.parent/(file+'.html')).read_text(encoding='utf8'))
    html=html.replace('</script>', '''Object.assign(window,{packButton,packKey,readReply,cancelMedia});
    Object.defineProperties(window,{activePlayer:{get:()=>source},pendingVoice:{get:()=>playbackRequest}})
    </script>''')
    page.route('**/ui',lambda route:route.fulfill(content_type='text/html',body=html))
    page.on('pageerror',lambda err:print(str(err)))
    page.goto(f'http://127.0.0.1:{server.server_port}/ui')
    page.evaluate('packButton.click()')
    page.wait_for_function('!packButton.disabled')
    assert page.evaluate('localStorage.getItem(packKey)')=='1',page.inner_text('#tamilState')
    page.evaluate('''()=>{void readReply([{text:"Vanakkam eppadi irukkeenga?"}],"woman",true)}''')
    page.wait_for_function('activePlayer?.buffer?.sampleRate===24000')
    assert page.evaluate('activePlayer.buffer.duration')>.5
    page.evaluate('cancelMedia()')
    assert page.evaluate('!activePlayer && !pendingVoice')
    page.evaluate('''()=>{void readReply([{text:"Vanakkam eppadi irukkeenga?"}],"man",true);cancelMedia()}''')
    page.wait_for_timeout(1200)
    assert page.evaluate('!activePlayer && !pendingVoice')
    page.evaluate('packButton.click()')
    page.wait_for_function('!packButton.disabled')
    assert page.evaluate('!localStorage.getItem(packKey)') and not page.evaluate('caches.has(packKey)')
    print('Install, cloud speech, stop, cancel pending speech and remove passed')
    browser.close()
server.shutdown()
