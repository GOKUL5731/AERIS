"""Registered mobile browser, Windows offline. Inspect actual downloaded files."""
from pathlib import Path
import io,json,subprocess,sys
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
from pypdf import PdfReader
from PIL import Image
from docx import Document
from pptx import Presentation
from openpyxl import Workbook

root=Path(__file__).resolve().parents[1]
assets=root/"cloud/companion/mobile-dist"
server=subprocess.Popen(["node","test/reminder-server.cjs"],cwd=root/"cloud",
    stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,encoding="utf8")
try:
    url=server.stdout.readline().strip()
    assert url.startswith("http://127.0.0.1:")
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="msedge",headless=True,args=["--use-fake-device-for-media-stream","--use-fake-ui-for-media-stream"])
        p=browser.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
        errors=[]
        requests=[]
        p.on("pageerror",lambda e:errors.append(str(e)))
        p.on("request",lambda r:requests.append((r.url,r.post_data_buffer)))
        p.add_init_script("localStorage.setItem('aeris-auto-speak','off')")
        def serve(route):
            file=(assets/urlsplit(route.request.url).path.lstrip("/")).resolve()
            assert file.is_relative_to(assets)
            route.fulfill(path=file,content_type="text/javascript")
        p.route("**/assets/scan/*.js*",serve)
        p.route("**/assets/scan/scan.css",lambda r:r.fulfill(path=assets/"assets/scan/scan.css",content_type="text/css"))
        p.route("**/phone-table.js*",serve)
        p.goto(url)
        expect(p.locator("#pairButton")).to_have_text("Cloud")
        box=p.locator("#phonePdf")
        status=box.get_by_role("status")
        def send(text):
            p.locator("#composer input").fill(text)
            p.locator("#send").click()
        def office(name,doc):
            out=io.BytesIO()
            doc.save(out)
            p.locator("#pdfSource").set_input_files(dict(name=name,mimeType="application/octet-stream",buffer=out.getvalue()))
        def verify(n):
            expect(status).to_contain_text("ready.",timeout=18000)
            assert box.evaluate("el=>el.scrollWidth<=el.clientWidth+1")
            assert box.locator("img").evaluate("el=>el.naturalWidth===420")
            with p.expect_download() as event:
                box.get_by_role("link").click()
            reader=PdfReader(io.BytesIO(event.value.path().read_bytes()))
            assert len(reader.pages)==n
            return [page.extract_text() for page in reader.pages]
        def close():
            box.get_by_label("Close PDF").click()
            expect(box.locator("a[href]")).to_have_count(0)
        send("Convert my Excel workbook to PDF on my phone")
        expect(box).to_be_visible()
        book=Workbook()
        book.active.append(["ID","Region","Value","Hidden Column"])
        book.active.column_dimensions["D"].hidden=True
        for i in range(27):
            book.active.append([i,"PrivateNorth",i*10,"Never disclose"])
        book.active.append([30,"Never disclose",12])
        book.active.row_dimensions[29].hidden=True
        book.create_sheet("Returns").append(["City","Price"])
        book["Returns"].append(["சென்னை","=1+1"])
        hidden=book.create_sheet("Private")
        hidden.append(["Never disclose"])
        hidden.sheet_state="hidden"
        office("orders.xlsx",book)
        pages=verify(3)
        assert "260" in pages[1] and all("PrivateNorth" in t and "Region" in t for t in pages[:2])
        assert "சென்னை" in pages[2] and "Never disclose" not in str(pages)
        assert "1 error or uncached" in status.inner_text()
        close()
        send("Convert my Word document to PDF on my phone")
        doc=Document()
        doc.add_paragraph("PrivateNorth")
        doc.add_paragraph("வணக்கம்")
        office("letter.docx",doc)
        page=verify(1)[0]
        assert "PrivateNorth" in page and "வணக்கம்" in page
        deck=Presentation()
        for title in ["First private slide","Hidden slide","Last private slide"]:
            slide=deck.slides.add_slide(deck.slide_layouts[0])
            slide.shapes.title.text=title
            if title.startswith("Hidden"):slide._element.set("show","0")
        office("slides.pptx",deck)
        pages=verify(2)
        assert "First private" in pages[0] and "Last private" in pages[1] and "Hidden slide" not in str(pages)
        p.locator("#pdfSource").set_input_files(dict(name="bad.docx",mimeType="application/octet-stream",buffer=b"invalid"))
        expect(status).to_contain_text("Could not finish")
        expect(box.locator("a")).to_be_hidden()
        close()
        send("Turn my photos into a PDF")
        photos=[]
        for i,size in enumerate([(960,640),(480,800)]):
            out=io.BytesIO()
            Image.new("RGB",size,["red","blue"][i]).save(out,"PNG")
            photos.append(dict(name=str(i)+".png",mimeType="image/png",buffer=out.getvalue()))
        p.locator("#pdfPhotos").set_input_files(photos)
        assert verify(2)==["",""]
        close()
        send("Kai, scan a document to PDF")
        scanner=p.get_by_role("dialog",name="Document scanner")
        for n in [1,2]:
            if n==2:
                scanner.get_by_role("button",name="Camera",exact=True).click()
            expect(scanner.get_by_role("status")).to_contain_text("Fit the whole page")
            scanner.get_by_role("button",name="Capture page").click()
            expect(scanner.get_by_role("status")).to_contain_text("File ready")
            assert scanner.locator("video").evaluate("el=>!el.srcObject")
            with p.expect_download() as event:
                scanner.get_by_role("link").click()
            assert len(PdfReader(str(event.value.path())).pages)==n
        p.once("dialog",lambda dialog:dialog.accept())
        scanner.get_by_label("Close scanner").click()
        print("PASS two camera captures, automatic PDF creation and camera release")
        assert not [(u,len(b or b"")) for u,b in requests if u.endswith(("/turn","/speak","/table","/reports")) or b"PrivateNorth" in (b or b"")]
        print("PASS local Excel with repeated headers, hidden sheet, Tamil, Word, PowerPoint, invalid input, photos and no content upload")
        p.route("**/cloud/turn",lambda r:r.fulfill(json={"reply":"Local sample answer","delivery":[]}))
        send("Tell me a story")
        expect(p.locator(".reply").last).to_contain_text("Local sample answer")
        send("Save this reply as a PDF on my phone")
        assert "Local sample answer" in verify(1)[0]
        close()
        send("atha phone la pdf save pannu")
        assert "Local sample answer" in verify(1)[0]
        assert not errors,errors
        assert len([u for u,b in requests if u.endswith("/turn")])==1
        print("PASS English and Tanglish reply conversion without an additional server turn")
        close()
        p.unroute("**/cloud/turn")
        command="Create a PDF checklist for a science exhibition"
        result={"reply":"[ ] Pack cable\n[ ] Test projector\n[ ] Prepare display",
                "cloud":True,"pdfDraft":True,"delivery":[]}
        if "--model" in sys.argv:
            result=json.loads(subprocess.check_output(["node","test/phone-draft-local.mjs",command],
                                                      cwd=root/"cloud",timeout=60))
        items=result["reply"].splitlines()
        assert len(items)>=2 and all(item.startswith("[ ] ") for item in items)
        def draft(route):
            assert route.request.post_data_json["text"]==command
            route.fulfill(json=result)
        p.route("**/cloud/turn",draft)
        send(command)
        link=p.locator(".draft-file a")
        expect(link).to_be_visible(timeout=15000)
        expect(p.get_by_alt_text("First page of the draft PDF")).to_be_visible()
        assert p.locator(".draft-file").evaluate("el=>el.scrollWidth<=el.clientWidth+1")
        with p.expect_download() as event:
            link.click()
        reader=PdfReader(str(event.value.path()))
        assert len(reader.pages)==1
        text=reader.pages[0].extract_text()
        assert "".join(text.split())=="CHECKLISTAERIS/01"+"".join(result["reply"].split()),text
        print("PASS",len(items),"items match the downloaded PDF")
        send("Save that as a PDF")
        assert "".join(verify(1)[0].split()).endswith("".join(result["reply"].split()))
        close()
        assert len([u for u,b in requests if u.endswith("/turn")])==2
        blob=link.get_attribute("href")
        p.locator("#newChat").click()
        expect(link).to_have_count(0)
        assert p.evaluate("async u=>{try{await fetch(u);return false}catch{return true}}",blob)
        assert not errors,errors
        print("PASS single cloud request, inline searchable PDF download, follow-up offline and URL cleanup")
        browser.close()
finally:
    server.stdin.close()
    server.wait(timeout=10)
