"""Measure card layout during filter transitions as well as after settling."""
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
import sys
base=Path(__file__).resolve().parent
url='https://gokul-portfolio-2026.s3.eu-north-1.amazonaws.com/index.html#projects'
measure="""() => {
 const all=Array.from(document.querySelectorAll('#projects article.project'))
 let errors=[], observations=0, animations=0
 function inspect(filter,phase){
  for(const card of all){
   const shown=filter==='all'||card.dataset.cat.split(' ').includes(filter)
   if(!!card.offsetWidth!==shown){errors.push([phase,filter,card.id,'visibility']);continue}
   if(!shown)continue
   observations++
   const rect=s=>card.querySelector(s).getBoundingClientRect()
   const title=rect('h3'),tile=rect('.tile'),actions=rect('.actions'),desc=rect('.projectbody>p')
   if(title.bottom>tile.bottom+1 || title.top<tile.top-1)
    errors.push([phase,filter,card.id,'title outside image by',Math.round(title.bottom-tile.bottom)])
   if(title.right>tile.right+1 || card.scrollWidth>card.clientWidth+1)errors.push([phase,filter,card.id,'horizontal overflow'])
   if(actions.top<desc.bottom || actions.bottom>card.getBoundingClientRect().bottom+1)errors.push([phase,filter,card.id,'actions'])
   const toggle=card.querySelector('.viewModel')
   if(toggle?.offsetWidth){
    const b=toggle.getBoundingClientRect()
    if(b.top<title.bottom&&b.bottom>title.top&&b.left<title.right)errors.push([phase,filter,card.id,'3D toggle overlaps title'])
   }
  }
 }
 for(const btn of document.querySelectorAll('#projects button[data-filter]')){
   btn.click()
   const effects=document.getAnimations().filter(a=>a.id==='filter-in')
   for(const a of effects){a.pause();a.currentTime=145}
   animations+=effects.length
   inspect(btn.dataset.filter,'during')
   for(const a of effects)a.finish()
   inspect(btn.dataset.filter,'after')
 }
 return {errors,observations,animations}
}"""
with sync_playwright() as p:
    with p.chromium.launch(channel='chrome',args=['--mute-audio']) as browser:
        page=browser.new_page(reduced_motion='no-preference')
        def route(r):
            u=urlsplit(r.request.url)
            if u.hostname!=urlsplit(url).hostname or u.path.endswith('aeris-counts.js'):return r.abort()
            if '--live' in sys.argv:return r.continue_()
            f=base/u.path.strip('/')
            if not f.is_file():f=base.parents[1]/'Portfolio-Studio'/u.path.strip('/')
            if f.is_file():return r.fulfill(path=f)
            r.abort()
        page.route('**/*',route)
        page.goto(url,wait_until='load',timeout=45000)
        issues=[]
        for mode in ['no-preference','reduce']:
            page.emulate_media(reduced_motion=mode)
            total=0
            for width in [320,390,600,760,761,844,970,971,1024,1100,1200,1440,1920]:
                page.set_viewport_size(dict(width=width,height=860))
                page.wait_for_timeout(80)
                info=page.evaluate(measure)
                assert info['observations']>=18
                assert bool(info['animations'])==(mode=='no-preference')
                total+=info['observations']
                if info['errors']:
                    issues.append((mode,width,len(info['errors']),info['errors'][0],info['errors'][-1]))
            print(mode,total,'observations')
        for issue in issues:print(issue)
        assert not issues
