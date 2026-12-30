function details(id){
 const d=data[id]
 openDialog(d.title,d.num+' / '+d.category)
 const hero=el('div','','caseHero'),art=el('div','','caseArt')
 const original=document.getElementById(id).querySelector('.tile')
 const print=original.querySelector('.print,.newprint')
 art.setAttribute('aria-hidden','true')
 if(print){
  const style=getComputedStyle(print)
  art.style.backgroundImage=style.backgroundImage
  art.style.backgroundSize=style.backgroundSize
  art.style.backgroundPosition=style.backgroundPosition
 }else{
  const orb=original.querySelector('canvas')
  if(orb){
   const copy=document.createElement('canvas')
   copy.width=copy.height=800
   if(window.drawAeris)window.drawAeris(copy.getContext('2d'),1,0,0,'idle',true,true)
   else copy.getContext('2d').drawImage(orb,0,0,800,800)
   art.append(copy)
  }
 }
 const stack=el('div','','stack')
 d.tech.forEach(t=>stack.append(el('span',t)))
 hero.append(art,content.querySelector('.eyebrow'),content.querySelector('h2'),stack)
 const overview=el('div','','caseOverview'),evaluation=el('div','','caseEvaluation')
 const tabs=el('div','','caseTabs')
 tabs.setAttribute('role','tablist')
 tabs.setAttribute('aria-label','Project information')
 const sections=[overview,evaluation]
 function select(index){
  sections.forEach((section,i)=>{
   const button=tabs.children[i]
   button.setAttribute('aria-selected',String(i===index))
   button.tabIndex=i===index?0:-1
   section.hidden=i!==index
  })
 }
 sections.forEach((section,i)=>{
  section.id='projectPanel'+i
  section.setAttribute('role','tabpanel')
  section.tabIndex=0
  const button=el('button',i?'Evaluation & limits':'Overview')
  button.id='projectTab'+i
  button.setAttribute('role','tab')
  button.setAttribute('aria-controls',section.id)
  section.setAttribute('aria-labelledby',button.id)
  button.onclick=()=>select(i)
  button.onkeydown=e=>{
   if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return
   e.preventDefault();e.stopPropagation()
   const next=e.key==='Home'?0:e.key==='End'?1:1-i
   select(next);tabs.children[next].focus()
  }
  tabs.append(button)
 })
 const method=el('div','','caseMethod')
 method.append(el('p',d.idea))
 const result=el('div','','caseResult')
 const [label,note]=CASE_METRICS[id]
 const [number]=label.match(/^[\d,]+(?: of [\d,]+)?/)||['']
 result.append(el('strong',number),el('span',label.slice(number.length).trim()))
 method.append(el('p',note,'caseNote'))
 overview.append(method,result)
 const list=el('ul','')
 d.highlights.filter(x=>x!==d.measured).forEach(x=>list.append(el('li',x)))
 evaluation.append(el('h3','How it works'),el('p',d.detail),el('h3','Results and limits'),list)
 if(d.datasets.length){
  const datasets=el('p','','evidenceLinks')
  datasets.append('Test data')
  for(const [name,url] of d.datasets){
   const a=el('a',name+' ↗');a.href=url;a.target='_blank';a.rel='noopener noreferrer';datasets.append(a)
  }
  evaluation.append(datasets)
 }
 const links=el('div','','actions')
 const replay=el('button','Listen to Aeris','hearProject')
 replay.setAttribute('aria-label','Hear AERIS explain this project')
 replay.onclick=()=>window.dispatchEvent(new CustomEvent('projectvoice',{detail:id}))
 links.append(replay)
 const link=(name,url)=>{
  const a=el('a',name+' ↗');a.href=url;a.target='_blank';a.rel='noopener noreferrer';links.append(a)
 }
 link('GitHub',d.github)
 if(d.source)link('Project tests',d.github+'/'+d.source)
 select(0)
 content.replaceChildren(hero,tabs,overview,evaluation,links)
 content.scrollTop=0
}
