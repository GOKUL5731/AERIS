import {useQuery} from '@tanstack/react-query'
import {Link} from 'react-router-dom'
import {ArrowUpRight, AudioLines, Bot, Database, ListChecks, Workflow, Mic, Waypoints, Orbit, Activity, Box, Clapperboard, ScanEye, ChevronRight, Radio} from 'lucide-react'
import {useWebSocket} from '../hooks/useWebSocket'
import {api} from '../lib/api'
import CommandBar from '../components/layout/CommandBar'
import AerisOrb from '../components/AerisOrb'

export default function MissionControl(){
 const {isConnected,recentEvents,modules,metrics}=useWebSocket()
 const {data:agentData}=useQuery({queryKey:['agents'],queryFn:api.getAgents,refetchInterval:5000})
 const {data:wfData}=useQuery({queryKey:['workflows'],queryFn:api.getWorkflows,refetchInterval:5000})
 const {data:state}=useQuery({queryKey:['runtimeState'],queryFn:api.getRuntimeState,refetchInterval:5000})
 const {data:diag}=useQuery({queryKey:['diagnostics'],queryFn:api.getDiagnostics,refetchInterval:8000})
 const agents=agentData?.agents??[]
 const active=(s:string)=>['running','active','online'].includes(s)
 const counts=state?.world?.counts
 const stats=[
 {name:'Active agents',value:agentData?agents.filter(a=>active(a.status)).length:null,icon:Bot,to:'/agents'},
 {name:'Open tasks',value:counts?.open_tasks,icon:ListChecks,to:'/tasks'},
 {name:'Workflows',value:wfData?.total,icon:Workflow,to:'/workflows'},
 {name:'Memories',value:counts?.memories,icon:Database,to:'/memory'}]
 const events=recentEvents.length?recentEvents:Array.isArray(diag?.recent_events)?diag.recent_events:[]
 const world=state?.world
 const date=new Date()
 const hello=date.getHours()<12?'Good morning':date.getHours()<18?'Good afternoon':'Good evening'
 const services=modules.length?modules:Array.isArray(diag?.modules)?diag.modules:[]
 return <div className="os-home">
  <section className="os-hero">
   <AerisOrb/>
   <div className="os-intro">
    <p>{date.toLocaleDateString('en-US',{weekday:'long',month:'long',day:'numeric'})}</p>
    <h1>{hello}<span>.</span></h1>
    <div className="os-prompt">What would you like to work on?</div>
    <CommandBar inline/>
    <div className="os-shortcuts">
      <Link to="/presence"><AudioLines/>Aeris Live</Link>
      <Link to="/media"><Clapperboard/>Media Studio</Link>
      <Link to="/vision"><ScanEye/>Vision</Link>
    </div>
   </div>
  </section>
  <section aria-label="Overview" className="os-stats">
  {stats.map(({icon:Icon,name,value,to})=><Link key={to} to={to}><div className="os-icon"><Icon/></div>
  <div><span>{name}</span><strong>{value?.toLocaleString()??'—'}</strong></div><ArrowUpRight className="os-out"/></Link>)}
  </section>
  <div className="os-panels">
   <section><header><h2>Agents</h2><Link to="/agents">View all <ChevronRight/></Link></header>
    {agents.slice(0,5).map((a,i)=>{
     const Icon=({planner:Orbit,voice:Mic,workflow:Waypoints} as Record<string,typeof Bot>)[a.name.toLowerCase()]??Bot
     return <Link to="/agents" className="os-row" key={a.name+i}>
      <div className="os-icon"><Icon/></div><div><b>{a.name.replace(/_/g,' ')}</b><small>{{planner:'Plans multi-step tasks',workflow:'Coordinates workflows',voice:'Handles voice requests'}[a.name.toLowerCase()]||a.role}</small></div>
      <em className={active(a.status)?'up':''}><i/>{a.status}</em>
     </Link>
    })}
    {!agents.length&&<p className="os-empty">No agents reported yet.</p>}
   </section>
   <section><header><h2>System health</h2><Link to="/diagnostics">Diagnostics <ChevronRight/></Link></header>
    <div className="os-row"><div className="os-icon"><Radio/></div><div><b>Runtime</b><small>{state?.mode?.replaceAll('_',' ').toLowerCase()||'Waiting for runtime'}</small></div><em className={isConnected?'up':''}><i/>{isConnected?'Connected':'Offline'}</em></div>
    <div className="os-row"><div className="os-icon"><Box/></div><div><b>Modules</b><small>Reporting healthy</small></div><strong>{services.length?services.filter((m:any)=>m.alive).length+' / '+services.length:'—'}</strong></div>
    <div className="os-row"><div className="os-icon"><Activity/></div><div><b>Event stream</b><small>Events processed</small></div><strong>{(metrics?.total_events??diag?.event_bus?.total_events??counts?.recent_events)?.toLocaleString()??'—'}</strong></div>
   </section>
   <section><header><h2>Recent activity</h2><Activity size={18}/></header>
    {events.slice(0,6).map((e:any,i:number)=><div className="os-row" key={i}><div><b>{e.topic||e.type||'System event'}</b><small>{e.source||'System'}</small></div><small>{e.timestamp?new Date(e.timestamp).toLocaleTimeString():''}</small></div>)}
    {!events.length&&<p className="os-empty">No recent events. Updates will appear here as Aeris works.</p>}
   </section>
   <section><header><h2>Runtime details</h2><Link to="/brain">Brain <ChevronRight/></Link></header>
    <div className="os-flow">{state?.loop?.map((phase:string)=><span key={phase}>{phase.toLowerCase()}</span>)}</div>
    <details><summary>Services and connections</summary>
     {[['Desktop',world?.edge?.online?'Online':world?.edge?.online===false?'Offline':null],['D1',world?.cloud?.d1],['KV',world?.cloud?.kv],['Queue',world?.cloud?.queue],['Groq',world?.providers?.groq],...services.map((m:any)=>[m.module,m.status])].map(([k,v],i)=><div key={i}>{k}<span>{String(v??'Unknown')}</span></div>)}
    </details>
   </section>
  </div>
 </div>
}
