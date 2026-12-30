import {openDemo} from './demos.js'
const $=id=>document.getElementById(id),guide=$('aGuide'),reply=$('aReply'),body=$('aBody'),orb=$('aLight'),ctx=orb.getContext('2d'),reduce=matchMedia('(prefers-reduced-motion:reduce)')
let action=0,selected=null,voice=true,listen,phase='idle',step=-1,prev=0,elapsed=0
function draw(now){
 if(now-prev>(guide.classList.contains('mini')?190:85)&&!document.hidden&&!document.querySelector('dialog[open]')){
 elapsed+=Math.min(.1,(now-prev)/1000);prev=now
 window.drawAeris(ctx,elapsed,elapsed*.48,.28,phase,true,window.orbEnergy[phase])
 }
 if(!reduce.matches)requestAnimationFrame(draw)
}
draw(99)
function stopSpeech(){stopAnswer();if(listen){listen.onresult=null;listen.abort();listen=null}window.speechSynthesis?.cancel();phase='idle';$('aSpeak').textContent='Speak'}
function expand(on){
 if(on)dismissTour()
 guide.classList.toggle('open',on);guide.classList.remove('mini');body.hidden=!on
 $('aToggle').setAttribute('aria-expanded',String(on));$('aGreet').textContent=on?'Portfolio guide':'Hi, want a quick tour?'
 if(!on)stopSpeech()
}
function mini(){dismissTour();cancelMove();expand(false);guide.classList.add('mini')}
$('aToggle').onclick=()=>expand(body.hidden)
$('aHide').onclick=mini
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!body.hidden){mini();$('aToggle').focus()}})
document.addEventListener('visibilitychange',()=>{if(document.hidden)stopSpeech()})
function say(t){
 if(!voice||!window.speechSynthesis)return
 speechSynthesis.cancel()
 const u=new SpeechSynthesisUtterance(t);u.lang='en-IN'
 u.onstart=()=>phase='speak';u.onend=u.onerror=()=>phase='idle';speechSynthesis.speak(u)
}
function choices(list){
 $('aChoices').replaceChildren(...list.map(([name,fn])=>{const b=document.createElement('button');b.textContent=name;b.onclick=fn;return b}))
}
const home=()=>choices([['Start guided tour',()=>playAt(0)],['Try BioKey',()=>launch(true)],['Run SQL',()=>launch(false)],['Commands',()=>question('help')]])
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
function go(id){move(id);tell(sections[id]);home()}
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
   press(b,'Filtering projects by '+b.textContent+'.');return true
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

function presentProject(card,details=false,answer=''){
 const list=Array.from(document.querySelectorAll('article.project'))
 if(card.hidden)one('[data-filter="all"]').click()
 const shown=list.filter(c=>!c.hidden)
 const index=shown.indexOf(card)
 if(index<0)return tell('That project is hidden. Choose a different filter.')
 selected=card
 const data=JSON.parse($('data').textContent)[card.id]
 const button=card.querySelector('.actions button')
 tell(answer||data.title+' · '+data.idea+' '+data.measured)
 choices([['← Previous',()=>question('previous project')],['Next →',()=>question('next project')],
  ['Details',()=>presentProject(card,true)],['Hear results',()=>{if(!voice)$('aAudio').click();say(data.measured)}],
  ['All projects',()=>question('show all projects')]])
 point(details?button:card.querySelector('.tile'),details?()=>{if(!card.hidden&&button.isConnected)button.click()}:null,'start')
}
document.addEventListener('click',event=>{
 if(event.target.closest('[data-filter],article.project'))comparison=[]
 if(event.target.closest('[data-filter]'))selected=null
 const card=event.target.closest('article.project')
 if(card&&!card.hidden)selected=card
})


window.addEventListener('portfolio-resume',()=>{if(active())pauseTour();stopSpeech()})
function question(q){
 $('aInput').value=''
 const command=q.trim().toLowerCase().replace(/[,.!?]/g,' ').replace(/\s+/g,' ').trim()
 if(/^(?:hey )?(?:aeris )?(?:(?:can|could|would) you )?(?:please )?(?:resume|continue)(?: (?:the |your )?(?:portfolio tour|tour|audio|narration|playback|guide))?(?: please)?$/.test(command)){
  if(blocked){blocked=false;silent=false}
  playAt(current,!!one('dialog[open]'),true)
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
  $('lastQuestion').hidden=true;choices(options);tell(message)
  return
 }
 stopSpeech();$('lastQuestion').hidden=true;reply.textContent='How can I help?'
 const t=q.toLowerCase().replace(/[^a-z0-9 ]/g,' ').replace(/\s+/g,' ').trim().replace(/^((hey |ok )?(aeris|aries) )?(please )?(?=(click|show|scroll|open|go|take|switch|run|select|find|tell|press|what|start|stop|move)\b)/,'').replace(/\s+/g,' ').replace('move down','scroll down').replace('move up','scroll up');if(!t)return
 $('aInput').value='';home()
 const allCards=Array.from(document.querySelectorAll('article.project'))
 const records=JSON.parse($('data').textContent)
 const intent=projectRequest(q,allCards,allCards.filter(c=>!c.hidden),selected,records)
 if(intent.message){
  if(intent.options?.length)choices(intent.options.map(c=>[records[c.id].title,()=>question('show '+records[c.id].title)]))
  return tell(intent.message)
 }
 if(intent.card)return presentProject(intent.card,intent.open,intent.answer)
 if(intent.context)selected=intent.context
 if(/^(hi|hey|hello|why|which|when|where|would|could|can|compare|recommend|describe|explain|tell me|how|what|who|is|does|did|are|and|more|give me an example)\b/.test(t)&&!/\b(tour|guide me|scroll|commands|click|open|take me|show me|accuracy|benchmark|results?)\b/.test(t))return askAI(q)
 if(route(t))return
 if(/tour|guide me/.test(t))return playAt(0)
 if(t==='next')return playAt((current+1)%stops.length)
 if(!/accuracy|result|test|metric|benchmark|explain|describe|tell me|how does/.test(t)&&/scan|try bio|unlock/.test(t))return launch(true)
 if(/run (live )?sql|try sql|test sql|query editor/.test(t))return launch(false)
 if(/email|contact|reach|hire/.test(t))return go('contact')
 if(/resume|cv|rsum/.test(t)){tell('Open Gokul’s one-page resume as a PDF.');return choices([['View resume',()=>window.dispatchEvent(new Event('view-resume'))],['Menu',home]])}
 if(/intern|experience|education|graduate/.test(t))return go('experience')
 if(/skills|stack|languages/.test(t))return go('skills')
 const clean=t.replaceAll(' ','').replace('aerisassistant','aeris').replace('analyticssql','analyticsql')
 const card=[...document.querySelectorAll('article.project')].find(n=>clean.includes(n.id.replaceAll('-',''))||n.id==='formmate-ai'&&clean.includes('formmate')||n.id==='aeris'&&clean.includes('aries'))
 if(card){
 selected=card;
 if(/accuracy|results?|test|metric|benchmark|score|performance|how well/.test(t)){
  const info=JSON.parse($('data').textContent)[card.id]
  reply.textContent=info.title+' · '+info.measured
  choices([['Hear results',()=>{voice=true;say(info.measured)}],['Details',()=>{mini();card.querySelector('.actions button').click()}]])
  if(voice)say(info.measured)
  return
 }
 document.querySelector('[data-filter="all"]').click()
 if(/tell me|explain|describe|how does/.test(t)&&!/click|open/.test(t)){
  playAt(stops.findIndex(s=>s.key===card.id));return
 }
 if(/click|open|details/.test(t)){
  press(card.querySelector('.actions button'),'Opening '+card.querySelector('h3').textContent+'.');return
 }
 point(card.querySelector('.tile'),null,'start')
 tell(card.querySelector('h3').textContent+'. '+card.querySelector('.projectbody>p').textContent+' '+card.querySelector('.result').textContent+'.')
 choices([['Details',()=>{mini();card.querySelector('.actions button').click()}],['All projects',()=>go('projects')]])
 return
 }
 if(/project|work|github|recommend/.test(t))return go('projects')
 if(/about|who|gokul/.test(t))return go('about')
 return askAI(q)
}
$('aForm').onsubmit=e=>{e.preventDefault();question($('aInput').value)}
$('aAudio').onclick=()=>{voice=!voice;$('aAudio').textContent='Voice replies '+(voice?'on':'off');$('aAudio').setAttribute('aria-pressed',String(voice));if(voice)say(reply.textContent);else stopSpeech()}
if(!window.speechSynthesis)$('aAudio').hidden=true
const SR=window.SpeechRecognition||window.webkitSpeechRecognition
if(!SR||!isSecureContext){$('aSpeak').hidden=true;$('aPrivacy').textContent='AERIS Cloud gets your question and one prior exchange. Voice input needs a compatible browser on HTTPS.'}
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

const stops=[{"key": "welcome", "text": "Hi, I’m Aeris, your guide. Gokul studies AI and machine learning. He builds tools that control Windows, search meetings and help people fill out forms. Let’s start with his desktop assistant."}, {"key": "aeris", "text": "I’m Aeris. Gokul built me to control Windows by voice or text. I can open apps, locate a field, click and type. For a calculation, I can check the number shown on screen."}, {"key": "formmate-ai", "text": "FormMate helps fill English and Tamil forms. It reads the section heading as well as the field label. It matched twenty of twenty two known fields in a controlled test."}, {"key": "acos", "text": "ACOS finds passages by meaning. Searching within a known article, it ranked the right paragraph first for three hundred and forty three of four hundred and eighty questions."}, {"key": "meeting-memory", "text": "Meeting Memory takes you from a question to a timestamp or a document page. In twenty nine of thirty five test meetings, a relevant passage appeared among the first four results."}, {"key": "lifeflow", "text": "Life Flow links purchases to warranties and reminders. Receipt parsing needs review. It found the correct total in seventy three of three hundred and sixty one transcripts."}, {"key": "analyticsql", "text": "Analytics Q L turns queries into SQL and charts. Gokul compared ninety days of bike rental forecasts. Reusing the previous day’s count beat the linear model."}, {"key": "biokey", "text": "BioKey checks face image quality before enrollment. The demo shows framing and lighting. Nineteen software tests passed, but the demo does not verify your identity."}, {"key": "aios-x", "text": "A I O S X compresses files and checks them during recovery. It restored all four sample files byte for byte and saved about seventy eight percent of the original space."}, {"key": "click2fix", "text": "Click to Fix connects customers with repair workers. Workers can track jobs through completion. Automatic routing still needs work. It matched six of twenty two grouped repair descriptions."}, {"key": "about", "text": "Here’s where you can try the projects. Choose Vision for a face scan, or Data to edit and run a SQL query on two hundred sample records."}, {"key": "skills", "text": "Gokul uses Python for machine learning, SQL for data analysis, and JavaScript for web interfaces. Open any skill group to see an example."}, {"key": "experience", "text": "Gokul completed two web development internships in Chennai and Trichy. He’s studying computer science with a focus on AI and machine learning, and expects to graduate in 2027."}, {"key": "contact", "text": "Thanks for exploring Gokul’s work with me. He’s looking for internships and graduate roles. You can reach him by email or use the links here to start a conversation."}]
const audio=new Audio()
audio.crossOrigin='anonymous'
const clip=i=>new URL('../narration-v3/'+(i===0?'intro':stops[i].key)+(i===0?'.mp3?v=2':'.mp3'),import.meta.url).href
audio.src=clip(0)
audio.preload='auto'
let current=0,state='ready',pending=0,settle,focused,muted=false,advance
const tray=$('tourTray'),toggle=$('tourPlay'),title=$('tourTitle'),note=$('tourCaption'),meter=$('tourMeter')
const active=()=>state==='auto'||state==='follow'
function clearFocus(){
 focused?.classList.remove('onTour')
 focused=null;guide.classList.remove('tourLeft')
}
function ui(){
 const playing=active();$('resumeTour').hidden=state!=='follow'
 guide.classList.toggle('narrating',playing)
 toggle.textContent=playing?'Pause':state==='paused'?'Resume':state==='done'?'Replay':'Start tour'
 $('tourMute').hidden=!playing||(silent&&!muted)
 $('tourMute').textContent=muted?'Unmute':'Mute'
 $('tourMute').setAttribute('aria-pressed',String(muted))
 $('aGreet').textContent=playing?'Portfolio tour':state==='paused'?'Tour paused':'Welcome to Gokul’s portfolio'
 phase=playing&&!muted&&!silent?'speak':'idle'
}
function halt(next='paused'){
 hideCue();compactTour();pending++;clearTimeout(watchdog);clearTimeout(advance);audio.pause();clearTimeout(settle);cancelMove();clearFocus();state=next;ui()
}
function dismissTour(){halt('off');tray.hidden=true;tourControls(false)}
function pauseTour(){halt();title.textContent='Tour paused'}
function describe(index,navigate){
 current=index
 const s=stops[index],item=$(s.key)
 const card=item?.matches('article.project')
 clearFocus()
 title.textContent=card?index+' / 9 · '+item.querySelector('h3').textContent:['Welcome','About','Skills','Experience','Contact'][index?index-9:0]
 note.textContent=s.text
 meter.style.width=((index+1)/stops.length*100)+'%'
 if(card){focused=item;selected=item;item.classList.add('onTour')}
 if(!navigate)return
 if(!index){if(scrollY>90)point(one('.cover'),null,'start');return}
 if(card){
  if(item.hidden)one('[data-filter="all"]').click()
  if(innerWidth>760&&item.getBoundingClientRect().left>innerWidth*.44)guide.classList.add('tourLeft')
  point(item.querySelector('.tile'),null,'start')
 }else{
  const btn={about:one('.steps button:nth-child(2)'),skills:one('.skillBtn'),experience:one('.careerTabs button')}[s.key]
  const target=s.key==='skills'?btn:s.key==='about'&&innerWidth<=760?one('.signal'):item.querySelector('h2')
  point(target,()=>{
   if(state!=='auto'||!btn)return
   if(s.key!=='skills'||btn.getAttribute('aria-expanded')!=='true')btn.click()
  },'start')
 }
}
// The tour keeps the full transcript for the controls. The compact caption
// follows the media clock, including seeks, pauses and changes in speed.
const orbButton=$('aToggle'),cue=document.createElement('span')
cue.id='aLiveCaption'
cue.hidden=true
cue.setAttribute('aria-live','polite')
cue.setAttribute('aria-atomic','true')
orbButton.append(cue)
const compactStyle=document.createElement('style')
compactStyle.textContent="#aGuide.orbTour:not(.tourControls):has(>#tourTray:not([hidden])){\n width:max-content;max-width:calc(100vw - 28px);border-radius:28px;\n background:#151311ed;border-color:#59463a;box-shadow:0 5px 22px #0005\n}\n#aGuide.orbTour:has(>#tourTray:not([hidden])) #aToggle>span:not(#aLiveCaption),\n#aGuide.orbTour:not(.tourControls):has(>#tourTray:not([hidden])) #askHost,\n#aGuide.orbTour:not(.tourControls)>#tourTray,\n#aGuide.orbTour:not(.captioning)>#tourTray #tourCaption,\n#aGuide.orbTour.tourControls #aLiveCaption{display:none}\n#aGuide.orbTour:has(>#tourTray:not([hidden])) #aToggle{padding:3px;min-width:46px;min-height:46px;gap:6px}\n#aGuide.orbTour #aLight{flex:none}\n#aGuide.orbTour #aLiveCaption{max-width:min(265px,calc(100vw - 108px));padding:5px 13px 5px 0;font:14px/1.4 \"Segoe UI\",sans-serif;text-wrap:balance;overflow-wrap:anywhere}\n#aGuide.orbTour #aToggle:focus-visible{outline:2px solid #ff9969;outline-offset:-3px;border-radius:24px}\n#aGuide.orbTour.tourControls #tourCaption{max-height:20dvh;overflow:auto}\n\n"
document.head.append(compactStyle)
let phrases=[],speaking=false,orbRetry=false
const tracks={"welcome": [[0, 0], [2.24, 27], [5.08, 66], [7.58, 104], [10.66, 152]], "aeris": [[0, 0], [1.26, 11], [4.78, 63], [6.08, 80], [8.4, 112], [9.64, 131]], "formmate-ai": [[0, 0], [3.38, 45], [4.66, 74], [6.78, 102], [8.44, 134]], "acos": [[0, 0], [2.78, 32], [4.7, 66], [6.38, 102], [8.1, 136]], "meeting-memory": [[0, 0], [1.94, 41], [5.16, 76], [8.46, 121], [9.84, 149]], "lifeflow": [[0, 0], [1.34, 26], [3.62, 55], [5.96, 85], [7.34, 112], [8.3, 129]], "analyticsql": [[0, 0], [4.42, 49], [5.8, 76], [7.84, 102], [9.8, 135]], "biokey": [[0, 0], [2.16, 33], [3.78, 52], [6.36, 89], [8.58, 121]], "aios-x": [[0, 0], [2.18, 27], [4.5, 60], [7.06, 94], [9.12, 124]], "click2fix": [[0, 0], [1.56, 32], [3.2, 53], [6.16, 96], [8.6, 132], [10.1, 161]], "about": [[0, 0], [2.3, 39], [4.54, 70], [6.96, 106]], "skills": [[0, 0], [2.88, 40], [5.1, 63], [7.66, 98]], "experience": [[0, 0], [2.04, 36], [4.82, 71], [6.32, 102], [9.5, 143]], "contact": [[0, 0], [2.88, 43], [6, 92], [7.4, 119]]}
function splitCaption({key,text}){
 const track=tracks[key]
 return track.map(([start,offset],i)=>({
  start,line:text.slice(offset,track[i+1]?.[1]).trim()
 }))
}
function hideCue(){
 speaking=false;cue.hidden=true;cue.textContent=''
 guide.classList.remove('captioning')
}
function updateCue(){
 if(!speaking||!active()||silent||muted||audio.muted||audio.paused||audio.ended||audio.seeking||!guide.contains(tray)){
  hideCue();return
 }
 const next=phrases.findLast(p=>p.start<=audio.currentTime)
 if(!next)return
 if(cue.textContent!==next.line)cue.textContent=next.line
 cue.hidden=false;guide.classList.add('captioning')
}
audio.addEventListener('playing',()=>{speaking=true;updateCue()})
audio.addEventListener('seeked',()=>{if(!audio.paused&&audio.readyState>=3){speaking=true;updateCue()}})
for(const event of ['pause','waiting','ended','error','seeking','emptied'])audio.addEventListener(event,hideCue)
for(const event of ['timeupdate','volumechange','durationchange'])audio.addEventListener(event,updateCue)
function tourControls(open){
 guide.classList.toggle('tourControls',open)
 orbButton.setAttribute('aria-expanded',String(open))
 const touring=!tray.hidden&&guide.contains(tray)
 orbButton.setAttribute('aria-controls',touring?'tourTray':'aBody')
 const label=!touring?'Open or close AERIS portfolio guide':open?'Minimize tour controls':blocked&&active()?'Play Aeris narration':'Show Aeris tour controls'
 orbButton.setAttribute('aria-label',label)
 orbButton.title=label
}
const normalToggle=orbButton.onclick
orbButton.onclick=()=>{
 if(tray.hidden||!guide.contains(tray))return normalToggle()
 if(blocked&&active()&&!muted&&!orbRetry){
  orbRetry=true
  silent=blocked=false;playAt(current,state==='follow',false,true);return
 }
 tourControls(!guide.classList.contains('tourControls'))
}
guide.addEventListener('keydown',e=>{
 if(e.key==='Escape'&&guide.classList.contains('tourControls')){
  e.stopPropagation();tourControls(false);orbButton.focus({preventScroll:true})
 }
})
document.addEventListener('pointerdown',e=>{
 if(guide.classList.contains('tourControls')&&!guide.contains(e.target))tourControls(false)
},true)
function compactTour(){
 const refocus=tray.contains(document.activeElement)
 tourControls(false)
 if(refocus)orbButton.focus({preventScroll:true})
}
guide.classList.add('orbTour')

let silent=false,watchdog,blocked=false
function retryWelcome(e){
 if(!blocked||!active()||muted||!e.isTrusted)return
 if(e.target.closest?.('input,textarea,select,button,a,[role=button],[contenteditable]')&&e.key!=='Tab')return
 blocked=false;silent=false;playAt(current,state==='follow',false,true)
}
for(const event of ['pointerup','click','keydown'])document.addEventListener(event,retryWelcome,true)
function playAt(index=0,follow=false,resume=false,retrying=false){
 clearTimeout(advance);clearTimeout(settle);clearTimeout(watchdog);stopSpeech();cancelMove()
 if(!body.hidden)expand(false)
 const token=++pending
 guide.classList.remove('mini');tray.hidden=false
 state=follow?'follow':'auto'
 current=index
 hideCue();compactTour();phrases=splitCaption(stops[index])
 describe(index,!retrying&&!follow&&!reduce.matches)
 function fallback(){
  if(token!==pending||!active())return
  clearTimeout(watchdog);audio.pause();silent=true;hideCue();ui();tourControls(guide.classList.contains('tourControls'))
  if(!follow)advance=setTimeout(()=>{if(token===pending&&active())finished()},Math.max(8000,stops[index].text.split(/\s+/).length*405))
 }
 if(silent||muted){fallback();return}
 audio.muted=false
 if(!resume||audio.ended||audio.error||audio.src!==clip(index))audio.src=clip(index)
 ui()
 watchdog=setTimeout(fallback,7000)
 audio.play().then(()=>{
  if(token!==pending||silent)return
  orbRetry=false
  clearTimeout(watchdog)
  watchdog=setTimeout(fallback,40000)
 }).catch(err=>{
  if(token===pending&&err.name==='NotAllowedError')blocked=true
  fallback()
 })
}
function finished(){
 hideCue();compactTour()
 clearTimeout(watchdog)
 if(!active())return
 phase='idle'
 if(state==='follow'){if(one('dialog[open]')){dismissTour();return}title.textContent='Following your scroll';return}
 if(current===stops.length-1){halt('done');title.textContent='Tour complete';note.textContent='Thanks for visiting. Ask me about Gokul’s work.';return}
 advance=setTimeout(()=>{if(state==='auto')playAt(current+1)},520)
}
audio.onended=()=>{if(!silent)finished()}
$('resumeTour').onclick=()=>playAt(current)
toggle.onclick=()=>{
 if(active()){pauseTour();return}
 if(state==='paused'){
  if(blocked){blocked=false;silent=false}
  playAt(current,!!one('dialog[open]'),true)
 }
 else playAt(0)
}
$('tourMute').onclick=()=>{
 if(silent||muted){
  silent=false;muted=false;playAt(current,state==='follow'||!!one('dialog[open]'))
 }else{muted=true;audio.muted=true;hideCue();compactTour();ui()}
}

$('tourEnd').onclick=()=>{dismissTour();mini()}
function inspectScroll(){
 if(state!=='follow'||one('dialog[open]'))return
 const candidates=stops.slice(1).map((s,i)=>({index:i+1,el:$(s.key)})).filter(o=>!o.el.hidden)
 let nearest=null,score=Infinity
 for(const o of candidates){
  const r=o.el.getBoundingClientRect()
  if(r.bottom<110||r.top>innerHeight*.75)continue
  const dist=Math.abs(r.top+Math.min(r.height/2,250)-innerHeight*.42)
  if(dist<score){nearest=o;score=dist}
 }
 if(nearest&&nearest.index!==current)playAt(nearest.index,true)
}
function takeover(){
 if(!active())return
 clearTimeout(advance)
 if(state==='auto'){cancelMove();state='follow';title.textContent='Following your scroll';$('resumeTour').hidden=false}
 clearTimeout(settle);settle=setTimeout(inspectScroll,600)
}
for(const type of ['wheel','touchmove'])window.addEventListener(type,e=>{if(!guide.contains(e.target)&&!one('dialog[open]'))takeover()},{passive:true})
window.addEventListener('scroll',()=>{if(state==='follow')takeover()},{passive:true})
document.addEventListener('keydown',e=>{
 if(!active())return
 if(e.key==='Escape'){dismissTour();mini()}
 else if(['PageDown','PageUp','End','Home','ArrowDown','ArrowUp',' '].includes(e.key)&&!guide.contains(e.target))takeover()
})
document.addEventListener('click',e=>{
 if(!active()||!e.isTrusted||guide.contains(e.target)||tray.contains(e.target)||e.target.closest('dialog'))return
 const project=e.target.closest('article.project')
 if(project){
  const i=stops.findIndex(s=>s.key===project.id)
  if(i>0&&current!==i)playAt(i,true)
  else {clearTimeout(advance);state='follow';ui();cancelMove()}
 }else if(e.target.closest('nav,.filters,.worklink,.skillBtn,.careerTabs,.steps'))takeover()
})
document.querySelectorAll('dialog').forEach(d=>{
 function releaseNarration(){
  if(!d.contains(tray))return
  guide.append(tray)
  mini()
 }
 const observer=new MutationObserver(()=>{
  if(!d.open){releaseNarration();return}
  if(d.querySelector('#projectMatches')){
   releaseNarration()
   if(active())pauseTour()
   return
  }
  if(!active())return
  const i=stops.findIndex(s=>$(s.key)?.matches('article.project')&&$(s.key).querySelector('h3').textContent===d.querySelector('#dialogtitle')?.textContent)
  if(i>0){
   if(i!==current)playAt(i,true)
   else {state='follow';ui();cancelMove()}
   d.append(tray)
  }else pauseTour()
 })
 observer.observe(d,{attributes:true,attributeFilter:['open']})
 // Project details and the search form replace each other without reopening.
 // Avoid observing the playback controls or individual filtered rows.
 const panel=d.querySelector('#content')
 if(panel)observer.observe(panel,{childList:true})
})
document.addEventListener('visibilitychange',()=>{if(document.hidden&&active())pauseTour()})
window.addEventListener('projectvoice',e=>{
 const index=stops.findIndex(s=>s.key===e.detail)
 const dialog=one('dialog[open]')
 if(index<1||index>9||!dialog)return
 silent=false
 dialog.append(tray);muted=false;playAt(index,true)
})
let historyText='',cloudJob,spoken=new Audio(),currentSpeech=0
$('askHost').onclick=()=>{expand(true);home();$('aInput').focus({preventScroll:true})}
function stopAnswer(){
 currentSpeech++
 cloudJob?.abort();cloudJob=null
 spoken.pause();spoken.removeAttribute('src');spoken.load()
}
function readAnswer(text){
 if(!voice)return
 say(text)
}
function localReply(q){
 const data=JSON.parse($('data').textContent)
 const words=q.toLowerCase().match(/[a-z0-9]+/g)||[]
 const keys=['aeris','formmate-ai','acos','meeting-memory','lifeflow','analyticsql','biokey','aios-x','click2fix']
 const topics=['aeris voice desktop control screen ocr windows command assistant keyboard mouse click type calculator','formmate forms form bilingual tamil autofill extension','acos semantic embedding embeddings similarity retrieval paraphrase','meeting meetings transcript transcripts evidence quote timestamp','lifeflow receipts receipt reminder warranty purchases','analyticsql sql forecasting forecast chart query database','biokey face biometric enrollment security','aios storage compression compress recovery restore','click2fix repair repairs worker customer flutter']
 const matches=keys.map((key,i)=>({key,score:words.reduce((v,w)=>v+(topics[i].split(' ').includes(w)?1:0),0)})).filter(x=>x.score).sort((a,b)=>b.score-a.score)
 if(/^(hello|hi|hey)[ !,.?]*$/i.test(q))return 'Hi! I’m AERIS. I can show you Gokul’s work or explain any of his nine projects.'
 if(!matches.length){
  if(/experience|intern|education|graduat/i.test(q))return sections.experience
  if(/skill|language|tools|python/i.test(q))return sections.skills
  if(/contact|reach|email/i.test(q))return sections.contact
  return ''
 }
 return matches.slice(0,/compare|difference|versus/i.test(q)?2:1).map(({key})=>data[key].title+'. '+data[key].idea+' '+data[key].measured).join(' ')
}
let cloudRetryAt=0
async function askAI(q){
 stopSpeech()
 const token=currentSpeech
 const controller=cloudJob=new AbortController()
 const timer=setTimeout(()=>controller.abort(),12000)
 phase='think'
 reply.textContent='Thinking…'
 $('aProgress').hidden=true
 const user=$('lastQuestion')
 user.textContent=q;user.hidden=false
 guide.scrollTop=0
 try{
  const query=()=>fetch('https://aeris-paired.antique-bagel.workers.dev/portfolio/ask',{method:'POST',headers:{'Content-Type':'application/json'},credentials:'omit',referrerPolicy:'no-referrer',signal:controller.signal,body:JSON.stringify({q:q.slice(0,180),last:historyText,man:true,voice})})
  const fact=localReply(q)
  if(fact && !/\b(compare|versus|why|difference|recommend|how would|architecture)\b/i.test(q)){
   historyText=(q+' — '+fact).slice(0,540)
   phase='idle';reply.textContent='From the portfolio · '+fact;readAnswer(fact);return
  }
  if(Date.now()<cloudRetryAt || location.hostname==='gokul-m-portfolio.web.app' || location.hostname==='gokul-m-portfolio.firebaseapp.com')throw Error('local')
  const res=await query()
  if(res.status===503||res.status===429)cloudRetryAt=Date.now()+30000
  if(!res.ok)throw Error(String(res.status))
  const result=await res.json()
  if(token!==currentSpeech)return
  if(!result.reply)throw Error('empty')
  historyText=(q+' — '+result.reply).slice(0,540)
  reply.textContent=result.reply;phase='idle'
  if(voice&&result.mp3){
   spoken.src='data:audio/mpeg;base64,'+result.mp3
   spoken.onended=()=>{if(token===currentSpeech)phase='idle'}
   try{await spoken.play();if(token===currentSpeech)phase='speak'}catch{if(token===currentSpeech)readAnswer(result.reply)}
  }else readAnswer(result.reply)
 }catch(err){
  if(token!==currentSpeech)return
  phase='idle'
  const local=localReply(q)
  if(local){reply.textContent='From the portfolio · '+local;readAnswer(local);return}
  reply.textContent='Live replies are unavailable. Ask about a project by name, Gokul’s skills or his internships, or start the narrated tour.'
  choices([['Start tour',()=>playAt(0)],['Projects',()=>go('projects')],['Retry',()=>askAI(q)]])
 }finally{clearTimeout(timer);if(token===currentSpeech)cloudJob=null}
}

function begin(){
 if(location.hash||scrollY>120){mini();return}
 if(document.hidden){
  document.addEventListener('visibilitychange',()=>{if(state==='ready'&&body.hidden)begin()},{once:true})
  return
 }
 playAt(0)
}
begin()
