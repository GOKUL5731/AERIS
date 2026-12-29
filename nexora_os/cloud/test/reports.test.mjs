import {test} from 'node:test'
import assert from 'node:assert/strict'
import {reports,dispatchReports,acknowledgeReport} from '../companion/reports.js'
import {syncDevices} from '../companion/cloud-mode.js'
const owner='a'.repeat(64),other='b'.repeat(64),now=Date.now()
const make=()=>({action:'save',id:now+'-'+crypto.randomUUID().replaceAll('-',''),text:'Test file · நேரம்'})
function setup(){
 const map=new Map([['paired',{[owner]:now+86400000,[other]:now+86400000}]])
 const packets=[]
 const socket={readyState:1,deserializeAttachment:()=>({reports:true,devices:[owner]}),send:msg=>packets.push(JSON.parse(msg))}
 const db={transaction:fn=>fn(db),list:({prefix})=>new Map([...map].filter(([k])=>k.startsWith(prefix))),
   get:k=>structuredClone(map.get(k)),put:(k,v)=>map.set(k,structuredClone(v)),delete:k=>map.delete(k),
   getAlarm:()=>db.alarm,setAlarm:value=>db.alarm=value}
 return {db,socket,packets}
}
test('offline save, two reconnects, stale receipt, verified bytes, no text after acknowledgment',async()=>{
 const {db,socket,packets}=setup(),job=make()
 const before=await reports(db,owner,job)
 assert.equal(before.reports[0].status,'queued')
 assert.equal((await reports(db,owner,job)).reports.length,1)
 assert.equal((await reports(db,owner,{...job,text:'changed'})).error,409)
 assert.equal((await reports(db,other,{action:'list'})).reports.length,0)
 await dispatchReports(db,null,now)
 assert.equal(packets.length,0)
 await dispatchReports(db,socket,now)
 await dispatchReports(db,socket,now+50)
 assert.equal(packets.length,1)
 await dispatchReports(db,socket,now+61000)
 assert.equal(packets.length,2)
 const proof={status:'saved',verification:{verified:true,file:'Aeris-'+job.id+'.txt',digest:packets[0].digest,bytes:Buffer.byteLength(job.text)}}
 assert.equal(await acknowledgeReport(db,{...packets[0],body:proof}),false)
 assert.equal(await acknowledgeReport(db,{...packets[1],body:proof}),true)
 await dispatchReports(db,socket,now+123000)
 assert.equal(packets.length,2)
 assert.equal((await reports(db,owner,job)).reports[0].status,'saved')
 assert.equal(db.get('reports:'+owner)[0].text,undefined)
})
test('cancel before delivery, expire, revoke and reject false success',async()=>{
 const {db,socket,packets}=setup(),job=make()
 await reports(db,owner,job)
 assert.equal((await reports(db,owner,{...job,action:'cancel'})).reports[0].status,'cancelled')
 await dispatchReports(db,socket)
 assert.equal(packets.length,0)
 const job2=make()
 await reports(db,owner,job2)
 await dispatchReports(db,socket)
 assert.equal((await reports(db,owner,{...job2,action:'cancel'})).error,409)
 await acknowledgeReport(db,{...packets[0],body:{status:'saved',verification:{verified:true}}})
 assert.equal((await reports(db,owner,job2)).reports[0].status,'unconfirmed')
 await reports(db,owner,make())
 await syncDevices(db,{[other]:now+86400000})
 assert.equal(db.get('reports:'+owner),undefined)
 assert.equal((await reports(db,owner,make())).error,401)
 await reports(db,other,make())
 await dispatchReports(db,null,now+86400001)
 assert.equal(db.get('reports:'+other),undefined)
})

test('office exports wait for version two, reject format changes and require output evidence',async()=>{
 const {db,socket,packets}=setup()
 const job={...make(),format:'xlsx'}
 assert.equal((await reports(db,owner,{...job,format:'xlsm'})).error,422)
 await reports(db,owner,job)
 assert.equal((await reports(db,owner,{...job,format:'docx'})).error,409)
 await dispatchReports(db,socket)
 assert.equal(packets.length,0)
 socket.deserializeAttachment=()=>({reports:true,devices:[owner],office:true})
 await dispatchReports(db,socket)
 assert.equal(packets.length,1)
 assert.equal(packets[0].format,'xlsx')
 const body={status:'saved',verification:{verified:true,file:'Aeris-'+job.id+'.xlsx',digest:packets[0].digest,bytes:Buffer.byteLength(job.text)}}
 await acknowledgeReport(db,{...packets[0],body})
 assert.equal((await reports(db,owner,{action:'list'})).reports[0].status,'unconfirmed')
})

test('PDF stays queued for older Windows versions and needs output proof',async()=>{
 const {db,socket,packets}=setup()
 const job={...make(),format:'pdf'}
 assert.equal((await reports(db,owner,job)).reports[0].status,'queued')
 socket.deserializeAttachment=()=>({reports:true,devices:[owner],office:true})
 await dispatchReports(db,socket)
 assert.equal(packets.length,0)
 socket.deserializeAttachment=()=>({reports:true,devices:[owner],office:true,pdf:true})
 await dispatchReports(db,socket)
 assert.equal(packets.length,1)
 assert.equal(packets[0].format,'pdf')
 const body={status:'saved',verification:{verified:true,file:'Aeris-'+job.id+'.pdf',digest:packets[0].digest,
   bytes:Buffer.byteLength(job.text),output_bytes:14890,output_digest:'c'.repeat(64)}}
 await acknowledgeReport(db,{...packets[0],body})
 const row=(await reports(db,owner,{action:'list'})).reports[0]
 assert.equal(row.status,'saved')
 assert.equal(row.outputBytes,14890)
 assert.equal(db.get('reports:'+owner)[0].text,undefined)
})
