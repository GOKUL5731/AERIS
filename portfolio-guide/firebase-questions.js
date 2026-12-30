
 let questionJob=null,previous=''
 function isQuestion(t){
  return /^(why|how|where|when|which|who|what|would|does|did|is|has|could|recommend|explain|tell me)\b/.test(t)&&
   !/\b(open|click|show me|go to|take me|tour|contact|email|phone|resume|linkedin|github|filter|download)\b/.test(t)
 }
 async function askPortfolio(q,context){
  halt();step=-1
  if(context)current=context
  const last=context?title(context):current?title(current):previous
  const options=[['Projects',()=>visit('projects')],['Experience',()=>visit('experience')]]
  ui('p').textContent='Checking the portfolio…'
  ui('nav').replaceChildren()
  const id=speakId,job=questionJob=new AbortController()
  const timer=setTimeout(()=>job.abort(),12000)
  try{
   const response=await fetch('https://aeris-paired.antique-bagel.workers.dev/portfolio/ask',{
    method:'POST',headers:{'Content-Type':'application/json'},credentials:'omit',referrerPolicy:'no-referrer',
    signal:job.signal,body:JSON.stringify({q:q.slice(0,180),last})
   })
   if(!response.ok)throw Error()
   const {reply}=await response.json()
   if(id!==speakId)return
   if(typeof reply!=='string'||!reply.trim())throw Error()
   previous=(q+' — '+reply).slice(0,540)
   show(reply,options)
  }catch{
   if(id!==speakId)return
   if(context)return project(context)
   show('I couldn’t fetch an answer. You can still explore the projects and experience here.',options)
  }finally{
   clearTimeout(timer)
   if(job===questionJob)questionJob=null
  }
 }

