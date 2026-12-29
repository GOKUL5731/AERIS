// Local companion test. Simulate a previously registered phone and disconnected Windows.
const {Miniflare}=require('miniflare')
const {build}=require('esbuild')
const {createHash,randomBytes}=require('node:crypto')
const http=require('node:http')
const fs=require('node:fs')
const path=require('node:path')
async function main(){
 const {outputFiles}=await build({entryPoints:[path.resolve(__dirname,'../companion/worker.js')],
   format:'esm',bundle:true,platform:'browser',write:false,loader:{'.html':'text'},external:['cloudflare:workers']})
 const connector=randomBytes(30).toString('hex'),ticket=randomBytes(32).toString('base64url')
 const owner=createHash('sha256').update(ticket).digest('hex')
 const mf=new Miniflare({workers:[{config:{manifest:{mainModule:'worker.js',modules:{'worker.js':{type:'esm',contents:outputFiles[0].text}}},
   name:'aeris',compatibilityDate:'2026-04-01',
   env:{CONNECTOR:{type:'text',value:connector},RELAY:{type:'durable-object',worker:'aeris',exportName:'Relay'}},
   exports:{Relay:{type:'durable-object',storage:'sqlite'}}}}]})
 const base='https://example.test'
 const auth=await mf.dispatchFetch(base+'/connect',{headers:{Upgrade:'websocket',Authorization:'Bearer '+connector,
       'X-Pair':'a'.repeat(64),'X-Devices':owner,'X-Device-Expires':String(Math.floor(Date.now()/1000)+7*86400),'X-Device-Version':'1','X-Report-Version':'2'}})
 auth.webSocket.accept()
 auth.webSocket.close(1000)
 const server=http.createServer(async(req,res)=>{
   try{
   const route=new URL(req.url,base).pathname
   if(route==='/aeris-48.png'){res.statusCode=204;return res.end()}
   if(route==='/reminder-worker.js'||route==='/recorder.js'){
     res.setHeader('Content-Type','text/javascript')
     return res.end(fs.readFileSync(path.resolve(__dirname,'../companion'+route)))
   }
   if(!['/','/session','/turn','/monitor','/cloud/turn','/cloud/briefings','/cloud/reminders','/cloud/reports'].includes(route)){res.statusCode=404;return res.end()}
   const raw=[]
   for await(const chunk of req)raw.push(chunk)
   const response=await mf.dispatchFetch(base+route,{method:req.method,headers:{Origin:base,Cookie:'__Host-aeris='+ticket,
     'Content-Type':'application/json',...(raw.length?{'Content-Length':String(Buffer.concat(raw).length)}:{})},body:raw.length?Buffer.concat(raw):undefined})
   res.writeHead(response.status,Object.fromEntries(response.headers))
   res.end(Buffer.from(await response.arrayBuffer()))
   }catch(error){console.error(error);if(!res.headersSent)res.writeHead(502);res.end()}
 })
 server.listen(0,'127.0.0.1',()=>console.log('http://127.0.0.1:'+server.address().port))
 // Local test process only. Send a queued packet to the Python test over stdio.
 let testSocket
 const lines=require('node:readline').createInterface({input:process.stdin})
 lines.on('line',async line=>{
   if(line==='connect'){
     const connected=await mf.dispatchFetch(base+'/connect',{headers:{Upgrade:'websocket',Authorization:'Bearer '+connector,
       'X-Pair':'a'.repeat(64),'X-Devices':owner,'X-Device-Expires':String(Math.floor(Date.now()/1000)+7*86400),'X-Device-Version':'1','X-Report-Version':'2'}})
     testSocket=connected.webSocket
     testSocket.addEventListener('message',e=>console.log(e.data))
     testSocket.accept()
   }else if(testSocket)testSocket.send(line)
 })
 process.stdin.resume()
 process.stdin.on('end',async()=>{server.close();await mf.dispose();process.exit(0)})
}
main().catch(e=>{console.error(e);process.exit(1)})

