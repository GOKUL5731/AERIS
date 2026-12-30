import {Miniflare, Log, LogLevel} from 'miniflare'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
const key='a'.repeat(64)
import {readFileSync} from 'node:fs'
const mf=new Miniflare({log:new Log(LogLevel.ERROR),workers:[{config:{manifest:{mainModule:'worker.js',modules:{'worker.js':{type:'esm',contents:readFileSync('visits/worker.mjs','utf8')}}},
 name:'visits',compatibilityDate:'2026-04-01',
 env:{REPORT_HASH:{type:'text',value:createHash('sha256').update(key).digest('hex')},COUNTS:{type:'durable-object',worker:'visits',exportName:'VisitTotals'}},
 exports:{VisitTotals:{type:'durable-object',storage:'sqlite'}}}}]})
try{
 const get=(path,opts)=>mf.dispatchFetch('https://test.local/'+path,opts)
 const post=(event,origin='https://gokul-portfolio-8a8b.web.app',headers={})=>get('count/'+event,{method:'POST',headers:{origin,'Content-Length':'0',...headers}})
 assert.equal((await get('report')).status,401)
 assert.equal((await get('report',{headers:{Authorization:'Bearer '+'b'.repeat(64)}})).status,403)
 assert.equal((await post('view','https://example.org')).status,404)
 assert.equal((await post('private')).status,404)
 const website='http://gokul-portfolio-2026.s3-website.eu-north-1.amazonaws.com'
 assert.equal((await post('view',website+'.example.org')).status,404)
 assert.equal((await post('view',website,{'Sec-GPC':'1'})).status,204)
 assert.equal((await post('view',website,{DNT:'1'})).status,204)
 for(const event of ['view','contact','guide','end']){
  assert.equal((await post(event,website)).status,204,event)
 }
 await post('view',undefined,{DNT:'1'})
 const batch=await Promise.all(Array.from({length:10},()=>post('view')))
 console.log(batch[0].status,(await batch[0].text()).slice(0,300));assert(batch.every(x=>x.status===204))
 await post('end','https://gokul-portfolio-2026.s3.eu-north-1.amazonaws.com')
 const report=await get('report',{headers:{Authorization:'Bearer '+key}})
 const {rows}=await report.json()
 assert.equal(rows.length,5)
 assert.equal(rows.find(r=>r.site==='firebase').n,10)
 assert.deepEqual(Object.fromEntries(rows.filter(r=>r.site==='aws').map(r=>[r.event,r.n])),{view:1,contact:1,guide:1,end:2})
 console.log('Counter checks passed')
}finally{await mf.dispose()}





