import {test} from 'node:test'
import assert from 'node:assert/strict'
import {build} from 'esbuild'
import {Miniflare} from 'miniflare'
import {createHash,randomBytes} from 'node:crypto'
import {spawnSync} from 'node:child_process'
import {existsSync} from 'node:fs'
import {once} from 'node:events'
import {fileURLToPath} from 'node:url'

test('paired relay accepts an offline request and checks Windows evidence on reconnect',{timeout:30000},async()=>{
 const {outputFiles}=await build({entryPoints:[fileURLToPath(new URL('../companion/worker.js',import.meta.url))],format:'esm',bundle:true,
   platform:'browser',write:false,loader:{'.html':'text'},external:['cloudflare:workers']})
 const connector=randomBytes(30).toString('hex'),ticket=randomBytes(32).toString('base64url')
 const owner=createHash('sha256').update(ticket).digest('hex')
 const mf=new Miniflare({workers:[{config:{manifest:{mainModule:'worker.js',modules:{'worker.js':{type:'esm',contents:outputFiles[0].text}}},
   name:'aeris',compatibilityDate:'2026-04-01',
    env:{CONNECTOR:{type:'text',value:connector},RELAY:{type:'durable-object',worker:'aeris',exportName:'Relay'}},
    exports:{Relay:{type:'durable-object',storage:'sqlite'}}}}]})
 const url='https://example.com'
 const call=(path,data,token=ticket)=>mf.dispatchFetch(url+path,{method:'POST',headers:{'Content-Length':String(Buffer.byteLength(JSON.stringify(data))),Cookie:'__Host-aeris='+token,Origin:url,'Content-Type':'application/json'},body:JSON.stringify(data)})
 async function connect(){
   const res=await mf.dispatchFetch(url+'/connect',{headers:{Upgrade:'websocket',Authorization:'Bearer '+connector,
       'X-Pair':'a'.repeat(64),'X-Devices':owner,'X-Device-Version':'1','X-Report-Version':'1'}})
   assert.equal(res.status,101)
   return res.webSocket
 }
 try{
   assert.equal((await call('/desktop/image',{prompt:'Test'})).status,403)
   const imageRequest=body=>mf.dispatchFetch(url+'/desktop/image',{method:'POST',headers:{Authorization:'Bearer '+connector,'Content-Length':String(body.length)},body})
   assert.equal((await imageRequest('{}')).status,400)
   assert.equal((await imageRequest('a'.repeat(4097))).status,413)
   const first=await connect()
   first.accept()
   first.close(1000)
   await new Promise(resolve=>setTimeout(resolve,120))
   assert.equal((await call('/cloud/reports',{action:'list'},'b'.repeat(43))).status,401)
   assert.equal((await call('/cloud/reminders',{action:'key'},'b'.repeat(43))).status,401)
   const push=await (await call('/cloud/reminders',{action:'key'})).json()
   assert.equal(push.publicKey?.length,87)
   assert.equal(push.privateKey,undefined)
   const reminder={action:'add',requestId:Date.now()+'-'+crypto.randomUUID(),title:'Test offline',due:Date.now()+800}
   assert.equal((await call('/cloud/reminders',reminder)).status,200)
   const repeat=await (await call('/cloud/reminders',reminder)).json()
   assert.equal(repeat.duplicate,true)
   let alarm
   for(let n=0;n<30;n++){
     await new Promise(resolve=>setTimeout(resolve,150))
     alarm=await (await call('/cloud/reminders',{action:'list'})).json()
     if(alarm.items[0].status==='due')break
   }
   assert.equal(alarm.items[0].status,'due')
   const data={action:'save',id:Date.now()+'-'+randomBytes(16).toString('hex'),text:'Example'}
   const saved=await call('/cloud/reports',data)
   assert.equal(saved.status,200)
   assert.equal((await saved.json()).reports[0].status,'queued')
   assert.equal((await (await call('/session',{})).json()).cloud,true)
   const offlineTurn=await call('/turn',{text:'test offline'})
   assert.equal(offlineTurn.status,503)
   assert.equal(offlineTurn.headers.get('X-Aeris-Dispatch'),'not-sent')
   const ws=await connect()
   const next=once(ws,'message',{signal:AbortSignal.timeout(5000)})
   ws.accept()
   const msg=JSON.parse((await next)[0].data)
   assert.equal(msg.id,data.id)
   assert.equal(msg.text,data.text)
   const root=fileURLToPath(new URL('../../',import.meta.url))
   const python=root+'venv/Scripts/python.exe'
   const result=spawnSync(existsSync(python)?python:'python',['-c',`
import json, sys, tempfile
from pathlib import Path
from aeris_reports import deliver
job=json.load(sys.stdin)
with tempfile.TemporaryDirectory() as scratch:
    root=Path(scratch)
    def run():
        return deliver(job,root,root/'journal.sqlite',lambda key:key==sys.argv[1],lambda:None)
    first=run()
    assert run()==first
    files=list((root/'Aeris Reports').iterdir())
    assert len(files)==1 and files[0].read_bytes()==job['text'].encode()
    print(json.dumps(first))
`,owner],{cwd:root,input:JSON.stringify(msg),encoding:'utf8',timeout:10000})
   assert.equal(result.status,0,result.stderr)
   ws.send(JSON.stringify({op:'report-result',owner,id:msg.id,claim:msg.claim,body:JSON.parse(result.stdout)}))
   let row
   for(let i=0;i<15;i++){
     row=(await (await call('/cloud/reports',{action:'list'})).json()).reports[0]
     if(row.status==='saved')break
     await new Promise(resolve=>setTimeout(resolve,100))
   }
   assert.equal(row.status,'saved')
   assert.equal(row.text,undefined)
   assert.equal((await call('/table',{text:'Count rows'},'b'.repeat(43))).status,401)
   assert.equal((await call('/table',{text:'x'.repeat(501)})).status,422)
   const asked=once(ws,'message',{signal:AbortSignal.timeout(5000)})
   const table=call('/table',{text:'Count rows',path:'ignored',owner:'ignored'})
   const query=JSON.parse((await asked)[0].data)
   assert.equal(query.op,'table')
   assert.equal(query.device,ticket)
   assert.deepEqual(JSON.parse(query.body),{text:'Count rows'})
   ws.send(JSON.stringify({id:query.id,status:200,body:{reply:'3 rows'}}))
   assert.equal((await (await table).json()).reply,'3 rows')
   const screen={id:'1'.repeat(32),action:'frame'}
   assert.equal((await call('/screen',screen,'x'.repeat(43))).status,401)
   assert.equal((await call('/screen',{...screen,action:'click'})).status,422)
   const incoming=once(ws,'message',{signal:AbortSignal.timeout(5000)})
   const frame=call('/screen',{...screen,untrusted:'discard'})
   const request=JSON.parse((await incoming)[0].data)
   assert.equal(request.op,'screen')
   assert.equal(request.device,ticket)
   assert.deepEqual(JSON.parse(request.body),screen)
   const image={state:'live',jpeg:'a'.repeat(180000)}
   ws.send(JSON.stringify({id:request.id,status:200,body:image}))
   const response=await frame
   assert.match(response.headers.get('cache-control'),/no-store/)
   assert.deepEqual(await response.json(),image)
   const dispatched=once(ws,'message',{signal:AbortSignal.timeout(5000)})
   const pending=call('/turn',{text:'test connected'})
   const job=JSON.parse((await dispatched)[0].data)
   assert.equal(job.op,'turn')
   ws.send(JSON.stringify({id:job.id,status:503,body:{detail:'PC offline. Use Cloud mode or reconnect Windows.',notSent:true}}))
   const failure=await pending
   assert.equal(failure.status,503)
   assert.equal(failure.headers.get('X-Aeris-Dispatch'),null)
   ws.close(1000)
 }finally{await mf.dispose()}
})

