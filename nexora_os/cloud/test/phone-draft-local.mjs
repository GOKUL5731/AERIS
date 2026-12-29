import {runCloud} from '../companion/cloud-mode.js'
import assert from 'node:assert/strict'

const map=new Map()
const db={get:k=>map.get(k),put:(k,v)=>map.set(k,v),transaction:fn=>fn(db)}
const ai={run:async(_,input)=>{
  const response=await fetch('http://127.0.0.1:11434/api/chat',{method:'POST',body:JSON.stringify({
    model:'granite4:micro',messages:input.messages,stream:false,options:{temperature:0,num_predict:input.max_tokens}
  })})
  assert.ok(response.ok)
  return (await response.json()).message.content
}}
const result=await runCloud(db,ai,'demo','turn',{text:process.argv[2]})
assert.equal(result.pdfDraft,true,result.reply)
console.log(JSON.stringify(result))
