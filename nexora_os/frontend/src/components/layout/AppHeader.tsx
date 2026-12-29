import {useState,useEffect,useRef} from 'react'
import {useQuery} from '@tanstack/react-query'
import {Link,useNavigate,useLocation} from 'react-router-dom'
import {Menu,Search,Settings2,ChevronRight,X} from 'lucide-react'
import {useWebSocket} from '../../hooks/useWebSocket'
import Appearance from './Appearance'
import {destinations} from './AppSidebar'

export default function AppHeader({onMenuClick}:{onMenuClick:()=>void}){
 const {isConnected}=useWebSocket()
 const route=useLocation()
 const current=destinations.find(d=>d.to===route.pathname+route.search)??destinations.find(d=>d.to===route.pathname)
 const [query,setQuery]=useState('')
 const [selected,setSelected]=useState(0)
 const dialog=useRef<HTMLDialogElement>(null)
 const search=useRef<HTMLInputElement>(null)
 const navigate=useNavigate()
 const results=destinations.filter(({label,group})=>(label+' '+group).toLowerCase().includes(query.toLowerCase().trim()))
 function open(){setSelected(0);setQuery('');dialog.current?.showModal();search.current?.focus()}
 useEffect(()=>{
  const key=(e:KeyboardEvent)=>{if(e.key==='/'&&(e.ctrlKey||e.metaKey)){e.preventDefault();open()}}
  window.addEventListener('keydown',key)
  return ()=>window.removeEventListener('keydown',key)
 },[])
 useEffect(()=>{window.scrollTo(0,0)},[route.pathname,route.search])
 const local=['127.0.0.1','localhost','[::1]'].includes(location.hostname)
 const revision=useQuery({
  queryKey:['local-runtime-revision'],
  enabled:local&&isConnected,
  staleTime:60000,refetchInterval:300000,retry:false,
  queryFn:async({signal})=>{
   const response=await fetch('/api/runtime/version',{cache:'no-store',signal})
   if(!response.ok)return false
   const value=await response.json()
   return value.status==='SOURCE_CHANGED'&&value.restart_required===true
  }
 })
 const pendingUpdate=local&&isConnected&&revision.data===true
 return <>
  <header className="os-header">
   <button className="md:hidden" aria-label="Open navigation" onClick={onMenuClick}><Menu size={22}/></button>
   <Link to="/" className="os-logo"><img src={new URL('../../aeris.svg',import.meta.url).href} alt=""/>AERIS</Link>
   <div className="os-path"><span>{current?.group}</span><ChevronRight size={14}/>{current?.label}</div>
   <button className="os-search" aria-label="Search pages" onClick={open}><Search size={16}/><span>Search pages</span><kbd>Ctrl /</kbd></button>
   <span className={'os-connected '+(isConnected?'':'offline')} role="status"
    title={pendingUpdate?'Save any Aeris draft. Choose Quit Aeris from the Windows tray, then reopen Aeris to load the update.':undefined}>
    <i/>{pendingUpdate?'Local online · Restart needed':isConnected?(local?'Local online':'Cloud online'):'Offline'}
   </span>
   <Appearance/>
   <Link to="/settings" aria-label="Settings"><Settings2 size={19}/></Link>
  </header>
  <dialog className="os-palette" ref={dialog} aria-label="Search pages" onClick={e=>{if(e.target===dialog.current)dialog.current.close()}}>
    <form onSubmit={e=>{e.preventDefault();if(results.length){dialog.current?.close();navigate(results[selected].to)}}}>
     <Search size={18}/><input ref={search} aria-label="Search workspace" placeholder="Find a page…" value={query} role="combobox" aria-expanded="true" aria-controls="page-results"
      aria-activedescendant={results.length?'destination-'+selected:undefined}
      onChange={e=>{setSelected(0);setQuery(e.target.value)}} onKeyDown={e=>{
        if(!results.length||!['ArrowDown','ArrowUp'].includes(e.key))return
        e.preventDefault()
        const next=(selected+(e.key==='ArrowUp'?-1:1)+results.length)%results.length
        setSelected(next)
        document.getElementById('destination-'+next)?.scrollIntoView({block:'nearest'})
      }}/>
     <button type="button" aria-label="Close search" onClick={()=>dialog.current?.close()}><X size={18}/></button>
    </form>
    <div id="page-results" role="listbox" aria-label="Pages">{results.map(({to,label,group,Icon},index)=><Link role="option" id={"destination-"+index} aria-selected={selected===index} key={to} to={to} onClick={()=>dialog.current?.close()}><Icon size={18}/>{label}<small>{group}</small></Link>)}{!results.length&&<p>No matching pages</p>}</div>
  </dialog>
 </>
}
