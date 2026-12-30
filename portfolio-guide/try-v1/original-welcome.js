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

function question(q){
 stopSpeech();$('lastQuestion').hidden=true;reply.textContent='How can I help?'
 const t=q.toLowerCase().replace(/[^a-z0-9 ]/g,' ').replace(/\s+/g,' ').trim().replace(/^((hey |ok )?(aeris|aries) )?(please )?(?=(click|show|scroll|open|go|take|switch|run|select|find|tell|press|what|start|stop|move)\b)/,'').replace(/\s+/g,' ').replace('move down','scroll down').replace('move up','scroll up');if(!t)return
 $('aInput').value='';home()
 if(/^(hi|hey|hello|why|which|when|where|would|could|can|compare|recommend|describe|explain|tell me|how|what|who|is|does|did|are|and|more|give me an example)\b/.test(t)&&!/\b(tour|guide me|scroll|commands|click|open|take me|show me|accuracy|benchmark|results?)\b/.test(t))return askAI(q)
 if(route(t))return
 if(/tour|guide me/.test(t))return playAt(0)
 if(t==='next')return playAt((current+1)%stops.length)
 if(!/accuracy|result|test|metric|benchmark|explain|describe|tell me|how does/.test(t)&&/scan|try bio|unlock/.test(t))return launch(true)
 if(/run (live )?sql|try sql|test sql|query editor/.test(t))return launch(false)
 if(/email|contact|reach|hire/.test(t))return go('contact')
 if(/resume|cv|rsum/.test(t)){tell('Open Gokul’s one-page résumé as a PDF.');return choices([['View résumé',()=>window.open('assets/resume.pdf','_blank','noopener')],['Menu',home]])}
 if(/intern|experience|education|graduate/.test(t))return go('experience')
 if(/skills|stack|languages/.test(t))return go('skills')
 const clean=t.replaceAll(' ','').replace('aerisassistant','aeris').replace('analyticssql','analyticsql')
 const card=[...document.querySelectorAll('article.project')].find(n=>clean.includes(n.id.replaceAll('-',''))||n.id==='formmate-ai'&&clean.includes('formmate')||n.id==='aeris'&&clean.includes('aries'))
 if(card){
 selected=card;
 if(/accuracy|results?|test|metric|benchmark|score|performance|how well/.test(t)){
  const info=JSON.parse($('data').textContent)[card.id]
  reply.textContent=info.title+' · '+info.measured
  choices([['Hear results',()=>playAt(stops.findIndex(s=>s.key===card.id))],['Details',()=>{mini();card.querySelector('.actions button').click()}]])
  if(voice||/tell me|hear|explain/.test(t))playAt(stops.findIndex(s=>s.key===card.id))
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

const stops=[{"key": "welcome", "text": "Welcome to Gokul\u2019s portfolio. I\u2019m Aeris, your guide. Let\u2019s explore nine projects he built, starting with me. You can pause at any time."}, {"key": "aeris", "text": "I\u2019m Aeris, a Windows assistant that finds files and reads text on screen. On fifty receipt scans, my text reader had a token error rate of forty two point one three percent. That measures receipt reading, not voice recognition."}, {"key": "formmate-ai", "text": "FormMate reads form labels and nearby headings to suggest saved information. In a controlled test, it matched ten of eleven fields in English and ten of eleven in Tamil. It also made two unwanted suggestions on twelve unfamiliar fields."}, {"key": "acos", "text": "ACOS finds passages by meaning. On four hundred and eighty Stanford reading questions, it ranked the source paragraph first three hundred and forty three times. The fallback did that two hundred and two times. Each search stayed within one article."}, {"key": "meeting-memory", "text": "Meeting Memory links an answer to a transcript or document. In thirty five test meetings, the first result touched the relevant discussion eighteen times. Looking through up to four results raised that to twenty nine. This measures evidence retrieval."}, {"key": "lifeflow", "text": "Life Flow turns receipts into purchase records and reminders. On three hundred and sixty one receipt transcripts, the parser got seventy three totals right. It was given the text directly. This result shows why users should review totals before saving."}, {"key": "analyticsql", "text": "Analytics Q L turns supported questions into SQL and charts the results. On ninety days of bike rentals, its linear forecast missed by about eleven hundred and forty five rentals a day. Repeating yesterday\u2019s count did better, missing by about nine hundred and forty eight."}, {"key": "biokey", "text": "BioKey checks face image quality before enrollment. Seventeen Python tests and two Rust tests passed. Those are software checks, not face recognition accuracy. The demo checks framing and lighting, and any well positioned face can open the simulated desktop."}, {"key": "aios-x", "text": "A I O S X compresses files into blocks and checks them during recovery. Four public data files shrank by about seventy eight percent in total. All four were restored byte for byte. Already compressed files may behave differently."}, {"key": "click2fix", "text": "Click to Fix connects customers with repair workers. Its classifier matched six of twenty two grouped repair descriptions from New York City. Those groups covered about thirty nine percent of requests by volume. The test did not measure price estimates."}, {"key": "about", "text": "Here\u2019s where you can try the projects. Choose Vision for a face scan, or Data to edit and run a SQL query on two hundred sample records."}, {"key": "skills", "text": "Gokul uses Python for machine learning, SQL for data analysis, and JavaScript for web interfaces. Open any skill group to see an example."}, {"key": "experience", "text": "Gokul completed two web development internships in Chennai and Trichy. He\u2019s studying computer science with a focus on AI and machine learning, and expects to graduate in 2027."}, {"key": "contact", "text": "Thanks for exploring Gokul\u2019s work with me. He\u2019s looking for internships and graduate roles. You can reach him by email or use the links here to start a conversation."}]
const audio=new Audio()
audio.crossOrigin='anonymous'
const clip=i=>i===0?new URL('./hello-aeris.mp3',import.meta.url).href:'https://aeris-paired.antique-bagel.workers.dev/portfolio/v1/'+stops[i].key+(i>=1&&i<=9?'-results':'')
stops[0].text="Hi, I am AERIS. Welcome to Gokul’s portfolio. Ask me about his work any time, or come with me to explore his nine projects."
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
 $('tourMute').hidden=!playing&&state!=='paused'
 $('tourMute').textContent=muted?'Unmute':'Mute'
 $('tourMute').setAttribute('aria-pressed',String(muted))
 $('aGreet').textContent=playing?'Portfolio tour':state==='paused'?'Tour paused':'Welcome to Gokul’s portfolio'
 phase=playing&&!muted?'speak':'idle'
}
function halt(next='paused'){
 pending++;clearTimeout(advance);audio.pause();clearTimeout(settle);cancelMove();clearFocus();state=next;ui()
}
function dismissTour(){halt('off');tray.hidden=true}
function pauseTour(){halt();title.textContent='Tour paused';note.textContent='Resume here or ask AERIS a question.'}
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
function playAt(index=0,follow=false,resume=false){
 const token=++pending
 clearTimeout(advance);clearTimeout(settle);stopSpeech();cancelMove()
 if(!body.hidden)expand(false)
 guide.classList.remove('mini');tray.hidden=false
 state=follow?'follow':'auto';audio.muted=muted
 if(!resume||audio.ended||audio.error||audio.src!==clip(index))audio.src=clip(index)
 current=index
 function blocked(err){
  if(token!==pending)return
  halt(index?'paused':'ready')
  title.textContent=index?'Tour paused':'Welcome'
  note.textContent=err.name==='NotAllowedError'?'Hi, I am AERIS. Tap once to hear the complete tour.':'Audio unavailable. Retry or tap the orb to explore by text.'
 }
 audio.play().then(()=>{
  if(token!==pending)return
  ui();describe(index,state==="auto")
 }).catch(blocked)
}
audio.onended=()=>{
 if(!active())return
 phase='idle'
 if(state==='follow'){if(one('dialog[open]')){dismissTour();return}title.textContent='Following your scroll';return}
 if(current===stops.length-1){halt('done');title.textContent='Tour complete';note.textContent='Thanks for visiting. Tap the orb to ask me a question.';return}
 advance=setTimeout(()=>{if(state==='auto')playAt(current+1)},520)
}
$('resumeTour').onclick=()=>playAt(current,false,true)
toggle.onclick=()=>{
 if(active()){pauseTour();return}
 
 if(state==='paused')playAt(current,!!one('dialog[open]'),true)
 else playAt(0)
}
$('tourMute').onclick=()=>{muted=!muted;audio.muted=muted;ui()}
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
 new MutationObserver(()=>{
  if(!d.open||!active())return
  const i=stops.findIndex(s=>$(s.key)?.matches('article.project')&&$(s.key).querySelector('h3').textContent===d.querySelector('#dialogtitle')?.textContent)
  if(i>0){
   if(i!==current)playAt(i,true)
   else {state='follow';ui();cancelMove()}
   d.append(tray)
  }else pauseTour()
 }).observe(d,{attributes:true,attributeFilter:['open']})
 d.addEventListener('close',()=>{if(d.contains(tray)){dismissTour();guide.append(tray);mini()}})
})
document.addEventListener('visibilitychange',()=>{if(document.hidden&&active())pauseTour()})
window.addEventListener('projectvoice',e=>{
 const index=stops.findIndex(s=>s.key===e.detail)
 const dialog=one('dialog[open]')
 if(index<1||index>9||!dialog)return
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
 const topics=['aeris voice desktop screen ocr windows command assistant','formmate forms form bilingual tamil autofill extension','acos semantic embedding embeddings similarity retrieval paraphrase','meeting meetings transcript transcripts evidence quote timestamp','lifeflow receipts receipt reminder warranty purchases','analyticsql sql forecasting forecast chart query database','biokey face biometric enrollment security','aios storage compression compress recovery restore','click2fix repair repairs worker customer flutter']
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
 if(location.hash){mini();return}
 if(scrollY>120||reduce.matches||document.hidden){
  if(!location.hash&&!scrollY&&!document.hidden){tray.hidden=false;ui()}else if(scrollY>120)mini();else if(document.hidden)document.addEventListener('visibilitychange',()=>{if(state==='ready')begin()},{once:true})
  return
 }
 tray.hidden=false;ui();playAt(0)
}
begin()
