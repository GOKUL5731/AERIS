import {test} from 'node:test'
import assert from 'node:assert/strict'
import {agenda,agendaChoice,agendaIntent} from '../companion/agenda.js'
import {runCloud} from '../companion/cloud-mode.js'

function fixture(now){
 const data=new Map([['paired',{a:now+7*86400000,b:now+7*86400000}]])
 return {get:k=>structuredClone(data.get(k)),put:(k,v)=>data.set(k,structuredClone(v)),
   transaction(fn){return fn(this)},getAlarm(){return this.alarm},setAlarm(t){this.alarm=t}}
}

test('calendar requests are separate from instructions and unrelated questions',()=>{
 for(const text of ['What do I need to do today?', 'Mira, show me my cloud agenda for today','Plan my day','Inniku enna velai?'])
   assert.equal(agendaIntent(text),'today',text)
 assert.equal(agendaIntent('What is next on my cloud agenda?'),'next')
 assert.equal(agendaIntent('Show overdue cloud items'),'overdue')
 for(const text of ['What is the weather today?','Add a task called plan my day','Delete my agenda','Show my cloud agenda and email it'])
   assert.equal(agendaIntent(text),undefined)
})

test('one view per local date across short and long days, with linked tasks counted once',async()=>{
 for(const [stamp,hours] of [['2026-03-08T05:00Z',23],['2026-11-01T04:00Z',25]]){
  const start=Date.parse(stamp),now=start+60000,end=start+hours*3600000
  const db=fixture(now),read=view=>agenda(db,'a',view,'America/New_York',now)
  db.put('tasks:a',{tasks:[{id:11,title:'Later',reminderId:2},{id:4,title:'Open'}]})
  db.put('reminders:a',{items:[{id:2,title:'Later',taskId:11,due:end},{id:1,title:'Past',due:start-1},{id:3,title:'Today',due:end-1}]})
  assert.deepEqual((await read('today')).items.map(i=>i.title),['Past','Today','Open'])
  assert.deepEqual((await read('due')).items.map(i=>i.title),['Today'])
  assert.deepEqual((await read('tomorrow')).items.map(i=>i.title),['Later'])
  assert.equal((await read('overdue')).items.length,1)
  assert.equal((await read('next')).items[0].time.includes('11:59 PM'),true)
  assert.equal((await agenda(db,'b','today','UTC',now)).items.length,0)
  assert.equal((await agenda(db,'c','today','UTC',now)).error,401)
  assert.equal((await agenda(db,'a','today','Invalid',now)).error,422)
 }
})

test('explicit time and day override mistakes observed with a real local model',()=>{
 assert.equal(agendaChoice('{"agenda":"today-morning"}','Enakku naalaiku morning edhavadhu work irukka?'),'tomorrow-morning')
 assert.equal(agendaChoice('{"agenda":"TOMORROW-AFTERNOON"}','Am I tied up tomorrow after 5 pm?'),'tomorrow-evening')
 assert.equal(agendaChoice('{"agenda":"today"}','What is on my plate next week?'),undefined)
 assert.equal(agendaChoice('{"agenda":"today"}','Am I busy today and tomorrow?'),undefined)
})

test('spoken time periods split local days at noon, 5pm and midnight',async()=>{
 const now=Date.parse('2026-04-03T19:00Z'),db=fixture(now)
 const times=['00:00','11:59','12:00','16:59','17:00','23:59']
 db.put('reminders:a',{items:times.map((title,i)=>({title,id:i+1,due:Date.parse('2026-04-04T'+title+':00+05:30')}))})
 for(const [i,period] of ['morning','afternoon','evening'].entries()){
   const view=agendaIntent('Do I have anything planned this '+period+'?')
   assert.equal(view,'today-'+period)
   const result=await agenda(db,'a',view,'Asia/Kolkata',now)
   assert.deepEqual(result.items.map(i=>i.title),times.slice(i*2,i*2+2))
   assert.equal((await agenda(db,'a','tomorrow-'+period,'Asia/Kolkata',now)).items.length,0)
 }
 assert.equal(agendaIntent('Anything due tonight?'),'today-evening')
})

test('unfamiliar wording can retrieve only current registration data in one AI turn',async()=>{
 const db=fixture(Date.now()),calls=[]
 db.put('tasks:a',{tasks:[{id:2,title:'Private project'}]})
 db.put('tasks:b',{tasks:[{id:1,title:'Other device'}]})
 const ask=(text,response)=>runCloud(db,{run(model,args){calls.push(args);return {response}}},'a','turn',{text,zone:'UTC'})
 const question='What have I got on my plate?'
 assert.equal(agendaIntent(question),undefined)
 const reply=await ask(question,'{"agenda":"today"}')
 assert.equal(calls.length,1)
 assert.match(calls[0].messages[0].content,/today-evening/)
 assert.doesNotMatch(JSON.stringify(calls),/Private project|Other device/)
 assert.equal(reply.private,true)
 assert.deepEqual(reply.agenda.items.map(i=>i.title),['Private project'])
 for(const bad of ['{"agenda":"today","owner":"b"}','{"agenda":"delete"}','{"agenda":"today","action":"complete"}'])
   assert.equal((await ask(question,bad)).agenda,undefined)
 assert.equal((await ask('Can you email my agenda?','{"agenda":"today"}')).agenda,undefined)
 assert.equal(db.get('tasks:a').tasks.length,1)
})

test('next includes an open task when there are no scheduled items',async()=>{
 const now=Date.now(),db=fixture(now)
 db.put('tasks:a',{tasks:[{id:1,title:'Sort documents'}]})
 const next=await agenda(db,'a','next','Asia/Kolkata',now)
 assert.equal(next.items[0].group,'No scheduled time')
 assert.equal(next.items[0].title,'Sort documents')
 assert.equal((await agenda(db,'a','due','Asia/Kolkata',now)).items.length,0)
})

test('edits use the displayed reminder time and task ID and cannot change a stale item',async()=>{
 const db=fixture(Date.now()),say=(text,extra={})=>runCloud(db,{run(){assert.fail('no AI needed')}},'a','turn',{
   text,requestId:Date.now()+'-'+crypto.randomUUID(),zone:'Asia/Kolkata',...extra})
 await say('Add cloud task unrelated')
 await say('Add task to review and remind me in 5 minutes')
 const first=await say("What's next?")
 const item=first.agenda.items[0]
 assert.equal(item.taskId,2)
 assert.equal(item.reminderId,1)
 assert.equal(first.private,true)
 await say('Snooze cloud reminder #1',{agendaItem:item})
 const moved=db.get('reminders:a').items[0].due
 assert.ok(moved>item.due)
 assert.match((await say('Snooze cloud reminder #1',{agendaItem:item})).reply,/changed/)
 assert.match((await say('Complete cloud task #2',{agendaItem:item,expectedTask:'review'})).reply,/changed/)
 assert.equal(db.get('reminders:a').items[0].due,moved)
 assert.equal(db.get('tasks:a').tasks.length,2)
 const fresh=(await say("What's next?")).agenda.items[0]
 assert.match((await say('Complete cloud task #2',{agendaItem:fresh,expectedTask:'review'})).reply,/Removed its reminder/)
 assert.deepEqual(db.get('tasks:a').tasks.map(t=>t.title),['unrelated'])
 assert.equal(db.get('reminders:a').items.length,0)
})
