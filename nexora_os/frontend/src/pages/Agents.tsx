import {useState} from 'react'
import {Link} from 'react-router-dom'
import {ArrowUpRight, RefreshCw, Bot, ChevronRight} from 'lucide-react'
import {useAgents} from '../hooks/useAgents'

export default function Agents(){
 const {agents,isLoading,error,refetch}=useAgents()
 const [name,setName]=useState('')
 const active=agents.find(a=>a.name===name)||agents[0]
 const tools:string[]=active&&((active as any).tools||active.permissions||[])
 return <div className="os-agents">
  <header><div><h1>Agents</h1><p>Inspect the assistants registered with this runtime.</p></div>
   <button onClick={()=>refetch()} aria-label="Refresh agents"><RefreshCw size={16}/></button>
   <Link to="/presence?skills=Agents">Agent commands <ArrowUpRight size={16}/></Link>
  </header>
  {isLoading?<p>Loading agents…</p>:error?<p>Unable to load agents. Check the connection and refresh.</p>:!active?<p>No agents registered.</p>:
   <div className="os-agents-body">
    <div>{agents.map(agent=><button key={agent.name} aria-pressed={active===agent} className="os-row" onClick={()=>setName(agent.name)}>
     <Bot size={20}/><b>{agent.name}</b><em className={['running','online','active'].includes(agent.status)?'up':''}><i/>{agent.status}</em><ChevronRight size={16}/>
    </button>)}</div>
    <section><h2>{active.name}</h2>
     <div className="os-setting">Role <span>{active.role||'Not reported'}</span></div>
     <div className="os-setting">Type <span>{active.type||'Runtime'}</span></div>
     <div className="os-setting">Status <span>{active.status}</span></div>
     {typeof active.health?.uptime==='number'&&<div className="os-setting">Uptime <span>{Math.floor(active.health.uptime)} seconds</span></div>}
     <h3>Reported tools</h3><p>{tools.length?tools.join(', '):'No tools reported.'}</p>
    </section>
   </div>}
 </div>
}
