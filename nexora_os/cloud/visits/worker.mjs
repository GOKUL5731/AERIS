import {DurableObject} from 'cloudflare:workers'
const origins=new Map([
 ['http://gokul-portfolio-2026.s3-website.eu-north-1.amazonaws.com','aws'],
 ['https://gokul-portfolio-2026.s3.eu-north-1.amazonaws.com','aws'],
 ['https://gokul-portfolio-8a8b.web.app','firebase'],
 ['https://gokul-portfolio-8a8b.firebaseapp.com','firebase']
])
const day=86400000
const date=t=>new Date(t+19800000).toISOString().slice(0,10)
export class VisitTotals extends DurableObject {
 constructor(ctx,env){
  super(ctx,env)
  this.sql=ctx.storage.sql
  this.sql.exec('CREATE TABLE IF NOT EXISTS totals (d TEXT,site TEXT,event TEXT,n INTEGER, PRIMARY KEY(d,site,event))')
 }
 async fetch(req){
  const [,site,event]=new URL(req.url).pathname.split('/')
  if(site==='report'){
   let mobile=null
   try{mobile=await this.env.ALERTS.visit(null)}catch{}
   return Response.json({...this.report(),mobile},{headers:{'Cache-Control':'no-store'}})
  }
  await this.count(site,event)
  if(event==='view'&&this.env.ALERTS){
   this.ctx.waitUntil(this.env.ALERTS.visit(site).catch(()=>console.warn('Portfolio push unavailable')))
  }
  return new Response(null,{status:204})
 }
 async count(site,event){
  const now=Date.now()
  this.sql.exec('INSERT INTO totals VALUES (?,?,?,1) ON CONFLICT(d,site,event) DO UPDATE SET n=n+1',date(now),site,event)
  if(await this.ctx.storage.getAlarm()===null)await this.ctx.storage.setAlarm(now+day)
 }
 async alarm(){
  this.sql.exec('DELETE FROM totals WHERE d<?',date(Date.now()-29*day))
  if(this.sql.exec('SELECT 1 FROM totals LIMIT 1').toArray().length)await this.ctx.storage.setAlarm(Date.now()+day)
 }
 report(){
  const now=Date.now()
  return {today:date(now),rows:this.sql.exec('SELECT * FROM totals WHERE d>=? ORDER BY d DESC',date(now-29*day)).toArray()}
 }
}
export default {
 async fetch(req,env){
  const u=new URL(req.url)
  const site=origins.get(req.headers.get('Origin'))
  const event=/^\/count\/(view|guide|contact|end)$/.exec(u.pathname)?.[1]
  const empty=status=>new Response(null,{status,headers:{'Cache-Control':'no-store'}})
  if(u.search)return empty(400)
  if(event&&site&&req.method==='POST'){
   if(req.headers.get('DNT')!=='1'&&req.headers.get('Sec-GPC')!=='1')
    return env.COUNTS.getByName('portfolio').fetch('https://internal/'+site+'/'+event)
   return empty(204)
  }
  if(u.pathname==='/report'&&req.method==='GET'&&env.REPORT_HASH){
   const auth=req.headers.get('Authorization')||''
   if(!/^Bearer [a-f0-9]{64}$/.test(auth))return empty(401)
   const digest=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(auth.slice(7)))
   const expected=Uint8Array.from(env.REPORT_HASH.match(/../g),h=>parseInt(h,16))
   if(!crypto.subtle.timingSafeEqual(digest,expected))return empty(403)
   return env.COUNTS.getByName('portfolio').fetch('https://internal/report')
  }
  return empty(404)
 }
}



