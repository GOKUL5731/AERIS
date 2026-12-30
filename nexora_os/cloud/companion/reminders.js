import {buildPushPayload} from '@block65/webcrypto-web-push'
import {base64url} from 'jose'

const day=86400000, prefix='reminders:'
const fail=(error,detail)=>({error,detail})
const invalid=()=>fail(422,'Check the reminder and time.')
const validId=id=>typeof id==='string'&&/^\d{13}-[a-f0-9-]{36}$/.test(id)
async function schedule(txn,at){
  const alarm=await txn.getAlarm()
  if(!alarm||alarm>at)await txn.setAlarm(at)
}

async function pushKeys(storage){
  const existing=await storage.get('webpush-identity')
  if(existing)return existing
  const pair=await crypto.subtle.generateKey({name:'ECDSA',namedCurve:'P-256'},true,['sign','verify'])
  const publicKey=base64url.encode(new Uint8Array(await crypto.subtle.exportKey('raw',pair.publicKey)))
  const privateKey=(await crypto.subtle.exportKey('jwk',pair.privateKey)).d
  return storage.transaction(async txn=>{
    const prior=await txn.get('webpush-identity')
    if(prior)return prior
    const keys={publicKey,privateKey,subject:'https://aeris-paired.antique-bagel.workers.dev/'}
    await txn.put('webpush-identity',keys)
    return keys
  })
}

export function sameSubscription(a,b){
  return !!a&&!!b&&a.endpoint===b.endpoint&&a.keys.auth===b.keys.auth&&a.keys.p256dh===b.keys.p256dh
}

export function clearPortfolio(state){
  delete state.portfolio
  delete state.visitSent
  delete state.lastVisit
  delete state.lastAccepted
  delete state.acceptedBySite
}

// Existing registrations may have a single acceptance predating per-site status.
export function siteAcceptances(state){
  if(!state.subscription||state.portfolio!==true)return
  const times={}
  for(const site of ['aws','firebase']){
    const at=state.acceptedBySite?.[site]??(state.lastAccepted?.site===site?state.lastAccepted.at:null)
    if(Number.isSafeInteger(at)&&at>0)times[site]=at
  }
  return times
}

function subscriptionOf(value){
  try{
    const url=new URL(value.endpoint)
    const {auth,p256dh}=value.keys
    if(url.protocol!=='https:'||url.port||url.username||url.password||url.hash||url.href.length>2048||
      !/^(?:[a-z0-9-]+\.)?web\.push\.apple\.com$|^(?:fcm\.googleapis\.com|updates\.push\.services\.mozilla\.com|[a-z0-9-]+\.notify\.windows\.com)$/.test(url.hostname)||
      !/^[-\w]{22}$/.test(auth)||!/^[-\w]{87}$/.test(p256dh))return
    return {endpoint:url.href,expirationTime:null,keys:{auth,p256dh}}
  }catch{return}
}

export async function reminders(storage,owner,original,now=Date.now(),chat=false,addTask=null){
  const data=original,action=data?.action
  if(!chat&&(action==='answer'||action==='move'||data?.focus))return invalid()
  const key=prefix+owner
  if(!['summary','list','add','cancel','snooze','move','answer','subscribe','unsubscribe','key','portfolio','checkPush'].includes(action))return invalid()
  if(action==='checkPush'&&chat)return invalid()
  if(action==='portfolio'&&(chat||typeof data.enabled!=='boolean'))return invalid()
  if(action==='key')return {publicKey:(await pushKeys(storage)).publicKey}
  const change=['add','cancel','snooze','move','answer'].includes(action)
  let fingerprint
  if(change){
    if(!validId(data.requestId))return fail(422,'Reload Aeris to update reminders.')
    const age=now-Number(data.requestId.slice(0,13))
    if(age < -300000||age>=day)return fail(409,'Request expired. Check your reminder list.')
    const fields=[action,data.id,data.title,data.due,data.delay]
    if(addTask)fields.push('linked-task')
    if(data.focus)fields.push(data.focus)
    if(chat&&data.agendaItem)fields.push(data.agendaItem)
    const input=JSON.stringify(fields)
    fingerprint=base64url.encode(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(input))))
  }
  return storage.transaction(async txn=>{
    let data=original,action=data.action
    const expires=(await txn.get('paired'))?.[owner]
    if(!(expires>now))return fail(401,'Pair this device again.')
    const state=await txn.get(key)||{items:[],next:1,receipts:[]}
    if(action==='checkPush')return {matches:sameSubscription(state.subscription,subscriptionOf(data.subscription))}
    const present=extra=>({...extra,now,enabled:!!state.subscription,
      portfolio:!!state.subscription&&state.portfolio===true,lastAccepted:state.lastAccepted,
      acceptedBySite:siteAcceptances(state),
      items:state.items.map(({id,title,due,status})=>({id,title,due,status})).sort((a,b)=>a.due-b.due)})
    if(action==='summary'){
      const future=state.items.filter(i=>i.due>now).map(i=>i.due)
      return {now,count:state.items.length-future.length,next:future.length?Math.min(...future):null}
    }
    // A short-lived question is private to this registration. Only expose its
    // random identifier to the conversation, never rely on model-generated history.
    const remember=(items,pending)=>{
      const token=crypto.randomUUID()
      state.focus={token,until:now+120000,ids:items.map(i=>i.id),pending}
      return token
    }
    if(action==='list'){
      if(!chat||!state.items.length)return present({})
      const focus=remember(state.items)
      await txn.put(key,state)
      return present({focus})
    }
    if(action==='subscribe'){
      const sub=subscriptionOf(data.subscription)
      if(!sub)return fail(422,'Unsupported notification service. Use a supported browser.')
      if(!sameSubscription(state.subscription,sub))clearPortfolio(state)
      state.subscription=sub
    }
    if(action==='portfolio'){
      if(data.enabled&&!state.subscription)return fail(422,'Enable notifications on this phone first.')
      state.portfolio=data.enabled
      if(!data.enabled)clearPortfolio(state)
    }
    if(action==='unsubscribe'){delete state.subscription;clearPortfolio(state)}
    let receipt,focus
    if(change){
      state.receipts=state.receipts.filter(r=>r.until>now)
      const prior=state.receipts.find(r=>r.requestId===data.requestId)
      if(prior)return prior.fingerprint===fingerprint?present({action:prior.action,requestId:prior.requestId,id:prior.id,due:prior.due,taskId:prior.taskId,duplicate:true}):fail(409,'Request changed. Check your reminder list.')
      if(state.receipts.length>=120)return fail(429,'Daily reminder change limit reached.')
      let target=data.id
      if(data.focus){
        const question=state.focus
        if(!chat||!question||question.token!==data.focus||question.until<=now)
          return {help:'That reminder conversation has changed or expired. List cloud reminders again.'}
        if(action==='answer'&&!question.pending)return {help:'Tell me what to change, for example “snooze reminder two”.'}
        if(action==='answer'){
          if(!question.ids.includes(target))return {help:'Choose a number from your cloud reminder list.',focus:question.token}
          data={...data,...question.pending}
          action=data.action
        }else if(question.ids.length!==1){
          focus=remember(state.items,{action,due:data.due,delay:data.delay})
          await txn.put(key,state)
          const options=present({}).items.slice(0,3).map(i=>'#'+i.id+' '+i.title.slice(0,60))
          const intent=action==='cancel'?'cancel':action==='snooze'?'snooze':'reschedule'
          return {help:'Which cloud reminder should I '+intent+'? Say the reminder number. '+options.join('. '),focus}
        }else target=question.ids[0]
      }
      let item=state.items.find(r=>r.id===target)
      if(chat&&data.agendaItem){
        const prior=data.agendaItem
        if(action!=='snooze'||!item||item.id!==prior.reminderId||item.due!==prior.due||item.title!==prior.title)
          return {help:'That reminder changed. Refresh your agenda before snoozing it.'}
      }
      if(action==='add'){
        if(state.items.length>=40)return fail(429,'Finish or cancel one of your 40 reminders first.')
        if(typeof data.title!=='string'||!data.title.trim()||data.title.length>240)return invalid()
        const due=data.delay===undefined?data.due:now+data.delay
        if(!Number.isSafeInteger(due)||due<=now||due>now+365*day||due>=expires)
          return fail(422,'Choose a future time within one year and before pairing expires.')
        item={id:state.next++,due,title:data.title.trim(),status:'scheduled'}
        if(addTask){
          const task=await addTask(txn,item.id,fingerprint)
          if(task.error||task.help)return task
          item.taskId=task.id
        }
        state.items.push(item)
      }else{
        if(!item)return fail(404,'That reminder is no longer on this list.')
        if(action==='cancel')state.items=state.items.filter(r=>r!==item)
        else{
          const due=action==='snooze'?now+600000:data.delay===undefined?data.due:now+data.delay
          if(!Number.isSafeInteger(due)||due<=now||due>now+365*day||due>=expires)return invalid()
          Object.assign(item,{due,status:'scheduled',attempts:0,retry:0})
        }
      }
      delete state.focus
      if(chat&&action!=='cancel')focus=remember([item])
      receipt={action,requestId:data.requestId,id:item.id,due:item.due,until:Number(data.requestId.slice(0,13))+day,fingerprint}
      if(item.taskId)receipt.taskId=item.taskId
      state.receipts.push(receipt)
      if(action!=='cancel')await schedule(txn,item.due)
    }
    await txn.put(key,state)
    await schedule(txn,expires)
    return present({focus,action,requestId:receipt?.requestId,id:receipt?.id,due:receipt?.due,taskId:receipt?.taskId})
  })
}

const help='Try “Remind me in 15 minutes to check the oven” or choose a date in Cloud reminders.'
// Resolve a clock time in the phone's IANA zone. Reject skipped/repeated DST times.
function atTime(zone,base,dayName,hour,minute,period){
  if(!zone||minute>59||hour>23||period&&(hour<1||hour>12))return
  if(period)hour=hour%12+(/p/i.test(period)?12:0)
  const local=new Intl.DateTimeFormat('en-GB',{timeZone:zone,year:'numeric',month:'numeric',day:'numeric',
    hour:'numeric',minute:'numeric',hourCycle:'h23'})
  function wall(time){
    const d=Object.fromEntries(local.formatToParts(time).map(p=>[p.type,Number(p.value)]))
    return Date.UTC(d.year,d.month-1,d.day,d.hour,d.minute)
  }
  const here=wall(base)
  let target=Math.floor(here/day)*day+(hour*60+minute)*60000
  if(dayName==='tomorrow'||!dayName&&target<=here)target+=day
  const candidates=new Set()
  for(const probe of [target-day,target,target+day]){
    const instant=target-(wall(probe)-probe)
    if(wall(instant)===target)candidates.add(instant)
  }
  if(candidates.size===1)return [...candidates][0]
}
const words='zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split(' ')
const numbers=new Map(words.map((word,i)=>[word,i]))
numbers.set('a',1).set('an',1)
for(const [i,tens] of ['twenty','thirty','forty','fifty','sixty'].entries()){
  numbers.set(tens,20+i*10)
  for(let n=1;n<10;n++)numbers.set(tens+' '+words[n],20+i*10+n)
}

const tamilNumbers={onnu:1,rendu:2,moonu:3,naalu:4,anju:5,aaru:6,ezhu:7,ettu:8,onbadhu:9,pathu:10,patthu:10,irubathu:20,muppathu:30,
  'ஒன்று':1,'இரண்டு':2,'மூன்று':3,'நான்கு':4,'ஐந்து':5,'ஆறு':6,'ஏழு':7,'எட்டு':8,'ஒன்பது':9,'பத்து':10,'இருபது':20,'முப்பது':30}
for(const [word,n] of Object.entries(tamilNumbers))numbers.set(word,n)
const clockWords=[...numbers].filter(([key,n])=>n>0&&n<=12&&key!=='a'&&key!=='an').map(([key])=>key).join('|')
const duration='(\\d{1,5}|'+[...numbers.keys()].join('|').replaceAll(' ','[ -]')+') (minutes?|mins?|hours?|hrs?|days?)'
const time='(?:(today|tomorrow) )?at (\\d{1,2}|'+clockWords+')(?::(\\d\\d))?\\s*(a\\.?m\\.?|p\\.?m\\.?)?(?: (today|tomorrow))?'
function interval(n,unit){
  const scale=/^d/i.test(unit)?day:/^h/i.test(unit)?3600000:60000
  return reminderNumber(n)*scale
}
function clockTime(zone,base,before,h,m,period,after){
  h=reminderNumber(h)
  if(before&&after)return {help:'Please give just one day for the reminder.'}
  if(!m&&!period&&h>=1&&h<=12){
    const dayName=(before||after||'').toLowerCase()
    return {help:'Did you mean '+h+' AM or '+h+' PM?',clock:(dayName?dayName+' ':'')+'at '+h}
  }
  let due
  try{due=atTime(zone,base,(before||after||'').toLowerCase(),Number(h),Number(m||0),period)}catch{}
  if(!due)return {help:'I couldn’t resolve that local time. Choose another time in Cloud reminders.'}
  return {due}
}

// Normalize only command boundaries. Preserve the title as dictated.
function cleanSpeech(text){
  return text.trim().replace(/\s+/g,' ').replace(/^(?:actually|instead|sorry|please|illa|illai|இல்லை)[, ]+/i,'')
    .replace(/^please[, ]+/i,'').replace(/[.!?]+$/,'')
}
function tanglishReminder(text){
  const match=text.match(/^(?:cloud )?(.+?)\s+(?:la|ku|க்கு|ல)\s+(.+?)\s+(?:nu |ன்னு )?(?:remind|ரிமைண்ட்) (?:pannu(?:nga)?|பண்ணு(?:ங்க)?)$/i)
  if(!match)return text
  const value=match[1].replace(/(?:nimisham|nimidam|நிமிஷம்|நிமிடம்|நிமிடங்கள்)$/i,'minutes')
  if(new RegExp('^'+duration+'$','i').test(value))return 'remind me in '+value+' to '+match[2]
  const clock=value.replace(/^(?:naalaiku|naalaikku|naalai|நாளை) /i,'tomorrow at ').replace(/^(?:innaiku|இன்று) /i,'today at ')
  return 'remind me '+(/^(today|tomorrow) at /.test(clock)?'':'at ')+clock+' to '+match[2]
}

export function parseReminder(text,zone,base=Date.now()){
  text=tanglishReminder(cleanSpeech(text))
  if(/^(?:show|list|view) (?:my )?(?:cloud )?reminders$/i.test(text))return {action:'list'}
  const change=text.match(/^(cancel|delete|complete|snooze) (?:cloud )?reminder (?:number )?#?(\d+|[a-z]+(?:[ -][a-z]+)?)$/i)
  if(change&&reminderNumber(change[2]))return {action:change[1].toLowerCase()==='snooze'?'snooze':'cancel',id:reminderNumber(change[2])}
  const lead='(?:remind me|(?:add|set|create) (?:a )?(?:cloud )?reminder)'
  const start=text.match(new RegExp('^'+lead+' in '+duration+' (?:to |about |for )?(.+)$','i'))
  const end=text.match(new RegExp('^'+lead+' (?:to |about |for )?(.+) in '+duration+'$','i'))
  if(start||end){
    const [,n,unit,title]=start||[null,end[2],end[3],end[1]]
    return {action:'add',title,delay:interval(n,unit)}
  }
  const early=text.match(new RegExp('^'+lead+' '+time+' (?:to |about |for )?(.+)$','i'))
  const late=text.match(new RegExp('^'+lead+' (?:to |about |for )?(.+?) '+time+'$','i'))
  if(early||late){
    const [,before,h,m,period,after,title]=early||[null,...late.slice(2),late[1]]
    const parsed=clockTime(zone,base,before,h,m,period,after)
    if(parsed.clock)return {...parsed,clarify:{prefix:'remind me '+parsed.clock,suffix:' to '+title}}
    return parsed.help?parsed:{action:'add',title,...parsed}
  }
  if(/^(?:remind me|(?:set|add|create|cancel|snooze|delete|complete) (?:a )?(?:cloud )?reminder)\b/i.test(text))return {help}
}

export function reminderNumber(value){
  return /^\d+$/.test(value)?Number(value):numbers.get(value.toLowerCase().replace('-',' '))
}
function followReminder(text,zone,base,focus){
  let words=cleanSpeech(text).toLowerCase()
  const tamil=words.match(/^(?:(?:atha|adha|athai|அதை) )?(.+?) (?:ku|la|க்கு|ல) (?:maathu(?:nga)?|mathu|change pannu(?:nga)?|மாத்து(?:ங்க)?|மாற்று)$/)
  if(tamil){
    const value=tamil[1].replace(/(?:nimisham|nimidam|நிமிடம்|நிமிஷம்|நிமிடங்கள்)$/,'minutes')
      .replace(/^(?:naalaiku|naalaikku|naalai|நாளை) /,'tomorrow at ')
    words='move it to '+value
  }
  if(/^(?:atha|adha|athai|அதை) (?:cancel|கேன்சல்) (?:pannu(?:nga)?|பண்ணு(?:ங்க)?)$/.test(words))words='cancel it'
  const number=words.match(/^(?:number |reminder |#)(.+)$/)
  if(number&&reminderNumber(number[1]))return {action:'answer',id:reminderNumber(number[1]),focus}
  const change=words.match(/^(cancel|delete|complete|snooze|move|reschedule|make) (?:(?:that|this|the) (?:cloud )?reminder|it|that|this)(?: (.+))?$/)
  if(!change)return
  const [,verb,when]=change
  if(!when&&['cancel','delete','complete','snooze'].includes(verb))
    return {action:verb==='snooze'?'snooze':'cancel',focus}
  if(when&&['move','reschedule','make','snooze'].includes(verb)){
    const value=when.replace(/^(?:to |for )/,'')
    const relative=value.match(new RegExp('^(?:in )?'+duration+'$','i'))
    if(relative)return {action:'move',delay:interval(relative[1],relative[2]),focus}
    const absolute=/^(?:at|today at|tomorrow at) /.test(value)?value:'at '+value
    const match=absolute.match(new RegExp('^'+time+'$','i'))
    if(match){
      const parsed=clockTime(zone,base,...match.slice(1))
      if(parsed.clock)return {...parsed,focus,clarify:{prefix:'move it to '+parsed.clock,suffix:''}}
      return {...parsed,action:'move',focus}
    }
  }
  return {help:'Try “move it to 7 PM” or “snooze it for fifteen minutes”.',focus}
}

export function formatDue(due,requestedZone){
  let zone='UTC'
  try{if(typeof requestedZone==='string'&&requestedZone.length<80)zone=new Intl.DateTimeFormat('en',{timeZone:requestedZone}).resolvedOptions().timeZone}catch{}
  return new Intl.DateTimeFormat('en',{timeZone:zone,month:'short',day:'numeric',hour:'numeric',minute:'2-digit',timeZoneName:'short'}).format(due)
}

export async function reminderTurn(storage,owner,data){
  const base=validId(data.requestId)?Number(data.requestId.slice(0,13)):Date.now()
  const local=typeof data.zone==='string'&&data.zone.length<80?data.zone:null
  const token=typeof data.reminderFocus==='string'&&/^[a-f0-9-]{36}$/.test(data.reminderFocus)?data.reminderFocus:null
  const command=parseReminder(data.text,local,base)||(token&&followReminder(data.text,local,base,token))
  if(!command)return
  if(command.help)return {reply:command.help,requestId:data.requestId,reminderFocus:command.focus,clarify:command.clarify}
  const result=await reminders(storage,owner,{...command,requestId:data.requestId,agendaItem:data.agendaItem},Date.now(),true)
  if(result.help)return {reply:result.help,requestId:data.requestId,reminderFocus:result.focus}
  if(result.error)return result
  const date=due=>formatDue(due,data.zone)
  let reply
  if(command.action==='list')reply=result.items.map(r=>'#'+r.id+' · '+date(r.due)+' · '+r.title).join('\n')||'No cloud reminders on this device.'
  else if((result.action||command.action)==='cancel')reply='Removed cloud reminder #'+result.id+'.'
  else if(!result.items.some(r=>r.id===result.id&&r.due===result.due))reply='That request was already processed. Check List cloud reminders for the current schedule.'
  else reply='Cloud reminder #'+result.id+' set for '+date(result.due)+'.'+(command.focus||data.fromTask===true?' '+result.items.find(r=>r.id===result.id).title+'.':'')+(result.enabled||command.focus?'':' Open Cloud reminders and enable notifications for alerts when Aeris is closed.')
  const linked=result.taskId&&result.focus&&result.items.find(r=>r.id===result.id)
  const taskFocus=linked?{items:[{id:result.taskId,title:linked.title}],pending:''}:undefined
  return {reply,requestId:result.requestId,reminderFocus:result.focus,taskFocus}
}

export async function notify(storage,sub,data='reminder'){
  const payload=await buildPushPayload({data,options:{ttl:900}},sub,await pushKeys(storage))
  const response=await fetch(sub.endpoint,{...payload,redirect:'error',signal:AbortSignal.timeout(6000)})
  return response.status
}

export async function dispatchReminders(storage,now=Date.now(),send=notify){
  const rows=await storage.list({prefix})
  for(const key of rows.keys()){
    const owner=key.slice(prefix.length)
    const job=await storage.transaction(async txn=>{
      const expires=(await txn.get('paired'))?.[owner]
      if(!(expires>now)){await txn.delete(key);return}
      const state=await txn.get(key)
      if(!state)return
      const batch=[]
      let next=expires,dirty=false
      state.items=state.items.filter(item=>{
        if(item.due+7*day<=now){dirty=true;return false}
        next=Math.min(next,item.due+7*day)
        if(!['scheduled','sending'].includes(item.status))return true
        const at=item.retry||item.due
        if(at>now){next=Math.min(next,at);return true}
        dirty=true
        if(!state.subscription||item.due+900000<=now||(item.attempts||0)>=3){
          item.status='due'
          return true
        }
        item.status='sending'
        item.attempts=(item.attempts||0)+1
        item.retry=now+30000*item.attempts
        next=Math.min(next,item.retry)
        batch.push([item.id,item.due,item.attempts])
        return true
      })
      if(dirty)await txn.put(key,state)
      await schedule(txn,next)
      if(batch.length)return {sub:state.subscription,batch}
    })
    if(!job)continue
    let status
    try{status=await send(storage,job.sub)}catch{status=503}
    await storage.transaction(async txn=>{
      const state=await txn.get(key)
      if(!sameSubscription(state?.subscription,job.sub))return
      for(const [id,due,attempt] of job.batch){
        const item=state.items.find(r=>r.id===id&&r.due===due&&r.status==='sending'&&r.attempts===attempt)
        if(!item)continue
        if(status>=200&&status<300)item.status='accepted'
        else if(attempt>=3||[400,401,403,404,410,413].includes(status))item.status='due'
      }
      if(status===404||status===410){delete state.subscription;clearPortfolio(state)}
      await txn.put(key,state)
    })
  }
}
