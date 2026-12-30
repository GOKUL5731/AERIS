import {useState} from 'react'
import {Link} from 'react-router-dom'
import {ArrowUpRight, RefreshCw, Bot, ChevronRight} from 'lucide-react'
import type {Agent} from '../types'
import {useAgents} from '../hooks/useAgents'

function identity(agent: Agent) {
 return agent.agent_id ? 'id/' + agent.agent_id : agent.type + '/' + agent.name
}

export default function Agents(){
 const {agents,isLoading,isFetching,error,refetch}=useAgents()
 const [selection,setSelection]=useState('')
 const active=selection ? agents.find(a=>identity(a)===selection) : agents[0]
 const tools=active?.tools ?? []
 const permissions=active?.permissions ?? []
 return <div className="os-agents">
  <header><div><h1>Agents</h1><p>Inspect the assistants registered with this runtime.</p></div>
   <button disabled={isFetching} onClick={()=>refetch()} aria-label="Refresh agents"><RefreshCw className={isFetching?"animate-spin":""} size={16}/></button>
   <Link to="/presence?skills=Agents">Agent commands <ArrowUpRight size={16}/></Link>
  </header>
  {isLoading?<p>Loading agents…</p>:error?<p>Unable to load agents. Check the connection and refresh.</p>:!agents.length?<p>No agents registered.</p>:
   <div className="os-agents-body">
    <div>{agents.map(agent=><button key={identity(agent)} aria-pressed={active===agent} className="os-row" onClick={()=>setSelection(identity(agent))}>
     <Bot size={20}/><b className="min-w-0 break-words">{agent.name}
      {agents.some(other=>other!==agent&&other.name===agent.name)&&<span className="block text-xs font-normal">{agent.type} · {agent.role}</span>}
     </b><em className={['running','online','active'].includes(agent.status)?'up':''}><i/>{agent.status}</em><ChevronRight size={16}/>
    </button>)}</div>
    {!active?<p role="status">The selected agent is no longer registered. Select another agent.</p>:
    <section aria-live="polite"><h2>{active.name}</h2>
     <div className="os-setting">Role <span>{active.role||'Not reported'}</span></div>
     <div className="os-setting">Type <span>{active.type||'Runtime'}</span></div>
     <div className="os-setting">Status <span>{active.status}</span></div>
     {typeof active.health?.uptime==='number'&&<div className="os-setting">Uptime <span>{Math.floor(active.health.uptime)} seconds</span></div>}
     {typeof active.health?.events_processed==='number'&&<div className="os-setting">Events processed <span>{active.health.events_processed}</span></div>}
     {permissions.length>0&&<><h3>Permissions</h3><p>{permissions.join(', ')}</p></>}
     <h3>Reported tools</h3><p>{tools.length?tools.join(', '):'No tools reported.'}</p>
    </section>}
   </div>}
 </div>
}
