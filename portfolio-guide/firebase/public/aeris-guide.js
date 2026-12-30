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
 p{white-space:pre-line;margin:6px 0 14px;line-height:1.6}nav{flex-wrap:wrap}nav button:first-child,form button{background:#ffaf80;color:#1c1009;font-weight:600}
 form{margin-top:14px}input{min-width:0;flex:1;cursor:text;font-size:16px;background:#080809}
 footer button{font-size:12px;border:0;padding:8px 5px;color:#ddd}small{display:block;font-size:11px;color:#aaa}
 @media(max-width:650px){section{max-height:50dvh}button{padding:7px 9px}}
 </style><section><header><button id="toggle" aria-controls="panel" aria-expanded="false"><i></i><strong>AERIS</strong><span>Take a tour</span></button><button id="hide" aria-label="Minimize guide">×</button></header>
 <main id="panel" hidden><p aria-live="polite"></p><nav aria-label="Guide actions"></nav>
 <form><input aria-label="Ask Aeris" maxlength="180" placeholder="Ask about Gokul…"><button aria-label="Send">→</button></form>
 <footer><button id="mic">Speak</button><button id="audio" aria-pressed="false">Voice replies off</button><button id="menu">Menu</button></footer>
 <small>Portfolio questions may use Cloudflare or Groq. Voice input may use your browser’s speech service.</small></main></section>`
 const ui=s=>root.querySelector(s),panel=ui('main'),input=ui('input')
 const reduced=matchMedia('(prefers-reduced-motion: reduce)')
 const narration=new Audio()
 let advanceTimer,speakId=0
 const synth=window.speechSynthesis, SR=window.SpeechRecognition||window.webkitSpeechRecognition
 let timer,step=-1,playing=false,voice=false,mic,current,utterance
 function stopAudio(){
  questionJob?.abort();questionJob=null
  narration.pause();narration.onended=null;narration.onerror=null;clearTimeout(advanceTimer);speakId++
  if(utterance){synth.cancel();utterance=null}
  if(mic){const r=mic;mic=null;r.abort();ui('#mic').textContent='Speak'}
 }
 function halt(){ui('#audio').hidden=!synth;ui('#audio').setAttribute('aria-pressed',String(voice));ui('#audio').textContent='Voice replies '+(voice?'on':'off');clearTimeout(timer);playing=false;stopAudio()}
 function open(on){
  if(!on){if(playing)pause();else halt()}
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
  if(voice&&!playing){utterance=new SpeechSynthesisUtterance(text);utterance.lang='en-IN';synth.speak(utterance)}
 }
 const sections=[
  ['about','Meet Gokul, a computer science student working on AI and machine learning. Explore his story, education and interests.'],
  ['projects','His featured project, AnalyticsQL, combines a compiler, a desktop editor and forecasting tools. Open any project for its case study.'],
  ['skills','Gokul works with Python, SQL and web technologies. Select a skill on the page to see related work.'],
  ['experience','Explore his experience and certifications, including his work in web development.'],
  ['contact','You can download Gokul’s resume or reach him through email, GitHub or LinkedIn.']
 ]
 function menu(){
  halt();step=-1;current=null
  show('I’m Aeris. I can show you around Gokul’s portfolio or take you straight to a project.',[
   ['Auto tour',()=>tour(0)],...sections.map(([id])=>[id[0].toUpperCase()+id.slice(1),()=>visit(id)])])
 }
 let tourSound=true,blocked=false
 function retryWelcome(e){
  if(!blocked||!playing||!tourSound||!e.isTrusted)return
  if(e.composedPath()[0].closest?.('input,textarea,select,button,a,[role=button],[contenteditable]')&&e.key!=='Tab')return
  blocked=false;tour(step,true,false,true)
 }
 for(const event of ['pointerup','click'])document.addEventListener(event,retryWelcome,true)
 document.addEventListener('keydown',retryWelcome)
 const chapters=['intro','ai-assistant','analyticsql','face-recognition','nexora-os','college-mgmt','click2fix','ml-playground']
 const clipKey={'ai-assistant':'aeris'}
 function tour(i,auto=true,resume=false,retrying=false){
  if(resume)blocked=false
  halt();current=null
  if(i>=chapters.length)return visit('contact')
  step=Math.max(0,i);playing=auto
  const key=chapters[step],card=cards.find(c=>c.dataset.modal===key)
  const text=card?title(card)+' · '+card.querySelector('p').textContent:"Hi, I’m Aeris, your guide. Gokul studies AI and machine learning. He builds tools that control Windows, search meetings and help people fill out forms. Let’s start with his desktop assistant."
  if(!retrying&&!reduced.matches){
   if(card&&!visible().includes(card))one('[data-pf="all"]').click()
   move(card||one('#home'))
  }
  show(text,[
   ...(step?[['Back',()=>tour(step-1,playing)]]:[]),[auto?'Pause':'Resume',()=>auto?pause():tour(step)],
   [step===chapters.length-1?'Finish':'Next →',()=>tour(step+1,playing)],
   ...(card?[['Details',()=>project(card,true)]]:[]),['End tour',menu]])
  if(!auto)return
  ui('#audio').hidden=false
  const id=speakId
  const next=()=>{if(playing&&id===speakId)tour(step+1)}
  const captions=()=>{
   if(!playing||id!==speakId)return
   clearTimeout(advanceTimer);narration.pause()
   ui('#audio').hidden=tourSound
   ui('#audio').textContent='Unmute'
   ui('#audio').setAttribute('aria-pressed','false')
   advanceTimer=setTimeout(next,Math.max(8000,text.split(/\s+/).length*410))
  }
  if(!tourSound||blocked)return captions()
  ui('#audio').textContent='Mute'
  ui('#audio').setAttribute('aria-pressed','true')
  const src='narration-v3/'+(clipKey[key]||key)+(step?'.mp3':'.mp3?v=2')
  if(!resume||narration.ended||narration.error||narration.getAttribute('src')!==src)narration.src=src
  narration.onended=next
  narration.onerror=captions
  advanceTimer=setTimeout(captions,7500)
  narration.play().then(()=>{
   if(id!==speakId||!tourSound)return
   clearTimeout(advanceTimer);advanceTimer=setTimeout(next,40000)
  }).catch(err=>{
   if(id===speakId&&err.name==='NotAllowedError')blocked=true
   captions()
  })
 }

 function pause(){
  if(!playing)return
  halt()
  const b=[...ui('nav').children].find(b=>b.textContent==='Pause')
  if(b){b.textContent='Resume';b.onclick=()=>tour(step,true,true)}
 }
 const cards=all('#projects [data-pcat]')
 const visible=()=>cards.filter(c=>!c.classList.contains('hidden')&&c.style.display!=='none')
 const title=c=>c.querySelector('h3').textContent.split(' — ')[0]
 function project(c,details=false,answer=""){
  if(!c)return visit('projects')
  halt();step=-1;current=c
  if(!visible().includes(c))one('[data-pf="all"]').click()
  const list=visible(),i=list.indexOf(c)
  move(c)
  show(answer||(i+1)+' / '+list.length+' · '+title(c)+'. '+c.querySelector('p').textContent+' '+c.querySelector('.project-evidence').textContent,[
   ['Details',()=>project(c,true)],['← Previous',()=>ask('previous project')],
   ['Next →',()=>ask('next project')],['Filters',()=>visit('projects')]])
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
   contact:['resume-btn','email','linkedin','github','phone'].map((key,i)=>[['Resume','Email','LinkedIn','GitHub','Call'][i],()=>key==='resume-btn'?window.dispatchEvent(new Event('view-resume')):one('#contact-'+key).click()])
  }
  show(sections.find(s=>s[0]===id)[1],items[id])
 }
// Resolve against current page order. A visitor may have changed filters manually.
let comparison=[]
function projectRequest(raw,all,shown,selected,records){
 const clean=s=>s.toLowerCase().replace(/[^a-z0-9]+/g,' ').trim()
 const compact=s=>clean(s).replaceAll(' ','')
 const text=clean(raw).replace(/^(?:hey |ok )?(?:aeris|aries) (?=(?:please|could|would|can|show|what|where|which|take|go|filter|switch|open|next|back|previous|find|tell|compare|choose|give|start|stop|how|do|explain|describe|list|click|select|help|run|try|read)\b)/,'')
 const key=compact(text).replace('clicktofix','click2fix').replace('analyticssql','analyticsql')
 const matches=all.filter(c=>{
  const id=c.dataset.modal||c.id
  const label=c.querySelector('h3').textContent.split(' — ')[0]
  return [id,label,id==='formmate-ai'?'formmate':''].some(n=>n&&key.includes(compact(n)))
 })
 const direct=matches.length===1?matches[0]:null
 const details=/\b(details?|case study|open it|open this|more about it)\b/.test(text)
 const metric=/\b(results?|metrics?|scores?|tests?|accuracy|benchmarks?|performance|numbers|how well)\b/.test(text)
 const chosen=shown.includes(selected)?selected:null
 const record=c=>records[c.dataset.modal||c.id]
 const stack=/\b(tech(?:nology|nologies)?|stack|tools?|frameworks?|libraries|programming languages?|built (?:with|using|in)|written in|built .{1,18} with)\b/.test(text)
 const compare=/\b(compare|comparison|differences?|differ|versus|vs|both|their|them)\b/.test(text)
 const completing=comparison.length===1&&direct&&comparison[0]!==direct&&
   (key===compact(record(direct).title)||/^(?:show|with|and|compare|versus|vs)\b/.test(text))
 const group=completing?[comparison[0],direct]:matches.length>1?matches:!matches.length&&compare?comparison:[]
 comparison=[]
 if(group.length>1&&(compare||completing)){
  comparison=group
  const lines=group.map(c=>{
   const r=record(c)
   return r.title+' · '+(stack?r.tech.join(', '):metric?r.measured||r.metric:r.idea)
  })
  if(metric&&!stack)lines.push('Each result applies to its own test. There is no shared ranking.')
  return {text,message:lines.join('\n\n'),options:group}
 }
 if(compare&&direct&&/\b(compare|versus|vs|difference|differ)\b/.test(text)){
  comparison=[direct]
  return {text,message:'Which other project should I compare with '+record(direct).title+'?',options:all.filter(c=>c!==direct)}
 }
 if(!direct&&/\bprojects?\b/.test(text)&&/\b(which|what|list|find|show)\b/.test(text)){
  const technologies=new Set(all.flatMap(c=>record(c).tech))
  const terms=[...technologies].filter(n=>(' '+text+' ').includes(' '+clean(n)+' '))
  if(terms.length){
   const options=all.filter(c=>terms.every(n=>record(c).tech.includes(n)))
   const names=options.map(c=>record(c).title)
   return {text,options,message:terms.join(' + ')+' · '+(names.join(', ')||'No project here lists that combination.')}
  }
 }
 if(stack&&!/\b(contact|github|resume|demo|tour|internship|all projects)\b/.test(text)){
  const card=direct||(/\b(it|its|this|that|the project)\b/.test(text)?chosen:null)
  if(card){
   const r=record(card)
   return {text,card,answer:r.title+' · '+r.tech.join(', ')+'.'}
  }
 }
 if(matches.length>1||/\b(compare|versus|vs|tour|resume|github|source code|demo|scan|talk to|try|run sql|contact|internships?|education)\b/.test(text))return {text}
 const open=details||/\b(open|click)\b/.test(text)
 if(direct){
  if(metric||open||/^(?:please )?(?:show|find|select|view|choose|take me|what about|go to|tell me about|describe|explain)\b/.test(text)||/^what (?:is [\w ]+|does [\w ]+ do)$/.test(text)||compact(direct.querySelector('h3').textContent.split(' — ')[0])===key)
   return {card:direct,open:open&&!metric,text}
  return {text,context:direct}
 }
 const ordinal=text.match(/\b(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|last|\d+(?:st|nd|rd|th)?) (?:one|project|result|card|item)\b|\b(?:project|result|card|item) (?:number )?(\d+)\b/)
 const move=text.match(/^(?:(?:please|could you|can you|show me|take me to|go|open|the|show|to) )*(next|previous|back)(?: (?:one|a|project|item|result|card|please|details))*$/)
 if(ordinal||move){
  let index
  if(ordinal){
   const n=ordinal[1]||ordinal[2]
   index=n==='last'?shown.length-1:/^\d/.test(n)?parseInt(n,10)-1:
     'first second third fourth fifth sixth seventh eighth ninth'.split(' ').indexOf(n)
  }else{
   const d=move[1]==='next'?1:-1
   index=chosen?(shown.indexOf(chosen)+d+shown.length)%shown.length:(d===1?0:shown.length-1)
  }
  return shown[index]?{card:shown[index],open,text}:{message:'This filter shows '+shown.length+' projects. Choose a number from the list.',text}
 }
 if((metric||details)&&/\b(its?|that|this|these|those|their|the)\b|^(?:show |open )?(?:details?|metrics?|results?|case study)$/.test(text)&&!/\b(filters?|projects|skills|search|contact|about gokul)\b/.test(text)){
  return chosen?{card:chosen,open:details&&!metric,text}:{message:'Which project? '+shown.map(c=>c.querySelector('h3').textContent.split(' — ')[0]).join(', ')+'.',text}
 }
 return {text}
}

 let questionJob=null,previous=''
 function isQuestion(t){
  return /^(why|how|where|when|which|who|what|would|does|did|is|has|could|recommend|explain|tell me)\b/.test(t)&&
   !/\b(open|click|show me|go to|take me|tour|contact|email|phone|resume|linkedin|github|filter|download)\b/.test(t)
 }
 async function askPortfolio(q,context){
  halt();step=-1
  if(context)current=context
  const last=context?title(context):current?title(current):previous
  const options=[['Projects',()=>visit('projects')],['Experience',()=>visit('experience')]]
  ui('p').textContent='Checking the portfolio…'
  ui('nav').replaceChildren()
  const id=speakId,job=questionJob=new AbortController()
  const timer=setTimeout(()=>job.abort(),12000)
  try{
   const response=await fetch('https://aeris-paired.antique-bagel.workers.dev/portfolio/ask',{
    method:'POST',headers:{'Content-Type':'application/json'},credentials:'omit',referrerPolicy:'no-referrer',
    signal:job.signal,body:JSON.stringify({q:q.slice(0,180),last})
   })
   if(!response.ok)throw Error()
   const {reply}=await response.json()
   if(id!==speakId)return
   if(typeof reply!=='string'||!reply.trim())throw Error()
   previous=(q+' — '+reply).slice(0,540)
   show(reply,options)
  }catch{
   if(id!==speakId)return
   if(context)return project(context)
   show('I couldn’t fetch an answer. You can still explore the projects and experience here.',options)
  }finally{
   clearTimeout(timer)
   if(job===questionJob)questionJob=null
  }
 }


 document.addEventListener('click',e=>{
  if(e.target.closest('.pf-btn,[data-pcat]'))comparison=[]
  if(e.isTrusted&&e.target.closest('.pf-btn')){halt();current=null;step=-1}
  const card=e.target.closest('[data-pcat]')
  if(card){halt();current=card;step=-1}
 })
 window.addEventListener('portfolio-resume',()=>{if(playing)pause();else stopAudio()})
 function ask(q){
  input.value=''
  const command=q.trim().toLowerCase().replace(/[,.!?]/g,' ').replace(/\s+/g,' ').trim()
 if(/^(?:hey )?(?:aeris )?(?:(?:can|could|would) you )?(?:please )?(?:resume|continue)(?: (?:the |your )?(?:portfolio tour|tour|audio|narration|playback|guide))?(?: please)?$/.test(command)){
  tour(Math.max(0,step),true,step>=0)
  return
 }
 const request=q.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f'’]/g,'').replace(/\s+/g,' ').trim()
 if(/\b(?:curriculum vitae|cv|resume)\b/.test(request)){
  const actions={
   open:()=>window.dispatchEvent(new Event('view-resume')),
   download:()=>document.querySelector('a[download][href="assets/resume.pdf"]').click()
  }
  const wanted=new Set(),excluded=new Set()
  const guidance=/\b(?:how|where|why|which|what|when|whether|or|if|help|instructions|explain|cant|cannot|couldnt|wont|unable|trouble|failed|issue|problem|doesnt|didnt|already|broken|error)\b/.test(request)
  const clauses=request.replace(/\b(?:instead of|rather than|without)\b/g,', not ').split(/[,;.!?]|\bbut\b/)
  for(const part of clauses){
   let negative=false
   for(const [word] of part.matchAll(/\b(?:dont|not|no|never|avoid|cancel|stop|skip|open(?:ing)?|view(?:ing)?|read(?:ing)?|see|show(?:ing)?|display(?:ing)?|download(?:ing)?|save|saving)\b/g)){
    if(/^(dont|not|no|never|avoid|cancel|stop|skip)$/.test(word)){negative=true;continue}
    const kind=/^(download|sav)/.test(word)?'download':'open'
    const bucket=negative?excluded:wanted
    bucket.add(kind)
   }
  }
  for(const kind of excluded)wanted.delete(kind)
  if(!guidance&&wanted.size===1&&navigator.userActivation?.isActive!==false){
   const [kind]=wanted
   actions[kind]()
   return
  }
  const options=[]
  if(!excluded.has('open'))options.push(['Open Resume',actions.open])
  if(!excluded.has('download'))options.push(['Download Resume',actions.download])
  const message=excluded.size?'I left the resume alone.':'Use the Resume menu to open the PDF in a new tab or download a copy.'
  window.dispatchEvent(new Event('portfolio-resume'))
  show(message,options)
  return
 }
  const records=typeof PROJECT_DATA!=='undefined'?PROJECT_DATA:Object.fromEntries(cards.map(c=>[c.dataset.modal,{
   title:title(c),idea:c.querySelector('p').textContent,metric:c.querySelector('.project-evidence').textContent,
   tech:[...c.querySelectorAll('.pc-stack span,.fp-stack span')].map(s=>s.textContent)
  }]))
  const intent=projectRequest(q,cards,visible(),current||cards.find(c=>c.dataset.modal===chapters[step]),records)
  const t=intent.text,key=t.replaceAll(' ','')
  input.value=''
  if(intent.message){
   halt()
   const options=(intent.options||[]).map(c=>[title(c),()=>ask('show '+title(c))])
   return show(intent.message,[...options,['Filters',()=>visit('projects')]])
  }
  if(intent.card&&!(step>=0&&/^(next|back|previous)$/.test(t)))return project(intent.card,intent.open,intent.answer)
  if(isQuestion(t))return askPortfolio(q,intent.context)

  if(!t)return
  if(/^(stop|cancel|end tour|close)$/.test(t))return open(false)
  if(t==='pause')return pause()
  if(step>=0&&/^(resume|continue)$/.test(t))return tour(step,true,true)
  if(/^(next|back|previous)( one| project| section)?$/.test(t)){
   const d=t.startsWith('next')?1:-1,list=visible()
   if(current)return project(list[(list.indexOf(current)+d+list.length)%list.length])
   if(t.includes('project'))return project(list[0])
   return tour(step+d,false)
  }
  if(/tour|show me around|guide me/.test(t))return tour(0)
  if(/contact|reach|email|hire|phone|resume|rsum|linkedin|github|\bcv\b/.test(t))return visit('contact')
  const named=key.includes('aeris')?one('[data-modal="ai-assistant"]'):cards.find(c=>key.includes(c.dataset.modal.replaceAll('-',''))||key.includes(title(c).toLowerCase().replace(/[^a-z0-9]/g,'')))
  if(named)return project(named,/details|open|case study/.test(t))
  if(current&&/details|open it|more about/.test(t))return project(current,true)
  const tab=all('.id-tab').find(b=>t.includes(b.dataset.tab))
  if(tab){visit('about');tab.click();return move(tab)}
  if(current&&/metrics|score|test|result/.test(t))return project(current)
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
 input.addEventListener('focus',pause)
 ui('#audio').onclick=()=>{if(playing){tourSound=!tourSound;return tour(step)}voice=!voice;stopAudio();ui('#audio').textContent='Voice replies '+(voice?'on':'off');ui('#audio').setAttribute('aria-pressed',String(voice))}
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
  if(ev==='keydown'&&e.key.startsWith('AudioVolume'))return
  if(blocked&&playing&&e.target!==host){
   if(ev==='keydown'&&e.key==='Tab')return
   if(ev==='pointerdown'&&!e.target.closest?.('button,a,input,textarea,select,[role=button],[contenteditable]'))return
  }
  if(e.target!==host||root.activeElement===input)pause()
 },{capture:true,passive:true})
 document.addEventListener('visibilitychange',()=>{if(document.hidden){pause();stopAudio()}})
 root.addEventListener('keydown',e=>{e.stopPropagation();if(e.key==='Escape'){open(false);ui('#toggle').focus()}})
 menu()
 function welcome(){
  if(location.hash||scrollY>120||!panel.hidden)return
  if(document.hidden){document.addEventListener('visibilitychange',welcome,{once:true});return}
  open(true);tour(0)
 }
 welcome()
})()
