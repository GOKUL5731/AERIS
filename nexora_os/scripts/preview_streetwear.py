"""Render the clothing study offline, without modifying the Aeris build or avatar preferences."""
import subprocess
from pathlib import Path
from playwright.sync_api import sync_playwright

root=Path(__file__).resolve().parents[1]
out=root/'docs/artifacts/companion/brooklyn-v2'
bundle=r"""
const esbuild=require("esbuild"), fs=require("fs")
esbuild.build({write:false,bundle:true,minify:true,define:{"process.env.NODE_ENV":'"production"'},
  stdin:{resolveDir:process.cwd(),loader:'jsx',contents:`
    import React from 'react'
    import {createRoot} from 'react-dom/client'
    import Body from './src/components/AerisBody'
    const root=createRoot(document.getElementById("root"))
    window.pose=(motion='stand',angle=0)=>{
      window.angle=angle
      root.render(<Body man={false} full={true} motion={motion} phase="Ready" mood="warm" direction={1} gaze={{current:null}} level={{current:0}}/>)
    }
    window.pose()`},
  plugins:[{name:'wardrobe',setup(build){
    build.onLoad({filter:/AerisBody\.tsx$/},args=>{
      const source=fs.readFileSync(args.path,'utf8')
      const contents=source.replace('const a=leg.upper',`
         if(motion==='stand'){
            ax=s*.39; ay=-1; az=.08
            ex=-s*.41; ey=-1; ez=.52; leg.wrist.rotation.z=s*(-.92)
         }
         const a=leg.upper`).replace('leg.thigh(s*.065','leg.thigh(motion==="stand"?(s>0?.16:.02):s*.065').replace('leg.shin(0,','leg.shin(motion==="stand"?(s>0?.25:.115):0,').replace('leg.foot(0,','leg.foot(motion==="stand"?(s>0?.055:-.10):0,').replace('const round=speaking','if(motion==="stand") group.current.rotation.y+=(window.angle-group.current.rotation.y)*ease;const round=speaking')
      if(!contents.includes('window.angle'))throw Error('Pose hook missing')
      return {contents,loader:'tsx'}
    })
  }}]
}).then(r=>process.stdout.write(r.outputFiles[0].contents))
"""
js=subprocess.check_output(['node','-e',bundle],cwd=root/'frontend')
html="""<style>body{margin:0;background:#8d919f}
#root{height:100vh}body:before{content:"";position:absolute;bottom:7.5%;width:55%;left:30%;height:3%;background:#34324255;filter:blur(9px);border-radius:50%}</style><div id="root"></div><script src="/study.js"></script>"""
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel='msedge',args=['--use-angle=swiftshader','--enable-unsafe-swiftshader'])
    page=browser.new_page(viewport=dict(width=440,height=860))
    def route(r):
        if r.request.url.endswith('/study.js'):
            return r.fulfill(body=js,content_type='application/javascript')
        if '/aeris-mira.vrm' in r.request.url:
            return r.fulfill(path=out/'mira-brooklyn.vrm',content_type='model/gltf-binary')
        return r.fulfill(body=html,content_type='text/html')
    page.route('**/*',route)
    page.on('pageerror',lambda e:print(str(e)[:200]))
    page.goto('http://localhost/')
    page.wait_for_selector('canvas[data-character=Mira]',timeout=15000)
    for name,angle in [('front',0),('quarter',-.61),('back',2.8),('sit',0),('walk',0)]:
        motion=name if name in ('sit','walk') else 'stand'
        page.evaluate('([m,a])=>window.pose(m,a)',[motion,angle])
        page.wait_for_selector(f'canvas[data-motion="{motion}"]')
        page.wait_for_timeout(1450 if name in ('front','sit') else 1150)
        page.screenshot(path=out/f'{name}.png')
        print(name,flush=True)
    browser.close()
