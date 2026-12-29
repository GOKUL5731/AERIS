// Run explicitly with local Ollama and a synthetic registration.
import assert from 'node:assert/strict'
import {runCloud} from '../companion/cloud-mode.js'
const data=new Map([['paired',{test:Date.now()+600000}],['tasks:test',{tasks:[{id:1,title:'Prepare slides'}]}]])
const db={transaction:fn=>fn(db),get:k=>data.get(k),put:(k,v)=>data.set(k,v)}
const ai={async run(_, {messages}){const result=await fetch("http://127.0.0.1:11434/api/chat",{method:"POST",body:JSON.stringify({model:"granite4:micro",messages,stream:false,options:{temperature:0,num_predict:90}})});const response=(await result.json()).message.content;console.log(response.slice(0,100));return {response}}}
const expected=["today","tomorrow-evening","tomorrow-morning",undefined]
for(const text of ["What have I got on my plate?","Am I tied up tomorrow after 5 pm?","Enakku naalaiku morning edhavadhu work irukka?","What's a good way to plan my day?"]){
const result=await runCloud(db,ai,'test','turn',{text,zone:'Asia/Kolkata'})
assert.equal(result.error,undefined)
assert.equal(result.agenda?.view,expected.shift(),text)
console.log("PASS",text,result.agenda?.view||"advice")}
