from catalog import *
def resume_copy(source):
    return source.replace('Résumé','Resume').replace('résumé','resume')

reader=read('resume-reader.html')
# Translating .projectbody changes the containing block of the artwork title.
s=edit(s,"#projects article:not([hidden]) .projectbody","#projects article:not([hidden])")
s=edit(s,'</head>','<style>\n'+read('project-panels.css')+read('case-layout.css')+read('portfolio-cursor.css')+'\n</style></head>')
s=s[:s.index('function search(){')]+read('project-search.js')+"\n"+s[s.index("$('#find').onclick=search;"):]
s=edit(s,' dialog.scrollTop=0;', ' dialog.scrollTop=0;content.scrollTop=0;')
short_copy={
 'aeris':'Open apps, type and check results on Windows by voice or text.',
 'formmate-ai':'Suggest saved answers for English and Tamil forms.',
 'acos':'Find relevant paragraphs even when the wording differs.',
 'meeting-memory':'Trace answers to a meeting timestamp or document page.',
 'lifeflow':'Turn receipts into expenses and warranty reminders.',
 'analyticsql':'Query data, chart results and compare forecasts.',
 'biokey':'Check framing and lighting before face enrollment.',
 'aios-x':'Compress files and verify each restored copy.',
 'click2fix':'Report repairs and track each job through completion.'
}
for key,(idea,label,note,_) in cards.items():
    s=edit(s,'<p>'+html.escape(idea)+'</p><div class="measurement">','<p>'+short_copy[key]+'</p><div class="measurement">')
    s=edit(s,'<p>'+html.escape(note)+'</p></div><div class="actions">','</div><div class="actions">')
details=edit(read('project-details.js'),'CASE_METRICS',js({k:v[1:3] for k,v in cards.items()}))
s=s[:s.index('function details(id){')]+details+"\n"+s[s.index("document.querySelectorAll('[data-id]')"):]
s=edit(s,'<a class="button" href="assets/resume.pdf" download="Gokul_AI_ML_Resume.pdf">','<a class="button" href="assets/resume.pdf" data-cv>')
chevron='<svg aria-hidden="true" width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="m3 6 5 5 5-5"/></svg>'
s=re.sub(r'data-cv>Résumé <svg.*?</svg>','data-cv>Resume '+chevron,s)
write('index.html',edit(resume_copy(s),'</body>',reader+'<script>'+read('orb-cursor.js')+'</script>'+'</body>'))
resumeIntent=r"""const command=q.trim().toLowerCase().replace(/[,.!?]/g,' ').replace(/\s+/g,' ').trim()
 if(/^(?:hey )?(?:aeris )?(?:(?:can|could|would) you )?(?:please )?(?:resume|continue)(?: (?:the |your )?(?:portfolio tour|tour|audio|narration|playback|guide))?(?: please)?$/.test(command)){
  CONTINUE_TOUR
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
  RESUME_CHOICES
  return
 }"""
g=read('try-v1/guided-work.js')
g=re.sub(r'^const clip=i=>.*$',"""const clip=i=>new URL('../narration-v3/'+(i===0?'intro':stops[i].key)+'.mp3',import.meta.url).href""",g,flags=re.M)
g=edit(g,"['Hear results',()=>playAt(stops.findIndex(s=>s.key===card.id))]","['Hear results',()=>{voice=true;say(info.measured)}]")
g=edit(g,"if(voice||/tell me|hear|explain/.test(t))playAt(stops.findIndex(s=>s.key===card.id))","if(voice)say(info.measured)")
captions=edit(read('orb-captions.js'),'CSS_TEXT',js(read('orb-captions.css')))
# Phrase starts measured from narration-v3. Anchor to the reviewed text so a
# transcription error can never replace a name, benchmark or qualification.
timings=json.loads(read('caption-times.json'))
assert set(timings)=={s['key'] for s in stops}
tracks={}
for stop in stops:
    key,text=stop['key'],stop['text']
    cues=[[0,0]]
    for second,anchor in timings[key]:
        offset=text.index(' '+anchor,cues[-1][1])+1
        assert second>cues[-1][0] and offset>cues[-1][1],key
        cues.append([second,offset])
    tracks[key]=cues
captions=edit(captions,'CAPTION_TRACKS',js(tracks))
g=g[:g.index('function playAt(')]+captions+read('auto-tour.js')+g[g.index("$('tourEnd').onclick"):]
g=edit(g,'function dismissTour(){halt(\'off\');tray.hidden=true}',"function dismissTour(){halt('off');tray.hidden=true;tourControls(false)}")
g=edit(g,'pending++;clearTimeout(advance);audio.pause()', 'hideCue();compactTour();pending++;clearTimeout(advance);audio.pause()')
g=edit(g,"playing&&!muted?'speak'","playing&&!muted&&!silent?'speak'")
g=edit(g,"pending++;clearTimeout(advance)","pending++;clearTimeout(watchdog);clearTimeout(advance)")
g=edit(g,";note.textContent='Resume here or ask AERIS a question.'","")
g=edit(g,"$('tourMute').hidden=!playing&&state!=='paused'","$('tourMute').hidden=!playing||(silent&&!muted)")
g=edit(g,"if(index<1||index>9||!dialog)return","if(index<1||index>9||!dialog)return\n silent=false")
g=edit(g,"if(!active())return\n clearTimeout(advance)\n if(state==='auto')","if(!active())return\n clearTimeout(advance)\n if(state==='auto')")
g=g[:g.index('function begin(){')]+"""function begin(){
 if(location.hash||scrollY>120){mini();return}
 if(document.hidden){
  document.addEventListener('visibilitychange',()=>{if(state==='ready'&&body.hidden)begin()},{once:true})
  return
 }
 playAt(0)
}
begin()
"""
nav=read('project-navigation.js')
g=edit(g,'function question(q){',nav+'\n'+read('project-controls.js')+'\nfunction question(q){')
g=edit(g," $('aInput').value='';home()", """ $('aInput').value='';home()
 const allCards=Array.from(document.querySelectorAll('article.project'))
 const records=JSON.parse($('data').textContent)
 const intent=projectRequest(q,allCards,allCards.filter(c=>!c.hidden),selected,records)
 if(intent.message){
  if(intent.options?.length)choices(intent.options.map(c=>[records[c.id].title,()=>question('show '+records[c.id].title)]))
  return tell(intent.message)
 }
 if(intent.card)return presentProject(intent.card,intent.open,intent.answer)
 if(intent.context)selected=intent.context""")
g=edit(g,"+'.mp3',import.meta.url)","+(i===0?'.mp3?v=2':'.mp3'),import.meta.url)")
g=edit(g,'function question(q){',"window.addEventListener('portfolio-resume',()=>{if(active())pauseTour();stopSpeech()})\nfunction question(q){\n $('aInput').value=''\n "+resumeIntent.replace('CONTINUE_TOUR',"""if(blocked){blocked=false;silent=false}
  playAt(current,!!one('dialog[open]'),true)""").replace('RESUME_CHOICES',"$('lastQuestion').hidden=true;choices(options);tell(message)"))
g=edit(g,"()=>window.open('assets/resume.pdf','_blank','noopener')","()=>window.dispatchEvent(new Event('view-resume'))")
g=edit(g,""" new MutationObserver(()=>{
  if(!d.open||!active())return""",""" function releaseNarration(){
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
  if(!active())return""")
g=edit(g,""" }).observe(d,{attributes:true,attributeFilter:['open']})
 d.addEventListener('close',()=>{if(d.contains(tray)){dismissTour();guide.append(tray);mini()}})""",""" })
 observer.observe(d,{attributes:true,attributeFilter:['open']})
 // Project details and the search form replace each other without reopening.
 // Avoid observing the playback controls or individual filtered rows.
 const panel=d.querySelector('#content')
 if(panel)observer.observe(panel,{childList:true})""")
write('try-v1/guided-work.js',resume_copy(g))

# Keep the older Firebase collection. Only shared projects receive recorded benchmark results.
f=read('source-fb.html')
m=read('firebase-main.before.js')
names={'analyticsql':'analyticsql','ai-assistant':'aeris','click2fix':'click2fix'}
older={
'face-recognition':('AI Face Recognition Attendance','A camera-based attendance prototype records timestamps in CSV and lets an administrator filter attendance records.','The workflow covers face matching, record keeping and review. No measured recognition accuracy is available.'),
'nexora-os':('Nexora OS','A Python systems project exploring how software components coordinate work and share resources.','This is a systems prototype. No operating-system throughput or latency benchmark is available.'),
'college-mgmt':('College Management System','Students, faculty and administrators use separate views to manage attendance, marks and courses.','Three user roles are described in the project. No production usage figures are available.'),
'ml-playground':('ML Playground','A collection of Python notebooks for exploring classification, regression and computer vision.','The notebooks explore separate tasks. No common evaluation dataset or aggregate model score is available.')}
items={}
for i,k in enumerate(['analyticsql','face-recognition','ai-assistant','nexora-os','college-mgmt','click2fix','ml-playground'],1):
    raw=m.split("'"+k+"': {")[1].split('\n  }')[0]
    if k in names:
        d=data[names[k]]
        title,desc,metric=d['title'],d['idea'],d['measured']
        if k=='ai-assistant': title='AERIS'
        item=dict(title=title,idea=desc,problem=d['problem'],tech=d['tech'],highlights=[d['detail'],metric],github=d['github'])
    else:
        title,desc,metric=older[k]
        item=dict(title=title,idea=desc,problem=re.search(r"problem: '(.*)'",raw)[1],
                  tech=re.findall(r"'([^']+)'",re.search(r"tech: \[(.*?)\]",raw)[1]),highlights=[metric],github=None)
        newclips[k]=desc
    item['num']=f'{i:02}'
    item['metric']=metric
    items[k]=item
    if k=='analyticsql':
        f=re.sub(r'<p class="fp-desc">.*?</p>',lambda _:f'<p class="fp-desc">{desc}</p><p class="project-evidence">{metric}</p>',f,flags=re.S)
        f=re.sub(r'<ul class="fp-highlights">.*?</ul>','<ul class="fp-highlights"><li>Compile queries into SQL</li><li>Inspect charts and compare forecasts</li></ul>',f,flags=re.S)
        continue
    a=f.index('<article class="proj-card reveal"',f.index('id="projGrid"'))
    a=f.rindex('<article',a,f.index('data-modal="'+k+'"',a))
    b=f.index('</article>',a)
    block=f[a:b]
    block=re.sub(r'<h3 class="pc-title">.*?</h3>',lambda _:f'<h3 class="pc-title">{title}</h3>',block)
    block=re.sub(r'<p class="pc-desc">.*?</p>',lambda _:f'<p class="pc-desc">{desc}</p><p class="project-evidence">{metric}</p>',block)
    if item['github']:block=re.sub(r'href="https://github.com/GOKUL5731[^"]*"',lambda _:'href="'+item['github']+'"',block)
    else:block=re.sub(r'<a [^>]*class="pc-gh-link".*?</a>','',block,flags=re.S)
    if k=='ai-assistant':block=block.replace('data-pcat="ai"','data-pcat="ai systems"').replace('NLP','Desktop control')
    f=f[:a]+block+f[b:]
fb_email=re.search(r'href="mailto:([^"]+)" class="cc-item" id="contact-email"',f)[1]
fb_profile=re.sub(r'Email [^ ]+\.',lambda _:'Email '+fb_email+'.',profile)
fb_projects={names.get(k,k):dict(title=v['title'],tech=v['tech'],idea=v['idea'],measured=v['metric']) for k,v in items.items()}
with (base/cloud/'portfolio-facts.js').open('a',encoding='utf8',newline='\n') as stream:
    stream.write('export const firebasePortfolio='+js(dict(profile=fb_profile,projects=fb_projects))+'\n')
m=m[:m.index('const PROJECT_DATA =')]+'const PROJECT_DATA = '+js(items)+';\n'+m[m.index('function openModal('):]
m=m.replace("name: 'AI Assistant', hint: 'NLP project'","name: 'AERIS', hint: 'Windows desktop control'")
f=edit(f,'</head>','<style>.project-evidence{font:14px/1.55 Inter,sans-serif;color:#c4c7ce;margin:12px 0 18px;padding-top:12px;border-top:1px solid #ffffff24}.proj-card{height:auto;min-width:0}</style></head>')
for key,item in items.items():
    start=f.index('data-modal="'+key+'"',f.index('data-pcat='))
    end=f.find('data-pcat=',start)
    stack=re.search(r'<div class="(fp|pc)-stack">(.*?)</div>',f[start:end],re.S)
    assert stack,key
    attr=' class="ftag"' if stack[1]=='fp' else ''
    tags=''.join(f'<span{attr}>{html.escape(t)}</span>' for t in item['tech'])
    f=f[:start+stack.start(2)]+tags+f[start+stack.end(2):]
f=edit(f,'href="assets/resume.pdf" download class="topnav-resume"','href="assets/resume.pdf" data-cv class="topnav-resume"')
f=re.sub(r'Resume <svg.*?</svg>','Resume '+chevron,f)
f=edit(f,'href="assets/resume.pdf" download>↓ Resume','href="assets/resume.pdf" data-cv>Resume '+chevron)
f=edit(f,'</head>',"""<style>
/* Keep all mobile links reachable above the floating guide, even in landscape. */
#topnav:has(#mobileMenu:not([hidden])){z-index:930;background:var(--bg-secondary)}
#mobileMenu{max-height:calc(100dvh - 64px - env(safe-area-inset-bottom,0px));overflow-y:auto;overscroll-behavior:contain;box-sizing:border-box}
</style>
</head>""")
write('firebase/public/index.html',edit(f,'</body>',reader+'</body>'))
write('firebase/public/main.js',m)
p=read(cloud/'portfolio.js')
for k in older:
    p=p.replace("const path='/portfolio/v1/'",'clips.set("work-'+k+'",'+js(newclips[k])+')\n'+"const path='/portfolio/v1/'")
write(cloud/'portfolio.js',p)
fb=read('firebase-guide.before.js')
fb=edit(fb,'p{margin:6px 0 14px;', 'p{white-space:pre-line;margin:6px 0 14px;')
fb=fb.replace('function stopAudio(){','function stopAudio(){\n  narration.pause();narration.onended=null;narration.onerror=null;clearTimeout(advanceTimer);speakId++')
fb=fb.replace('const synth=',"const narration=new Audio()\n let advanceTimer,speakId=0\n const synth=")
fb=edit(fb,"if(voice){utterance","if(voice&&!playing){utterance")
fb=edit(fb,"function tour(i,auto=true){","function sectionTour(i,auto=true){")
fb=edit(fb,'if(!on)halt()', 'if(!on){if(playing)pause();else halt()}')
fb=edit(fb,'b.onclick=()=>tour(step)', 'b.onclick=()=>tour(step,true,true)')
fb=edit(fb,'/^(resume|continue)$/.test(t))return tour(step)', '/^(resume|continue)$/.test(t))return tour(step,true,true)')
fb=fb[:fb.index(' function sectionTour(')]+edit(read('firebase-tour.js'),'WELCOME_TEXT',js(intro))+fb[fb.index(' function pause()'):]
fb=fb.replace("const named=cards.find","const named=key.includes('aeris')?one('[data-modal=\"ai-assistant\"]'):cards.find")
fb=fb.replace("c.querySelector('p').textContent.split('. ')[0].replace(/\\.$/,'')+'.'","c.querySelector('p').textContent+' '+c.querySelector('.project-evidence').textContent")
fb=fb.replace("if(/tour|show me around|guide me/.test(t))","if(/tour|show me around|guide me/.test(t))")
fb=fb.replace("if(/skill|language", "if(current&&/metrics|score|test|result/.test(t))return project(current)\n  if(/skill|language")
fb=fb.replace("ui('#audio').onclick=()=>{voice=!voice;", "ui('#audio').onclick=()=>{if(playing){tourSound=!tourSound;return tour(step)}voice=!voice;")
fb=fb.replace("function halt(){clearTimeout(timer);","function halt(){ui('#audio').textContent='Voice replies '+(voice?'on':'off');clearTimeout(timer);")
fb=fb.replace(' menu()\n})()',""" menu()
 function welcome(){
  if(location.hash||scrollY>120||!panel.hidden)return
  if(document.hidden){document.addEventListener('visibilitychange',welcome,{once:true});return}
  open(true);tour(0)
 }
 welcome()
})()""")
fb=edit(fb,'function project(c,details=false){','function project(c,details=false,answer=""){')
fb=edit(fb,"show((i+1)+' / '","show(answer||(i+1)+' / '")
fb=edit(fb,'Voice input may use your browser’s speech service.', 'Portfolio questions may use Cloudflare or Groq. Voice input may use your browser’s speech service.')
fb=edit(fb,'function stopAudio(){','function stopAudio(){\n  questionJob?.abort();questionJob=null')
fb=edit(fb,' function ask(q){',nav+read('firebase-questions.js')+"""
 document.addEventListener('click',e=>{
  if(e.target.closest('.pf-btn,[data-pcat]'))comparison=[]
  if(e.isTrusted&&e.target.closest('.pf-btn')){halt();current=null;step=-1}
  const card=e.target.closest('[data-pcat]')
  if(card){halt();current=card;step=-1}
 })
 function ask(q){""")
start=fb.index('  const t=q.toLowerCase()')
fb=fb[:start]+"""  const records=typeof PROJECT_DATA!=='undefined'?PROJECT_DATA:Object.fromEntries(cards.map(c=>[c.dataset.modal,{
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
"""+fb[fb.index("  input.value=''",start)+len("  input.value=''"):]
fb=edit(fb,'()=>project(list[(i+list.length-1)%list.length])',"()=>ask('previous project')")
fb=edit(fb,'()=>project(list[(i+1)%list.length])',"()=>ask('next project')")
fb=edit(fb,"function halt(){ui('#audio')","function halt(){ui('#audio').hidden=!synth;ui('#audio').setAttribute('aria-pressed',String(voice));ui('#audio')")
fb=edit(fb,"ui('#audio').hidden=!synth\n","ui('#audio').hidden=!synth\n input.addEventListener('focus',pause)\n")
fb=edit(fb,"if(e.target!==host||root.activeElement===input)pause()", """if(ev==='keydown'&&e.key.startsWith('AudioVolume'))return
  if(blocked&&playing&&e.target!==host){
   if(ev==='keydown'&&e.key==='Tab')return
   if(ev==='pointerdown'&&!e.target.closest?.('button,a,input,textarea,select,[role=button],[contenteditable]'))return
  }
  if(e.target!==host||root.activeElement===input)pause()""")
fb=edit(fb,' function ask(q){'," window.addEventListener('portfolio-resume',()=>{if(playing)pause();else stopAudio()})\n function ask(q){\n  input.value=''\n  "+resumeIntent.replace('CONTINUE_TOUR','tour(Math.max(0,step),true,step>=0)').replace('RESUME_CHOICES','show(message,options)'))
fb=edit(fb,"()=>one('#contact-'+key).click()","()=>key==='resume-btn'?window.dispatchEvent(new Event('view-resume')):one('#contact-'+key).click()")
write('firebase/public/aeris-guide.js',resume_copy(fb))

