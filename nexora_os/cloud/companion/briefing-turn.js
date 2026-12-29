import {briefings} from './briefings.js'
import {reminderNumber} from './reminders.js'
import {textReply} from './cloud-mode.js'

const days='sunday monday tuesday wednesday thursday friday saturday'.split(' ')
const repeatName=value=>value==='daily'?'daily':value==='weekdays'?'on weekdays':'every '+days[Number(value)]
const timeLabel=(time,zone)=>new Intl.DateTimeFormat('en-US',{timeZone:zone,month:'short',day:'numeric',hour:'numeric',minute:'2-digit',timeZoneName:'short'}).format(time)
const tidy=text=>text.toLowerCase().trim().replace(/\s+/g,' ').replace(/[.!?]+$/,'')
 .replace(/^(?:(?:hey )?(?:kai|mira|aeris|meera)[, ]+)?(?:(?:can you|could you|please|actually|instead|illa|illai)[, ]+)*/,'')
 .replace(/^(?:my |the |a )?(?:cloud )?briefing pannu(?:nga)?$/,'prepare cloud briefing')
const target='(?:(?:a|my|the|our) )?(?:cloud )?briefings?'
const exact=pattern=>new RegExp('^'+pattern+'$')
const periods={morning:'am',kaalai:'am',kaalaile:'am','காலை':'am',evening:'pm',night:'pm',afternoon:'pm',maalai:'pm',saayankalam:'pm','மாலை':'pm','இரவு':'pm'}

function parse(text,follow){
 const t=tidy(text)
 if(follow&&/^(?:stop it|turn it off|cancel it|atha cancel pannu)$/.test(t))return {action:'off'}
 if(exact('(?:turn off|disable|stop|cancel|pause) '+target+'(?: schedule)?').test(t)||exact(target+' (?:stop|cancel) pannu(?:nga)?').test(t))return {action:'off'}
 if(exact('(?:when is |what is |check |show |read )?'+target+' (?:schedule|status)').test(t)||exact('when is (?:my |the )?next (?:cloud )?briefing').test(t))return {action:'status'}
 if(exact('(?:(?:show|read|give|tell)(?: me)? )?(?:(?:my|the|a) )?(?:latest |last )?(?:cloud )?briefing(?: aloud| sollu(?:nga)?)?').test(t))return {action:'read'}
 if(exact('(?:generate|prepare|make|create|run|refresh|give me) '+target+'(?: now)?').test(t)||exact(target+' (?:now|(?:prepare|ready) pannu(?:nga)?)').test(t))return {action:'now'}
 let rest
 if(follow)rest=t.match(/^(?:move it to|change it to|make it|reschedule it (?:to|for)) (.+)$/)?.[1]||
     t.match(/^(?:(?:atha|adha|அதை) )?(.+?) (?:ku|க்கு) (?:maathu(?:nga)?|மாத்து)$/)?.[1]
 if(!rest){
   const match=t.match(exact('(?:(?:set|schedule|prepare|create|send|give me|move|change|reschedule) )?'+target+' (.+)'))
   const front=t.match(exact('(?:(?:schedule|set|prepare|give me) )?(?:(?:my|a) )?(daily|weekday|morning|evening) (?:cloud )?briefing (.+)'))
   const tamil=t.match(/^((?:daily|dhinamum|thinamum|தினமும்|weekdays) .+?) (?:ku|க்கு) (?:cloud )?briefing (?:kudu|kodu|sollu|pannu|venum)(?:nga)?$/)
   if(front)rest=front[1]+' '+front[2]
   else if(tamil)rest=tamil[1]
   else if(match)rest=match[1]
   else if(exact('(?:schedule|set|reschedule) '+target).test(t)||exact(target+' schedule pannu(?:nga)?').test(t))return {action:'help'}
   else return
 }
 rest=rest.replace(/^(?:for|to) /,'').replace(/ (?:ku|க்கு) (?:schedule |set )?pannu(?:nga)?$/,'')
 let repeat,period
 rest=rest.replace(/(?:^| )(every day|daily|dhinamum|thinamum|தினமும்|(?:on |every )?weekdays?|(?:every |on )(?:sunday|monday|tuesday|wednesday|thursday|friday|saturday)s?)(?= |$)/,(_,part)=>{
   const idx=days.indexOf(part.replace(/^(?:on|every) /,'').replace(/s$/,''))
   repeat=idx>=0?String(idx):part.includes('weekday')?'weekdays':'daily'
   return ' '
 }).trim()
 rest=rest.replace(/(?:^| )(every |in the )?(morning|evening|afternoon|night|kaalai|kaalaile|maalai|saayankalam|காலை|மாலை|இரவு)(?= |$)/,(_,prefix,p)=>{
   if(prefix==='every '&&!repeat)repeat='daily'
   period=periods[p]
   return ' '
 }).trim().replace(/^at /,'').replace(/\s+/g,' ')
 const clock=rest.match(/^([a-z]+|[\u0b80-\u0bff]+|\d{1,2})(?::(\d\d))?\s*(a\.?\s?m|p\.?\s?m)?$/)
 if(!clock)return {action:'help',repeat}
 const h=reminderNumber(clock[1]),m=Number(clock[2]||0)
 if(clock[3]){
   const meridiem=clock[3].startsWith('p')?'pm':'am'
   if(period&&period!==meridiem)return {action:'help'}
   period=meridiem
 }
 if(!Number.isInteger(h)||h>23||m>59||period&&(h<1||h>12))return {action:'help'}
 return {action:'schedule',repeat,h,m,period,ambiguous:!period&&h>=1&&h<=12&&!/^0\d/.test(clock[1])}
}

function reportText(r,zone){
 const lines=['Cloud briefing · '+timeLabel(r.at,zone),r.advice||r.notice]
 if(r.tasks?.length)lines.push('Open tasks ('+r.tasks.length+' of '+r.taskCount+')',...r.tasks.map(t=>'• '+t))
 if(r.reminders?.length)lines.push('Due and upcoming ('+r.reminders.length+' of '+r.reminderCount+')',...r.reminders.map(x=>timeLabel(x.due,zone)+' · '+x.title))
 return lines.join('\n')
}

export async function briefingTurn(storage,owner,data,now=Date.now()){
 if(typeof data?.text!=='string'||data.text.length>2000)return
 const answer=tidy(data.text)
 const question=data.briefingQuestion
 let instruction=data.text
 if(data.briefingFocus&&typeof question==='string'&&question.length<80){
   if(question.startsWith('time:')&&/^(?:at )?(?:(?:morning|kaalai|maalai|evening) )?(?:[a-z]{3,10}|\d{1,2}(?::\d\d)?)(?:\s*[ap]\.?m)?$/.test(answer)){
     const value=answer.replace(/^at /,'').split(/[: ]/).filter(word=>!periods[word])[0]
     if(Number.isInteger(reminderNumber(value?.replace(/[ap]m$/,'')||'')))instruction='schedule cloud briefing '+question.slice(5)+' '+answer
   }else if(question.startsWith('repeat:')&&/^(?:daily|every day|weekdays|every weekday|(?:every |on )?(?:sunday|monday|tuesday|wednesday|thursday|friday|saturday))$/.test(answer)){
     const cadence=days.includes(answer)?'every '+answer:answer
     instruction='schedule cloud briefing '+cadence+' at '+question.slice(7)
   }
 }
 const cmd=parse(instruction,!!data.briefingFocus)
 if(!cmd)return
 const call=params=>briefings(storage,owner,params,now)
 const current=await call({action:'list'})
 if(current.error)return current
 const respond=(message,s=current,extra={})=>({...textReply(message),briefingFocus:s.revision,...extra})
 const status=s=>s.rule?'Cloud briefing '+repeatName(s.rule.repeat)+'. Next run '+timeLabel(s.next,s.rule.zone)+'.':'Cloud briefing scheduling is off.'
 const help=()=>cmd.repeat?respond('At what time should I prepare it '+repeatName(cmd.repeat)+'?',current,{briefingQuestion:'time:'+repeatName(cmd.repeat)}):respond('Tell me when to prepare it. Try “Schedule my cloud briefing every weekday at 8 AM”.')
 if(cmd.action==='help')return help()
 if(cmd.action==='status')return respond(status(current))
 const expected=data.briefingFocus||current.revision
 if(cmd.action==='off'){
   const result=await call({action:'off',expected})
   return result.error?textReply(result.detail):textReply('Cloud briefing scheduling is off. Your last report is still available if saved.')
 }
 if(cmd.action==='schedule'){
   const repeat=cmd.repeat||current.rule?.repeat
   if(!repeat){
     const time=(cmd.ambiguous?String(cmd.h):String(cmd.h).padStart(2,'0'))+':'+String(cmd.m).padStart(2,'0')+(cmd.period||'')
     return respond('Should I prepare it daily, on weekdays, or on a particular day?',current,{briefingQuestion:'repeat:'+time})
   }
   const cadence=repeatName(repeat)
   if(cmd.ambiguous){
     const clock=cmd.h+(cmd.m?':'+String(cmd.m).padStart(2,'0'):'')
     return respond('Did you mean '+clock+' AM or '+clock+' PM?',current,{clarify:{prefix:'Schedule cloud briefing '+cadence+' at '+clock,suffix:'',briefing:true}})
   }
   const hour=cmd.period?cmd.h%12+(cmd.period==='pm'?12:0):cmd.h
   const time=[hour,cmd.m].map(v=>String(v).padStart(2,'0')).join(':')
   const result=await call({action:'schedule',repeat,time,zone:data.zone,alert:!!current.rule?.alert&&current.push,expected})
   return result.error?textReply(result.detail):respond(status(result),result)
 }
 let zone='UTC'
 try{if(typeof data.zone==='string')zone=new Intl.DateTimeFormat('en',{timeZone:data.zone}).resolvedOptions().timeZone}catch{}
 const result=cmd.action==='now'?await call({action:'now'}):current
 if(result.error)return textReply(result.detail)
 if(data.briefingJob&&result.pending&&data.briefingJob!==result.jobId)return textReply('That briefing was replaced. Ask for the latest cloud briefing.')
 if(result.pending)return respond('Preparing your cloud briefing. You can ask me to read it when it’s ready.',result,{briefingJob:result.jobId})
 if(data.briefingJob&&data.briefingJob!==result.latest?.id)return textReply('That briefing is no longer pending. Ask for your latest cloud briefing.')
 return result.latest?respond(reportText(result.latest,zone),result,{briefingReady:true}):respond('No saved cloud briefing yet. Say “Prepare my cloud briefing now”.')
}
