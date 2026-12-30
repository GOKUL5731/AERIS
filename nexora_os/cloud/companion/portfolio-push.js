import {notify,clearPortfolio,sameSubscription,siteAcceptances} from './reminders.js'

// Only an explicit opt-in on a currently paired phone can receive alerts.
// Do not transfer subscription details outside this durable object.
export async function portfolioPush(storage,site,now=Date.now(),send=notify){
 if(![null,'aws','firebase'].includes(site))throw Error('Invalid site')
 const paired=await storage.get('paired')||{}
 const result={subscribed:0,enabled:0,accepted:0}
 const sent=new Map()
 for(const [owner,expires] of Object.entries(paired)){
  if(!(expires>now))continue
  const key='reminders:'+owner
  const sub=await storage.transaction(async txn=>{
   const row=await txn.get(key)
   if(!row?.subscription)return
   if(!((await txn.get('paired'))?.[owner]>now))return
   if(!row.portfolio||!site)return {enabled:!!row.portfolio,accepted:row.lastAccepted}
   // Coalesce refresh bursts per site without dropping any page counts.
   if(row.visitSent?.[site]!=null&&now-row.visitSent[site]<30000)return {enabled:true}
   row.visitSent={...row.visitSent,[site]:now}
   await txn.put(key,row)
   return {enabled:true,target:row.subscription}
  })
  if(!sub)continue
  result.subscribed++
  if(sub.enabled)result.enabled++
  if(!site&&sub.enabled&&sub.accepted?.at>(result.lastAccepted?.at||0))result.lastAccepted=sub.accepted
  if(!sub.target)continue
  let status=sent.get(sub.target.endpoint)
  if(status===undefined){
   try{status=await send(storage,sub.target,'portfolio-'+site)}catch{status=0}
   sent.set(sub.target.endpoint,status)
   if(status>=200&&status<300)result.accepted++
  }
  await storage.transaction(async txn=>{
   const row=await txn.get(key)
   if(!row?.portfolio||!sameSubscription(row.subscription,sub.target)||row.visitSent?.[site]!==now)return
   if(status>=200&&status<300){
    row.acceptedBySite={...siteAcceptances(row),[site]:now}
    if(!row.lastAccepted||row.lastAccepted.at<=now)row.lastAccepted={site,at:now}
   }else{
    delete row.visitSent[site]
    if(status===404||status===410){delete row.subscription;clearPortfolio(row)}
   }
   await txn.put(key,row)
  })
 }
 return result
}
