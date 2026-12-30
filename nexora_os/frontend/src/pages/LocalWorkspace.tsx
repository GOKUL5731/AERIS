import RoutingReview from './RoutingReview'
import ServerControls from './ServerControls'
import {useEffect,useRef,useState} from 'react'
import {useQuery} from '@tanstack/react-query'
import {ArrowUpRight, RefreshCw, Monitor, Code2, ScanEye, Cpu, Plug, X} from 'lucide-react'
import {Link} from 'react-router-dom'

const panels={
 twin:{title:'Digital Twin',icon:Monitor,info:'Windows host and desktop controls',actions:['List running apps','List installed apps','Check system health','List Windows services']},
 vision:{title:'Vision',icon:ScanEye,info:'Look at a single frame from your primary screen',actions:['Read the error on my screen','Describe my screen','What app am I using?']},
 dev:{title:'Developer',icon:Code2,info:'Inspect, test and repair local projects',actions:['List build tools','Inspect my project','Test my Python project','Debug my Python project','Open VS Code and fix my Python repository','Show my projects']},
 mcp:{title:'MCP servers',icon:Plug,info:'Manage bundled tools and their access on this PC',actions:[]},
 improvement:{title:'Self-improvement',icon:Cpu,info:'Train and evaluate candidates on verified outcomes',actions:['Show learning status','Train local candidates']},
}
type Panel=keyof typeof panels
async function read(url:string,data?:object,signal?:AbortSignal){
 const res=await fetch('/api/'+url,data?{signal,method:'POST',headers:{'Content-Type':'application/json','X-Aeris':'live'},body:JSON.stringify(data)}:{})
 const body=await res.json()
 if(!res.ok)throw Error(typeof body.detail==='string'?body.detail:body.reason||'Could not complete request')
 return body
}
export default function LocalWorkspace({panel}:{panel:Panel}){
 const {title,icon:Icon,info,actions}=panels[panel]
 const [reply,setReply]=useState('')
 const [error,setError]=useState('')
 const [busy,setBusy]=useState('')
 const [image,setImage]=useState('')
 const [command,setCommand]=useState('')
 const preview=useRef<AbortController|null>(null)
 const [capturing,setCapturing]=useState(false)
 useEffect(()=>()=>{
  preview.current?.abort()
  preview.current=null
 },[])
 function clearPreview(){
  const pending=preview.current
  preview.current=null
  pending?.abort()
  setCapturing(false)
  setImage('')
  if(pending){setBusy('');setReply('Preview dismissed.')}
  else if(reply.startsWith('Captured once'))setReply('')
 }
 const path=panel==='mcp'?'mcp/local':panel==='improvement'?'neural/status':'diagnostics'
 const query=useQuery({queryKey:['localWorkspace',path],queryFn:()=>read(path),retry:false,refetchInterval:panel==='twin'?5000:false})
 const review=useQuery({queryKey:['routingReview'],queryFn:()=>read('models/local-chat'),enabled:panel==='improvement',retry:false,refetchInterval:panel==='improvement'&&!busy?30000:false})
 const data=query.data
 const gpu=data?.metrics?.gpu
 const readiness=data?.training_readiness
 const options:string[]=actions
 const desktop=panel==='twin'||panel==='vision'
 async function run(task:string,capture=false){
  if(!task.trim()||busy)return
  setBusy(task);setReply('');setError('')
  const controller=capture?new AbortController():null
  try{
   if(controller){
    preview.current=controller
    setCapturing(true)
    setImage('')
    const value=await read('desktop/preview',{},controller.signal)
    if(controller.signal.aborted)return
    if(value?.ok===false||typeof value?.image!=='string'||!value.image)
     throw Error(value?.error||'No desktop image was returned.')
    const decoded=new Image()
    decoded.src='data:image/jpeg;base64,'+value.image
    try{await decoded.decode()}catch{throw Error('The desktop image could not be displayed.')}
    if(controller.signal.aborted)return
    if(decoded.naturalWidth!==value.width||decoded.naturalHeight!==value.height)
     throw Error('The desktop image dimensions could not be verified.')
    setImage(decoded.src)
    setReply('Captured once · '+value.width+' × '+value.height)
   }else{
    const turn=await read('presence/turn',{text:task})
    if(!turn?.reply)throw Error(turn?.error||'Aeris returned no response.')
    setReply(turn.reply);setCommand('')
    if(panel==='mcp'||panel==='improvement')await query.refetch()
    if(panel==='improvement')await review.refetch()
   }
  }catch(e){
   if(!controller?.signal.aborted)setError(e instanceof Error?e.message:'Request failed')
  }finally{
   if(!controller||preview.current===controller){
    preview.current=null
    setCapturing(false)
    setBusy('')
   }
  }
 }
 return <div className="local-work">
  <header><Icon size={26}/><div><h1>{title}</h1><p>{info}</p></div>
   <button title="Refresh status" aria-label="Refresh status" disabled={query.isFetching} onClick={()=>{void query.refetch();if(panel==='improvement')void review.refetch()}}><RefreshCw size={17}/></button>
  </header>
  {query.isError&&<p role="alert">The Windows service did not return a status. Refresh to retry.</p>}
  {data&&<div className="local-metrics">
   {panel==='mcp'?<><span>Available servers<b>{data.servers?.length}</b></span><span>Enabled servers<b>{data.servers?.filter((s:{enabled:boolean})=>s.enabled).length}</b></span><span>Enabled tools<b>{data.tools?.length}</b></span></>:
   readiness?<><span>Verified examples<b>{readiness.eligible_real_episodes} / {readiness.minimum_episodes}</b></span><span>Distinct goals<b>{readiness.independent_goals} / {readiness.minimum_independent_goals}</b></span><span>Active models<b>{Object.keys(data.registry?.production||{}).length}</b></span></>:
   <><span>Windows host<b>{data.status}</b></span><span>Processor<b>{data.metrics?.cpu_percent??'—'}%</b></span><span>Memory<b>{data.metrics?.ram_percent??'—'}%</b></span></>}
  </div>}
  {panel==='twin'&&data&&<section aria-label="Graphics performance">
   <h2>{gpu?.name||'Graphics processor'}</h2>
   {gpu?.available?<><p>GPU load {gpu.utilization}% · {gpu.memory_free_mib.toLocaleString()} MiB free of {gpu.memory_total_mib.toLocaleString()} MiB</p>
    <progress aria-label="GPU memory in use" max={gpu.memory_total_mib} value={gpu.memory_total_mib-gpu.memory_free_mib}/>
    <p>System-wide memory use · Updated {new Date(gpu.sampled_at*1000).toLocaleTimeString()}</p></>:<p>GPU readings unavailable. Check the NVIDIA driver on this PC.</p>}
  </section>}
  {readiness&&<section><h2>Evaluation readiness</h2><progress max="1" value={Math.min(1,readiness.eligible_real_episodes/readiness.minimum_episodes,readiness.independent_goals/readiness.minimum_independent_goals)}/>
   <p>{readiness.promotion_eligible?'Enough data to evaluate candidates.':'More independently verified outcomes are needed.'} Candidates stay inactive until evaluated. Automatic action learning is opt-in.</p>
   <Link to="/brain">Inspect brain activity →</Link></section>}
  {panel==='improvement'&&<RoutingReview review={review.data?.review} available={review.data?.available}
    loading={review.isLoading} busy={!!busy} run={run}/>}
  {desktop&&<section><h2>Desktop preview</h2><p>Capture takes one screenshot immediately. Visible private information may appear here until you clear the preview or leave.</p>
   {image&&<img alt="One-time desktop preview" src={image}/>}
   <button disabled={!!busy} onClick={()=>run('Capture screen',true)}>Capture screen <ScanEye size={16}/></button>
   {(image||capturing)&&<button onClick={clearPreview}>{capturing?'Dismiss preview':'Clear preview'} <X size={16}/></button>}
   {panel==='twin'&&<p>For remote control, use the paired mobile dashboard. Manage registrations from the Windows tray.</p>}
  </section>}
  {panel==='mcp'?<ServerControls servers={data?.servers||[]} run={run} busy={!!busy}/>:<section><h2>Actions</h2>
   <div className="local-actions">{options.map(task=><button key={task} disabled={!!busy} onClick={()=>run(task)}>{task}<ArrowUpRight size={16}/></button>)}</div>
   {panel==='improvement'&&<p>Say “Enable action learning” to retain supported task categories and outcomes for future training.</p>}
   <form onSubmit={e=>{e.preventDefault();void run(command)}}><input aria-label="Desktop request" maxLength={1450} disabled={!!busy} value={command} onChange={e=>setCommand(e.target.value)} placeholder={panel==='dev'?'Describe a project or development task…':'Ask Aeris to do something…'}/><button disabled={!command.trim()||!!busy}>Send</button></form>
  </section>}
  {error&&<p role="alert">{error}</p>}
  <output className={panel==='mcp'&&(busy||reply)?'mcp-result':undefined} aria-live="polite">{busy?busy+'…':reply}</output>
 </div>
}
