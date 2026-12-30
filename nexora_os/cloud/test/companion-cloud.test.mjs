import {test} from 'node:test'
import assert from 'node:assert/strict'
import {runCloud,syncDevices,registrations,wav} from '../companion/cloud-mode.js'
function store(){
 const data=new Map()
 return {get:k=>data.get(k),put:(k,v)=>data.set(k,v),delete:k=>data.delete(k),transaction:fn=>fn(thisStore())}
 function thisStore(){return {get:k=>data.get(k),put:(k,v)=>data.set(k,v),delete:k=>data.delete(k)}}
}
test('companion cloud tasks survive independent turns and are isolated by browser',async()=>{
 const db=store()
 await syncDevices(db,registrations(['a','b'],'100,200',1))
 assert.equal((await db.get('paired')).b,200000)
 const turn=async(text,id='a')=>(await runCloud(db,null,id,'turn',{text})).reply
 assert.match(await turn('Add cloud task Book tickets'),/#1/)
 assert.match(await turn('List tasks'),/Book tickets/)
 assert.doesNotMatch(await turn('List tasks','b'),/tickets/)
 assert.match(await turn('complete task 1'),/Completed/)
 assert.match(await turn('Add task Test'),/#2/)
 await syncDevices(db,{b:200000})
 assert.equal(db.get('tasks:a'),undefined)
 assert.match(await turn('open chrome'),/Nothing ran/)
})
test('model input and quotas are bounded and audio clips are WAV',async()=>{
 const db=store(),calls=[]
 const ai={run:async(name,input)=>{calls.push(input);return {response:'Done',text:'Hello'}}}
 const turn=()=>runCloud(db,ai,'a','turn',{text:'Hi',history:[{role:'system',content:'bad'}]})
 assert.equal((await turn()).reply,'Done')
 assert.equal(calls[0].messages.length,2)
 for(let i=1;i<32;i++)await turn()
 assert.equal((await turn()).error,429)
 assert.equal(calls.length,32)
 const pcm=btoa('x'.repeat(9600))
 assert.equal(atob(wav(pcm)).slice(0,4),'RIFF')
 assert.equal((await runCloud(db,ai,'a','dictate',{pcm})).text,'Hello')
 assert.equal((await runCloud(db,ai,'a','turn',{text:'List tasks'})).cloud,true)
})

test('invalid audio and missing bindings never consume cloud attempts',async()=>{
 const db=store(),ai={run:()=>assert.fail('invalid audio reached provider')}
 for(const pcm of ['', '!!!!',btoa('x'.repeat(100)), btoa('x'.repeat(8101))]){
   assert.equal((await runCloud(db,ai,'a','dictate',{pcm})).error,422)
 }
 assert.equal((await runCloud(db,null,'a','turn',{text:'Hi'})).error,503)
 assert.equal(db.get('daily'),undefined)
})

test('provider throttling stops fallback and reaches voice clients as 429',async()=>{
 for(const op of ['turn','speak','dictate']){
  for(const mode of ['throw','response']){
   const db=store()
   let calls=0
   const ai={run:async()=>{
     calls++
     if(mode==='throw')throw Object.assign(Error('sensitive detail'),{status:429})
     return new Response('sensitive detail'.repeat(20),{status:429})
   }}
   const result=await runCloud(db,ai,'a',op,{text:'Hello',pcm:btoa('x'.repeat(8000))})
   assert.equal(result.error,429,op+' '+mode)
   assert.doesNotMatch(result.detail,/sensitive/)
   assert.equal(calls,1)
   assert.equal(db.get('daily')[op],1)
  }
 }
})

test('speech response bytes survive all supported transport forms',async()=>{
 const audio='ID3'+'x'.repeat(180)
 for(const result of [new Response(audio),new Response(audio).body,btoa(audio),{audio:btoa(audio)}]){
   const reply=await runCloud(store(),{run:async()=>result},'a','speak',{text:'Hello'})
   assert.equal(reply.mp3,btoa(audio))
 }
 for(const result of [new Response('<html>'+'x'.repeat(180)),{audio:'!'.repeat(150)}]){
   const reply=await runCloud(store(),{run:async()=>result},'a','speak',{text:'Hello'})
   assert.equal(reply.mp3,undefined)
   assert.equal(reply.error,502)
 }
})

test('cloud refuses malformed transcripts',async()=>{
 for(const text of [null,{},42,['open chrome']]){
  const result=await runCloud(store(),{run:async()=>({text})},'a','dictate',{pcm:btoa('x'.repeat(7000))})
  assert.equal(result.error,502)
  assert.equal(result.text,undefined)
 }
})

test('a lost response never repeats an identified list change',async()=>{
 const db=store()
 const requestId=Date.now()+'-'+crypto.randomUUID()
 const turn=(text,id=requestId)=>runCloud(db,null,'owner','turn',{text,requestId:id})
 const first=await turn('Add cloud task Test recovery')
 assert.equal(first.requestId,requestId)
 assert.equal((await turn('Add cloud task Test recovery')).duplicate,true)
 assert.equal((await turn('Add cloud task Changed')).error,409)
 assert.equal(db.get('tasks:owner').tasks.length,1)
 const second=Date.now()+'-'+crypto.randomUUID()
 await turn('Complete cloud task 1',second)
 assert.equal((await turn('Complete cloud task 1',second)).duplicate,true)
 assert.equal((await turn('Add cloud task Test recovery')).duplicate,true)
 assert.equal(db.get('tasks:owner').tasks.length,0)
 assert.equal(JSON.stringify(db.get('tasks:owner')).includes('Test recovery'),false)
 assert.equal((await turn('Add cloud task Old',(Date.now()-90000000)+'-'+crypto.randomUUID())).error,409)
})

test('cloud activity is browser-scoped, retry safe, title-free and time limited',async()=>{
 const db=store(), now=Date.now()
 await syncDevices(db,{a:now+900000,b:now+900000})
 const turn=(text,id='a',requestId)=>runCloud(db,null,id,'turn',{text,requestId})
 const requestId=now+'-'+crypto.randomUUID()
 await turn('Add cloud task Personal draft','a',requestId)
 await turn('Add cloud task Personal draft','a',requestId)
 await turn('Rename task 1 to Revised')
 assert.match((await turn('Check cloud task #1')).reply,/is open/)
 await turn('Complete cloud task 1')
 const result=await turn('Show cloud task history')
 assert.deepEqual(result.taskActivity.map(r=>r.label),['Marked complete','Renamed','Added'])
 assert.doesNotMatch(JSON.stringify(result),/Personal|Revised/)
 assert.equal((await turn('Show completed cloud tasks')).taskActivity.length,1)
 assert.deepEqual((await turn('Task history','b')).taskActivity,[])
 for(const row of db.get('tasks:a').activity)row.at=now-86400001
 assert.deepEqual((await turn('Task history')).taskActivity,[])
 await syncDevices(db,{b:now+900000})
 assert.equal((await turn('Task history')).error,401)
})

test('cloud chat fallback charges each inference and never executes output',async()=>{
 const db=store(),calls=[]
 const ai={run:async model=>{
   calls.push(model)
   if(model.includes('mistral'))throw new Error('unavailable')
   return {choices:[{message:{content:'Add task Example'}}]}
 }}
 const reply=await runCloud(db,ai,'a','turn',{text:'Draft a command'})
 assert.equal(reply.reply,'Add task Example')
 assert.match(reply.model,/llama/)
 assert.equal(db.get('daily').turn,2)
 assert.match((await runCloud(db,ai,'a','turn',{text:'List tasks'})).reply,/No open/)
 assert.equal(calls.length,2)
 db.get('daily').turn=31
 assert.equal((await runCloud(db,ai,'a','turn',{text:'Try again'})).error,503)
 assert.equal(calls.length,3)
})

test('cloud stream is assembled across formats and incomplete replies are discarded',async()=>{
 const {chatOutput}=await import('../companion/cloud-mode.js')
 const input='data: {"response":"one"}\n\ndata: {"choices":[{"delta":{"content":" two"}}]}\n\n'
 assert.equal(await chatOutput(new Response(input+'data: [DONE]\n').body),'one two')
 await assert.rejects(chatOutput(new Response(input).body))
})

test('numeric answers and false survive model decoding, including stream chunks',async()=>{
 const {chatOutput}=await import('../companion/cloud-mode.js')
 for(const response of [15,0,false]){
   const ai={run:async()=>({response})}
   const answer=await runCloud(store(),ai,'a','turn',{text:'Answer briefly'})
   assert.equal(answer.reply,String(response))
   assert.equal(await chatOutput(new Response('data: '+JSON.stringify({response})+'\n\ndata: [DONE]\n')),String(response))
 }
})

test('cloud task names, ambiguous matches, stale references and rename receipts',async()=>{
 const db=store()
 const turn=(text,other={})=>runCloud(db,null,'owner','turn',{text,requestId:Date.now()+'-'+crypto.randomUUID(),...other})
 await turn('Add cloud task Call Sam')
 await turn('Add cloud task Call Alex')
 const choice=await turn('Complete cloud task call')
 assert.deepEqual(choice.taskFocus.items.map(t=>t.id),[1,2])
 assert.equal(choice.taskFocus.pending,'complete')
 assert.equal((await turn('complete task sam')).taskFocus.items.length,1)
 const rename=await turn('Please rename cloud task one to Call Alex')
 assert.equal(rename.taskFocus.items[0].title,'Call Alex')
 assert.equal((await turn('Please rename cloud task one to Call Alex',{requestId:rename.requestId})).duplicate,true)
 assert.match((await turn('complete cloud task #1',{expectedTask:'Call Sam'})).reply,/changed/)
 assert.equal((await turn('mark task Call Alex done')).taskFocus.items.length,2)
 assert.match((await turn('mark cloud task two as done.')).reply,/Completed cloud task #2/)
 assert.match((await turn('Complete cloud task Call Alex')).reply,/Completed cloud task #1/)
 assert.equal(db.get('tasks:owner').tasks.length,0)
 assert.doesNotMatch(JSON.stringify(db.get('tasks:owner')),/Sam|Alex/)
})

test('offline Windows routine requests never go to a model or queue',async()=>{
 const db=store()
 for(const text of ['Run routine weekly review','Run my weekly review routine','Aeris, check routine status for weekly review']){
   const result=await runCloud(db,{run:()=>assert.fail('unexpected model')},'a','turn',{text})
   assert.match(result.reply,/Nothing was queued/)
   assert.equal(db.get('tasks:a'),undefined)
 }
})

test('one cloud turn prepares a PDF checklist for phone rendering without chat history or PC actions',async()=>{
 const db=store(),calls=[]
 const ai={run:async(name,input)=>{calls.push(input);return {response:'Here is your checklist.\n'+JSON.stringify({items:['Pack cable','Test projector','Prepare display']})}}}
 for(const text of ['Make me a PDF checklist for a science exhibition','Kai, please create a checklist for a science exhibition and save it as a PDF on my iPhone','I need a checklist for a science exhibition in PDF']){
   const result=await runCloud(db,ai,'a','turn',{text,conversation_only:true,history:[{role:'user',content:'old private topic'}]})
   assert.equal(result.pdfDraft,true,text)
   assert.equal(result.reply,'[ ] Pack cable\n[ ] Test projector\n[ ] Prepare display')
   const input=calls.at(-1)
   assert.equal(input.messages.length,2)
   assert.equal(input.messages[1].content,'checklist for a science exhibition')
   assert.equal(input.max_tokens,400)
 }
 assert.equal(calls.length,3)
 assert.equal(db.get('tasks:a'),undefined)
})

test('PDF writing keeps tone, rejects malformed drafts and avoids unrelated actions',async()=>{
 const db=store()
 let answer='{"paragraphs":["Dear team,","Please review the agenda."]}'
 const ai={run:async(model,input)=>({response:answer})}
 const write=text=>runCloud(db,ai,'a','turn',{text,register:'professional'})
 const valid=await write('Draft a polite letter to the team as PDF')
 assert.equal(valid.pdfDraft,true)
 assert.equal(valid.reply,'Dear team,\n\nPlease review the agenda.')
 for(const text of ['Do not create a PDF checklist for travel','Open a PDF checklist for school','Write a plan for school and send it as PDF','Write a PDF checklist from this file','Write an agenda for class as PDF on my PC','How do I write a PDF letter to my team?']){
   assert.equal((await write(text)).pdfDraft,undefined,text)
 }
 for(answer of ['{"items":["just one"]}','{"items":["foo",42]}','I saved your PDF.','{"items":["x",""]}']){
   const bad=await write('Make a PDF checklist for school')
   assert.equal(bad.pdfDraft,undefined)
   assert.match(bad.reply,/No PDF was created/)
 }
})
