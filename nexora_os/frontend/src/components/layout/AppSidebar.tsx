import {useEffect} from 'react'
import {NavLink,useLocation} from 'react-router-dom'
import {Orbit, LayoutDashboard, AudioLines, MessagesSquare, ListChecks, BrainCircuit, Bot, Database, Network, GraduationCap, Workflow, Clapperboard, Monitor, Blocks, ScanEye, Mic, Route, Wrench, Server, Puzzle, ShieldCheck, Activity, Settings2, Code2, Sparkles, X, type LucideIcon} from 'lucide-react'

export const groups:[string,[string,string,LucideIcon][]][]=[
 ['Workspace',[['/','Home',Orbit],['/?view=overview','Mission Control',LayoutDashboard],['/presence','Aeris Live',AudioLines],['/dialog','Chat',MessagesSquare],['/tasks','Tasks',ListChecks],['/media','Media Studio',Clapperboard]]],
 ['Intelligence',[['/brain','Cognitive Brain',BrainCircuit],['/agents','Agents',Bot],['/workflows','Workflows',Workflow],['/memory','Memory',Database],['/graph','Knowledge Graph',Network],['/learning','Learning',GraduationCap]]],
 ['Computer',[['/apps','Applications',Blocks],['/twin','Digital Twin',Monitor],['/vision','Vision',ScanEye],['/voice','Voice',Mic]]],
 ['System',[['/models','Model Routing',Route],['/tools','Tools',Wrench],['/mcp','MCP Servers',Server],['/plugins','Plugins',Puzzle],['/improvement','Self-Improvement',Sparkles],['/dev','Developer Center',Code2],['/security','Permissions',ShieldCheck],['/diagnostics','Diagnostics',Activity],['/settings','Settings',Settings2]]]
]
export const destinations=groups.flatMap(([group,items])=>items.map(([to,label,Icon])=>({to,label,Icon,group})))

export default function AppSidebar({mobileOpen,onMobileClose}:{mobileOpen:boolean;onMobileClose:()=>void}){
 const location=useLocation()
 useEffect(()=>{
  if(!mobileOpen)return
  function close(e:KeyboardEvent){if(e.key==='Escape')onMobileClose()}
  window.addEventListener('keydown',close)
  return ()=>window.removeEventListener('keydown',close)
 },[mobileOpen,onMobileClose])
 return <>
 {mobileOpen&&<button className="os-scrim md:hidden" aria-label="Close menu" onClick={onMobileClose}/>}
 <aside className={'os-rail '+(mobileOpen?'is-open':'')}>
 <button className="md:hidden ml-auto p-2" aria-label="Close navigation" onClick={onMobileClose}><X size={20}/></button>
 {groups.map(([group,items])=><nav key={group} aria-label={group}>
 <h2>{group}</h2>
 {items.map(([to,label,Icon])=><NavLink key={to} end to={to} className={location.pathname+location.search===to?'active':''} onClick={onMobileClose}><Icon size={17} strokeWidth={1.75}/>{label}</NavLink>)}
 </nav>)}
 </aside></>
}
