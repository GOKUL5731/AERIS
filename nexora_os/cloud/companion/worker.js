import {publicQuestion,answerVisitor} from './visitor.js'
import {tourAudio,tourKey} from './portfolio.js'
import {briefingTurn} from './briefing-turn.js'
import {briefings, dispatchBriefings} from './briefings.js'
import {reminders, dispatchReminders} from './reminders.js'
import {reports, dispatchReports, acknowledgeReport} from './reports.js'
import {registrations, syncDevices, runCloud, checkedResult, throttled, allocationSpent} from './cloud-mode.js'
import media from './media.html'
import panel from './panel.html'
import template from './mobile.html'
import renderer from './renderer.generated.html'
import { DurableObject, WorkerEntrypoint } from 'cloudflare:workers'
import {portfolioPush} from './portfolio-push.js'

const page = template.replace('/* EMBER_RENDERER */',()=>renderer).replace('/* DEVICE_PANEL */',()=>panel).replace('/* MEDIA */',()=>media)
const headers = {'Cache-Control':'private, no-store','Referrer-Policy':'no-referrer','X-Frame-Options':'DENY',
  'X-Content-Type-Options':'nosniff','Permissions-Policy':'camera=(self), microphone=(self), geolocation=(), display-capture=(), usb=()'}
const error = (status,detail)=>Response.json({detail},{status,headers})
const digest = value=>crypto.subtle.digest('SHA-256',new TextEncoder().encode(value))
const hex = async value=>Array.from(new Uint8Array(await digest(value)),n=>n.toString(16).padStart(2,'0')).join('')
const deviceOf=req=>(req.headers.get('Cookie')||'').match(/(?:^|;\s*)__Host-aeris=([\w-]{43})(?:;|$)/)?.[1]||''
const cookie=token=>'__Host-aeris='+token+'; Secure; HttpOnly; SameSite=Strict; Path=/; Max-Age='+(token?31536000:0)
const branding=new Set(['/tv-remote.js','/phone-table.js','/reminder-worker.js','/scanner.js','/recorder.js','/apple-touch-icon.png','/aeris-48.png','/aeris-192.png','/aeris-512.png','/manifest.webmanifest'])
const assets=new Set(['/body.js','/aeris-man.glb','/aeris-mira.vrm'])
const operations=new Set(['/cloud/briefings','/cloud/reminders','/cloud/reports','/cloud/turn','/cloud/dictate','/cloud/speak','/pair','/turn','/session','/forget','/monitor','/screen','/table','/devices','/dictate','/speak'])

export default {
  async fetch(req,env) {
    const url = new URL(req.url)
    if(url.protocol!=='https:') return error(403,'HTTPS required')
    if(url.pathname==='/portfolio/ask')return publicQuestion(req,env)
    if(req.method==='GET'&&tourKey(url)){
      // Never forward cookies, visitor input or authorization to the paired desktop.
      return env.RELAY.getByName('portfolio-voice-v1').fetch('https://portfolio.internal'+url.pathname)
    }
    if(url.pathname==='/desktop/image'&&req.method==='POST'){
      if(!env.CONNECTOR || req.headers.has('Origin') || !crypto.subtle.timingSafeEqual(
        await digest(req.headers.get('Authorization')),await digest('Bearer '+env.CONNECTOR)))return error(403,'Denied')
      if(!req.headers.has('Content-Length')||Number(req.headers.get('Content-Length'))>4096)return error(413,'Message too large')
      let prompt
      try{prompt=(await req.json()).prompt}catch{return error(400,'Invalid request')}
      if(typeof prompt!=='string'||!prompt.trim()||prompt.length>1100)return error(400,'Invalid request')
      try{
        const result=checkedResult(await env.AI.run('@cf/black-forest-labs/flux-1-schnell',{prompt,steps:8}))
        if(!result?.image)return error(502,'No image returned')
        return Response.json({image:result.image},{headers})
      }catch(exc){
        if(allocationSpent(exc))return error(429,'Daily cloud AI allowance used. It resets at 00:00 UTC.')
        if(Number(exc?.status)===429)return error(429,throttled().detail)
        return error(503,'Image service unavailable or request declined')
      }
    }
    if(req.method==='GET'&&/^\/assets\/tamil\/(?:voice\.js|ort\.wasm\.bundle\.min\.mjs|ort-wasm-simd-threaded\.wasm|config\.json|credits\.txt|(?:text_encoder0|flow_decoder0|vocoder[012])\.bin)$/.test(url.pathname)){
      const file=await env.ASSETS.fetch(new URL(url.pathname,url.origin))
      const type=url.pathname.endsWith('js')?'text/javascript':url.pathname.endsWith('.wasm')?'application/wasm':url.pathname.endsWith('.txt')?'text/plain; charset=utf-8':url.pathname.endsWith('.json')?'application/json':'application/octet-stream'
      return new Response(file.body,{status:file.status,headers:{'Content-Type':type,'Cache-Control':url.pathname.endsWith('js')?'no-cache':'no-store',
       'X-Content-Type-Options':'nosniff',"Content-Security-Policy":"default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'"}})
    }
    if(req.method==='GET'&&/^\/assets\/call\/(?:vision\.js|vision_wasm_(?:nosimd_)?internal\.(?:js|wasm)|(?:face_landmarker|gesture_recognizer)\.task)$/.test(url.pathname)){
      const file=await env.ASSETS.fetch(new URL(url.pathname,url.origin))
      const type=url.pathname.endsWith('.js')?'text/javascript':url.pathname.endsWith('.wasm')?'application/wasm':'application/octet-stream'
      return new Response(file.body,{status:file.status,headers:{'Content-Type':type,'Cache-Control':'public, max-age=3600',
        'X-Content-Type-Options':'nosniff',"Content-Security-Policy":"default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'"}})
    }
    if(req.method==='GET'&&/^\/assets\/scan\/(?:(?:scan|worker|core|pdf-reader|pdf-worker|chunk-[A-Z0-9]{8})\.js|scan\.css|(?:eng|tam)\.traineddata\.gz)$/.test(url.pathname)){
      const file=await env.ASSETS.fetch(new URL(url.pathname,url.origin))
      const type=url.pathname.endsWith('.js')?'text/javascript':url.pathname.endsWith('.css')?'text/css':'application/octet-stream'
      return new Response(file.body,{status:file.status,headers:{'Content-Type':type,'Cache-Control':'public, max-age=3600','X-Content-Type-Options':'nosniff'}})
    }
    if(['GET','HEAD'].includes(req.method)&&branding.has(url.pathname)){
      const asset=await env.ASSETS.fetch(new URL(url.pathname,url.origin))
      return new Response(req.method==='HEAD'?null:asset.body,{status:asset.status,headers:{
        'Content-Type':url.pathname.endsWith('.js')?'text/javascript':url.pathname.endsWith('.png')?'image/png':'application/manifest+json',
        'Cache-Control':'public, max-age=3600','X-Content-Type-Options':'nosniff'}})
    }
    if(req.method==='GET' && url.pathname==='/'){
      const nonce=crypto.randomUUID()
      return new Response(page.replaceAll('__nonce__',nonce),{headers:{...headers,
        'Content-Type':'text/html; charset=utf-8',
        'Content-Security-Policy':"default-src 'none'; script-src 'nonce-"+nonce+"' 'self'; style-src 'nonce-"+nonce+"' 'self'; style-src-attr 'unsafe-inline'; connect-src 'self' blob: data:; media-src 'self' blob:; worker-src 'self'; manifest-src 'self'; img-src 'self' blob: data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"}})
    }
    if(url.pathname==='/connect' && req.method==='GET' && req.headers.get('Upgrade')==='websocket'){
      if(!env.CONNECTOR || req.headers.has('Origin') || !crypto.subtle.timingSafeEqual(
        await digest(req.headers.get('Authorization')),await digest('Bearer '+env.CONNECTOR))) return error(403,'Denied')
    } else if(assets.has(url.pathname) && req.method==='GET'){
      if(!deviceOf(req))return error(401,'Pair your PC first.')
      const auth=await env.RELAY.getByName('desktop').fetch(req)
      if(!auth.ok)return auth
      const asset=await env.ASSETS.fetch(new URL(url.pathname,url.origin))
      if(!asset.ok)return error(404,'Model unavailable')
      return new Response(asset.body,{headers:{...headers,'Content-Type':url.pathname==='/body.js'?'text/javascript':'model/gltf-binary'}})
    } else if(operations.has(url.pathname) && req.method==='POST'){
      if(req.headers.has('Origin') && req.headers.get('Origin')!==url.origin) return error(403,'Denied')
      const pairing=/^Bearer [\w-]{32}$/.test(req.headers.get('Authorization')||'')
      if(!(pairing&&['/turn','/pair'].includes(url.pathname)) && (url.pathname==='/pair'||!deviceOf(req)))return error(401,'Pair with your PC.')
      if(!req.headers.has('Content-Length') || Number(req.headers.get('Content-Length'))>(url.pathname.endsWith('/dictate')?513000:32768)) return error(413,'Message too large')
    } else return error(404,'Unavailable')
    return env.RELAY.getByName('desktop').fetch(req)
  }
}

// Private service binding only. No public HTTP route can request a push.
export class PortfolioAlerts extends WorkerEntrypoint {
  visit(site){return this.env.RELAY.getByName('desktop').visit(site)}
}
export class Relay extends DurableObject {
  visit(site){return portfolioPush(this.ctx.storage,site)}
  pending = new Map()
  async alarm(){
    try{
      try{await dispatchReminders(this.ctx.storage)}
      finally{await dispatchReports(this.ctx.storage,this.ctx.getWebSockets().find(s=>s.readyState===1))}
    }finally{await dispatchBriefings(this.ctx.storage,this.env.AI)}
  }
  async fetch(req){
    if(req.url==='https://portfolio.internal/ask-portfolio'&&req.method==='POST')return answerVisitor(this.ctx.storage,this.env.AI,await req.json(),this.env.GROQ_API_KEY)
    const publicClip=tourKey(new URL(req.url))
    if(publicClip&&req.method==='GET')return tourAudio(this.ctx.storage,this.env.AI,publicClip)
    const socket = this.ctx.getWebSockets().find(s=>s.readyState===1)
    const path=new URL(req.url).pathname
    if(path==='/connect'){
      const fingerprint=req.headers.get('X-Pair')
      if(!/^[a-f0-9]{64}$/.test(fingerprint||''))return error(400,'Invalid pairing')
      if(socket) socket.close(1000,'Reconnected')
      const devices=(req.headers.get('X-Devices')||'').split(',').filter(v=>/^[a-f0-9]{64}$/.test(v)).slice(0,24)
      await syncDevices(this.ctx.storage,registrations(devices,req.headers.get('X-Device-Expires')||''))
      const [client,server]=Object.values(new WebSocketPair())
      this.ctx.acceptWebSocket(server)
      server.serializeAttachment({fingerprint,expires:Date.now()+3600000,devices,version:req.headers.get('X-Device-Version'),reports:['1','2','3'].includes(req.headers.get('X-Report-Version')),
        office:['2','3'].includes(req.headers.get('X-Report-Version')),pdf:req.headers.get('X-Report-Version')==='3'})
      await dispatchReports(this.ctx.storage,server)
      return new Response(null,{status:101,webSocket:client})
    }
    if(path.startsWith('/cloud/')||(!socket&&(path==='/session'||assets.has(path)))){
      const device=deviceOf(req)
      if(!device)return error(401,'Pair with your PC.')
      const hash=await hex(device)
      const paired=await this.ctx.storage.get('paired')
      if(!(paired?.[hash]>Date.now()))return error(401,'Pair with your PC while it is online.')
      const op=path.startsWith('/cloud/')?path.slice(7):'session'
      let data={}
      if(op!=='session'){
        try{data=await req.json()}catch{return error(422,'Invalid message.')}
      }
      if(op==='briefings'){
        const result=await briefings(this.ctx.storage,hash,data)
        return result.error?error(result.error,result.detail):Response.json(result,{headers})
      }
      if(op==='reminders'){
        const result=await reminders(this.ctx.storage,hash,data)
        return result.error?error(result.error,result.detail):Response.json(result,{headers})
      }
      if(op==='reports'){
        const result=await reports(this.ctx.storage,hash,data)
        if(result.error)return error(result.error,result.detail)
        if(data.action==='save'&&socket)await dispatchReports(this.ctx.storage,socket)
        return Response.json(result,{headers})
      }
      const briefing=op==='turn'?await briefingTurn(this.ctx.storage,hash,data):null
      const result=briefing||await runCloud(this.ctx.storage,this.env.AI,hash,op,data)
      return result.error?error(result.error,result.detail):Response.json(result,{headers})
    }
    // Only the relay can attest that a request never reached Windows.
    // Replies forwarded from a PC never inherit this header.
    if(!socket)return Response.json({detail:'PC offline. Use Cloud mode or reconnect Windows.'},
      {status:503,headers:{...headers,'X-Aeris-Dispatch':'not-sent'}})
    const session=socket.deserializeAttachment()
    const op=assets.has(path)?'session':path.slice(1)
    const key=op==='pair'||op==='turn'?(req.headers.get('Authorization')||'').slice(7):''
    const device=key?'':deviceOf(req)
    if(key){
      if(Date.now()>=session.expires || !crypto.subtle.timingSafeEqual(await digest(key),
        Uint8Array.from(session.fingerprint.match(/../g),x=>parseInt(x,16))))return error(401,'Check the pairing key')
    }else if(!device || !session.devices?.includes(await hex(device)))return error(401,'Pair with your PC.')
    if(op!=='turn'&&session.version!=='1')return error(503,'Restart the Windows app to enable device registration.')
    let body=['turn','devices','dictate','speak','screen','table'].includes(op)?await req.text():''
    if(op==='table'){
      try{
        const {text}=JSON.parse(body)
        if(typeof text!=='string'||!text.trim()||text.length>500)throw Error()
        body=JSON.stringify({text})
      }catch{return error(422,'Ask a table question of up to 500 characters.')}
    }
    if(op==='screen'){
      try{
        const {id,action}=JSON.parse(body)
        if(typeof id!=='string'||!/^[a-f0-9]{32}$/.test(id)||!['start','frame','stop'].includes(action))throw Error()
        body=JSON.stringify({id,action})
      }catch{return error(422,'Invalid window request')}
    }
    if(op==='dictate'){
      try{
        const {pcm,language}=JSON.parse(body)
        if(typeof pcm!=='string'||pcm.length>512000||!/^[a-zA-Z0-9+/]+=*$/.test(pcm)||
          !['auto','tanglish','english'].includes(language))throw Error()
        body=JSON.stringify({pcm,language})
      }catch{return error(422,'Invalid audio payload')}
    }
    const ua=req.headers.get('User-Agent')||''
    const label=(ua.match(/iPhone|iPad|Android|Windows|Macintosh|Linux/)?.[0]||'Device')+' · '+
      (ua.match(/Edg|Firefox|Chrome|Safari/)?.[0]||'Browser')
    if(this.pending.size>=6||([...this.pending.values()].some(j=>j.op===op)&&!['session','devices'].includes(op)))return error(409,'PC busy. Please wait.')
    const id=crypto.randomUUID()
    return new Promise(resolve=>{
      const timer=setTimeout(()=>this.pending.get(id)?.finish(error(504,'No response. Check the PC before retrying.')),85000)
      const finish=result=>{clearTimeout(timer);this.pending.delete(id);resolve(result)}
      this.pending.set(id,{socket,finish,op,device})
      try{socket.send(JSON.stringify({id,key,body,op,device,label}))}catch{finish(error(503,'PC disconnected'))}
    })
  }
  async webSocketMessage(socket,data){
    const packet=JSON.parse(data)
    if(packet.op==='report-result'){
      const session=socket.deserializeAttachment()
      if(session?.reports&&session.devices.includes(packet.owner))await acknowledgeReport(this.ctx.storage,packet)
      return
    }
    const {id,status,body}=packet
    const job=this.pending.get(id)
    if(job?.socket!==socket)return
    if(job.op==='pair'){
      if(status!==200||!/^[\w-]{43}$/.test(body.token)||!/^[a-f0-9]{64}$/.test(body.next))
        return job.finish(error(status===409?409:401,'Registration failed. Check your PC.'))
      const hash=await hex(body.token)
      const state=socket.deserializeAttachment()
      await this.ctx.storage.transaction(async txn=>{
        const paired=await txn.get('paired')||{}
        paired[hash]=Date.now()+365*86400000
        await txn.put('paired',paired)
      })
      state.devices.push(hash)
      state.fingerprint=body.next
      socket.serializeAttachment(state)
      return job.finish(Response.json({paired:true},{headers:{...headers,'Set-Cookie':cookie(body.token)}}))
    }
    if(job.op==='forget'&&status===200){
      const hash=await hex(job.device)
      const state=socket.deserializeAttachment()
      await this.ctx.storage.transaction(async txn=>{
        const paired=await txn.get('paired')||{}
        delete paired[hash]
        await txn.put('paired',paired)
        await txn.delete('tasks:'+hash)
        await txn.delete('reports:'+hash)
        await txn.delete('reminders:'+hash)
        await txn.delete('briefing:'+hash)
      })
      state.devices=state.devices.filter(d=>d!==hash)
      socket.serializeAttachment(state)
      return job.finish(Response.json({removed:true},{headers:{...headers,'Set-Cookie':cookie('')}}))
    }
    job.finish(Response.json(body,{status,headers}))
  }
  webSocketClose(socket,code,reason){
    socket.close(1000)
    for(const job of this.pending.values())if(job.socket===socket)job.finish(error(503,'PC disconnected'))
  }
  webSocketError(socket){this.webSocketClose(socket)}
}
