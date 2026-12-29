const help='Try “Rank model by lowest price then highest rating where battery at least 8”. Use your column headings and up to four priorities and four requirements.'
const ops={above:'>',over:'>',below:'<',under:'<','at least':'>=','at most':'<=',is:'=',equals:'='}
const fail=message=>{throw Error(message)}
function rules(text){
  if(!text)return []
  const parts=text.split(' and ')
  if(parts.length>4)fail(help)
  return parts.map(rule=>{
    const m=rule.match(/^(.+?) (at least|at most|above|over|below|under|is|equals|>=|<=|=|>|<) (.+)$/)
    if(!m)fail(help)
    return [m[1],ops[m[2]]||m[2],m[3]]
  })
}
export function parseRanking(text,old){
  if(text==='compare options')fail(help)
  if(old?.order){
    if(text.startsWith('why not '))return {...old,why:text.slice(8)}
    old={...old,why:null}
    if(['show more options','next options','more options'].includes(text))return {...old,offset:old.offset+5}
    if(['remove filters','remove requirements'].includes(text))return {...old,filters:[],offset:0}
    const priority=text.match(/^prioriti[sz]e (.+)$/)
    if(priority){
      const field=priority[1]
      if(!old.order.some(([f])=>f===field))fail('Choose a priority from '+old.order.map(([f])=>f).join(', ')+'.')
      return {...old,order:[...old.order].sort(([a],[b])=>Number(b===field)-Number(a===field)),offset:0}
    }
    if(text.startsWith('what if ')){
      const changes=rules(text.slice(8))
      const filters=old.filters.filter(([f,o])=>!changes.some(([field,op])=>f===field&&o[0]===op[0])).concat(changes)
      if(filters.length>4)fail(help)
      return {...old,filters,offset:0}
    }
  }
  const m=text.match(/^(?:rank|compare|sort) (.+?) by (.+)$/)
  if(!m)return
  const [priority,limits,...rest]=m[2].split(' where ')
  if(rest.length||limits==='')fail(help)
  const order=[]
  for(const part of priority.split(/,\s*(?:then )?| (?:then|and) /)){
    const p=part.match(/^(lowest|highest|least|most) (.+)$/)
    if(!p||order.length>=4||order.some(([f])=>f===p[2]))fail(help)
    order.push([p[2],['highest','most'].includes(p[1])])
  }
  return {op:'ranking',field:m[1],order,filters:rules(limits),offset:0}
}

export function rankRows(table,q,numeric,key){
  const {headers,keys,name,data}=table
  const col=field=>{
    const i=keys.indexOf(field)
    if(i<0)fail('Choose a column from '+headers.join(', ').slice(0,400)+'.')
    return i
  }
  const label=col(q.field)
  const order=q.order.map(([f,high])=>[col(f),high])
  const filters=q.filters.map(([f,op,v])=>[col(f),op,op==='='?v:numeric(v)])
  const rows=[]
  let missing=0,excluded=0
  const found=q.why?data.filter(row=>key(row[label])===q.why):[]
  if(q.why&&found.length!==1)return {reply:'Found '+found.length+' matching rows. Rank by a column with unique names.'}
  const target=found[0]
  let problem=''
  for(const row of data){
    let current
    try{
      if(!row[label]){missing++;continue}
      const failed=filters.findIndex(([i,op,v])=>{
        current=i
        if(!row[i])fail('Missing value')
        if(op==='=')return key(row[i])!==v
        const n=numeric(row[i])
        return !(op==='<'?n.lt(v):op==='>'?n.gt(v):op==='<='?n.lte(v):n.gte(v))
      })
      if(failed>=0){
        const [i,op,v]=filters[failed]
        if(row===target)problem=headers[i]+' is '+row[i].slice(0,70)+'. Required '+op+' '+v+'.'
        excluded++;continue
      }
      rows.push({row,values:order.map(([i])=>{current=i;return numeric(row[i])})})
    }catch{
      if(row===target)problem='Missing or invalid '+headers[current]+'.'
      missing++
    }
  }
  function compare(a,b){
    for(let i=0;i<order.length;i++){
      const cmp=a.values[i].cmp(b.values[i])
      if(cmp)return order[i][1]?-cmp:cmp
    }
    return 0
  }
  rows.sort(compare)
  const scope=name+' · '+rows.length+' of '+data.length+' eligible · '+excluded+' outside requirements · '+missing+' incomplete or invalid'
  let priority=order.map(([i,high])=>(high?'highest ':'lowest ')+headers[i]).join(' then ')
  if(filters.length)priority+=' where '+filters.map(([i,op,v])=>headers[i]+' '+op+' '+v).join(' and ')
  if(target){
    if(!problem){
      const option=rows.find(r=>r.row===target),best=rows[0]
      const j=option.values.findIndex((v,i)=>!v.eq(best.values[i]))
      if(j===-1)problem=rows[1]&&!compare(best,rows[1])?'Tied for first.':'Already the best match.'
      else{
        const [i,high]=order[j]
        problem=best.row[label].slice(0,100)+' has '+(high?'higher ':'lower ')+headers[i]+' ('+best.row[i].slice(0,70)+' vs '+target[i].slice(0,70)+').'
      }
    }
    const lead=target[label].slice(0,100)+' · '+problem
    return {reply:lead+'\n'+priority,spoken_summary:lead}
  }
  if(!rows.length)return {reply:'No eligible options. '+scope+'\n'+priority}
  if(q.offset>=rows.length)return {reply:'No more options. '+scope}
  const ties=rows.filter(r=>!compare(rows[0],r)).length
  const first=rows[0],second=rows[1]
  let lead=ties>1?ties+' tied for first':'Best match · '+first.row[label].slice(0,100)
  if(ties===1&&second){
    const [idx,high]=order[first.values.findIndex((v,i)=>!v.eq(second.values[i]))]
    lead+=' · '+(high?'higher ':'lower ')+headers[idx]+' than '+second.row[label].slice(0,100)+' ('+first.row[idx]+' vs '+second.row[idx]+')'
  }
  const lines=[lead,scope,priority]
  const fields=[...new Set([...order,...filters].map(([i])=>i))]
  rows.slice(q.offset,q.offset+5).forEach(({row},n)=>{
    lines.push((q.offset+n+1)+'. '+row[label].slice(0,100)+' · '+fields.map(i=>headers[i]+' '+row[i].slice(0,70)).join(' · '))
  })
  if(q.offset+5<rows.length)lines.push('Say “more options” for the next five.')
  return {reply:lines.join('\n'),spoken_summary:lead+'. '+scope}
}
