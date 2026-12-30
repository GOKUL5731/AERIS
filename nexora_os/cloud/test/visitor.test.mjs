import {publicQuestion,answerVisitor} from '../companion/visitor.js'
import test from 'node:test'
import assert from 'node:assert/strict'
import {facts,portfolio} from '../companion/portfolio-facts.js'
import {runCloud} from '../companion/cloud-mode.js'
test('public fallback uses Groq after 4006, counts failures, stops at the cap and resets',async t=>{
 const map=new Map(),store={get:k=>map.get(k),put:(k,v)=>map.set(k,v),transaction:f=>f(store)}
 const ai={run:async()=>{throw Error('4006: exhausted')}}
 const ask=async()=>{
  map.delete('lastAsk')
  return (await answerVisitor(store,ai,{q:'Explain Aeris'},'fake')).json()
 }
 let calls=0
 t.mock.method(globalThis,'fetch',async(url,opt)=>{
  calls++
  assert.equal(url,'https://api.groq.com/openai/v1/chat/completions')
  assert.equal(opt.headers.Authorization,'Bearer fake')
  assert.equal(opt.redirect,'manual')
  assert.equal(JSON.parse(opt.body).model,'openai/gpt-oss-20b')
  if(calls===2)return new Response('private error',{status:429})
  return Response.json({choices:[{finish_reason:'stop',message:{content:'["aeris.idea"]'}}]})
 })
 assert.deepEqual(await ask(),{source:'groq',reply:'AERIS · '+portfolio.projects.aeris.idea})
 assert.equal((await ask()).source,'portfolio')
 assert.equal(map.get('groqUsage').count,2)
 map.get('groqUsage').count=32
 assert.equal((await ask()).source,'portfolio')
 assert.equal(calls,2)
 map.get('groqUsage').day--
 assert.equal((await ask()).source,'groq')
 assert.equal(map.get('groqUsage').count,1)
})
test('website origin can preflight public questions',async()=>{
 const origin='http://gokul-portfolio-2026.s3-website.eu-north-1.amazonaws.com'
 const res=await publicQuestion(new Request('https://example.org/portfolio/ask',{method:'OPTIONS',headers:{Origin:origin}}),{})
 assert.equal(res.headers.get('Access-Control-Allow-Origin'),origin)
})
test('provider allocation stops retries and keeps supported public questions available until reset',async()=>{
 const map=new Map(),store={get:k=>map.get(k),put:(k,v)=>map.set(k,v),transaction:f=>f(store)}
 let calls=0
 const ai={run:async()=>{calls++;throw Error('4006: you have used up your daily free allocation')}}
 const ask=async(q,last='')=>{
  map.delete('lastAsk')
  return (await answerVisitor(store,ai,{q,last,voice:true})).json()
 }
 const first=await ask('Why did the baseline matter to AnalyticsQL?')
 assert.equal(first.reason,'daily')
 assert.equal(first.source,'portfolio')
 assert.match(first.reply,/948/)
 assert.doesNotMatch(first.reply,/4006/)
 const follow=await ask('What is its stack?',first.reply)
 assert.match(follow.reply,/PyQt6/)
 assert.match((await ask('Where did Gokul intern?')).reply,/8Queens/)
 assert.match((await ask('What can AERIS do?')).reply,/Windows/)
 assert.deepEqual(await ask('Unrelated personal question'),{busy:true,reason:'daily'})
 assert.equal((await runCloud(store,ai,null,'speak',{text:'Public answer'})).error,429)
 assert.equal(calls,1)
 map.get('daily').today--
 assert.match((await ask('Aeris, what does BioKey do?')).reply,/BioKey/)
 assert.equal(calls,2)
})
test('the public guide includes the reviewed project evidence once per project',()=>{
 for(const title of ['AERIS','FormMate AI','ACOS','Meeting Memory','LIFEflow','AnalyticsQL','BioKey','AIOS X','Click2Fix']){
  assert.equal(facts.split(title+' (').length-1,1,title)
 }
 assert.match(facts,/Windows UI Automation/)
 assert.doesNotMatch(facts,/42\.13% OCR/)
})
test('only public visitor fields are forwarded to isolated storage',async()=>{
 const call=(origin,q)=>new Request('https://example.org/portfolio/ask',{method:'POST',headers:{Origin:origin,'Content-Type':'application/json','Content-Length':'70'},body:JSON.stringify({q,task:'private',man:true})})
 const site='https://gokul-portfolio-2026.s3.eu-north-1.amazonaws.com'
 assert.equal((await publicQuestion(call('https://example.org','hi'),{})).status,403)
 assert.equal((await publicQuestion(call(site,'a'.repeat(181)),{})).status,422)
 const env={RELAY:{getByName(name){assert.equal(name,'portfolio-conversation-v1');return {fetch:(url,opt)=>{assert.deepEqual(JSON.parse(opt.body),{q:'Hi',voice:false,man:true,last:''});return Response.json({reply:'Hi'})}}}}}
 assert.equal((await publicQuestion(call(site,'Hi'),env)).status,200)
})
test('Firebase selects its own published facts by origin and keeps them on provider failure',async()=>{
 const map=new Map(),store={get:k=>map.get(k),put:(k,v)=>map.set(k,v),transaction:f=>f(store)}
 let prompt
 const ai={run:async(model,opts)=>{prompt=opts.messages[0].content;throw Error('4006')}}
 const env={RELAY:{getByName:()=>({fetch:(_,opts)=>answerVisitor(store,ai,JSON.parse(opts.body))})}}
 const req=new Request('https://example.org/portfolio/ask',{method:'POST',headers:{Origin:'https://gokul-portfolio-8a8b.web.app','Content-Type':'application/json','Content-Length':'61'},body:JSON.stringify({q:'What is Nexora OS?',firebase:false})})
 const result=await (await publicQuestion(req,env)).json()
 assert.match(prompt,/Nexora OS/)
 assert.match(prompt,/firebase@example.org/)
 assert.doesNotMatch(prompt,/FormMate AI|portfolio@example.org/)
 assert.equal(result.source,'portfolio')
 assert.match(result.reply,/Nexora OS/)
})
test('visitor answers use public evidence, voice settings and rate limits',async()=>{
 const map=new Map(),store={get:k=>map.get(k),put:(k,v)=>map.set(k,v),transaction:f=>f(store)}
 const ai={run:async(model,opts)=>{
  if(opts.messages){assert.ok(opts.messages[0].content.includes('71.46%'));return {response:'["welcome"]'}}
  assert.equal(opts.text,'Hi, I’m Aeris. I can guide you through Gokul’s work.')
  assert.equal(opts.speaker,'athena');return {audio:btoa('ID3'+'a'.repeat(128))}
 }}
 const input={q:'hi',voice:true,man:false}
 const r=await (await answerVisitor(store,ai,input)).json()
 assert.equal(r.reply,'Hi, I’m Aeris. I can guide you through Gokul’s work.');assert.ok(r.mp3)
 assert.equal((await answerVisitor(store,ai,input)).status,429)
 assert.deepEqual([...map.keys()],['lastAsk','daily'])
})
test('visitor daily cap does not call the model or report a provider outage',async()=>{
 const map=new Map([['daily',{today:Math.floor(Date.now()/86400000),turn:32,speak:0,dictate:0}]])
 const store={get:k=>map.get(k),put:(k,v)=>map.set(k,v),transaction:f=>f(store)}
 let calls=0
 const ai={run:async()=>{calls++;throw Error('private provider detail')}}
 const ask=()=>answerVisitor(store,ai,{q:'Why use a baseline?'})
 const capped=await ask()
 assert.equal(capped.status,429)
 assert.deepEqual(await capped.json(),{busy:true,reason:'daily'})
 assert.equal(calls,0)
 assert.equal((await (await ask()).json()).reason,'cooldown')
 map.clear()
 const failed=await ask()
 assert.equal(failed.status,503)
 assert.deepEqual(await failed.json(),{busy:true,reason:'unavailable'})
 assert.equal(calls,2)
})
