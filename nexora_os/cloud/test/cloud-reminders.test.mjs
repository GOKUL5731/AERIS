import {test} from 'node:test'
import assert from 'node:assert/strict'
import {reminders,dispatchReminders,parseReminder} from '../companion/reminders.js'
import {runCloud,syncDevices} from '../companion/cloud-mode.js'
const now=Date.now(),owner='abc'
const id=()=>now+'-'+crypto.randomUUID()
function store(days=1){
 const map=new Map([['paired',{abc:now+days*86400000,xyz:now+days*86400000}]])
 return {
  alarm:null, getAlarm(){return this.alarm}, setAlarm(time){this.alarm=time},
  put(k,v){map.set(k,structuredClone(v))},get:k=>structuredClone(map.get(k)),delete:k=>map.delete(k),
  list({prefix}){return new Map([...map].filter(([k])=>k.startsWith(prefix)))},
  transaction(fn){return fn(this)}
 }
}
test('one task and alert share a receipt, a time clarification and a lifecycle',async()=>{
 const db=store(5),say=(text,requestId=id(),extra={})=>runCloud(db,null,owner,'turn',{text,requestId,zone:'Asia/Kolkata',...extra})
 const ask=await say('Add a cloud task to submit my report and remind me tomorrow at seven.')
 assert.match(ask.reply,/7 AM or 7 PM/)
 assert.equal(db.get('tasks:abc'),undefined)
 assert.equal(db.get('reminders:abc'),undefined)
 const text=ask.clarify.prefix+' PM'+ask.clarify.suffix,receipt=id()
 const both=await say(text,receipt)
 assert.match(both.reply,/7:00 PM/)
 assert.equal(both.taskFocus.items[0].title,'submit my report')
 assert.ok(both.reminderFocus)
 assert.equal((await say(text,receipt)).duplicate,true)
 assert.equal((await say(text.replace('report','slides'),receipt)).error,409)
 assert.equal((await say('Add cloud task report',receipt)).error,409)
 assert.equal(db.get('tasks:abc').tasks.length,1)
 assert.equal(db.get('reminders:abc').items.length,1)
 assert.equal(db.alarm,db.get('reminders:abc').items[0].due)
 await say('Remind me in ten minutes to submit my report')
 await say('Rename cloud task #1 to Submit final report')
 assert.deepEqual(db.get('reminders:abc').items.map(r=>r.title),['Submit final report','submit my report'])
 assert.match((await say('Complete cloud task #1')).reply,/Removed its reminder/)
 assert.equal(db.get('tasks:abc').tasks.length,0)
 assert.deepEqual(db.get('reminders:abc').items.map(r=>r.id),[2])
 assert.equal((await say(text,receipt)).duplicate,true)
 assert.equal(db.get('tasks:abc').tasks.length,0)
 assert.equal(db.get('tasks:xyz'),undefined)
})

test('compound request leaves both lists alone for invalid time, revocation and either capacity limit',async()=>{
 const db=store(),say=(text,user=owner)=>runCloud(db,null,user,'turn',{text,requestId:id(),zone:'UTC'})
 const prefix='Add cloud task call the dentist then remind me '
 for(const time of ['at noonish','at 26:91','tomorrow','in 0 minutes','in 30 minutes and email it','to call Dad in 20 minutes']){
  assert.match((await say(prefix+time)).reply,/Nothing was saved/,time)
 }
 const text=prefix+'in 15 minutes'
 assert.equal((await say(text,'unregistered')).error,401)
 assert.equal((await say(prefix+'in 3 days')).error,422)
 assert.equal(db.get('tasks:abc'),undefined)
 assert.equal(db.get('reminders:abc'),undefined)
 db.put('tasks:abc',{tasks:Array(50).fill({id:1,title:'test'})})
 assert.match((await say(text)).reply,/Nothing was saved/)
 assert.equal(db.get('reminders:abc'),undefined)
 db.delete('tasks:abc')
 db.put('reminders:abc',{items:Array(40).fill({id:1}),receipts:[]})
 assert.equal((await say(text)).error,429)
 assert.equal(db.get('tasks:abc'),undefined)
})

test('cancel only the alert and retain its task, including a title with and',async()=>{
 const db=store(),say=text=>runCloud(db,null,owner,'turn',{text,requestId:id(),zone:'UTC'})
 const response=await say('Please add a task to buy milk and bread, and remind me about it in ten minutes')
 assert.equal(response.taskFocus.items[0].title,'buy milk and bread')
 await say('Cancel cloud reminder #1')
 assert.equal(db.get('reminders:abc').items.length,0)
 assert.equal(db.get('tasks:abc').tasks[0].title,'buy milk and bread')
 assert.match((await say('Complete cloud task #1')).reply,/^Completed cloud task #1\.$/)
})

test('reminder-first and task-first language keeps both targets through edits',async()=>{
 for(const text of ['Remind me to return books tomorrow at 7 and add it to my task list',
                     'Remind me tomorrow at seven to return books and save it as a cloud task',
                     'Add a task to return books with a reminder for tomorrow at 7',
                     'Add cloud task return books and set a reminder tomorrow at seven']){
   const db=store(4)
   const say=(text,prior)=>runCloud(db,null,owner,'turn',{text,requestId:id(),zone:'UTC',reminderFocus:prior?.reminderFocus})
   const ask=await say(text)
   assert.ok(ask.clarify,text)
   const both=await say(ask.clarify.prefix+' AM'+ask.clarify.suffix)
   assert.equal(both.taskFocus.items[0].title,'return books')
   const rename=await say('Rename task #1 to return library books')
   const moved=await say('Move it to 8 PM tomorrow',rename)
   assert.equal(moved.taskFocus.items[0].title,'return library books')
   assert.match(moved.reply,/8:00 PM/)
   assert.equal(db.get('reminders:abc').items.length,1)
   assert.equal(db.get('tasks:abc').tasks.length,1)
 }
})

async function subscription(){
 const key=await crypto.subtle.generateKey({name:'ECDH',namedCurve:'P-256'},true,['deriveBits'])
 return {endpoint:'https://web.push.apple.com/test',keys:{
  p256dh:Buffer.from(await crypto.subtle.exportKey('raw',key.publicKey)).toString('base64url'),
  auth:Buffer.from(crypto.getRandomValues(new Uint8Array(16))).toString('base64url')
 }}
}
test('cloud chat creates once, lists, snoozes and cancels without AI or PC',async()=>{
 const db=store()
 const turn=(text,requestId=id(),user=owner)=>runCloud(db,null,user,'turn',{text,requestId,zone:'Asia/Kolkata'})
 const ref=id(),text='Remind me in 15 minutes to call Ravi'
 assert.match((await turn(text,ref)).reply,/Cloud reminder #1/)
 await turn(text,ref)
 assert.equal((await turn(text+' again',ref)).error,409)
 assert.equal(db.get('reminders:abc').items.length,1)
 assert.match((await turn('list cloud reminders')).reply,/call Ravi/)
 assert.doesNotMatch((await turn('list reminders',id(),'xyz')).reply,/Ravi/)
 await turn('Snooze reminder 1')
 assert.ok(db.alarm<now+700000)
 await turn('Cancel reminder 1')
 assert.doesNotMatch(JSON.stringify(db.get('reminders:abc')),/Ravi/)
 assert.match((await turn(text,ref)).reply,/already processed/)
 assert.match((await turn('remind me later')).reply,/Try/)
})
test('local times, missing period, daylight saving and relative time',()=>{
 const base=Date.parse('2026-03-07T14:00:00Z')
 assert.deepEqual(parseReminder('Remind me to return books tomorrow at 7 PM','Asia/Kolkata',Date.parse('2026-03-07T01:00:00Z')),
   {action:'add',title:'return books',due:Date.parse('2026-03-08T13:30:00Z')})
 assert.equal(parseReminder('Remind me tomorrow at 7 PM to eat','Asia/Kolkata',base).due,Date.parse('2026-03-08T13:30:00Z'))
 assert.equal(parseReminder('remind me to meet at 7:15 am tomorrow','America/New_York',base).due,Date.parse('2026-03-08T11:15:00Z'))
 assert.ok(parseReminder('remind me at 2:30 am tomorrow to meet','America/New_York',base).help)
 assert.ok(parseReminder('remind me at 5 to eat','Asia/Kolkata',base).help)
 assert.equal(parseReminder('Set a cloud reminder for dinner in an hour').delay,3600000)
})
test('respects earlier report alarms and preserves due items without push',async()=>{
 const db=store()
 db.alarm=now+100
 const due=now+5000
 await reminders(db,owner,{action:'add',title:'Read',due,requestId:id()},now)
 assert.equal(db.alarm,now+100)
 db.alarm=null
 await dispatchReminders(db,now+100)
 assert.equal(db.alarm,due)
 db.alarm=null
 await dispatchReminders(db,due,()=>assert.fail())
 assert.equal(db.get('reminders:abc').items[0].status,'due')
 await syncDevices(db,{xyz:now+86400000})
 assert.equal(db.get('reminders:abc'),undefined)
})
test('push batches, retries and clears a gone subscription',async()=>{
 const db=store(),sub=await subscription()
 for(const endpoint of ['https://example.test/','https://web.push.apple.com.example.org','http://web.push.apple.com/']){
  assert.equal((await reminders(db,owner,{action:'subscribe',subscription:{...sub,endpoint}},now)).error,422)
 }
 await reminders(db,owner,{action:'subscribe',subscription:sub},now)
 for(const title of ['A','B'])await reminders(db,owner,{action:'add',requestId:id(),due:now+500,title},now)
 let sends=0
 const send=async()=>++sends===1?503:410
 await dispatchReminders(db,now+500,send)
 await dispatchReminders(db,now+700,send)
 assert.equal(sends,1)
 await dispatchReminders(db,now+30500,send)
 assert.equal(sends,2)
 assert.equal(db.get('reminders:abc').subscription,undefined)
 assert.ok(db.get('reminders:abc').items.every(i=>i.status==='due'))
})
test('real Web Push packaging, simulated provider and revocation',async t=>{
 const db=store(),sub=await subscription()
 const key=await reminders(db,owner,{action:'key'})
 assert.deepEqual(Object.keys(key),['publicKey'])
 assert.equal(key.publicKey.length,87)
 await reminders(db,owner,{action:'subscribe',subscription:sub},now)
 await reminders(db,owner,{action:'add',title:'Sensitive',due:now+500,requestId:id()},now)
 let sent
 t.mock.method(globalThis,'fetch',async(url,payload)=>{sent={url,payload};return new Response(null,{status:201})})
 await dispatchReminders(db,now+500)
 assert.equal(sent.url,sub.endpoint)
 assert.equal(sent.payload.redirect,'error')
 assert.equal(new Headers(sent.payload.headers).get('Content-Encoding'),'aes128gcm')
 assert.equal(db.get('reminders:abc').items[0].status,'accepted')
 await syncDevices(db,{})
 assert.equal(db.get('reminders:abc'),undefined)
})
test('spoken intervals preserve times inside the title',()=>{
 assert.deepEqual(parseReminder('Remind me in ten minutes to meet at 7','UTC'),{action:'add',delay:600000,title:'meet at 7'})
 for(const phrase of ['twenty-five','Twenty five','25']){
   assert.equal(parseReminder('Set a cloud reminder to call in '+phrase+' minutes','UTC').delay,1500000)
 }
})
test('notification is private and opens reminders in an existing or new window',async()=>{
 const {runInNewContext}=await import('node:vm')
 const {readFileSync}=await import('node:fs')
 const handlers={},events=[],windows=[]
 const self={addEventListener:(k,f)=>handlers[k]=f,
  registration:{showNotification:(title,options)=>events.push([title,options.body])},
  clients:{matchAll:async()=>windows,openWindow:path=>events.push(path)}}
 runInNewContext(readFileSync(new URL('../companion/reminder-worker.js',import.meta.url),'utf8'),{self,URL})
 let pending
 const event={waitUntil:p=>pending=p,data:{text:()=> 'private meeting'},notification:{close:()=>events.push('close')}}
 handlers.push(event);await pending
 handlers.notificationclick(event);await pending
 windows.push({url:'https://example.test/',focus:()=>events.push('focus'),postMessage:m=>events.push(m)})
 handlers.notificationclick(event);await pending
 assert.deepEqual(events,[['Aeris reminder','A reminder is due. Open Aeris to see it.'],'close','/?reminders=1','close','focus','aeris-reminders'])
})
test('follow ups resolve the previous item once, with no AI or Windows',async()=>{
 // Tomorrow evening can be more than 24 hours away.
 const db=store(3),items=()=>db.get('reminders:abc').items
 const turn=(text,previous,requestId=id(),user=owner)=>runCloud(db,null,user,'turn',
   {text,requestId,reminderFocus:previous?.reminderFocus,zone:'Asia/Kolkata'})
 const added=await turn('Set a cloud reminder in twenty minutes to call Ravi')
 assert.ok(added.reminderFocus)
 const other=await turn('Cancel it',added,id(),'xyz')
 assert.match(other.reply,/changed or expired/)
 const request=id()
 const moved=await turn('Snooze it for fifteen minutes',added,request)
 assert.ok(moved.reminderFocus)
 assert.ok(Math.abs(items()[0].due-Date.now()-900000)<1000)
 const original=items()[0].due
 await turn('Snooze it for fifteen minutes',added,request)
 assert.equal(items()[0].due,original)
 const stale=await turn('Cancel that reminder',added)
 assert.match(stale.reply,/changed or expired/)
 assert.equal(items().length,1)
 const precise=await turn('Move it to 7 PM tomorrow',moved)
 assert.match(precise.reply,/7:00 PM/)
 assert.equal(items()[0].title,'call Ravi')
 await turn('Cancel that reminder',precise)
 assert.equal(items().length,0)
})
test('ambiguous follow-ups ask for the displayed ID and reject stale replies',async()=>{
 const db=store()
 const turn=(text,previous)=>runCloud(db,null,owner,'turn',{text,requestId:id(),reminderFocus:previous?.reminderFocus,zone:'UTC'})
 await turn('Remind me in 1 hour to walk')
 await turn('Remind me in 15 minutes to read')
 const list=await turn('List cloud reminders')
 assert.ok(list.reply.startsWith('#2'))
 const prompt=await turn('Cancel it',list)
 assert.match(prompt.reply,/Which cloud reminder/)
 const retry=await turn('Number nine',prompt)
 assert.match(retry.reply,/Choose a number/)
 assert.equal(db.get('reminders:abc').items.length,2)
 const cancelled=await turn('Number two',retry)
 assert.match(cancelled.reply,/Removed cloud reminder #2/)
 assert.equal(db.get('reminders:abc').items[0].title,'walk')
 const latest=await turn('List cloud reminders')
 await reminders(db,owner,{action:'snooze',id:1,requestId:id()})
 assert.match((await turn('cancel it',latest)).reply,/changed or expired/)
 const last=await turn('List cloud reminders')
 const snapshot=db.get('reminders:abc')
 snapshot.focus.until=now-1
 db.put('reminders:abc',snapshot)
 assert.match((await turn('cancel it',last)).reply,/expired/)
 assert.match((await turn('cancel reminder one')).reply,/Removed cloud reminder #1/)
})

test('changing the intended action while choosing cannot cancel the wrong item',async()=>{
 const db=store()
 const say=(text,prev)=>runCloud(db,null,owner,'turn',{text,requestId:id(),reminderFocus:prev?.reminderFocus})
 await say('Remind me in 1 hour to walk')
 await say('Remind me in 2 hours to eat')
 const cancel=await say('Cancel it',await say('List cloud reminders'))
 const snooze=await say('Snooze it',cancel)
 assert.match(snooze.reply,/should I snooze/)
 assert.match((await say('Number one',cancel)).reply,/changed or expired/)
 await say('Number one',snooze)
 const items=db.get('reminders:abc').items
 assert.equal(items.length,2)
 assert.ok(Math.abs(items[0].due-Date.now()-600000)<1000)
})

test('spoken corrections, English, Tamil and Tanglish keep one reminder and the original title',async()=>{
 // Tomorrow evening can be more than 24 hours away.
 const db=store(3),say=(text,previous)=>runCloud(db,null,owner,'turn',
   {text,zone:'Asia/Kolkata',requestId:id(),reminderFocus:previous?.reminderFocus})
 const first=await say('Cloud pathu nimisham la Call Ravi nu remind pannu.')
 assert.match(first.reply,/Cloud reminder #1/)
 const corrected=await say('Actually, make it 20 minutes.',first)
 const check=minutes=>{
   const items=db.get('reminders:abc').items
   assert.equal(items.length,1)
   assert.equal(items[0].title,'Call Ravi')
   assert.ok(Math.abs(items[0].due-Date.now()-minutes*60000)<2000)
 }
 check(20)
 const tamil=await say('அதை பத்து நிமிடம் ல மாத்து',corrected)
 check(10)
 const changed=await say('Illa, atha muppathu nimisham ku maathu.',tamil)
 check(30)
 const clarify=await say('Actually, move it to seven tomorrow.',changed)
 check(30)
 assert.deepEqual(clarify.clarify,{prefix:'move it to tomorrow at 7',suffix:''})
 const result=await say(clarify.clarify.prefix+' PM',clarify)
 assert.match(result.reply,/7:00 PM/)
 assert.equal(db.get('reminders:abc').items.length,1)
 assert.match((await say('Adha cancel pannu',result)).reply,/Removed/)
})
test('ambiguous requests do not save anything until AM or PM is supplied',async()=>{
 // Tomorrow evening can be more than 24 hours away.
 const db=store(3)
 const say=text=>runCloud(db,null,owner,'turn',{text,zone:'UTC',requestId:id()})
 const answer=await say('Remind me tomorrow at seven to pick up my order.')
 assert.equal(db.get('reminders:abc'),undefined)
 assert.match(answer.reply,/7 AM or 7 PM/)
 const {prefix,suffix}=answer.clarify
 assert.match((await say(prefix+' AM'+suffix)).reply,/7:00 AM/)
 assert.equal(db.get('reminders:abc').items[0].title,'pick up my order')
 assert.equal(parseReminder('நாளை ஏழு ku புத்தகம் படிக்க nu remind pannu','Asia/Kolkata').clock,'tomorrow at 7')
 assert.equal(parseReminder('Actually, remind me in five minutes to eat.').delay,300000)
})
import {portfolioPush} from '../companion/portfolio-push.js'
test('checking a phone subscription is paired, read-only and returns only the match flag',async()=>{
 const db=store()
 const subscription={endpoint:'https://web.push.apple.com/phone',keys:{auth:'a'.repeat(22),p256dh:'a'.repeat(87)}}
 const query={action:'checkPush',subscription}
 await reminders(db,owner,{action:'subscribe',subscription},now)
 await reminders(db,owner,{action:'portfolio',enabled:true},now)
 const before=db.get('reminders:'+owner)
 assert.deepEqual(await reminders(db,owner,query,now),{matches:true})
 assert.deepEqual(await reminders(db,'xyz',query,now),{matches:false})
 assert.equal((await reminders(db,owner,query,now,true)).error,422)
 assert.equal((await reminders(db,owner,query,now+86400001)).error,401)
 for(const candidate of [null,{}, {...subscription,endpoint:subscription.endpoint+'2'},
  {...subscription,keys:{...subscription.keys,auth:'b'.repeat(22)}}]){
  assert.deepEqual(await reminders(db,owner,{...query,subscription:candidate},now),{matches:false})
 }
 assert.deepEqual(db.get('reminders:'+owner),before)
})
test('visits only reach opted-in current paired registrations and burst suppression is per site',async()=>{
 const db=store(),calls=[]
 const send=async(_,sub,kind)=>{calls.push(kind);return 201}
 const sub={endpoint:'https://web.push.apple.com/test',keys:{auth:'a'.repeat(22),p256dh:'a'.repeat(87)}}
 for(const who of ['abc','xyz'])await reminders(db,who,{action:'subscribe',subscription:sub},now)
 assert.equal((await portfolioPush(db,'aws',now,send)).enabled,0)
 await reminders(db,owner,{action:'portfolio',enabled:true},now)
 assert.equal((await portfolioPush(db,null,now,send)).enabled,1)
 assert.equal((await portfolioPush(db,'aws',now,send)).accepted,1)
 await portfolioPush(db,'aws',now+1000,send)
 await portfolioPush(db,'firebase',now+1000,send)
 assert.deepEqual(calls,['portfolio-aws','portfolio-firebase'])
 await portfolioPush(db,'aws',now+32000,async()=>410)
 assert.equal((await portfolioPush(db,null,now+33000,send)).enabled,0)
 assert.equal((await portfolioPush(db,null,now+86400001,send)).subscribed,0)
 await assert.rejects(portfolioPush(db,'arbitrary text',now,send))
})
test('portfolio alert constructs a Web Push request without a desktop connection',async t=>{
 const db=store()
 const pair=await crypto.subtle.generateKey({name:'ECDH',namedCurve:'P-256'},true,['deriveBits'])
 const p256dh=Buffer.from(await crypto.subtle.exportKey('raw',pair.publicKey)).toString('base64url')
 const endpoint='https://web.push.apple.com/simulated'
 const subscription={endpoint,keys:{auth:Buffer.from(crypto.getRandomValues(new Uint8Array(16))).toString('base64url'),p256dh}}
 await reminders(db,owner,{action:'subscribe',subscription},now)
 await reminders(db,owner,{action:'portfolio',enabled:true},now)
 let captured
 t.mock.method(globalThis,'fetch',async (url,options)=>{
  captured={url,options}
  return new Response(null,{status:201})
 })
 const r=await portfolioPush(db,'firebase',now)
 assert.equal(r.accepted,1)
 assert.equal(captured.url,endpoint)
 assert.equal(captured.options.method.toUpperCase(),'POST')
 assert.equal(captured.options.redirect,'error')
 assert.equal(new Headers(captured.options.headers).get('Content-Encoding'),'aes128gcm')
 assert.equal(new Headers(captured.options.headers).get('TTL'),'900')
})

const phone={endpoint:'https://web.push.apple.com/phone',keys:{auth:'x'.repeat(22),p256dh:'b'.repeat(87)}}
async function optIn(db,who=owner,subscription=phone){
 await reminders(db,who,{action:'subscribe',subscription},now)
 await reminders(db,who,{action:'portfolio',enabled:true},now)
}

test('a rejected notification never appears as accepted and a new view can retry',async()=>{
 const db=store()
 await optIn(db)
 for(const failure of [async()=>503,async()=>{throw Error('offline')}]){
  const r=await portfolioPush(db,'aws',now,failure)
  assert.equal(r.accepted,0)
  assert.equal((await portfolioPush(db,null,now)).lastAccepted,undefined)
  assert.equal(db.get('reminders:abc').visitSent.aws,undefined)
 }
 await portfolioPush(db,'aws',now+1,async()=>201)
 await portfolioPush(db,'firebase',now+2,async()=>429)
 assert.deepEqual((await portfolioPush(db,null,now+3)).lastAccepted,{site:'aws',at:now+1})
})

test('offline phone keeps independent push acceptances and clears both when opted out',async()=>{
 const db=store()
 await optIn(db)
 const key='reminders:'+owner
 const legacy=db.get(key)
 legacy.lastAccepted={site:'aws',at:now}
 db.put(key,legacy)
 const read=t=>reminders(db,owner,{action:'list'},t)
 assert.deepEqual((await read(now)).acceptedBySite,{aws:now})
 await portfolioPush(db,'firebase',now+10,async()=>201)
 await portfolioPush(db,'aws',now+20,async()=>503)
 const both=await read(now+21)
 assert.deepEqual(both.acceptedBySite,{aws:now,firebase:now+10})
 assert.deepEqual(both.lastAccepted,{site:'firebase',at:now+10})
 assert.equal((await reminders(db,'xyz',{action:'list'},now+21)).acceptedBySite,undefined)
 await reminders(db,owner,{action:'portfolio',enabled:false},now+22)
 assert.equal((await read(now+23)).acceptedBySite,undefined)
 assert.equal(db.get(key).acceptedBySite,undefined)
})

test('a renewed subscription does not inherit opt-in or a late response from old keys',async()=>{
 const db=store()
 await optIn(db)
 await portfolioPush(db,'aws',now,async()=>{
  await reminders(db,owner,{action:'subscribe',subscription:{...phone,keys:{...phone.keys,auth:'z'.repeat(22)}}},now+1)
  return 410
 })
 const state=await reminders(db,owner,{action:'list'},now+2)
 assert.equal(state.enabled,true)
 assert.equal(state.portfolio,false)
 assert.equal(state.lastAccepted,undefined)
})

test('duplicate registrations share one attempt and expire together',async()=>{
 const db=store()
 await optIn(db);await optIn(db,'xyz')
 let attempts=0
 await portfolioPush(db,'firebase',now,async()=>{attempts++;return 410})
 assert.equal(attempts,1)
 assert.equal((await portfolioPush(db,null,now+1)).subscribed,0)
})

test('a late push response cannot restore an opted-out alert',async()=>{
 const db=store()
 await optIn(db)
 await portfolioPush(db,'aws',now,async()=>{
  await reminders(db,owner,{action:'portfolio',enabled:false},now+1)
  return 201
 })
 assert.equal(db.get('reminders:abc').lastAccepted,undefined)
 assert.equal((await portfolioPush(db,null,now+2)).enabled,0)
})
