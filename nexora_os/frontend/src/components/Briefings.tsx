import BriefingSchedule,{type ScheduleInfo} from './BriefingSchedule'
import Markdown from 'react-markdown'
import {useState} from 'react'
import {useQuery} from '@tanstack/react-query'
import {Play, Plus} from 'lucide-react'

const sources = {system_health:'PC health',list_tasks:'Open tasks',list_reminders:'Reminders'}
type Source = keyof typeof sources
type Result = {ok:boolean;error?:string;completed:string[];outputs:Record<string,{text?:string;model?:string;message?:string}>}
type Saved = {name:string;enabled:boolean;node_count:number}
async function request<T>(path:string, body?:object):Promise<T>{
  const response=await fetch('/workflows/'+path,body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{cache:'no-store'})
  const data=await response.json()
  if(!response.ok)throw new Error(data.detail||data.reason||'Windows could not process this workflow.')
  return data
}
export default function Briefings(){
  const library=useQuery({queryKey:['windows-graphs'],queryFn:()=>request<{graphs:Saved[];paused:boolean}>('graphs'),refetchInterval:30000})
  const [name,rename]=useState('Daily briefing')
  const [selected,select]=useState<Source[]>(['system_health'])
  const [prompt,edit]=useState('Summarize the readings and suggest what needs my attention first.')
  const [busy,setBusy]=useState('')
  const [status,show]=useState('')
  const [result,setResult]=useState<Result>()
  async function submit(existing?:string){
    setBusy(existing?'Reading sources and preparing your briefing…':'Saving…')
    show('');setResult(undefined)
    try{
      if(existing){
        const reply=await request<Result>('graph/run/'+encodeURIComponent(existing),{})
        setResult(reply)
        show(reply.ok?existing+' · '+reply.completed.length+' steps completed':reply.error||'Stopped before completion.')
      }else{
        const nodes=[...selected.map(id=>({id,type:id})),{id:'summary',type:'llm',data:{prompt:prompt.trim()}}]
        const edges=selected.map(source=>({source,target:'summary'}))
        await request('graph/save',{name:name.trim(),create_only:true,graph:{nodes,edges}})
        await library.refetch()
        show('Saved '+name.trim()+'. Run it below whenever you need a fresh briefing.')
      }
    }catch(error){show(error instanceof Error?error.message:'Could not reach Windows.')}
    finally{setBusy('')}
  }
  return <details className="wf-brief">
    <summary>Local briefings <small>Combine PC readings with a local AI summary</small></summary>
    <form onSubmit={event=>{event.preventDefault();void submit()}}>
      <label>Briefing name<input required maxLength={64} value={name} onChange={event=>rename(event.target.value)}/></label>
      <div><p>Include up to 10 open items per list. Processing stays on this PC.</p>
        <div className="wf-actions">{(Object.keys(sources) as Source[]).map(key=><button type="button" key={key} aria-pressed={selected.includes(key)}
          onClick={()=>select(selected.includes(key)?selected.filter(id=>id!==key):[...selected,key])}>{sources[key]}</button>)}</div>
      </div>
      <label>What should Aeris focus on?<input required maxLength={900} value={prompt} onChange={event=>edit(event.target.value)}/></label>
      <div className="wf-actions"><button className="wf-primary" disabled={!!busy||!name.trim()||!prompt.trim()||!selected.length}><Plus size={16}/>Save briefing</button></div>
    </form>
    {library.isError&&<p role="alert">Could not load saved briefings.</p>}
    {library.data?.graphs.map(graph=><div key={graph.name}><div className="wf-row">
      <span>{graph.name}<small>{graph.node_count} steps{graph.enabled?'':' · Disabled'}</small></span>
      <button disabled={!!busy||!graph.enabled} onClick={()=>void submit(graph.name)}><Play size={15}/>Run {graph.name}</button>
    </div>
      <BriefingSchedule<Result> graph={graph} paused={!!library.data?.paused} refresh={()=>library.refetch()} request={request}
        display={(date,report)=>{setResult(report);show(graph.name+' / '+date+' / '+(report.ok?'Scheduled report':report.error||'Incomplete'))}}/>
    </div>)}
    <p role="status">{busy||status}</p>
    {result&&[...result.completed].reverse().map(id=>{
      const output=result.outputs[id]
      return (output.text||output.message)&&<article key={id}><h2>{sources[id as Source]||output.model||id}</h2>{output.model?<Markdown skipHtml allowedElements={['p','strong','em','ul','ol','li','h2','h3','h4','code','br']} unwrapDisallowed>{output.text}</Markdown>:<p>{output.text||output.message}</p>}</article>
    })}
  </details>
}
