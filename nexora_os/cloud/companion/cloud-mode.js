import {formatDue,parseReminder,reminders,reminderTurn} from './reminders.js'
import {agenda,agendaIntent,agendaPrompt,agendaChoice} from './agenda.js'
// Only paired browsers can reach this module. No remote tool execution from generated text.
const day=86400000
export function registrations(devices,expires='',now=Date.now()){
  const times=expires.split(',')
  return Object.fromEntries(devices.map((d,i)=>[d,Math.min(Number(times[i])*1000||now+day,now+366*day)]))
}

export async function syncDevices(storage,devices){
  await storage.transaction(async txn=>{
    const previous=await txn.get('paired')||{}
    for(const hash of Object.keys(previous))if(!(hash in devices)){
      await txn.delete('tasks:'+hash)
      await txn.delete('reports:'+hash)
      await txn.delete('reminders:'+hash)
      await txn.delete('briefing:'+hash)
    }
    await txn.put('paired',devices)
  })
}

export function textReply(reply){
  const text=reply.replace(/https?:\/\/\S+/g,'link').replace(/[*#_~\\\/\x60]+/g,' ').replace(/\s+/g,' ').trim().slice(0,500)
  const boundary=text.slice(0,150).search(/[.?!]\s/)
  const parts=boundary>=10&&text.length>100?[text.slice(0,boundary+1),text.slice(boundary+1).trim()]:[text]
  return {cloud:true,kind:'cloud',reply,delivery:parts.filter(Boolean).map(text=>({text,mood:'warm',language:'english'}))}
}

function parseTask(input){
  const text=input.trim().replace(/^please[, ]+/i,'').replace(/\s+/g,' ')
  const add=text.match(/^(?:add|create|save) (?:a )?(?:cloud )?task(?:\s*:\s*|\s+)(.+)$/i)
  if(add)return {action:'add',title:add[1]}
  if(/^(?:(?:show|list|view|read)(?: me)? (?:my )?(?:open )?(?:cloud )?tasks|what(?:'s| is) on my (?:cloud )?(?:task|to.do) list)[.!?]*$/i.test(text))return {action:'list'}
  const rename=text.match(/^(?:rename|change the name of) (?:the )?(?:cloud )?task (.+?) to (.+)$/i)
  if(rename)return {action:'rename',selector:rename[1],title:rename[2]}
  const done=text.match(/^(?:complete|finish|mark done) (?:the )?(?:cloud )?task (.+)$/i)||
    text.match(/^mark (?:the )?(?:cloud )?task (.+?) (?:as )?(?:done|complete|finished)[.!?]*$/i)
  if(done)return {action:'complete',selector:done[1]}
}

// Keep only the action, server time and stable task number. A list change is
// not evidence that a Windows command ran. Retries return before this point.
function recordActivity(change,previous,action,now){
  const id=change.affected?.id??change.value.tasks.at(-1).id
  const recent=(previous?.activity||[]).filter(row=>row.at>now-day)
  change.value.activity=[{id,action,at:now},...recent.slice(0,149)]
}

export function historyIntent(input){
  const text=input.toLowerCase().replace(/\s+/g,' ').trim().replace(/[.!?]+$/,'')
    .replace(/^(?:(?:hey )?(?:kai|kia|mira|aeris|g)[, ]+)?(?:(?:can|could|would) you )?(?:please )?/,'')
  if(/^(?:(?:list|show|read|view|check)(?: me)? )?(?:my |the )?(?:cloud )?task (?:history|activity)$/.test(text))return {}
  if(/^(?:list|show|read|view)(?: me)? (?:my |the )?(?:completed|finished) (?:cloud )?tasks$/.test(text))return {completed:true}
  const match=text.match(/^(?:what happened to|show (?:me )?(?:the )?(?:status|history) (?:of|for)|check|check (?:the )?status of) (?:my |the )?(?:cloud )?task (?:number )?#?([1-9]\d{0,9})$/)
  if(match)return {id:Number(match[1])}
}

async function taskHistory(storage,hash,filter){
  return storage.transaction(async txn=>{
    const now=Date.now()
    if(!((await txn.get('paired'))?.[hash]>now))return {error:401,detail:'Pair this device again.'}
    const record=await txn.get('tasks:'+hash)
    const events=(record?.activity||[]).filter(row=>row.at>now-day&&
      (!filter.id||row.id===filter.id)&&(!filter.completed||row.action==='complete'))
    const open=record?.tasks||[]
    let summary
    if(filter.id){
      const status=open.some(item=>item.id===filter.id)?'is open':
        events.some(row=>row.action==='complete')?'was marked complete':'has no current or recent record here'
      summary='Cloud task #'+filter.id+' '+status+'.'
    }else if(filter.completed){
      summary=events.length+' marked complete on this browser’s cloud list in the last 24 hours.'
    }else{
      summary=open.length+' open on this browser’s cloud list. '+events.length+' recent changes in the last 24 hours.'
    }
    const labels={add:'Added',rename:'Renamed',complete:'Marked complete'}
    const rows=events.map(({id,at,action})=>({id,at,label:labels[action]}))
    return {...textReply(summary),private:true,taskActivity:rows}
  })
}

function taskMatches(tasks,selector){
  const normalize=s=>s.normalize('NFC').toLowerCase().replace(/[.?!]+$/,'').trim()
  const query=normalize(selector).replace(/^(?:called|named) /,'')
  if(!query)return {matches:[]}
  const id=query.match(/^(?:number )?#?(\d+|one|two|three|four|five|six|seven|eight|nine|ten)$/)
  if(id){
    const number=Number(id[1])||'zero one two three four five six seven eight nine ten'.split(' ').indexOf(id[1])
    return {matches:tasks.filter(t=>t.id===number)}
  }
  const exact=tasks.filter(t=>normalize(t.title)===query)
  if(exact.length)return {matches:exact}
  return {matches:tasks.filter(t=>normalize(t.title).includes(query)),partial:true}
}

export function taskChange(text,previous,expected){
  const command=parseTask(text)
  if(!command)return
  const {action,title,selector}=command
  const tasks=previous?.tasks||[]
  const show=items=>items.map(t=>'#'+t.id+' · '+t.title).join('\n')
  const focus=(items,pending='')=>({items:items.map(({id,title})=>({id,title})),pending})
  if(action==='list')return {reply:show(tasks)||'No open tasks on this cloud list.',taskFocus:focus(tasks)}
  if(title?.length>280)return {reply:'Use a task title of 280 characters or less.'}
  if(action==='add'){
    if(tasks.length>=50)return {reply:'Keep up to 50 open cloud tasks.'}
    const id=previous?.next||1,item={id,title}
    return {reply:'Added cloud task #'+id+' · '+title,taskFocus:focus([item]),value:{next:id+1,tasks:[...tasks,item]}}
  }
  const {matches,partial}=taskMatches(tasks,selector)
  if(!matches.length)return {reply:'No matching cloud task. Say “List cloud tasks”.'}
  if(matches.length>1||partial){
    return {reply:'Which task should I '+action+'? Say its number.\n'+show(matches),taskFocus:{...focus(matches,action),title}}
  }
  const item=matches[0]
  if(expected!==undefined&&expected!==item.title)return {reply:'That task changed. Please list cloud tasks again.'}
  if(action==='rename'){
    const updated={...item,title}
    return {reply:'Renamed cloud task #'+item.id+' · '+title,affected:item,taskFocus:focus([updated]),value:{...previous,tasks:tasks.map(t=>t===item?updated:t)}}
  }
  return {reply:'Completed cloud task #'+item.id+'.',affected:item,value:{...previous,tasks:tasks.filter(t=>t!==item)}}
}

// A single task and its alert share a transaction, even after an AM/PM follow-up.
async function taskAndReminder(storage,hash,data){
  const text=data.text.trim().replace(/\s+/g,' ').replace(/[.!?]+$/,'')
    .replace(/^(?:(?:hey )?(?:kai|mira|aeris)[, ]+)?(?:(?:can|could|would) you )?(?:please )?/i,'')
  const {requestId,zone}=data
  const nothing=message=>({...textReply(message+' Nothing was saved.'),requestId})
  const now=Date.now()
  const base=typeof requestId==='string'?Number(requestId.slice(0,13))||now:now
  const reverse=text.match(/^((?:please )?remind me .+?),? (?:and then|and|then) (?:also )?(?:add|save) (?:it|that|this) (?:as (?:a )?(?:cloud )?task|to (?:my |the )?(?:cloud )?(?:task list|tasks|to-do list))$/i)
  let title,clock
  if(reverse){
    clock=parseReminder(reverse[1],zone,base)
    title=clock?.title||clock?.clarify?.suffix?.replace(/^ to /,'')
  }else{
    const command=parseTask(text)
    if(command?.action!=='add')return
    const parts=command.title.match(/^(.+?)(?:(?:,? (?:and then|then|and)|,) (?:also )?(?:remind me|set (?:a )?reminder)| with (?:a )?reminder)\b(.*)$/i)
    if(!parts)return
    title=parts[1].trim().replace(/^to (?=.)/i,'')
    const time=parts[2].trim().replace(/^(?:about|of) (?:it|that|this|the task|this task) /i,'').replace(/^for /i,'')
    if(!time||/\b(?:and|then|remind|cancel|delete|also|instead)\b/i.test(time))
      return nothing('Give one reminder time, for example “in ten minutes”.')
    clock=parseReminder('Remind me '+time+' to linked-item',zone,base)
    if(clock?.title!=='linked-item'&&clock?.clarify?.suffix!==' to linked-item')
      return nothing('Give a time for this task, for example “tomorrow at 7 PM”.')
  }
  if(title?.length>240)return nothing('Keep the task and reminder title within 240 characters.')
  if(clock?.clarify&&title){
    return {...nothing(clock.help),clarify:{prefix:'Add cloud task to '+title+' and '+clock.clarify.prefix,suffix:''}}
  }
  if(!title||clock?.action!=='add'||!(clock.delay>0||Number.isSafeInteger(clock.due)))
    return nothing('Give a time for this task, for example “tomorrow at 7 PM”.')
  const saved=await reminders(storage,hash,{...clock,title,requestId},now,true,async(txn,reminderId,fingerprint)=>{
    const key='tasks:'+hash
    const previous=await txn.get(key)
    const receipts=(previous?.receipts||[]).filter(r=>r.expires>=now)
    if(receipts.some(r=>r.id===requestId))return {error:409,detail:'Request changed. Check your task list.'}
    if(receipts.length>=150)return {error:429,detail:'Daily task change limit reached. Nothing was saved.'}
    const change=taskChange('Add cloud task: '+title,previous)
    if(!change.value)return {help:change.reply}
    const item=change.value.tasks.at(-1)
    item.reminderId=reminderId
    recordActivity(change,previous,'add',now)
    receipts.push({id:requestId,fingerprint:'linked:'+fingerprint,summary:'Added cloud task #'+item.id,expires:Number(requestId.slice(0,13))+day})
    await txn.put(key,{...change.value,receipts})
    return {id:item.id}
  })
  if(saved.error)return saved
  if(saved.help)return nothing(saved.help)
  if(saved.duplicate)return {...textReply('Already saved task #'+saved.taskId+' and reminder #'+saved.id+'. Check your lists for current details.'),requestId,duplicate:true}
  const reply='Added cloud task #'+saved.taskId+' · '+title+'\nCloud reminder #'+saved.id+' set for '+formatDue(saved.due,zone)+
    '. Completing the task stops its reminder.'+(saved.enabled?'':' Enable notifications in Cloud reminders for alerts when Aeris is closed.')
  return {...textReply(reply),requestId,reminderFocus:saved.focus,taskFocus:{items:[{id:saved.taskId,title}],pending:''}}
}

// Keep a receipt in the same transaction as each cloud list mutation. A retried
// request can prove the prior change without retaining completed task titles.
export async function saveTaskTurn(storage,hash,text,requestId,now=Date.now(),expected,agendaItem){
  const command=parseTask(text)
  if(!command)return
  const mutation=command.action!=='list'
  const key='tasks:'+hash
  let fingerprint
  if(mutation&&requestId!==undefined){
    if(typeof requestId!=='string'||!/^\d{13}-[0-9a-f-]{36}$/.test(requestId))return {error:422,detail:'Invalid task reference.'}
    const stamp=Number(requestId.slice(0,13))
    if(stamp<now-day||stamp>now+300000)return {error:409,detail:'Check your clock and cloud task list before trying again.'}
    const input=agendaItem?JSON.stringify([text,expected,agendaItem]):expected===undefined?text:JSON.stringify([text,expected])
    const bytes=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(input))
    fingerprint=btoa(String.fromCharCode(...new Uint8Array(bytes)))
  }
  return storage.transaction(async txn=>{
    const previous=await txn.get(key)
    const receipts=(previous?.receipts||[]).filter(r=>r.expires>=now)
    if(fingerprint){
      const prior=receipts.find(r=>r.id===requestId)
      if(prior){
        if(prior.fingerprint!==fingerprint)return {error:409,detail:'The request changed. Check your cloud list.'}
        return {...textReply(prior.summary),requestId,duplicate:true}
      }
    }
    const change=taskChange(text,previous,expected)
    if(!change)return
    if(change.value){
      if(agendaItem){
        const task=change.affected
        const paired=(await txn.get('paired'))?.[hash]
        if(!(paired>now))return {error:401,detail:'Pair this device again.'}
        const alerts=(await txn.get('reminders:'+hash))?.items||[]
        const linked=alerts.find(r=>r.id===task?.reminderId&&r.taskId===task?.id)
        if(command.action!=='complete'||!task||task.id!==agendaItem.taskId||task.title!==agendaItem.title||
           linked?.id!==agendaItem.reminderId||linked?.due!==agendaItem.due)
          return {...textReply('That item changed. Refresh your agenda before completing it.'),requestId}
      }
      if(fingerprint){
        if(receipts.length>=150)return {error:429,detail:'Daily task change limit reached. You can still view the list.'}
        receipts.push({id:requestId,fingerprint,summary:change.reply.split(' · ')[0],expires:Number(requestId.slice(0,13))+day})
      }
      if(change.affected?.reminderId){
        const reminderKey='reminders:'+hash
        const state=await txn.get(reminderKey)
        const linked=state?.items.find(i=>i.id===change.affected.reminderId&&i.taskId===change.affected.id)
        if(linked){
          if(command.action==='rename'){
            if(command.title.length>240)return {...textReply('Use up to 240 characters for a task with a reminder.'),requestId}
            linked.title=command.title
            change.reminderFocus=crypto.randomUUID()
            state.focus={token:change.reminderFocus,until:now+120000,ids:[linked.id]}
            change.reply+='\nUpdated its reminder too.'
          }else{
            state.items=state.items.filter(i=>i!==linked)
            change.reply+=' Removed its reminder.'+(linked.status==='sending'?' An alert may already be on the way.':'')
            if(state.focus?.ids.includes(linked.id))delete state.focus
          }
          await txn.put(reminderKey,state)
        }
      }
      recordActivity(change,previous,command.action,now)
      await txn.put(key,{...change.value,receipts})
    }
    return {...textReply(change.reply),requestId,taskFocus:change.taskFocus,reminderFocus:change.reminderFocus,cloudTask:true}
  })
}

function base64(bytes){
  let s=''
  for(let i=0;i<bytes.length;i+=8192)s+=String.fromCharCode(...bytes.subarray(i,i+8192))
  return btoa(s)
}

export function wav(pcm){
  const binary=atob(pcm)
  if(binary.length<6400||binary.length>384000||binary.length%2)throw Error('Invalid clip')
  const data=new Uint8Array(44+binary.length),view=new DataView(data.buffer)
  for(const [i,s] of [[0,'RIFF'],[8,'WAVEfmt '],[36,'data']])data.set(new TextEncoder().encode(s),i)
  for(const [i,n] of [[4,36+binary.length],[16,16],[24,16000],[28,32000],[40,binary.length]])view.setUint32(i,n,true)
  for(const [i,n] of [[20,1],[22,1],[32,2],[34,16]])view.setUint16(i,n,true)
  for(let i=0;i<binary.length;i++)data[44+i]=binary.charCodeAt(i)
  return base64(data)
}

export function allocationSpent(error){
  return Number(error?.code)===4006||/^(?:AIError:\s*)?4006\b|used up your daily free allocation/i.test(String(error?.message||''))
}

async function saveLimit(storage,started){
  await storage.transaction(async txn=>{
    const usage=await txn.get('daily')
    if(usage?.today===started){
      usage.exhausted=true
      await txn.put('daily',usage)
    }
  })
  return {...throttled(),limit:'daily',detail:'Daily cloud AI allowance used. It resets at 00:00 UTC. Cloud tasks still work.'}
}

async function reserve(storage,op){
  return storage.transaction(async txn=>{
    const today=Math.floor(Date.now()/day)
    let usage=await txn.get('daily')
    if(usage?.today!==today)usage={today,turn:0,speak:0,dictate:0}
    if(usage.exhausted||usage[op]>={turn:32,speak:40,dictate:60}[op])return false
    usage[op]++
    await txn.put('daily',usage)
    return true
  })
}

export async function chatOutput(result){
  const content=value=>{
    const row=value?.result??value
    if(typeof row==='string')return row
    const first=row?.choices?.[0]
    const output=row?.response??first?.delta?.content??first?.message?.content??first?.text??row?.output_text
    // Workers AI may decode a valid JSON scalar such as 15, 0 or false.
    if(Number.isFinite(output)||typeof output==='boolean')return String(output)
    return output
  }
  if(result instanceof ReadableStream||result instanceof Response){
    const body=await (result instanceof Response?result:new Response(result)).text()
    if(body.length>256000)return
    if(!body.trimStart().startsWith('data:'))return content(JSON.parse(body))
    let reply=''
    for(const line of body.split(/\r?\n/)){
      if(!line.startsWith('data:'))continue
      const data=line.slice(5).trim()
      if(data==='[DONE]')return reply
      if(!data)continue
      const part=JSON.parse(data)
      if(part.error)throw Error('Stream failed')
      const delta=content(part)
      if(typeof delta==='string')reply+=delta
    }
    throw Error('Incomplete stream')
  }
  if(typeof result==='string'&&result.trimStart().startsWith('data:'))return chatOutput(new Response(result))
  return content(result)
}

export function pdfBrief(input){
  const text=input.replace(/\s+/g,' ').trim().replace(/[.!?]+$/,'')
    .replace(/^(?:(?:hey )?(?:kai|kia|mira|aeris|g)[, ]+)?(?:(?:can|could|would) you )?(?:please )?/i,'')
    .replace(/ (?:on|to) (?:my |this )?(?:iphone|phone|mobile)$/i,'')
  if(text.length>900||/https?:|@|\b(?:instead|never|without|not|don't|dont|or|upload|send|share|email it|delete|publish|download|submit|desktop|windows|pc|password|otp|secret|token|credentials|attachment|attached|from (?:this|that|the|my)|latest|research|word document|pptx|docx)\b/i.test(text))return
  const request=text.match(/^(?:(?:make|write|draft|compose|prepare|create|give|generate)(?: me)?|i (?:need|want|would like)|i'd like) (?:an? )?(.+)$/i)
  if(!request)return
  const match=request[1].match(/^pdf (.+)$/i)||request[1].match(/^(.+?)(?:,? (?:and then|and|then) (?:save|export|convert)(?: it)? (?:as|to)| as| in) (?:a )?pdf$/i)
  if(!match||/\b(?:pdf|then|also|and (?:open|run|add|save|set|remind|create|schedule))\b/i.test(match[1]))return
  const kind=match[1].match(/^(?:(?:short|polite|friendly|professional|formal|simple|brief|meeting|leave|packing|study|travel) ){0,3}(checklist|plan|agenda|letter|invitation|speech|note|outline|announcement|email|application|apology|story|poem) .{3,}$/i)
  if(kind)return {brief:match[1],checklist:kind[1].toLowerCase()==='checklist'}
}

function documentReply(raw,checklist){
  if(raw.error)return raw
  try{
    const start=raw.reply.indexOf('{'),end=raw.reply.lastIndexOf('}')
    if(start<0||end<=start||raw.reply.length>8000)throw Error()
    const value=JSON.parse(raw.reply.slice(start,end+1))
    if(Object.keys(value).length!==1)throw Error()
    const lines=value?.[checklist?'items':'paragraphs']
    if(!Array.isArray(lines)||lines.length<(checklist?2:1)||lines.length>12||
       lines.some(line=>typeof line!=='string'||!line.trim()||line.length>800||/[\x00-\x1f]/.test(line)))throw Error()
    const text=lines.map(s=>(checklist?'[ ] ':'')+s.trim()).join(checklist?'\n':'\n\n')
    if(text.length>3200)throw Error()
    return {...textReply(text),model:raw.model,pdfDraft:true}
  }catch{
    return textReply('I couldn’t verify the draft. Try a shorter topic or fewer items. No PDF was created.')
  }
}

async function agendaReply(storage,hash,view,zone){
  const result=await agenda(storage,hash,view,zone)
  if(result.error)return result
  const {reply,spoken,...details}=result
  return {...textReply(spoken),reply,agenda:details,private:true}
}

export const throttled=()=>({error:429,detail:'Cloud AI usage limit reached. Try again later. Cloud tasks are still available.'})

export function checkedResult(result){
  if(result instanceof Response&&!result.ok)throw Object.assign(Error('Provider rejected request'),{status:result.status})
  return result
}

async function speechBytes(result){
  const encoded=typeof result==='string'?result:result?.audio
  const failure={error:502,detail:'Cloud speech returned invalid audio. You can still read the reply.'}
  try{
    const mp3=typeof encoded==='string'?encoded:
      base64(new Uint8Array(await (result instanceof Response?result:new Response(result)).arrayBuffer()))
    if(mp3.length<100||mp3.length>8*1024*1024)return failure
    const raw=atob(mp3)
    // Accept an ID3 header or an MPEG frame sync. The phone still decodes the clip.
    if(!raw.startsWith('ID3')&&!(raw.charCodeAt(0)===255&&(raw.charCodeAt(1)&224)===224))return failure
    return {mp3,cloud:true}
  }catch{return failure}
}

export async function runCloud(storage,ai,hash,op,data){
  if(op==='session')return {paired:true,cloud:true}
  const text=typeof data?.text==='string'?data.text.trim():''
  let audio
  if(op==='turn'){
    if(!text||text.length>2000)return {error:422,detail:'Enter up to 2,000 characters.'}
    if(/^(?:(?:hey )?(?:kai|kia|mira|aeris|g)[, ]+)?(?:(?:can|could|would) you )?(?:please )?(?:(?:start|run) (?:routine\b|[a-z0-9 -]+ routine\b)|(?:show|check) routine status\b)/i.test(text))
      return textReply('This routine needs Windows online. Choose PC to run it or check its status. Nothing was queued.')
    const history=historyIntent(text)
    if(history)return taskHistory(storage,hash,history)
    const view=agendaIntent(text)
    if(view)return agendaReply(storage,hash,view,data.zone)
    const combined=await taskAndReminder(storage,hash,data)
    if(combined)return combined
    const reminder=await reminderTurn(storage,hash,data)
    if(reminder)return reminder.error?reminder:{...textReply(reminder.reply),requestId:reminder.requestId,reminderFocus:reminder.reminderFocus,taskFocus:reminder.taskFocus,clarify:reminder.clarify}
    const result=await saveTaskTurn(storage,hash,text,data.requestId,Date.now(),data.expectedTask,data.agendaItem)
    if(result)return result
    if(/^(?:please )?(?:open|launch|click|press|drag|type|scroll|minimize|maximize|restart|shutdown|system health|turn off|turn on|send|call|delete|run routine|play or pause)\b/i.test(text))
      return textReply('I can’t control Windows or send a message in cloud mode. Nothing ran. I can draft a message here or save a cloud task.')
  }else if(op==='speak'){
    if(!text||text.length>500)return {error:422,detail:'Use up to 500 characters for speech.'}
  }else if(op==='dictate'){
    if(typeof data?.pcm!=='string'||data.pcm.length>512000)return {error:422,detail:'Invalid clip.'}
    try{audio=wav(data.pcm)}catch{return {error:422,detail:'Invalid clip. Please record again.'}}
  }else return {error:503,detail:'This action needs your PC online.'}
  if(!ai)return {error:503,detail:'Cloud AI is unavailable. Cloud tasks are still available.'}
  const started=Math.floor(Date.now()/day)
  if(!await reserve(storage,op))return {error:429,limit:'daily',detail:'Daily cloud AI allowance used. It resets at 00:00 UTC. Cloud tasks still work.'}
  try{
    if(op==='dictate'){
      const result=checkedResult(await ai.run('@cf/openai/whisper-large-v3-turbo',{audio,vad_filter:true,...(data.language==='english'?{language:'en'}:{})}))
      if(typeof result?.text!=='string')return {error:502,detail:'Invalid transcription. Please repeat.'}
      return {text:result.text,cloud:true}
    }
    if(op==='speak'){
      const result=checkedResult(await ai.run('@cf/deepgram/aura-2-en',{text,speaker:data.person==='man'?'apollo':'athena',encoding:'mp3'}))
      return speechBytes(result)
    }
    const history=(Array.isArray(data.history)?data.history:[]).slice(-4)
      .filter(m=>['user','assistant'].includes(m?.role)&&typeof m.content==='string')
      .map(m=>({role:m.role,content:m.content.slice(0,400)}))
    const system='You are '+(data.person==='woman'?'Mira':'Kai')+', the Aeris cloud assistant. Answer concisely. You can reason, explain, summarize and draft text. Never claim to have taken an external action, contacted people, checked live information, set a reminder or touched files. '+
      (data.language==='tanglish'?'Use colloquial Tamil written in Latin letters mixed with English. ':'Match the user’s language. ')+
      (data.register==='professional'?'Professional tone.':'Warm and natural tone.')
    const draft=pdfBrief(text)
    if(draft){
      const schema=draft.checklist?'{"items":["first task","second task"]} with 3 to 8 short tasks, no bullets or numbering':
        '{"paragraphs":["first paragraph","next paragraph"]} with one string per paragraph'
      const prompt='Return only valid JSON in the form '+schema+
        '. Write the requested document content directly. Maximum 140 words. No markdown, commentary, or file status. Do not invent names, dates, personal circumstances or commitments. Use placeholders for missing details. '+
        (data.language==='tanglish'?'Use colloquial Tamil in Latin letters mixed with English. ':'Match the requested language. ')+
        (data.register==='professional'?'Professional tone.':'Warm and natural tone.')
      return documentReply(await generateText(storage,ai,[{role:'system',content:prompt},{role:'user',content:draft.brief}],false,true),draft.checklist)
    }
    const voice=data.conversation_only===true&&!/\b(detail(?:ed)?|step by step|full|long|story)\b/i.test(text)
    const lookup=data.zone&&agendaPrompt(text)
    const messages=[{role:'system',content:system+(voice?" Live voice conversation. Give the answer first. Use one or two short spoken sentences.":"")+(lookup?' '+lookup:'')},...history,{role:'user',content:text}]
    const answer=await generateText(storage,ai,messages,voice,true)
    if(lookup&&answer.reply){
      const view=agendaChoice(answer.reply,text)
      if(view)return agendaReply(storage,hash,view,data.zone)
      if(/^\s*(?:\x60{3}(?:json)?\s*)?\{\s*"agenda"\s*:/i.test(answer.reply))
        return textReply('Which part of your cloud agenda should I check? Try today, tomorrow morning or next.')
    }
    return answer
  }catch(error){
    if(allocationSpent(error))return saveLimit(storage,started)
    if(Number(error?.status)===429)return throttled()
    return {error:503,detail:'Cloud '+(op==='turn'?'AI':'audio')+' is unavailable. Try again or use cloud tasks.'}
  }
}


export async function generateText(storage,ai,messages,voice=false,reserved=false){
    if(!ai)return {error:503}
    const failures=[]
    for(const [index,model] of ['@cf/mistralai/mistral-small-3.1-24b-instruct','@cf/meta/llama-3.3-70b-instruct-fp8-fast'].entries()){
      const started=Math.floor(Date.now()/day)
      if((index || !reserved) && !await reserve(storage,"turn")){
        if(index)break // Preserve the initial provider failure if no retry budget remains.
        return {...throttled(),limit:'daily'}
      }
      try{
        const result=await ai.run(model,{messages,max_tokens:voice?160:400,stream:index===1})
        const output=await chatOutput(checkedResult(result))
        if(typeof output==='string'&&output.trim())return {...textReply(output.trim()),model}
        failures.push('empty')
      }catch(error){
        if(allocationSpent(error))return saveLimit(storage,started)
        const reason=String(error?.message||'')
        failures.push(reason.match(/\b\d{3,5}\b/)?.[0]||(/terms|agreement/i.test(reason)?'terms':/timeout/i.test(reason)?'timeout':/model/i.test(reason)?'model':'unavailable'))
        if(Number(error?.status)===429)return throttled()
        if([400,401,403].includes(Number(error?.status)))break
      }
    }
    return {error:503,detail:'Cloud AI unavailable ('+failures.join(', ')+'). Cloud tasks still work.'}
}
