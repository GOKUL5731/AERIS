import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import vm from 'node:vm'

function phone(){
 const handlers={},shown=[],opened=[]
 const self={
   addEventListener:(name,callback)=>handlers[name]=callback,
   registration:{showNotification:(title,details)=>shown.push({title,...details})},
   clients:{matchAll:async()=>[],openWindow:async url=>opened.push(url)}
 }
 vm.runInNewContext(readFileSync(new URL('../companion/reminder-worker.js',import.meta.url),'utf8'),{self,URL})
 async function dispatch(name,event){
   let job
   handlers[name]({...event,waitUntil:p=>job=p})
   await job
 }
 return {shown,opened,dispatch}
}
for(const [kind,site] of [['portfolio-aws','AWS'],['portfolio-firebase','Firebase']]){
 test('closed phone app displays '+site+' visit and opens the cloud panel',async()=>{
  const {shown,opened,dispatch}=phone()
  await dispatch('push',{data:{text:()=>kind}})
  assert.equal(shown.length,1)
  assert.equal(shown[0].title,'Aeris · Portfolio visit')
  assert.equal(shown[0].body,'Someone opened your '+site+' portfolio.')
  assert.equal(shown[0].tag,kind)
  await dispatch('notificationclick',{notification:{...shown[0],close(){}}})
  assert.deepEqual(opened,['/?reminders=1'])
 })
}
test('reminder, briefing and untrusted content have fixed messages',async()=>{
 const {shown,dispatch}=phone()
 for(const kind of ['reminder','briefing','portfolio-arbitrary details'])await dispatch('push',{data:{text:()=>kind}})
 assert.deepEqual(shown.map(x=>x.tag),['aeris-due','aeris-briefing','aeris-due'])
 assert(!JSON.stringify(shown).includes('arbitrary'))
})
