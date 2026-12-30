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
