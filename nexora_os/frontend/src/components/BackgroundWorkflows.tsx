import {useState} from 'react'
import {useQuery} from '@tanstack/react-query'
import {ChevronRight, RefreshCw} from 'lucide-react'
import catalog from '../lib/backgroundRules.json'

type Run = {time:number|string;status:string;current?:boolean;hint?:string;retryAt?:number}
type Rule = {id:string;title:string;steps:string[];command:string;active:boolean;retryable:number;events:Run[]}
type Snapshot = {enabled?:boolean;rules:Rule[];legacy?:boolean}
const labels:Record<string,string>={pdf:'PDF summaries',word:'Word summaries',powerpoint:'Slide summaries',
  tables:'Spreadsheet reports',downloads:'New file alerts',daily:'Daily performance',weekly:'Weekly PC health'}
async function readCommand(text:string):Promise<string>{
  const response=await fetch('/api/presence/turn',{method:'POST',
    headers:{'Content-Type':'application/json','X-Aeris':'live'},body:JSON.stringify({text})})
  if(!response.ok)throw Error('Unable to read the local automation list.')
  const data=await response.json()
  if(data.kind!=='system'||typeof data.reply!=='string')throw Error('Windows could not confirm the automation state.')
  return data.reply
}

async function legacySnapshot(id:string):Promise<Snapshot>{
  const list=(await readCommand('List automations')).split(/\r?\n/)
  const selected=catalog.find(item=>item.id===id)
  if(!selected||!list.every(row=>row==='No active automation rules.'||row==='Watch Codex and report Aeris build changes'
      ||row.includes(' · ')||catalog.some(item=>item.title===row)))throw Error('Refresh to check the current automation state.')
  const history=await readCommand('Show '+selected.id+' automation history')
  const runs:Run[]=[]
  for(const line of history.split(/\r?\n/)){
    const match=/^(.{3} \d{2} \d{2}:\d{2}) · ([a-z]+) · (done|failed|interrupted|pending|running|cancelled) · /.exec(line)
    if(match&&match[2]===id&&runs.length<5)runs.push({time:match[1],status:match[3]})
  }
  return {legacy:true,rules:catalog.map(item=>({...item,active:list.includes(item.title),
    retryable:0,events:item.id===id?runs:[]}))}
}

async function snapshot(id:string):Promise<Snapshot>{
  const response=await fetch('/api/workflows/background',{cache:'no-store'})
  if(response.status===404)return legacySnapshot(id)
  if(!response.ok)throw Error('Background status unavailable.')
  return response.json()
}

export default function BackgroundWorkflows({locked}:{locked:boolean}){
  const [open,setOpen]=useState(false)
  const [selection,select]=useState('pdf')
  const [saving,setSaving]=useState(false)
  const [message,show]=useState('')
  const state=useQuery({queryKey:['background-workflows',selection],queryFn:()=>snapshot(selection),
    enabled:open,refetchInterval:query=>open&&!query.state.data?.legacy?5000:false,
    gcTime:0,refetchOnWindowFocus:false,retry:1})
  const data=state.data
  const rule=data?.rules.find(r=>r.id===selection)
  const active=data?.rules.filter(r=>r.active).length
  const disabled=locked||saving||state.isError
  async function send(text:string){
    if(disabled)return
    setSaving(true)
    show('Checking with Windows…')
    try{
      const response=await fetch('/api/presence/turn',{method:'POST',
        headers:{'Content-Type':'application/json','X-Aeris':'live'},body:JSON.stringify({text})})
      const result=await response.json()
      show(response.ok?result.reply:result.detail||'Windows could not process the request.')
    }catch{show('Connection interrupted. Check the current rule status before retrying.')}
    finally{await state.refetch();setSaving(false)}
  }
  return <details className="wf-background" onToggle={event=>setOpen(event.currentTarget.open)}>
    <summary><ChevronRight size={16}/>Background automations
      <small>{state.isError?'Status unavailable':!data?(open?'Loading…':'View rules'):data.enabled===false?'Paused':active+' enabled'}</small>
    </summary>
    <div className="wf-row">
      <select aria-label="Background rule" disabled={saving||!rule} value={selection}
        onChange={event=>{select(event.target.value);show('')}}>
        {data?.rules.map(r=><option key={r.id} value={r.id}>{labels[r.id]||r.title}{r.active?' · On':''}</option>)}
      </select>
      <button aria-label="Refresh background status" disabled={state.isFetching||saving}
        onClick={()=>void state.refetch()}><RefreshCw size={15}/></button>
    </div>
    {state.isError?<p role="alert">{state.error instanceof Error?state.error.message:'Couldn’t load rules. Refresh to check their current status.'}</p>:rule&&<>
      <ol aria-label="Automation steps">{rule.steps.map(step=><li key={step}>{step}</li>)}</ol>
      {data?.legacy&&<p>Manual refresh · Restart Aeris for automatic updates, pause status and failure details.</p>}
      {data?.enabled===false&&<p role="alert">Background work is paused. Check Auto and the pause setting in the Windows tray.</p>}
      <p>{rule.active?'Enabled':'Off'} · {rule.id==='downloads'?'Only new files trigger a notification.':
        ['daily','weekly'].includes(rule.id)?'Reports run while Aeris is active.':'Only new downloads are processed. Reports stay in Aeris Projects / Reports.'}</p>
      <div className="wf-actions">
        <button className={rule.active?'':'wf-primary'} disabled={disabled}
          onClick={()=>void send(rule.active?'Stop '+rule.id+' automation':rule.command)}>
          {rule.active?'Stop automation':'Enable automation'}</button>
        {rule.retryable>0&&<button disabled={disabled} onClick={()=>void send('Retry failed '+rule.id+' automations')}>
          Retry failed runs ({rule.retryable})</button>}
        {data?.legacy&&rule.active&&rule.events.some(run=>['failed','interrupted'].includes(run.status))&&
          <button disabled={disabled} onClick={()=>void send('Retry failed '+rule.id+' automations')}>Retry failed runs</button>}
      </div>
      {message&&!(message.startsWith('Queued ')&&rule.events[0]?.status==='done')&&<p role="status">{message}</p>}
      <h2>Recent runs</h2>
      {rule.events.length===0?<small>No recorded runs yet.</small>:<ul>{rule.events.map((run,i)=>
        <li key={i}><span data-status={run.status}>{run.status}</span>
          <time>{typeof run.time==='string'?run.time:new Date(run.time*1000).toLocaleString()}</time>
          {run.current===false&&<small>Previous rule</small>}
          {run.hint&&<small>{run.hint}</small>}
          {run.retryAt&&<small>Retry scheduled for {new Date(run.retryAt*1000).toLocaleTimeString()}</small>}</li>)}</ul>}
    </>}
  </details>
}
