// Explicit manual check only. No access to live Aeris data or desktop bindings.
import {getPlatformProxy} from 'wrangler'
import {mkdtempSync,writeFileSync,unlinkSync,rmdirSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {chatOutput,checkedResult} from '../companion/cloud-mode.js'
const dir=mkdtempSync(join(tmpdir(),'aeris-ai-check-'))
const configPath=join(dir,'wrangler.json')
const model='@cf/mistralai/mistral-small-3.1-24b-instruct'
writeFileSync(configPath,JSON.stringify({name:'aeris-ai-check',compatibility_date:'2026-04-01',ai:{binding:'AI',remote:true}}))
let proxy
try{
 proxy=await getPlatformProxy({configPath,remoteBindings:true,persist:false})
 const result=await proxy.env.AI.run(model,{messages:[{role:'user',content:'Name the capital of France in one word.'}],max_tokens:32,stream:false})
 const reply=await chatOutput(checkedResult(result))
 console.log({model,format:Object.keys(result||{}).slice(0,6),passed:/Paris/i.test(reply||'')})
 if(!/Paris/i.test(reply||''))process.exitCode=1
}catch(err){
 console.log({type:err.name,status:err.status,code:err.code,message:String(err.message).replace(/https?:\S+|[\w-]{30,}/g,'…').slice(0,240)})
 process.exitCode=1
}finally{
 await proxy?.dispose()
 unlinkSync(configPath)
 try{rmdirSync(dir)}catch{}
}
