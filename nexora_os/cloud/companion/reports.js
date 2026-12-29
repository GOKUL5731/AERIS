// A request owns one immutable payload. Only the paired Windows connector can supply proof.
const day=86400000
const validId=id=>typeof id==='string'&&/^\d{13}-[a-f0-9]{32}$/.test(id)
const prefix='reports:'
const live=(rows,now)=>rows.filter(row=>row.expires>now)
const view=({id,status,bytes,created,updated,file,digest,format='txt',outputBytes,outputDigest})=>
  ({id,status,bytes,created,updated,file,digest,format,outputBytes,outputDigest})
const reject=(error,detail)=>({error,detail})
const name=(id,format='txt')=>'Aeris-'+id+'.'+format

async function schedule(txn,at){
  const alarm=await txn.getAlarm()
  if(!alarm||alarm>at)await txn.setAlarm(at)
}

export async function reports(storage,owner,data,now=Date.now()){
  if(!['list','save','cancel'].includes(data?.action))return reject(422,'Unknown report action.')
  const {action,id,text,format='txt'}=data
  if(!['txt','docx','xlsx','pptx','pdf'].includes(format))return reject(422,'Unsupported report format.')
  let digest,bytes
  if(action!=='list'&&!validId(id))return reject(422,'Invalid report ID.')
  if(action==='save'){
    const age=now-Number(id.slice(0,13))
    if(age < -300000||age>=day)return reject(409,'Request expired. Check the device clock and your saved reports.')
    if(typeof text!=='string'||!text.trim()||text.includes('\x00'))return reject(422,'Choose a text reply.')
    const raw=new TextEncoder().encode(text)
    bytes=raw.length
    if(bytes>8000)return reject(413,'Choose a shorter report, up to 8,000 bytes.')
    digest=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',raw)),x=>x.toString(16).padStart(2,'0')).join('')
  }
  return storage.transaction(async txn=>{
    if(!((await txn.get('paired'))?.[owner]>now))return reject(401,'Browser registration expired.')
    const key=prefix+owner
    const rows=live(await txn.get(key)||[],now)
    const existing=rows.find(r=>r.id===id)
    if(action==='save'){
      if(existing&&(existing.digest!==digest||(existing.format??'txt')!==format))return reject(409,'Report content changed. Start a new save.')
      if(!existing){
        if(rows.length>=10)return reject(429,'This browser has reached its 10 daily report saves.')
        const expires=Number(id.slice(0,13))+day
        rows.unshift({id,text,format,bytes,digest,status:'queued',created:now,updated:now,expires})
        await txn.put(key,rows)
        await schedule(txn,expires)
      }
    }
    if(action==='cancel'){
      if(!existing)return reject(404,'No matching report.')
      if(existing.status!=='queued')return reject(409,'The report has already left the queue. Refresh its status.')
      existing.status='cancelled'
      existing.updated=now
      delete existing.text
      await txn.put(key,rows)
    }
    return {reports:rows.map(view)}
  })
}

export async function dispatchReports(storage,socket,now=Date.now()){
  const session=socket?.readyState===1?socket.deserializeAttachment():null
  const keys=await storage.list({prefix})
  for(const key of keys.keys()){
    const owner=key.slice(prefix.length)
    const packets=await storage.transaction(async txn=>{
      const paired=await txn.get('paired')
      const rows=live(await txn.get(key)||[],now)
      if(!rows.length||!(paired?.[owner]>now)){
        await txn.delete(key)
        return []
      }
      const outgoing=[]
      for(const r of rows){
        const eligible=session?.reports&&session.devices.includes(owner)&&(r.format==='pdf'?session.pdf:((r.format??'txt')==='txt'||session.office))
        if(eligible&&
            (r.status==='queued'||(r.status==='sending'&&r.retryAt<=now))){
          r.status='sending'
          r.updated=now
          r.retryAt=now+60000
          r.claim=crypto.randomUUID()
          outgoing.push({op:'report',owner,id:r.id,format:r.format??'txt',text:r.text,digest:r.digest,claim:r.claim})
        }
        await schedule(txn,eligible&&r.status==='sending'?
          Math.min(r.retryAt,r.expires):r.expires)
      }
      await txn.put(key,rows)
      return outgoing
    })
    for(const packet of packets){
      if(socket.readyState!==1)break
      socket.send(JSON.stringify(packet))
    }
  }
}

export async function acknowledgeReport(storage,packet,now=Date.now()){
  const {owner,claim,id,body}=packet
  if(!validId(id)||!/^[a-f0-9]{64}$/.test(owner))return false
  return storage.transaction(async txn=>{
    if(!((await txn.get('paired'))?.[owner]>now))return false
    const key=prefix+owner
    const rows=live(await txn.get(key)||[],now)
    const row=rows.find(r=>r.id===id)
    if(!row||row.status!=='sending'||row.claim!==claim)return false
    const proof=body?.verification
    if(body?.status==='saved'&&proof?.verified===true&&proof.file===name(id,row.format)&&
       ((row.format??'txt')==='txt'||(Number.isSafeInteger(proof.output_bytes)&&proof.output_bytes>0&&
        typeof proof.output_digest==='string'&&/^[a-f0-9]{64}$/.test(proof.output_digest)))&&
       proof.digest===row.digest&&proof.bytes===row.bytes){
      row.status='saved'
      row.file=proof.file
      if((row.format??'txt')!=='txt'){
        row.outputBytes=proof.output_bytes
        row.outputDigest=proof.output_digest
      }
    }else{
      row.status=['conflict','blocked','changed'].includes(body?.status)?body.status:'unconfirmed'
    }
    row.updated=now
    delete row.text
    delete row.claim
    delete row.retryAt
    await txn.put(key,rows)
    return true
  })
}

