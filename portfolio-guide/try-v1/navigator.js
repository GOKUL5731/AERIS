import {openDemo} from './demos.js'
const $=id=>document.getElementById(id),guide=$('aGuide'),reply=$('aReply'),body=$('aBody'),orb=$('aLight'),ctx=orb.getContext('2d'),reduce=matchMedia('(prefers-reduced-motion:reduce)')
let action=0,selected=null,voice=false,listen,phase='idle',step=-1,prev=0,elapsed=0
function draw(now){
 if(now-prev>(guide.classList.contains('mini')?190:85)&&!document.hidden&&!document.querySelector('dialog[open]')){
 elapsed+=Math.min(.1,(now-prev)/1000);prev=now
 window.drawAeris(ctx,elapsed,elapsed*.48,.28,phase,true,window.orbEnergy[phase])
 }
 if(!reduce.matches)requestAnimationFrame(draw)
}
draw(99)
function stopSpeech(){if(listen){listen.onresult=null;listen.abort();listen=null}window.speechSynthesis?.cancel();phase='idle';$('aSpeak').textContent='Speak'}
function expand(on){
 guide.classList.toggle('open',on);guide.classList.remove('mini');body.hidden=!on
 $('aToggle').setAttribute('aria-expanded',String(on));$('aGreet').textContent=on?'Portfolio guide':'Hi, want a quick tour?'
 if(!on){halt();cancelMove();stopSpeech()}
}
function mini(){cancelMove();expand(false);guide.classList.add('mini')}
$('aToggle').onclick=()=>expand(body.hidden)
$('aHide').onclick=mini
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!body.hidden){mini();$('aToggle').focus()}})
document.addEventListener('visibilitychange',()=>{if(document.hidden){pause();cancelMove();stopSpeech()}})
if(location.hash)mini()
else setTimeout(()=>{if(body.hidden&&!guide.matches(':hover,:focus-within'))mini()},11000)
window.addEventListener('scroll',()=>{if(body.hidden&&scrollY>160)mini()},{passive:true})
function say(t){
 if(!voice||!window.speechSynthesis)return
 speechSynthesis.cancel()
 const u=new SpeechSynthesisUtterance(t);u.lang='en-IN'
 u.onstart=()=>phase='speak';u.onend=u.onerror=()=>phase='idle';speechSynthesis.speak(u)
}
function choices(list){
 $('aChoices').replaceChildren(...list.map(([name,fn])=>{const b=document.createElement('button');b.textContent=name;b.onclick=fn;return b}))
}
function home(){
 halt()
 selected=null;step=-1
 choices([['Auto tour',()=>tour(0,true)],['Projects',()=>browse(0)],['Skills',()=>go('skills')],['Experience',()=>go('experience')],['Contact',contact],['More controls',controls]])
}
function controls(){
 choices([['Quick tour',()=>tour(0)],...(window.speechSynthesis?[['Voice tour',()=>{if(!voice)$('aAudio').click();tour(0,true)}]]:[]),
 ['Try BioKey',()=>launch(true)],['Run SQL',()=>launch(false)],['Résumé',()=>question('resume')],['Commands',()=>question('help')],['Menu',home]])
}
function tell(t){reply.textContent=t;
 $('aProgress').hidden=!/^\d of 5/.test(t)
 if(!$('aProgress').hidden)$('aProgress').replaceChildren(...Array.from({length:5},(_,i)=>{const n=document.createElement('i');if(i<=step)n.className='done';return n}))
 if(!reduce.matches)reply.animate([{opacity:.3,translate:'0 5px'},{opacity:1,translate:'0 0'}],{duration:230})
 guide.scrollTop=0;say(t)}
const sections={
 projects:'Explore nine projects. Open Details for the approach and test results, or GitHub for the code.',
 about:'Try the three models. Voice opens this guide, Vision offers a local face scan, and Data lets you edit SQL.',
 skills:'Gokul works with Python, SQL and JavaScript. Expand a skill group to see how he uses it.',
 experience:'Gokul has completed two web development internships and expects to graduate in 2027.',
 contact:'Reach Gokul at portfolio@example.org. His email and professional links are here.'}
const ids=Object.keys(sections)
function move(id){point($(id).querySelector('h2')||$(id),null,'start')}
function go(id){
 home();move(id);tell(sections[id])
 if(id==='projects')choices([['Browse projects',()=>browse(0)],...Array.from(document.querySelectorAll('[data-filter]'),b=>[b.textContent.trim(),()=>filterBy(b)]),['Menu',home]])
 if(id==='skills'||id==='experience'){
  const buttons=document.querySelectorAll(id==='skills'?'.skillBtn':'.careerTabs button')
  choices([...Array.from(buttons,b=>[b.innerText.trim().replace(/^\d+\s*/,''),()=>press(b,'Showing '+b.innerText.trim()+'.',true)]),['Menu',home]])
 }
}
let timer,playing=false
function halt(){clearTimeout(timer);playing=false}
function pause(){
 if(!playing)return
 halt();cancelMove();stopSpeech();tourButtons()
}
function tourButtons(){
 choices([...(step?[['Back',()=>tour(step-1,playing)]]:[]),
 [playing?'Pause':'Resume',()=>playing?pause():tour(step,true)],
 [step===ids.length-1?'Finish':'Next →',()=>tour(step+1,playing)],['End tour',mini]])
}
function tour(i,auto=false){
 halt();selected=null
 if(i>=ids.length)return contact()
 step=Math.max(0,i);playing=auto
 const id=ids[step]
 move(id);tell((step+1)+' of '+ids.length+'. '+sections[id]);tourButtons()
 if(auto){
  const advance=()=>{
   if(!playing)return
   if(voice&&window.speechSynthesis?.speaking)timer=setTimeout(advance,500)
   else tour(step+1,true)
  }
  timer=setTimeout(advance,Math.max(7500,sections[id].split(' ').length*470))
 }
}
for(const ev of ['wheel','touchmove','pointerdown','keydown'])document.addEventListener(ev,e=>{
 if(!guide.contains(e.target)||e.target===$('aInput')||e.target===$('aSpeak'))pause()
},{capture:true,passive:true})
function linkChoice(label,link){
 return [label,()=>window.open(link.href,'_blank','noopener,noreferrer')]
}
function contact(){
 go('contact')
 choices([linkChoice('LinkedIn',one('.social a[href*="linkedin.com"]')),linkChoice('GitHub',one('.social a[href*="github.com"]')),
 ['Write email',()=>one('.flight').click()],['Copy email',()=>$('copyMail').click()],['Résumé',()=>question('resume')],['Menu',home]])
}
const cards=()=>Array.from(document.querySelectorAll('article.project'))
const visible=()=>cards().filter(card=>!card.hidden)
function filterBy(button){
 selected=null;step=-1
 point(button,()=>{
  button.click()
  const list=visible()
  tell(button.textContent.trim()+' · '+list.length+' projects. '+list.map(c=>c.querySelector('h3').textContent).join(', ')+'.')
  choices([['Browse results',()=>browse(0)],['Filters',()=>go('projects')],['Menu',home]])
 },'start')
}
function browse(index){
 const list=visible()
 if(!list.length)return go('projects')
 showCard(list[(index+list.length)%list.length])
}
function showCard(card,details=false){
 halt();step=-1;selected=card
 if(card.hidden)one('[data-filter="all"]').click()
 const list=visible(),index=list.indexOf(card)
 const title=card.querySelector('h3').textContent
 const button=card.querySelector('.actions button')
 point(details?button:card.querySelector('.tile'),details?()=>button.click():null,'start')
 tell((index+1)+' / '+list.length+' · '+title+'. '+card.querySelector('.projectbody>p').textContent)
 const repo=card.querySelector('a[href^="https://github.com/"]')
 choices([['← Previous',()=>browse(index-1)],['Next →',()=>browse(index+1)],['Details',()=>showCard(card,true)],
 ...(repo?[linkChoice('Source code',repo)]:[]),['Filters',()=>go('projects')],['Menu',home]])
}
function launch(bio){mini();openDemo(bio)}
const pointer=document.createElement('div')
pointer.id='guidePointer';pointer.setAttribute('aria-hidden','true')
pointer.innerHTML='<svg viewBox="0 0 28 30" width="26" height="28"><path d="M2 2L24 15L14 17L10 27Z" fill="#ff6927" stroke="#fff2df" stroke-width="2"/></svg><span>AERIS</span>'
document.body.append(pointer)

function cancelMove(){
 action++;document.getElementById("guidePointer")?.getAnimations().forEach(a=>a.cancel())
}
for(const ev of ['wheel','pointerdown','keydown'])document.addEventListener(ev,cancelMove,{capture:true,passive:true})
function point(target,activate,align='center'){
 cancelMove()
 const ticket=action
 const box=target.getBoundingClientRect(),bounds=$('aLight').getBoundingClientRect()
 const top=align==='start'?Math.max(98,innerWidth*.066):Math.max(102,(innerHeight-Math.min(box.height,innerHeight*.6))*(innerWidth<620?.22:.46))
 const dest=Math.max(0,Math.min(document.documentElement.scrollHeight-innerHeight,scrollY+box.top-top))
 const from=scrollY,duration=reduce.matches?0:Math.min(820,360+Math.abs(dest-from)*.08)
 const start=performance.now()
 function frame(now){
  if(action!==ticket)return
  const p=duration?Math.min(1,Math.max(0,(now-start)/duration)):1
  scrollTo({top:from+(dest-from)*(1-Math.pow(1-p,3)),behavior:'instant'})
  const r=target.getBoundingClientRect()
  const x=Math.max(8,Math.min(innerWidth-77,r.left+Math.min(r.width*.55,163)))
  const y=Math.min(innerHeight-64,r.top+Math.min(32,r.height*.58))
  const k=p*p*(3-2*p)
  pointer.style.transform='translate('+(bounds.x+22+(x-bounds.x-22)*k)+'px,'+(bounds.y+22+(y-bounds.y-22)*k-84*Math.sin(Math.PI*p))+'px)'
  if(p<1){requestAnimationFrame(frame);return}
  if(!reduce.matches){
   pointer.animate([{opacity:1},{opacity:1,offset:.45},{opacity:0}],{duration:675})
   target.animate([{outline:'2px solid #ff7f42',outlineOffset:'3px'},{outline:'2px solid transparent',outlineOffset:'9px'}],{duration:840})
  }
  if(activate)activate()
 }
 if(duration)pointer.animate([{opacity:0},{opacity:1,offset:.2},{opacity:1}],{duration})
 requestAnimationFrame(frame)
}
function press(el,txt,check=false){if(!el)return;
 tell(txt)
 point(el,()=>{if(el.tagName!=='DETAILS'&&(!check||el.getAttribute('aria-expanded')!=='true'))el.click()})
}
const one=s=>document.querySelector(s)
function route(t){
 const match=(re)=>re.test(t)
 if(match(/^(stop|cancel|close|hide|end tour|stop tour)$/)){cancelMove();mini();return true}
 if(match(/scroll (down|up)|page (down|up)|^(up|down)$/)){
  const sign=match(/up/)?-1:1
  window.scrollBy({top:sign*innerHeight*.74,behavior:reduce.matches?'instant':'smooth'})
  tell(sign>0?'Moving down.':'Moving up.');return true
 }
 if(match(/^(go |scroll |back |take me )?(to )?(the )?(home|top|start|bottom|footer)( page)?$/)){
  if(match(/bottom|footer/))go('contact')
  else{point(one('.cover'),null,'start');tell('Back at the introduction.')}
  return true
 }
 if(match(/click view work|press view work/)){press(one('.worklink'),'Opening selected work.');return true}
 if(match(/(show|open|click|choose|select|switch|go to|filter|press|view|take me|see)/)){
  const filter=match(/full ?stack/)?'fullstack':match(/systems/)?'systems':match(/vision (work|projects|filter)/)?'vision':match(/ai (and )?(ml|projects|work)|machine learning projects/)?'ai':match(/all (projects|work)/)?'all':''
  if(filter){
   const b=one('[data-filter="'+filter+'"]')
   filterBy(b);return true
  }
  const field=match(/backend/)?2:match(/cloud|tools/)?3:match(/language/)?1:match(/ai (and )?data/)?0:-1
  if(field>=0){
   const b=document.querySelectorAll('.skillBtn')[field]
   press(b,'Here are the tools Gokul uses.',true);return true
  }
  if(match(/internship|education|all experience/)){
   const b=document.querySelectorAll('.careerTabs button')[match(/internship/)?1:match(/education/)?2:0]
   press(b,'Showing '+b.textContent.toLowerCase()+' in the timeline.');return true
  }
  if(match(/awards|training|credentials/)){
   const el=document.querySelectorAll('.timeline summary')[match(/awards/)?0:1]
   press(el.parentElement.open?el.parentElement:el,'Here are the details.',false);return true
  }
  if(match(/\b(vision|voice|data)\b/)&&!match(/project|work|sql/)){
   const b=document.querySelectorAll('.steps button')[match(/vision/)?1:match(/voice/)?0:2]
   press(b,'Switching the About section to '+b.textContent.slice(2).trim()+'.');return true
  }
  if(match(/search/) && !match(/acos/)){press($('find'),'Opening project search.');return true}
  if(match(/details/) && selected&&!match(/aeris|bio|analytics|form|click|acos|life|aios|meeting/)){
   press(selected.querySelector('.actions button'),'Opening project details.');return true
  }
 }
 if(match(/^(click |press |open )?(talk to aeris|voice guide)$/)){tell('I’m ready. Ask about any project or say “Show internships”.');return true}
 if(match(/help|commands|what can you do/)){
  tell('Try “Scroll down”, “Click Systems”, “Open BioKey details”, “Show internships”, “Show cloud tools” or “Go home”.');return true
 }
 return false
}

function question(q){
 const t=q.toLowerCase().replace(/[^a-z0-9 ]/g,' ').replace(/\s+/g,' ').trim().replace(/^((hey |ok )?(aeris|aries) )?(please )?(?=(click|show|scroll|open|go|take|switch|run|select|find|tell|press|what|start|stop|move)\b)/,'').replace(/\s+/g,' ').replace('move down','scroll down').replace('move up','scroll up');if(!t)return
 $('aInput').value='';cancelMove()
 if(/^(pause|pause tour|hold on)$/.test(t))return pause()
 if(/^(resume|continue|resume tour|continue tour)$/.test(t)&&step>=0)return tour(step,true)
 if(/^(go )?(next|previous|back)( one| project| section)?$/.test(t)){
  const delta=t.includes('next')?1:-1
  if(selected||t.includes('project'))return browse(selected?visible().indexOf(selected)+delta:0)
  return tour(Math.max(0,step+delta),playing)
 }
 const prior=selected
 home()
 if(/^(menu|main menu|start over)$/.test(t))return tell('Where would you like to go?')
 if(/\b(auto|automatic|guided|voice|hands free) tour\b|show me around|walk me through/.test(t)){
  if(t.includes('voice')&&!voice&&window.speechSynthesis)$('aAudio').click()
  return tour(0,true)
 }
 if(/\b(linkedin|contact|email|reach|hire|phone|call)\b/.test(t))return contact()
 const compact=t.replaceAll(' ','').replace('analyticssql','analyticsql').replace('clicktofix','click2fix')
 const named=cards().find(c=>compact.includes(c.id.replaceAll('-',''))||c.id==='formmate-ai'&&compact.includes('formmate')||c.id==='aeris'&&compact.includes('aries'))
 const ordinal=t.match(/\b(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|last) (?:one|project|result)\b|\bproject (?:number )?(\d+)\b/)
 if(ordinal&&!named){
  const n=ordinal[2]?Number(ordinal[2])-1:ordinal[1]==='last'?visible().length-1:'first second third fourth fifth sixth seventh eighth ninth'.split(' ').indexOf(ordinal[1])
  return visible()[n]?showCard(visible()[n],t.includes('details')):tell('There are '+visible().length+' projects in this view.')
 }
 if(/github|source code|repository|repo\b/.test(t)){
  if(named||prior)return showCard(named||prior)
  return contact()
 }
 if(prior&&!named&&/\b(details|more about (it|this)|open (it|this))\b/.test(t))return showCard(prior,true)
 if(named&&!/try bio|scan|unlock|talk to aeris|run sql/.test(t))return showCard(named,/\b(open|click|details)\b/.test(t))
 if(route(t))return
 if(/tour|guide me/.test(t))return tour(0)
 if(/scan|try bio|unlock/.test(t))return launch(true)
 if(/run (live )?sql|try sql|test sql|query editor/.test(t))return launch(false)
 if(/email|contact|reach|hire/.test(t))return go('contact')
 if(/resume|cv|rsum/.test(t)){tell('Open Gokul’s one-page résumé as a PDF.');return choices([['View résumé',()=>window.open('assets/resume.pdf','_blank','noopener')],['Menu',home]])}
 if(/intern|experience|education|graduate/.test(t))return go('experience')
 if(/skills|stack|languages/.test(t))return go('skills')
 if(/find|search|built|which project|recommend/.test(t)){
  const words=t.split(' ').filter(w=>w.length>3&&!/^(find|search|built|which|project|projects|recommend|about|show|with|using|that|does|gokul)$/.test(w))
  const hits=cards().filter(c=>words.some(w=>c.querySelector('.projectbody').textContent.toLowerCase().includes(w)))
  if(hits.length===1)return showCard(hits[0])
  if(hits.length){
   tell('These projects mention your keywords. Choose one to explore.')
   return choices([...hits.map(c=>[c.querySelector('h3').textContent,()=>showCard(c)]),['Menu',home]])
  }
 }
 if(/project|work|github|recommend/.test(t))return go('projects')
 if(/about|who|gokul/.test(t))return go('about')
 tell('I can guide you through Gokul’s portfolio. Try “Show projects”, “Tell me about AERIS”, “Run SQL” or “Contact”.')
}
$('aForm').onsubmit=e=>{e.preventDefault();question($('aInput').value)}
$('aAudio').onclick=()=>{voice=!voice;$('aAudio').textContent='Voice replies '+(voice?'on':'off');$('aAudio').setAttribute('aria-pressed',String(voice));if(voice)say(reply.textContent);else stopSpeech()}
if(!window.speechSynthesis)$('aAudio').hidden=true
const SR=window.SpeechRecognition||window.webkitSpeechRecognition
if(!SR||!isSecureContext){$('aSpeak').hidden=true;$('aPrivacy').textContent='Text mode. Voice input needs a compatible browser on HTTPS.'}
$('aSpeak').onclick=()=>{
 if(listen){stopSpeech();return}
 stopSpeech()
 const r=listen=new SR();r.lang='en-IN';r.continuous=false;r.interimResults=false
 $('aSpeak').textContent='Stop listening';phase='listen'
 r.onresult=e=>{if(listen!==r)return;listen=null;phase='idle';$('aSpeak').textContent='Speak';question(e.results[0][0].transcript)}
 r.onerror=()=>{if(listen===r)reply.textContent='I couldn’t hear that. Try again or type your question.'}
 r.onend=()=>{if(listen===r){listen=null;phase='idle';$('aSpeak').textContent='Speak'}}
 try{r.start()}catch{stopSpeech();reply.textContent='Voice unavailable. Please type your question.'}
}
const tryNow=$('tryNow'),art=$('signalArt')
let mode=0
art.addEventListener('shape',e=>{mode=e.detail;tryNow.textContent=['Talk to AERIS','Try face scan','Run live SQL'][mode]})
tryNow.onclick=()=>{if(mode)return launch(mode===1);expand(true);home();tell('Hi, I’m AERIS. Ask about Gokul’s projects or choose a quick tour.');$('aInput').focus({preventScroll:true})}
home()
reply.textContent='I’m Aeris. I can guide you through Gokul’s work, open a case study or help you get in touch. Where shall we start?'
$('aGreet').textContent='Explore with Aeris →'
