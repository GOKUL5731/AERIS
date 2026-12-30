(() => {
 const one=s=>document.querySelector(s), all=s=>[...document.querySelectorAll(s)]
 const host=document.createElement('aside')
 host.id='aeris-guide'
 host.setAttribute('aria-label','Aeris portfolio guide')
 document.body.append(host)
 const root=host.attachShadow({mode:'open'})
 root.innerHTML=`<style>
 :host{position:fixed;right:clamp(12px,2vw,28px);bottom:max(14px,env(safe-area-inset-bottom));z-index:920;font:14px/1.5 Inter,system-ui;color:#eee;letter-spacing:normal;text-align:left}
 *{box-sizing:border-box}section{background:#141416f7;border:1px solid #ffffff30;border-radius:22px;box-shadow:0 8px 38px #0009;max-width:calc(100vw - 24px);overflow:auto;max-height:75dvh}
 button,input{font:inherit;color:inherit;border:1px solid #ffffff32;border-radius:12px;padding:8px 11px;background:transparent;cursor:pointer}
 button:hover,button[aria-pressed=true]{background:#fff2}button:focus-visible,input:focus-visible{outline:2px solid #ffb892;outline-offset:-2px}
 header,form,nav,footer{display:flex;align-items:center;gap:6px}header{justify-content:space-between}
 header button{border:none;display:flex;align-items:center;gap:10px}i{display:block;width:29px;height:29px;border-radius:50%;background:radial-gradient(circle,#fff8da 2%,#ffab52 10%,#351304 29%,#e96b24 43%,#321a11 56%,#ffba71 66%,transparent 70%);box-shadow:0 0 16px #ff752955}
 strong{letter-spacing:2px;font: bold 12px monospace}main{width:345px;max-width:100%;padding:0 16px 14px}
 p{margin:6px 0 14px;line-height:1.6}nav{flex-wrap:wrap}nav button:first-child,form button{background:#ffaf80;color:#1c1009;font-weight:600}
 form{margin-top:14px}input{min-width:0;flex:1;cursor:text;font-size:16px;background:#080809}
 footer button{font-size:12px;border:0;padding:8px 5px;color:#ddd}small{display:block;font-size:11px;color:#aaa}
 @media(max-width:650px){section{max-height:50dvh}button{padding:7px 9px}}
 </style><section><header><button id="toggle" aria-controls="panel" aria-expanded="false"><i></i><strong>AERIS</strong><span>Take a tour</span></button><button id="hide" aria-label="Minimize guide">×</button></header>
 <main id="panel" hidden><p aria-live="polite"></p><nav aria-label="Guide actions"></nav>
 <form><input aria-label="Ask Aeris" maxlength="180" placeholder="Ask about Gokul…"><button aria-label="Send">→</button></form>
 <footer><button id="mic">Speak</button><button id="audio" aria-pressed="false">Voice replies off</button><button id="menu">Menu</button></footer>
 <small>Voice input may use your browser’s speech service.</small></main></section>`
 const ui=s=>root.querySelector(s),panel=ui('main'),input=ui('input')
 const reduced=matchMedia('(prefers-reduced-motion: reduce)')
 const synth=window.speechSynthesis, SR=window.SpeechRecognition||window.webkitSpeechRecognition
 let timer,step=-1,playing=false,voice=false,mic,current,utterance
 function stopAudio(){
  if(utterance){synth.cancel();utterance=null}
  if(mic){const r=mic;mic=null;r.abort();ui('#mic').textContent='Speak'}
 }
 function halt(){clearTimeout(timer);playing=false;stopAudio()}
 function open(on){
  if(!on)halt()
  panel.hidden=!on
  ui('#toggle').setAttribute('aria-expanded',String(on))
  ui('span').textContent=on?'Portfolio guide':'Take a tour'
 }
 function move(el){
  el.scrollIntoView({block:'start',behavior:reduced.matches?'instant':'smooth'})
  if(!reduced.matches)el.animate([{outline:'2px solid #ffaf80',outlineOffset:'4px'},{outline:'2px solid transparent',outlineOffset:'10px'}],{duration:1700})
 }
 function show(text,items){
  stopAudio()
  ui('p').textContent=text
  ui('nav').replaceChildren(...items.map(([name,fn])=>{
   const b=document.createElement('button');b.textContent=name;b.onclick=fn;return b
  }))
  ui('section').scrollTop=0
  if(voice){utterance=new SpeechSynthesisUtterance(text);utterance.lang='en-IN';synth.speak(utterance)}
 }
 const sections=[
  ['about','Meet Gokul, a computer science student working on AI and machine learning. Explore his story, education and interests.'],
  ['projects','His featured project, AnalyticsQL, combines a compiler, a desktop editor and forecasting tools. Open any project for its case study.'],
  ['skills','Gokul works with Python, SQL and web technologies. Select a skill on the page to see related work.'],
  ['experience','Explore his experience and certifications, including his work in web development.'],
  ['contact','You can download Gokul’s résumé or reach him through email, GitHub or LinkedIn.']
 ]
 function menu(){
  halt();step=-1;current=null
  show('I’m Aeris. I can show you around Gokul’s portfolio or take you straight to a project.',[
   ['Auto tour',()=>tour(0)],...sections.map(([id])=>[id[0].toUpperCase()+id.slice(1),()=>visit(id)])])
 }
 function tour(i,auto=true){
  halt();current=null
  if(i>=sections.length)return visit('contact')
  step=Math.max(0,i);playing=auto
  const [id,text]=sections[step]
  move(one('#'+id))
  show((step+1)+' / '+sections.length+' · '+text,[
   ...(step?[['Back',()=>tour(step-1,playing)]]:[]),[auto?'Pause':'Resume',()=>auto?pause():tour(step)],
   [step===4?'Finish':'Next →',()=>tour(step+1,playing)],['End tour',menu]])
  if(auto){
   function advance(){
    if(!playing)return
    if(voice&&synth.speaking)timer=setTimeout(advance,400)
    else tour(step+1)
   }
   timer=setTimeout(advance,10500)
  }
 }
 function pause(){
  if(!playing)return
  halt()
  const b=[...ui('nav').children].find(b=>b.textContent==='Pause')
  if(b){b.textContent='Resume';b.onclick=()=>tour(step)}
 }
 const cards=all('#projects [data-pcat]')
 const visible=()=>cards.filter(c=>!c.classList.contains('hidden')&&c.style.display!=='none')
 const title=c=>c.querySelector('h3').textContent.split(' — ')[0]
 function project(c,details=false){
  if(!c)return visit('projects')
  halt();step=-1;current=c
  if(!visible().includes(c))one('[data-pf="all"]').click()
  const list=visible(),i=list.indexOf(c)
  move(c)
  show((i+1)+' / '+list.length+' · '+title(c)+'. '+c.querySelector('p').textContent.split('. ')[0].replace(/\.$/,'')+'.',[
   ['Details',()=>project(c,true)],['← Previous',()=>project(list[(i+list.length-1)%list.length])],
   ['Next →',()=>project(list[(i+1)%list.length])],['Filters',()=>visit('projects')]])
  if(details)c.querySelector('button[data-modal]').click()
 }
 function filter(b){
  halt();step=-1;current=null;b.click();move(one('.proj-filters'))
  show(b.textContent+' · '+visible().map(title).join(', ')+'.',[['Browse results',()=>project(visible()[0])],['Filters',()=>visit('projects')]])
 }
 function visit(id){
  halt();step=-1;current=null
  move(one('#'+id))
  const items={
   projects:[['Browse',()=>project(visible()[0])],...all('.pf-btn').map(b=>[b.textContent,()=>filter(b)])],
   about:all('.id-tab').map(b=>[b.textContent,()=>{b.click();move(b)}]),
   skills:all('#skills h3').map(h=>[h.textContent,()=>move(h)]),
   experience:[['Contact',()=>visit('contact')]],
   contact:['resume-btn','email','linkedin','github','phone'].map((key,i)=>[['Résumé','Email','LinkedIn','GitHub','Call'][i],()=>one('#contact-'+key).click()])
  }
  show(sections.find(s=>s[0]===id)[1],items[id])
 }
 function ask(q){
  const t=q.toLowerCase().replace(/[^a-z0-9 ]/g,' ').trim(),key=t.replaceAll(' ','')
  input.value=''
  if(!t)return
  if(/^(stop|cancel|end tour|close)$/.test(t))return open(false)
  if(t==='pause')return pause()
  if(step>=0&&/^(resume|continue)$/.test(t))return tour(step)
  if(/^(next|back|previous)( one| project| section)?$/.test(t)){
   const d=t.startsWith('next')?1:-1,list=visible()
   if(current)return project(list[(list.indexOf(current)+d+list.length)%list.length])
   if(t.includes('project'))return project(list[0])
   return tour(step+d,false)
  }
  if(/tour|show me around|guide me/.test(t))return tour(0)
  if(/contact|reach|email|hire|phone|resume|rsum|linkedin|github|\bcv\b/.test(t))return visit('contact')
  const named=cards.find(c=>key.includes(c.dataset.modal.replaceAll('-',''))||key.includes(title(c).toLowerCase().replace(/[^a-z0-9]/g,'')))
  if(named)return project(named,/details|open|case study/.test(t))
  if(current&&/details|open it|more about/.test(t))return project(current,true)
  const tab=all('.id-tab').find(b=>t.includes(b.dataset.tab))
  if(tab){visit('about');tab.click();return move(tab)}
  if(/skill|language|tools|stack(?! projects)|python/.test(t)&&!key.includes('fullstack'))return visit('skills')
  if(/experience|intern|certif/.test(t))return visit('experience')
  const f=/vision/.test(t)?'vision':key.includes('fullstack')?'fullstack':/systems/.test(t)?'systems':/\b(ai|ml)\b|machine learning/.test(t)?'ai':/all projects/.test(t)?'all':''
  if(f)return filter(one('[data-pf="'+f+'"]'))
  if(/project|work/.test(t))return visit('projects')
  if(/about|who|gokul/.test(t))return visit('about')
  if(/home|top/.test(t)){menu();return move(one('#home'))}
  menu();ui('p').textContent='Try “Show vision projects”, “Open AnalyticsQL”, “Education” or “Contact”.'
 }
 ui('form').onsubmit=e=>{e.preventDefault();ask(input.value)}
 ui('#menu').onclick=menu
 ui('#toggle').onclick=()=>open(panel.hidden)
 ui('#hide').onclick=()=>{open(false);ui('span').textContent=''}
 ui('#audio').hidden=!synth
 ui('#audio').onclick=()=>{voice=!voice;stopAudio();ui('#audio').textContent='Voice replies '+(voice?'on':'off');ui('#audio').setAttribute('aria-pressed',String(voice))}
 ui('#mic').hidden=ui('small').hidden=!SR||!isSecureContext
 ui('#mic').onclick=()=>{
  if(mic)return stopAudio()
  pause();stopAudio()
  const r=mic=new SR();r.lang='en-IN'
  ui('#mic').textContent='Stop'
  r.onresult=e=>{if(r===mic)ask(e.results[0][0].transcript)}
  r.onerror=()=>{if(r===mic)ui('p').textContent='Voice input unavailable. You can type instead.'}
  r.onend=()=>{if(r===mic){mic=null;ui('#mic').textContent='Speak'}}
  try{r.start()}catch{r.onerror();r.onend()}
 }
 for(const ev of ['pointerdown','wheel','touchmove','keydown'])document.addEventListener(ev,e=>{
  if(e.target!==host||root.activeElement===input)pause()
 },{capture:true,passive:true})
 document.addEventListener('visibilitychange',()=>{if(document.hidden){pause();stopAudio()}})
 root.addEventListener('keydown',e=>{e.stopPropagation();if(e.key==='Escape'){open(false);ui('#toggle').focus()}})
 menu()
})()
