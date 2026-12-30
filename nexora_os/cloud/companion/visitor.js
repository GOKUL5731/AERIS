import {generateText,runCloud} from './cloud-mode.js'
import {evidenceFor} from './visitor-evidence.js'

const site='https://gokul-portfolio-2026.s3.eu-north-1.amazonaws.com'
const firebaseSites=new Set(['https://gokul-portfolio-8a8b.web.app','https://gokul-portfolio-8a8b.firebaseapp.com'])
const sites=new Set([site,'http://gokul-portfolio-2026.s3-website.eu-north-1.amazonaws.com',...firebaseSites])
export async function publicQuestion(req,env){
 const origin=req.headers.get('Origin')
 if(!sites.has(origin))return new Response(null,{status:403})
 const cors={'Access-Control-Allow-Origin':origin,'Access-Control-Allow-Methods':'POST','Access-Control-Allow-Headers':'Content-Type','Cache-Control':'no-store','Vary':'Origin'}
 if(req.method==='OPTIONS')return new Response(null,{status:204,headers:cors})
 const len=Number(req.headers.get('content-length'))
 if(req.method!=='POST'||!len||len>4096||!req.headers.get('content-type')?.startsWith('application/json'))return new Response(null,{status:400,headers:cors})
 const b=await req.json().catch(()=>null)
 const q=typeof b?.q==='string'?b.q.trim():''
 if(!q||q.length>180)return new Response(null,{status:422,headers:cors})
 const last=typeof b.last==='string'?b.last.slice(0,540):''
 const fields={q,last,voice:b.voice===true,man:b.man!==false}
 if(firebaseSites.has(origin))fields.firebase=true
 const res=await env.RELAY.getByName('portfolio-conversation-v1').fetch('https://portfolio.internal/ask-portfolio',{method:'POST',body:JSON.stringify(fields)})
 return new Response(res.body,{status:res.status,headers:{...cors,'Content-Type':'application/json'}})
}
async function groqReply(store,key,messages){
 if(!key)return {}
 const allowed=await store.transaction(async tx=>{
  const day=Math.floor(Date.now()/86400000)
  const prior=await tx.get('groqUsage')
  const count=prior?.day===day?prior.count:0
  if(count>=32)return false
  await tx.put('groqUsage',{day,count:count+1})
  return true
 })
 if(!allowed)return {status:'limit'}
 const controller=new AbortController()
 const timeout=setTimeout(()=>controller.abort(),5500)
 try{
  const response=await fetch('https://api.groq.com/openai/v1/chat/completions',{
   method:'POST',redirect:'manual',signal:controller.signal,
   headers:{Authorization:'Bearer '+key,'Content-Type':'application/json','User-Agent':'AerisPortfolio/1.0'},
   body:JSON.stringify({model:'openai/gpt-oss-20b',messages,temperature:0.2,reasoning_effort:'low',max_completion_tokens:400})
  })
  if(!response.ok)return {status:response.status}
  const choice=(await response.json()).choices?.[0]
  const text=choice?.message?.content
  if(choice?.finish_reason==='stop'&&typeof text==='string'&&text.trim())return {text:text.trim()}
  return {status:'incomplete'}
 }catch{return {status:controller.signal.aborted?'timeout':'unavailable'}}
 finally{clearTimeout(timeout)}
}
export async function answerVisitor(store,ai,{q,last,voice,man,firebase},groqKey){
 // This storage contains quota counters only. No pairing, remote actions, or identity state.
 const reserve=await store.transaction(async tx=>{
  const now=Date.now(),prior=await tx.get('lastAsk')||0
  if(now-prior<2500)return false
  await tx.put('lastAsk',now);return true
 })
 if(!reserve)return Response.json({busy:true,reason:'cooldown'},{status:429})
 const evidence=evidenceFor(q,last,firebase)
 const messages=[{role:'system',content:evidence.prompt}]
 if(last)messages.push({role:'user',content:'Earlier visitor question and answer for context only: '+last})
 messages.push({role:'user',content:q})
 const result=await generateText(store,ai,messages,true)
 let reply=evidence.render(result.reply)
 let source='cloudflare'
 if(!reply){
  const backup=await groqReply(store,groqKey,messages)
  reply=evidence.render(backup.text)
  source='groq'
  if(!reply){
   const reason=result.limit==='daily'?'daily':result.error===429?'rate':'unavailable'
   const saved=evidence.local()
   if(saved)return Response.json({source:'portfolio',reason,backupStatus:backup.status,reply:'From the portfolio · '+saved})
   return Response.json({busy:true,reason},{status:result.error===429?429:503})
  }
 }
 const audio=voice&&source==='cloudflare'&&reply.length<=480?await runCloud(store,ai,null,'speak',{text:reply,person:man?'man':'woman'}):null
 return Response.json({source,reply,mp3:audio?.mp3})
}
