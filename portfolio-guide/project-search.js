function search(){
 menu(false)
 openDialog('Find a project','')
 const heading=$('#dialogtitle')
 content.replaceChildren(heading)
 function glyph(path){
  const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg'),line=document.createElementNS(ns,'path')
  svg.setAttribute('viewBox','0 0 24 24')
  svg.setAttribute('aria-hidden','true')
  line.setAttribute('d',path)
  svg.append(line)
  return svg
 }
 const icons={
  aeris:'M2 12h3m3-5v10m4-14v18m4-14v10m3-5h3',
  'formmate-ai':'M5 3h14v18H5z M9 8h6m-6 4h3m0 4 2 2 4-5',
  acos:'M12 2 2 7l10 5 10-5z M2 12l10 5 10-5M2 17l10 5 10-5',
  'meeting-memory':'M9 6a3 3 0 0 1 6 0v5a3 3 0 0 1-6 0z M5 10v1a7 7 0 0 0 14 0v-1m-7 8v4m-3 0h6',
  lifeflow:'M5 3h14v18l-3.5-2-3.5 2-3.5-2L5 21z M9 8h6m-6 4h4',
  analyticsql:'M3 3v18h18 M8 16v-5m5 5V5m5 11V8',
  biokey:'M3 8V4h5m8 0h5v4M3 16v4h5m8 0h5v-4 M8 12a4 4 0 1 0 8 0 4 4 0 1 0-8 0',
  'aios-x':'M3 3l7 7m-6 0h6V4m11 17-7-7m6 0h-6v6',
  click2fix:'M14 4a6 6 0 0 0-6 8L3 17a3 3 0 0 0 4 4l5-5a6 6 0 0 0 8-7l-4 4-4-4 4-4z'
 }
 const box=el('label','','lookup'),input=el('input',''),counter=el('span','','matchCount')
 input.type='search'
 input.placeholder='Project or technology'
 input.setAttribute('aria-label','Search projects')
 input.setAttribute('aria-controls','projectMatches')
 counter.setAttribute('role','status')
 box.append(glyph('M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0zm-2 5 6 6'),input)
 const results=el('div','')
 results.id='projectMatches'
 const meta=el('div','','lookupMeta')
 meta.append(counter,el('span','↑ ↓  Navigate     ↵  Open','keyHint'))
 content.append(box,meta,results)
 input.oninput=()=>{
  const term=input.value.trim().toLowerCase()
  results.replaceChildren()
  for(const [id,d] of Object.entries(data)){
   if(![d.title,d.category,d.idea,...d.tech,...d.highlights,d.detail].join(' ').toLowerCase().includes(term))continue
   const b=el('button','','row')
   b.append(glyph(icons[id]||icons.acos),el('span',d.title),el('small',d.category),glyph('M5 19 19 5M6 5h13v13'))
   b.onclick=()=>details(id)
   results.append(b)
  }
  const n=results.childElementCount
  counter.textContent=n+(term?(n===1?' match':' matches'):(n===1?' project':' projects'))
  if(!n)results.append(el('p','No matches. Try a project name or technology.'))
  results.scrollTop=0
 }
 function navigate(e){
  if(e.isComposing)return
  const rows=[...results.querySelectorAll('button')]
  if(e.key==='Enter'&&e.target===input){e.preventDefault();rows[0]?.click();return}
  if(!rows.length||!['ArrowDown','ArrowUp'].includes(e.key))return
  e.preventDefault();e.stopPropagation()
  const i=rows.indexOf(e.target)
  const target=e.key==='ArrowDown'?rows[i+1]||input:i<0?rows.at(-1):rows[i-1]||input
  target.focus({preventScroll:true})
  if(target!==input)target.scrollIntoView({block:'nearest'})
 }
 input.onkeydown=results.onkeydown=navigate
 input.oninput();input.focus()
}
