from pathlib import Path
from playwright.sync_api import sync_playwright
import tempfile,subprocess,base64
root=Path(__file__).resolve().parents[1]
frontend=root/'frontend'
with tempfile.TemporaryDirectory() as tmp,sync_playwright() as pw:
 bundle=Path(tmp)/'preview.js'
 subprocess.run([str(frontend/'node_modules/.bin/esbuild.cmd'),'preview-originals.ts','--bundle','--outfile='+str(bundle)],cwd=frontend,check=True)
 browser=pw.chromium.launch(channel='msedge',args=['--mute-audio','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
 page=browser.new_page()
 paths={'Mira':root/'art/characters/source.vrm','Kai':frontend/'public/aeris-man.glb'}
 def route(r):
  key=r.request.url.split('/')[-1]
  if key in paths:return r.fulfill(path=paths[key],content_type='model/gltf-binary')
  r.fulfill(body='<body></body>',content_type='text/html')
 page.route('**/*',route)
 page.goto('http://localhost/')
 page.add_script_tag(path=bundle)
 png=page.evaluate('window.preview()')
 (root/'docs/artifacts/companion/First-Aeris.png').write_bytes(base64.b64decode(png.split(',')[1]))
 browser.close()
