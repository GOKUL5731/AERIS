import {test} from 'node:test'
import assert from 'node:assert/strict'
import {briefings,dispatchBriefings,nextSlot} from '../companion/briefings.js'
import {syncDevices} from '../companion/cloud-mode.js'
const now=Date.parse('2026-12-21T03:29:00Z'),day=86400000
const schedule={action:'schedule',repeat:'daily',zone:'Asia/Kolkata',time:'09:00'}
function store(){
 const data=new Map([['paired',{a:now+30*day,b:now+30*day}],['tasks:a',{tasks:[{title:'Buy books'}]}],['reminders:a',{items:[{due:now+3600000,title:'Read'}]}]])
 return {alarm:null,getAlarm(){return this.alarm},setAlarm(t){this.alarm=t},transaction(fn){return fn(this)},get:k=>structuredClone(data.get(k)),put:(k,v)=>data.set(k,structuredClone(v)),delete:k=>data.delete(k),list:({prefix})=>new Map([...data].filter(([k])=>k.startsWith(prefix)))}
}
const read=(db,owner='a',at=now)=>briefings(db,owner,{action:'list'},at)
const dispatch=(db,ai,at=now)=>dispatchBriefings(db,ai,at,()=>at)
test('local day, weekly cadence, spring and fall changes',()=>{
 assert.equal(nextSlot(schedule,now),now+60000)
 assert.equal(nextSlot({...schedule,repeat:'5'},now),now+4*day+60000)
 assert.equal(nextSlot({...schedule,repeat:'weekdays'},now+5*day),now+7*day+60000)
 const us={...schedule,zone:'America/New_York',time:'02:30'}
 assert.equal(nextSlot(us,Date.parse('2026-03-08T05:00Z')),Date.parse('2026-03-08T07:30Z'))
 assert.equal(nextSlot({...us,time:'01:30'},Date.parse('2026-11-01T05:31Z')),Date.parse('2026-11-02T06:30Z'))
})
test('earlier alarm survives, one report, no replay, no cross-device data',async()=>{
 const db=store()
 db.alarm=now+500
 await briefings(db,'a',schedule,now)
 assert.equal(db.alarm,now+500)
 db.alarm=null
 await dispatch(db,null,now+500)
 assert.equal(db.alarm,now+60000)
 db.alarm=null
 let count=0
 const ai={run:async(model,prompt)=>{count++;assert.match(JSON.stringify(prompt),/Buy books/);return {response:'Check the library.'}}}
 await dispatch(db,ai,now+60000)
 await dispatch(db,ai,now+61000)
 assert.equal(count,1)
 const result=await read(db)
 assert.equal(result.next,now+60000+day)
 assert.equal(result.latest.advice,'Check the library.')
 assert.equal(result.latest.reminders[0].title,'Read')
 assert.equal((await read(db,'b')).latest,null)
 assert.equal((await read(db,'unregistered')).error,401)
 await briefings(db,'a',{action:'off'},now+62000)
 await dispatch(db,ai,now+day*8)
 assert.equal(count,1)
 assert.equal((await read(db)).latest,null)
})
test('invalid time, quota fallback, manual cooldown and immediate clear',async()=>{
 const db=store()
 for(const bad of [{zone:'wrong-zone'},{time:'24:00'},{repeat:'weekly'}])
   assert.equal((await briefings(db,'a',{...schedule,...bad},now)).error,422)
 await briefings(db,'a',{action:'now'},now)
 db.put('daily',{today:Math.floor(Date.now()/day),turn:32})
 let calls=0
 await dispatch(db,{run:()=>calls++})
 assert.equal(calls,0)
 const report=(await read(db)).latest
 assert.deepEqual(report.tasks,['Buy books'])
 assert.match(report.notice,/unavailable/)
 assert.equal((await briefings(db,'a',{action:'now'},now+1000)).error,429)
 await briefings(db,'a',{action:'clear'},now)
 assert.equal((await read(db)).latest,null)
})
test('removing registration during inference never restores private data',async()=>{
 const db=store()
 await briefings(db,'a',{action:'now'},now)
 await dispatch(db,{run:async()=>{await syncDevices(db,{});return {response:'late'}}})
 assert.equal(db.get('briefing:a'),undefined)
 assert.equal(db.get('tasks:a'),undefined)
})
test('multiple devices get separate slots and empty reports avoid AI',async()=>{
 const db=store()
 for(const owner of ['a','b'])await briefings(db,owner,{action:'now'},now)
 await dispatch(db,null)
 assert.equal((await read(db,'b')).pending,true)
 await dispatch(db,null,now+5100)
 assert.equal((await read(db,'b')).latest.taskCount,0)
})
test('alerts require subscription and explicit consent, never carry private titles',async()=>{
 const db=store(),sent=[]
 const run=t=>dispatchBriefings(db,null,t,()=>t,async(s,sub,data)=>sent.push(data))
 assert.equal((await briefings(db,'a',{...schedule,alert:true},now)).error,422)
 db.put('reminders:a',{subscription:{endpoint:'fixture'},items:[]})
 await briefings(db,'a',schedule,now)
 await run(now+60000)
 assert.deepEqual(sent,[])
 await briefings(db,'a',{...schedule,alert:true},now+62000)
 await run(now+day+60000)
 await run(now+day+62000)
 assert.deepEqual(sent,['briefing'])
 const {runInNewContext}=await import('node:vm')
 const {readFileSync}=await import('node:fs')
 const events={},shown=[]
 const self={addEventListener:(t,f)=>events[t]=f,registration:{showNotification:(title,opts)=>shown.push([title,opts.body,opts.tag])},
    clients:{matchAll:async()=>[],openWindow:path=>shown.push(path)}}
 runInNewContext(readFileSync(new URL('../companion/reminder-worker.js',import.meta.url),'utf8'),{self,URL})
 let work
 events.push({data:{text:()=>sent[0]},waitUntil:p=>work=p})
 await work
 events.notificationclick({notification:{tag:shown[0][2],close(){}},waitUntil:p=>work=p})
 await work
 assert.deepEqual(shown,[['Aeris briefing','Your cloud briefing is ready.','aeris-briefing'],'/?briefing=1'])
})

import {briefingTurn} from '../companion/briefing-turn.js'
const talk=(db,text,briefingFocus,extra={})=>briefingTurn(db,'a',{text,zone:'Asia/Kolkata',briefingFocus,...extra},now)
test('schedule conversationally, no guesses on ambiguous times, correct it and cancel',async()=>{
 const db=store()
 const q=await talk(db,'Kai, schedule my cloud briefing every weekday at seven.')
 assert.match(q.reply,/7 AM or 7 PM/)
 assert.equal((await read(db)).rule,null)
 const answer=await talk(db,q.clarify.prefix+' PM',q.briefingFocus)
 assert.match(answer.reply,/7:00 PM/)
 assert.equal((await read(db)).rule.repeat,'weekdays')
 const earlier=await talk(db,'Actually, make it 6:30 AM.',answer.briefingFocus)
 assert.match(earlier.reply,/6:30 AM/)
 const stale=await talk(db,'cancel it',answer.briefingFocus)
 assert.match(stale.reply,/changed/)
 assert.equal((await read(db)).rule.time,'06:30')
 await talk(db,'turn it off',earlier.briefingFocus)
 assert.equal((await read(db)).rule,null)
 assert.equal(await talk(db,'delete it'),undefined)
})
test('Tanglish times and correcting a weekly briefing preserves notifications',async()=>{
 const db=store()
 db.put('reminders:a',{items:[],subscription:{endpoint:'fixture'}})
 await briefings(db,'a',{...schedule,alert:true},now)
 const q=await talk(db,'Daily kaalai ezhu ku cloud briefing kudu')
 assert.match(q.reply,/7:00 AM/)
 const r=await talk(db,'Illa, atha maalai ettu ku maathu.',q.briefingFocus)
 assert.match(r.reply,/8:00 PM/)
 assert.equal((await read(db)).rule.alert,true)
 await talk(db,'Change my cloud briefing to every Friday at 18:45')
 assert.equal((await read(db)).rule.repeat,'5')
 assert.equal((await read(db)).rule.time,'18:45')
})
test('readback follows the requested job and reports actual stored data',async()=>{
 const db=store()
 const receipt=await talk(db,'Prepare my cloud briefing now')
 assert.ok(receipt.briefingJob)
 await dispatch(db,{run:async()=>({response:'Review reading list.'})})
 const result=await talk(db,'Read my cloud briefing',null,{briefingJob:receipt.briefingJob})
 assert.match(result.reply,/Buy books/)
 assert.match(result.reply,/Review reading list/)
 assert.match(result.reply,/Read/)
 assert.ok(result.delivery.length)
 assert.doesNotMatch((await talk(db,'Read cloud briefing',null,{briefingJob:'stale'})).reply,/Buy books/)
 assert.equal(await talk(db,'Add cloud task prepare cloud briefing'),undefined)
 assert.equal(await talk(db,'Remind me to cancel cloud briefing in ten minutes'),undefined)
})
