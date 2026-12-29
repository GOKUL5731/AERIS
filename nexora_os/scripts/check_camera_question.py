"""Check the running Windows dashboard with generated video and a sample portrait."""
import base64
from pathlib import Path
import matplotlib
from playwright.sync_api import sync_playwright, expect

url="http://127.0.0.1:8000/"
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel="msedge",headless=True,args=["--use-fake-device-for-media-stream","--use-fake-ui-for-media-stream"])
    page=browser.new_page()
    sent=[]
    scenes=[]
    def route(r):
        req=r.request
        if req.url.startswith(url) and req.method=="GET":
            return r.continue_()
        if req.url==url+"api/presence/signals?match=false":
            assert len(req.post_data_buffer)==230400
            return r.continue_()
        if req.url.startswith(url+"api/presence/scene?task="):
            assert len(req.post_data_buffer)==640*480*3
            assert page.evaluate("tracks.every(t=>t.readyState==='ended')")
            task=req.url.split("=")[-1]
            scenes.append(task)
            if task=="text":
                response=r.fetch(timeout=42000)
                print("Local model response",response.status,response.text()[:160])
                return r.fulfill(response=response)
            return r.fulfill(json={"reply":"Checked "+task})
        sent.append(req.url)
        r.abort()
    page.route("**/*",route)
    page.add_init_script("""localStorage.setItem('aeris-auto-speak','off')
    window.tracks=[]
    const media=navigator.mediaDevices,open=media.getUserMedia.bind(media)
    media.getUserMedia=async options=>{
      if(window.denied)throw new DOMException('blocked','NotAllowedError')
      const stream=await open(options)
      tracks.push(...stream.getTracks())
      return stream
    }""")
    page.goto(url)
    field=page.get_by_label("Message Aeris")
    def ask(q,expected):
        field.fill(q)
        field.press('Enter')
        expect(page.get_by_text(expected,exact=False).last).to_be_visible(timeout=50000)
        assert page.evaluate("tracks.length>0&&tracks.every(t=>t.readyState==='ended')")
        print('PASS',q,expected)
    ask('are you see me now','couldn’t detect a face')
    sample=Path(matplotlib.get_data_path())/"sample_data/grace_hopper.jpg"
    page.evaluate("""async data=>{
        const photo=new Image()
        photo.src=data
        await photo.decode()
        const proto=CanvasRenderingContext2D.prototype,draw=proto.drawImage
        proto.drawImage=function(src,...args){
          return draw.call(this,src instanceof HTMLVideoElement?photo:src,...args)
        }
    }""","data:image/jpeg;base64,"+base64.b64encode(sample.read_bytes()).decode())
    ask('Kai, are you see me now?','I see one face')
    page.evaluate("""()=>{
        const proto=CanvasRenderingContext2D.prototype
        proto.drawImage=function(){
            this.fillStyle='white';this.fillRect(0,0,640,480)
            this.fillStyle='black';this.font='bold 62px Arial'
            this.fillText('PAPER 8251',80,200)
        }
    }""")
    ask("What am I holding?", "Checked holding")
    ask("What color is the object in my hand?", "Checked color")
    ask("What can you see through my camera?", "Checked scene")
    ask("Read the label I am holding", "8251")
    assert scenes==["holding","color","scene","text"]
    page.evaluate("window.denied=true")
    ask('Naan theriyudha?','Camera access was denied')
    assert not any('/turn' in u for u in sent),sent
    browser.close()
