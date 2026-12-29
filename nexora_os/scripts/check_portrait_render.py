"""Compare actual rendered quiet, speech and return-to-rest frames on both rigs."""
from pathlib import Path
import sys,tempfile,subprocess,base64
from io import BytesIO
import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from backend.live_voice import render,Speech
study="--study" in sys.argv
human="--human" in sys.argv or study
frontend=root/"frontend"
out=root/"docs/artifacts/companion"
if study:out=out/"study-v2"
out.mkdir(parents=True,exist_ok=True)
with tempfile.TemporaryDirectory() as tmp,sync_playwright() as pw:
    bundle=Path(tmp)/'check.js'
    subprocess.run([str(frontend/'node_modules/.bin/esbuild.cmd'),'test-portrait-render.ts','--bundle','--outfile='+str(bundle)],cwd=frontend,check=True)
    files={}
    for name,person,model in [('Kai','man','kai'),('Mira','woman','mira-face')]:
        if human:model=name.lower()+'-human'
        files[name+'.glb']=(((root/'art/characters/study-v2' if study else frontend/'src/assets')/(model+'.glb')).read_bytes(),'model/gltf-binary')
        files[name+'.wav']=(render(Speech(text='Hello, how are you doing today?',person=person),False)[0],'audio/wav')
    def route(r):
        if r.request.url=='http://localhost/':
            return r.fulfill(body='<body></body>',content_type='text/html')
        data,kind=files[r.request.url.split('/')[-1]]
        r.fulfill(body=data,content_type=kind)
    browser=pw.chromium.launch(channel='msedge',args=['--mute-audio','--use-angle=swiftshader'])
    page=browser.new_page()
    page.route('**/*',route)
    page.goto('http://localhost/')
    page.add_script_tag(path=bundle)
    results=page.evaluate('human=>window.check(human)',human)
    assert len(results)==10
    for frame in results:
        name=frame['name']
        state=frame['state']
        png=base64.b64decode(frame['image'].split(',')[1])
        pixels=np.asarray(Image.open(BytesIO(png))).astype(int)
        if state=='quiet':base=pixels
        if state=='talk':
            diff=np.max(abs(pixels-base),axis=2)>12
            assert diff[230:345,130:270].sum()>60,name
            assert diff[:201].sum()==0,name
            print(name,'changed mouth pixels',int(diff.sum()),'jaw',round(frame['jaw'],2),'round',round(frame['round'],2))
        if state=='reset':
            assert np.array_equal(base,pixels)
            print(name,'rest restored exactly')
        else:
            (out/(name+('-human-' if human else '-')+state+'.png')).write_bytes(png)
    browser.close()