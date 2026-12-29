from pathlib import Path
from playwright.sync_api import sync_playwright
import sys
p=Path(sys.argv[1])
with sync_playwright() as api:
 browser=api.chromium.launch(channel="msedge",args=["--use-angle=swiftshader","--mute-audio"])
 page=browser.new_page(viewport={"width":570,"height":570})
 page.on('pageerror',lambda e: print(str(e)[:180]))
 page.route('**/*',lambda r: r.fulfill(path=p,content_type='model/gltf-binary') if r.request.url=='http://localhost/model.glb' else r.fulfill(path='art/characters/view-model.js',content_type='text/javascript') if r.request.url=='http://localhost/view.js' else r.fulfill(body='<body style="margin:0"><script src="/view.js"></script>',content_type='text/html') if r.request.url=='http://localhost/' else r.abort())
 page.goto('http://localhost/')
 page.wait_for_function('document.title==="Ready"',timeout=18000)
 page.screenshot(path=str(Path('art/characters')/(p.stem+'-preview.png')))
 browser.close()