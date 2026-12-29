"""Render both built clients, exercise camera, local OCR and inspect all exports."""
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
from pathlib import Path
import tempfile,threading,zipfile,io,re
from xml.etree.ElementTree import fromstring
from PIL import Image,ImageDraw,ImageFont
from playwright.sync_api import sync_playwright,expect
from pypdf import PdfReader

root=Path(__file__).resolve().parents[1]
directory=root/"cloud/companion"
html=(directory/"mobile.html").read_text(encoding="utf8")
for key,name in [("MEDIA","media"),("DEVICE_PANEL","panel"),("EMBER_RENDERER","renderer.generated")]:
    html=html.replace("/* "+key+" */",(directory/(name+".html")).read_text(encoding="utf8"))
policy=re.search(r"'Content-Security-Policy':\"(.+)\"",(directory/"worker.js").read_text(encoding="utf8"))[1]
nonce="abcdefghijklmnopqrstuvwx"
policy=policy.replace('"+nonce+"',nonce)
html=html.replace("__nonce__",nonce)


class Files(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def do_GET(self):
        name=self.path.split("?")[0]
        if name=="/" and mobile:
            data=html.encode()
        else:
            path=(assets/(name.lstrip("/") or "index.html")).resolve()
            if not path.is_relative_to(assets) or not path.is_file():
                return self.send_error(404)
            data=path.read_bytes()
        self.send_response(200)
        if mobile and name=="/":self.send_header("Content-Security-Policy",policy)
        if name=="/assets/call/vision.js":
            self.send_header("Content-Security-Policy","default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'")
        mime={".wasm":"application/wasm",".js":"text/javascript",".css":"text/css",".gz":"application/octet-stream",
              ".html":"text/html",".woff2":"font/woff2","":"text/html"}
        self.send_header("Content-Type",mime.get(Path(name).suffix,"application/octet-stream"))
        self.end_headers()
        try:self.wfile.write(data)
        except (ConnectionAbortedError,ConnectionResetError,BrokenPipeError):
            if not name.startswith('/assets/call/'):raise
    def do_POST(self):
        self.send_response(200)
        self.send_header("Content-Type","application/json")
        self.end_headers()
        self.wfile.write(b'{"paired":true,"devices":[]}')


def run(page,tmp):
    errors=[]
    page.on("pageerror",lambda ex:errors.append(str(ex)))
    page.on("console",lambda msg:print(msg.text[:175]) if mobile and msg.type=="error" else None)
    page.on("dialog",lambda dialog:dialog.accept())
    page.set_default_timeout(10000)
    page.add_init_script("""Object.defineProperties(navigator,{
      canShare:{value:({files})=>files.length===1},
      share:{value:async({files})=>{window.shared=[files[0].name,files[0].size]}}
    })""")
    page.goto(url)
    if mobile:
        page.locator("#settings").click()
        page.locator("#scanPages").click()
    else:
        page.get_by_label("Scan and edit documents").click()
    box=page.get_by_role("dialog",name="Document scanner")
    expect(box).to_be_visible()
    def click(name):
        box.get_by_role("button",name=name,exact=True).click()
    click("Camera")
    expect(box.locator("[role=status]")).to_have_text(re.compile("Fit the whole|Camera unavailable"))
    print(box.locator("[role=status]").inner_text(), errors)
    click("Capture page")
    expect(box.get_by_text("Page 1 added.")).to_be_visible()
    click("Remove")
    image=Image.new("RGB",(1150,420),"white")
    draw=ImageDraw.Draw(image)
    draw.text((55,80),"Project Orchard",font=ImageFont.truetype("arial.ttf",76),fill="black")
    draw.text((55,230),"Meeting at noon",font=ImageFont.truetype("arial.ttf",64),fill="black")
    sample=tmp/"test.png"
    image.save(sample)
    box.locator('input[multiple]').set_input_files(sample)
    expect(box.locator("#preview canvas")).to_have_count(1)
    if mobile: box.get_by_label("Recognition language").select_option("eng+tam")
    click("Read text")
    field=box.get_by_label("Document text")
    expect(field).to_have_value(re.compile("Orchard"),timeout=45000)
    assert 'noon' in field.input_value()
    click("Read again")
    expect(box.locator("[role=status]")).to_contain_text("Text ready",timeout=45000)
    assert field.input_value().count("Orchard")==1
    tamil="\u0bb5\u0ba3\u0b95\u0bcd\u0b95\u0bae\u0bcd"
    field.fill("Project Orchard\nRescheduled for Friday\n"+tamil)
    box.locator('input[multiple]').set_input_files(sample)
    expect(box.locator("#counter")).to_have_text("2 / 2")
    click("Rotate")
    assert box.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
    samples={}
    for name in ["Word","PowerPoint","PDF","Scan PDF","Text"]:
        click(name)
        with page.expect_download() as event:
            box.get_by_role("link").click()
        raw=event.value.path().read_bytes()
        click("Share file")
        assert page.evaluate("window.shared")==[event.value.suggested_filename,len(raw)]
        samples[name]=tmp/event.value.suggested_filename
        samples[name].write_bytes(raw)
        if name.endswith("PDF"):
            pdf=PdfReader(io.BytesIO(raw))
            assert len(pdf.pages)==(2 if name=="Scan PDF" else 1)
            assert all(len(p.images)==1 for p in pdf.pages)
            text=pdf.pages[0].extract_text()
            if name=="Scan PDF":
                assert "Orchard" in text and "noon" in text and "Friday" not in text,repr(text)
                assert not pdf.pages[1].extract_text()
            else:
                assert "Friday" in text and tamil in text,repr(text)
        elif name=="Text":
            assert b"Rescheduled for Friday" in raw
        else:
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                assert z.testzip() is None
                xml=z.read("word/document.xml" if name=="Word" else "ppt/slides/slide1.xml")
                assert "Rescheduled for Friday" in "".join(fromstring(xml).itertext())
    picker=box.locator("#document")
    for name in ["Word","PowerPoint","Text","PDF","Scan PDF"]:
        picker.set_input_files(samples[name])
        state=box.locator("[role=status]")
        expect(state).to_have_text(re.compile("Working copy opened|Image PDF loaded|Could not open"))
        assert "Could not" not in state.inner_text(),state.inner_text()
        if name.endswith("PDF"):
            expect(box.locator("#counter")).to_have_text("1 / 2" if name=="Scan PDF" else "1 / 1")
            assert ("noon" in field.input_value() if name=="Scan PDF" else tamil in field.input_value() and "Friday" in field.input_value()),repr(field.input_value())
            click("Remove")
            continue
        assert "Friday" in field.input_value()
        field.fill(field.input_value().replace("Friday","Monday"))
        expect(box.locator("#share")).to_be_hidden()
        if name!="Text":expect(box.locator("#layout")).to_contain_text("keeps the layout")
        click(name)
        with page.expect_download() as event:
            box.get_by_role("link").click()
        result=event.value.path().read_bytes()
        if name=="Text":
            assert b"Monday" in result
        else:
            with zipfile.ZipFile(samples[name]) as old,zipfile.ZipFile(io.BytesIO(result)) as new:
                part="word/document.xml" if name=="Word" else "ppt/slides/slide1.xml"
                assert "Monday" in "".join(fromstring(new.read(part)).itertext())
                assert set(old.namelist())==set(new.namelist())
                assert all(old.read(n)==new.read(n) for n in old.namelist() if n!=part)
        picker.set_input_files({"name":"bad.docx","mimeType":"application/octet-stream","buffer":b"bad"})
        expect(state).to_contain_text("Could not open")
        assert "Monday" in field.input_value()
    while box.locator("#pages").is_visible():click("Remove")
    field.fill("Edited introduction")
    box.locator("input[multiple]").set_input_files(sample)
    expect(box.locator("#counter")).to_have_text("1 / 1")
    click("Read text")
    expect(field).to_have_value(re.compile("Orchard"),timeout=45000)
    assert field.input_value().startswith("Edited introduction")
    box.locator("input[multiple]").set_input_files(sample)
    expect(box.locator("#counter")).to_have_text("2 / 2")
    click("Read text")
    expect(box.locator("[role=status]")).to_contain_text("Text ready",timeout=45000)
    assert field.input_value().count("Orchard")==2
    sample_page=browser.new_page()
    sample_page.set_content("<p>Lunch on Tuesday</p>")
    sample_page.pdf(path=tmp/"searchable.pdf")
    sample_page.close()
    picker.set_input_files(tmp/"searchable.pdf")
    expect(field).to_have_value(re.compile("Lunch on Tuesday"))
    field.fill("Lunch on Wednesday")
    click("Word")
    with page.expect_download() as event:
        box.get_by_role("link").click()
    with zipfile.ZipFile(event.value.path()) as output:
        assert b"Wednesday" in output.read("word/document.xml")
    click("Close scanner")
    if mobile:
        page.evaluate("""()=>{
          const api=navigator.mediaDevices,open=api.getUserMedia.bind(api)
          window.videoAttempts=0
          const RealWorker=window.Worker
          window.visionAttempts=0
          window.Worker=class extends RealWorker{
            constructor(url,...args){
              super(url,...args)
              if(url==='/assets/call/vision.js'&&++visionAttempts===1){
                this.terminate()
                queueMicrotask(()=>this.onmessage({data:{error:true}}))
              }
            }
          }
          api.getUserMedia=options=>{
            if(options.video&&++videoAttempts===1)return Promise.reject(new DOMException("Device switching","NotFoundError"))
            return open(options)
          }
        }""")
        page.locator("#call").click()
        page.locator("#callCamera").click()
        preview=page.locator("#selfie")
        try:expect(preview).to_be_visible()
        except AssertionError:
            print(page.locator("body").inner_text()[:420],errors)
            raise
        assert page.evaluate("videoAttempts")==2
        expect(page.locator("#framing")).to_have_text("No face in frame",timeout=20000)
        assert page.evaluate("[visionAttempts,videoAttempts]")==[2,2]
        preview.evaluate("v=>window.testVideoTrack=v.srcObject.getVideoTracks()[0]")
        page.locator("#composer input").fill("are you see me now")
        page.locator("#send").click()
        expect(page.locator("#messages")).to_contain_text("a face in the frame")
        import base64, matplotlib
        photo=Path(matplotlib.get_data_path())/"sample_data/grace_hopper.jpg"
        page.evaluate("""async data=>{
            const original=window.createImageBitmap.bind(window)
            const portrait=await original(await (await fetch(data)).blob())
            window.createImageBitmap=src=>original(src===document.querySelector('#selfie')?portrait:src)
        }""","data:image/jpeg;base64,"+base64.b64encode(photo.read_bytes()).decode())
        expect(page.locator("#framing")).to_contain_text("Face", timeout=10000)
        page.locator("#composer input").fill("Mira, naan theriyudha?")
        page.locator("#send").click()
        expect(page.locator("#messages")).to_contain_text("I see one face")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        page.locator("#call").click()
        expect(preview).to_be_hidden()
        assert page.evaluate("testVideoTrack.readyState")== "ended"
        page.locator("#call").click()
        page.locator("#callCamera").click()
        try:expect(preview).to_be_visible()
        except AssertionError:
            print(page.locator("body").inner_text()[:420],errors)
            raise
        preview.evaluate("v=>window.testVideoTrack=v.srcObject.getVideoTracks()[0]")
        page.evaluate("window.dispatchEvent(new Event('pagehide'))")
        expect(preview).to_be_hidden()
        assert page.evaluate("testVideoTrack.readyState")== "ended"
        print("PASS camera call, negative and positive face detection, framing answers, hangup and pagehide")

    assert not errors,errors
    print("PASS", "phone" if mobile else "desktop","camera, OCR, edit, five exports and local round trips",flush=True)


with ThreadingHTTPServer(("127.0.0.1",0),Files) as server,tempfile.TemporaryDirectory() as tmp,sync_playwright() as pw:
    url="http://127.0.0.1:"+str(server.server_port)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    browser=pw.chromium.launch(channel="msedge",headless=True,args=["--use-fake-device-for-media-stream","--use-fake-ui-for-media-stream"])
    try:
        for mobile in [True,False]:
            assets=directory/"mobile-dist" if mobile else root/"frontend/dist"
            page=browser.new_page(viewport={"width":390 if mobile else 1340,"height":840},reduced_motion="reduce")
            blocked=[]
            def intercept(route):
                request=route.request
                if request.url.endswith("/cloud/speak"):
                    import wave,base64
                    clip=io.BytesIO()
                    with wave.open(clip,"wb") as output:
                        output.setparams((1,2,16000,0,"NONE","NONE"))
                        output.writeframes(bytes(6400))
                    return route.fulfill(json={"mp3":base64.b64encode(clip.getvalue()).decode()})
                if request.url.startswith((url+"/","data:","blob:")):
                    if request.method=="POST" and (request.url.endswith("/turn") or len(request.post_data or "")>2048):
                        blocked.append(request.url)
                        return route.abort()
                    return route.continue_()
                blocked.append(request.url)
                route.abort()
            page.route("**/*",intercept)
            run(page,Path(tmp))
            assert not blocked,blocked
            page.close()
    finally:
        browser.close()
        server.shutdown()
