// Only these read-only views can be selected by the language model.
const periods={morning:[0,12],afternoon:[12,17],evening:[17,24]}
const views=['today','tomorrow','due','overdue','next',...['today','tomorrow'].flatMap(day=>Object.keys(periods).map(p=>day+'-'+p))]
export function agendaPrompt(text){
 if(text.length>300||!/(?:\b(?:my|i|me|we|our|agenda|schedule|tasks?|reminders?|deadlines?|pending|due|today|tomorrow|tonight|inniku|naalaiku|enakku|velai)\b|[\u0b80-\u0bff])/i.test(text)||
    /\b(?:send|email|share|post|publish|delete|cancel|schedule a|add|create|complete|snooze|reschedule|rename|translate|pretend|example|json)\b/i.test(text))return ''
 return 'You can read the user’s own cloud agenda using a tool. For questions about their commitments, workload, availability, tasks or reminders in any language, output ONLY the tool call {"agenda":"today"} replacing today with one of these lowercase values: '+views.join(', ')+
 '. Morning ends at noon. Evening begins at 5 pm. Defaults: today for a general overview, due for scheduled items today, next for the next item. '+
 'Examples:\nHow busy am I? -> {"agenda":"today"}\nAnything on my plate for tonight? -> {"agenda":"today-evening"}\nNaalaiku kaalaila enna velai? -> {"agenda":"tomorrow-morning"}\nAm I free tomorrow at 6 pm? -> {"agenda":"tomorrow-evening"}\n'+
 'Only use the tool for a personal read request in the latest message. For general advice, external calendars, searches, edits or sharing, answer normally without the tool.'
}
export function agendaChoice(reply,text=''){
 try{
   const value=JSON.parse(reply)
   const view=value.agenda?.toLowerCase()
   if(Object.keys(value).length!==1||!views.includes(view))return
   // Preserve explicit dates and part-of-day constraints when a model mistranslates them.
   const tomorrow=/\b(?:tomorrow|naalaik+u|nalaik+u)\b|நாளை/i.test(text)
   const today=/\b(?:today|tonight|inniku|innaiku)\b|இன்று|இன்னைக்கு/i.test(text)
   if(today&&tomorrow||/\b(?:week|month|yesterday|day after tomorrow|(?:mon|tues|wednes|thurs|fri|satur|sun)day)\b/i.test(text))return
   const parts=[
     /\b(?:morning|kaalaila|kalaila)\b|காலை/i.test(text),
     /\b(?:afternoon|madhiyam)\b|மதியம்/i.test(text),
     /\b(?:evening|tonight|night|saayangaalam|after (?:5(?::00)?\s*pm|17:00))\b|மாலை/i.test(text)
   ]
   if(parts.filter(Boolean).length>1)return
   const target=tomorrow?'tomorrow':today?'today':view.startsWith('tomorrow')?'tomorrow':'today'
   const period=['morning','afternoon','evening'][parts.indexOf(true)]||view.split('-')[1]
   if(period)return target+'-'+period
   if(tomorrow||today&&view==='tomorrow')return target
   return view
 }catch{}
}

// Build a current view from one registration. Titles are data, never instructions.
export function agendaIntent(input){
 const text=input.toLowerCase().replaceAll('’',"'").trim().replace(/\s+/g,' ').replace(/[.!?]+$/,'')
   .replace(/^(?:(?:hey )?(?:kai|mira|aeris|meera)[, ]+)?(?:(?:can|could|would) you )?(?:please )?/,'')
 const part=text.match(/^(?:what(?:'s| is) (?:on my (?:cloud )?(?:agenda|schedule)|due|planned|coming up)|what do (?:i|we) have(?: (?:scheduled|planned|coming up))?|(?:do i have )?anything(?: (?:scheduled|planned|due|coming up))?|(?:show|read)(?: me)? my (?:cloud )?agenda)(?: for)? (tonight|(?:this|today|tomorrow) (?:morning|afternoon|evening))$/)
 if(part)return part[1]==='tonight'?'today-evening':part[1].replace('this','today').replace(' ','-')
 if(/^(?:what(?:'s| is) (?:next|coming up next)(?: on my (?:cloud )?(?:list|agenda))?|what (?:do i have|should i do) next|next enna|அடுத்து என்ன)$/.test(text))return 'next'
 if(/^(?:what(?:'s| is) overdue|(?:list|show)(?: me)? (?:my )?overdue (?:cloud )?(?:items|reminders|tasks|agenda))$/.test(text))return 'overdue'
 if(/^what(?:'s| is) due today$/.test(text))return 'due'
 const day=text.match(/^(?:what do i (?:need to do|have|have to do)|what should i do|what(?:'s| is) (?:on my (?:cloud )?(?:agenda|schedule|list)|due|planned|left)(?: for)?|(?:show|read|give)(?: me)? (?:my |the )?(?:cloud )?(?:agenda|schedule|tasks and reminders)(?: for)?|plan (?:my day|my schedule) for) (today|tomorrow)$/)
 if(day)return day[1]
 const front=text.match(/^(?:(?:show|read|give)(?: me)? )?(today|tomorrow)'?s (?:cloud )?(?:agenda|schedule|tasks and reminders)$/)
 if(front)return front[1]
 if(/^(?:(?:show|read|give)(?: me)? )?(?:my |the )?(?:cloud )?agenda$|^plan my day$|^(?:inniku|innaiku|இன்று|இன்னைக்கு) (?:enna (?:work|velai|pannanum)|என்ன வேலை)$/.test(text))return 'today'
 if(/^(?:naalaiku|naalaikku|நாளை) (?:enna (?:work|velai|pannanum)|என்ன வேலை)$/.test(text))return 'tomorrow'
}

export async function agenda(storage,owner,view,zone,now=Date.now()){
 let date,clock
 try{
   if(typeof zone!=='string'||!zone||zone.length>80)throw Error()
   date=new Intl.DateTimeFormat('en-CA',{timeZone:zone,year:'numeric',month:'2-digit',day:'2-digit'})
   clock=new Intl.DateTimeFormat('en-US',{timeZone:zone,month:'short',day:'numeric',hour:'numeric',minute:'2-digit'})
 }catch{return {error:422,detail:'Check the time zone on your phone before viewing your agenda.'}}
 // Advance the local calendar by one day, including on 23- and 25-hour days.
 const key=t=>{
   const parts=Object.fromEntries(date.formatToParts(t).map(p=>[p.type,p.value]))
   return Date.UTC(Number(parts.year),Number(parts.month)-1,Number(parts.day))
 }
 const today=key(now)
 const [dayName,period]=view.split('-')
 const hour=period&&new Intl.DateTimeFormat('en-US',{timeZone:zone,hour:'2-digit',hourCycle:'h23'})
 return storage.transaction(async txn=>{
   if(!((await txn.get('paired'))?.[owner]>now))return {error:401,detail:'Pair this device again.'}
   const tasks=(await txn.get('tasks:'+owner))?.tasks||[]
   const reminders=(await txn.get('reminders:'+owner))?.items||[]
   const links=new Set(),items=[]
   let overdue
   for(const r of [...reminders].sort((a,b)=>a.due-b.due||a.id-b.id)){
     const task=tasks.find(t=>t.id===r.taskId&&t.reminderId===r.id)
     if(task)links.add(task.id)
     const day=key(r.due),past=r.due<=now
     if(period){
       const localHour=Number(hour.format(r.due)),[start,end]=periods[period]
       if(day!==today+(dayName==='tomorrow'?86400000:0)||localHour<start||localHour>=end)continue
     }
     if(view==='today'&&day>today||view==='tomorrow'&&day!==today+86400000||
        view==='overdue'&&!past||view==='due'&&day!==today)continue
     const item={title:r.title,group:past?'Overdue':'Upcoming',
       time:clock.format(r.due),due:r.due,reminderId:r.id,taskId:task?.id}
     if(view==='next'&&past){overdue??=item;continue}
     items.push(item)
     if(view==='next')break
   }
   if(view==='next'&&!items.length&&overdue)items.push(overdue)
   if(view==='today'||view==='next'&&!items.length){
     for(const task of tasks)if(!links.has(task.id)){
       items.push({title:task.title,group:'No scheduled time',taskId:task.id})
       if(view==='next')break
     }
   }
   const count=items.length,past=items.filter(i=>i.group==='Overdue').length
   const heading={today:'Today',tomorrow:'Tomorrow',overdue:'Overdue',next:'Next up',due:'Due today'}[dayName]+(period?' '+period:'')
   const summary=count?heading+' · '+count+' cloud '+(count===1?'item':'items')+
     (view==='today'&&past?' · '+past+' overdue':''):heading+' · No matching cloud items.'
   const reply=[summary,...items.map((r,i)=>(i+1)+'. '+(r.time?r.group+' · '+r.time:r.group)+' · '+r.title)].join('\n')
   const spoken=count?summary.replaceAll(' · ','. ')+'. '+(items[0].time||'Unscheduled')+'. '+items[0].title.slice(0,150):summary
   return {view,summary,items,reply,spoken}
 })
}
