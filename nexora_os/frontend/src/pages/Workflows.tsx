import {useState} from 'react'
import {useQuery} from '@tanstack/react-query'
import {ArrowDown,ArrowUp,Check,Copy,FolderOpen,Pencil,Play,Plus,RefreshCw,Trash2,Workflow as Flow,X} from 'lucide-react'
import {api} from '../lib/api'
import type {Workflow} from '../types'
import Briefings from '../components/Briefings'
import BackgroundWorkflows from '../components/BackgroundWorkflows'
import RoutineSchedule from '../components/RoutineSchedule'
import './workflows.css'

import WorkflowProgress,{type RunProgress} from '../components/WorkflowProgress'
type Reply={workflow?:RunProgress;reply:string;choice?:string;choices?:string[]}
const samples=['System health','List tasks','List reminders','Wi-Fi status','Open Calculator','Open Notepad','Use Editor to check Preview']
const initial=['System health','List tasks']
function Steps({flow}:{flow:Workflow}){
 if(flow.branches)return <div className="wf-decision">
  <h3>If {flow.condition}</h3>
  <h4>Then</h4><Steps flow={flow.branches.yes}/>
  <h4>Otherwise</h4><Steps flow={flow.branches.no}/>
 </div>
 return <>{flow.loop&&<h4>For each app · {flow.loop.apps.join(" → ")}</h4>}<ol className="wf-track">{flow.nodes?.map(({group,title,expected},i)=>
   <li key={i}><b>{i+1}</b><div><small>{group}</small><p>{title}</p>
    {expected&&<span><Check size={15}/>Verify that “{expected}” appears</span>}</div></li>)}</ol></>
}

export default function Workflows(){
 const library=useQuery({queryKey:['workflows'],queryFn:api.getWorkflows,refetchInterval:15000})
 const saved=(library.data?.workflows||[]).filter(x=>x.kind==='routine')
 const registered=(library.data?.workflows||[]).filter(x=>x.kind!=='routine')
 const [selected,select]=useState('')
 const active=saved.find(x=>x.id===selected)||saved[0]
 const [previous,setPrevious]=useState<string>()
 const [creating,create]=useState(false)
 const [name,setName]=useState('')
 const [rows,setRows]=useState(initial)
 const [preview,setPreview]=useState<Workflow>()
 const [reply,show]=useState<Reply>()
 const [running,setRunning]=useState<RunProgress>()
 const [busy,setBusy]=useState('')
 const [error,fail]=useState('')
 const locked=!!busy||!!reply?.choice
 const [condition,setCondition]=useState('')
 const [targets,setTargets]=useState('')
 const [controls,setControls]=useState(['check Preview'])
 const looping=condition==='each-app'
 const [otherwise,setOtherwise]=useState(['List reminders'])
 const join=(steps:string[])=>steps.map(x=>x.trim()).join(' then ')
 const sequence=looping?'For each app '+targets.trim()+': '+join(controls):condition?'If '+condition+' then '+join(rows)+' otherwise '+join(otherwise):join(rows)
 const valid=/^[a-z][a-z0-9 -]{1,39}$/i.test(name.trim())&&(looping?targets.trim()&&controls.every(x=>x.trim()):rows.concat(condition?otherwise:[]).every(x=>x.trim()))&&sequence.length<=850
 function reset(){show(undefined);fail('');setPreview(undefined)}
 function edit(flow?:Workflow,replace=false){
   reset();create(true);setPrevious(replace?flow?.command:undefined)
   setName(flow?(replace?flow.name:('Copy of '+flow.name).slice(0,40)):'')
   setCondition(flow?.loop?'each-app':flow?.condition||"")
   setTargets(flow?.loop?.apps.join(', ')||'')
   setControls(flow?.loop?.body.split(/\s+(?:and )?then\s+/i)||['check Preview'])
   const split=(command?:string)=>command?command.split(/^use /i.test(command)?/\s+then\s+(?=Use )/i:/\s+(?:and )?then\s+/i):initial
   setRows(split(flow?.branches?.yes.command||flow?.command))
   setOtherwise(flow?.branches?split(flow.branches.no.command):['List reminders'])
 }
 function fields(rows:string[],setRows:(r:string[])=>void,prefix=''){
 function move(i:number,j:number){
   const next=rows.slice()
   next.splice(j,0,...next.splice(i,1))
   setRows(next)
 }
   return <>
        {rows.map((row,i)=><div className="wf-input" key={i}><b>{i+1}</b><input list={looping?"wf-controls":"wf-samples"} disabled={!!busy} aria-label={prefix+'Step '+(i+1)} value={row} placeholder={looping?"check Preview":"Open Notepad"} maxLength={850} onChange={e=>setRows(rows.map((x,k)=>i===k?e.target.value:x))}/>
         <div><button type="button" aria-label={prefix+'Move step '+(i+1)+' up'} disabled={!i||!!busy} onClick={()=>move(i,i-1)}><ArrowUp size={15}/></button>
         <button type="button" aria-label={prefix+'Move step '+(i+1)+' down'} disabled={i===rows.length-1||!!busy} onClick={()=>move(i,i+1)}><ArrowDown size={15}/></button>
         <button type="button" aria-label={prefix+'Remove step '+(i+1)} disabled={rows.length===1||!!busy} onClick={()=>setRows(rows.filter((_,k)=>i!==k))}><X size={15}/></button></div></div>)}
        <div className="wf-actions"><button type="button" disabled={rows.length>=5||!!busy} onClick={()=>setRows([...rows,''])}><Plus size={16}/>{prefix?"Add otherwise step":"Add step"}</button></div>
   </>
 }
 async function save(review:boolean){
   setBusy(review?'Checking steps':'Waiting for Windows approval');fail('')
   try{
     const result=await api.createWorkflow(sequence,name.trim(),review,previous)
     if(review){setPreview(result.workflow);return}
     select(result.workflow.id);show({reply:result.reply||'Saved.'});create(false)
     await library.refetch()
   }catch(e){fail(e instanceof Error?e.message:'Unable to save the routine.')}
   finally{setBusy('')}
 }
 async function perform(text:string,choice='',remove=false){
   setBusy(remove?'Waiting for Windows approval':'Running on Windows');fail('')
   if(!choice)show(undefined)
   setRunning(undefined)
   const activity_id=crypto.randomUUID?.().replace(/-/g,'')
   const poll=new AbortController()
   let timer=0
   async function observe(){
     try{
       const response=await fetch('/api/presence/activity/'+activity_id,{signal:poll.signal,cache:'no-store'})
       const data=await response.json()
       if(data.workflow&&!poll.signal.aborted)setRunning(data.workflow)
     }catch{/* The turn result remains authoritative. */}
     if(!poll.signal.aborted)timer=window.setTimeout(observe,400)
   }
   if(activity_id)timer=window.setTimeout(observe,300)
   try{
     const response=await fetch('/api/presence/turn',{method:'POST',headers:{'Content-Type':'application/json','X-Aeris':'live'},body:JSON.stringify({text,choice,activity_id})})
     const result=await response.json()
     if(!response.ok)throw Error(typeof result.detail==='string'?result.detail:result.reason||'Request failed.')
     show(result)
     if(remove||result.input_kind==='schedule')await library.refetch()
   }catch(e){fail(e instanceof Error?e.message:'Connection lost. Check the app before retrying.')}
   finally{poll.abort();clearTimeout(timer);setBusy('');setRunning(undefined)}
 }
 return <div className="wf">
  <header><div><h1>Workflows</h1><p>Build a sequence once and run it on this PC.</p></div>
    <button className="wf-primary" disabled={locked||creating} onClick={()=>edit()}><Plus size={17}/>New workflow</button>
  </header>
  <BackgroundWorkflows locked={locked||creating}/>
  <Briefings/>
  <div className="wf-columns">
    <section aria-label="Saved routines" className="wf-list">
      <div className="wf-row"><h2>Saved routines · {saved.length}</h2>
        <button aria-label="Refresh workflows" disabled={library.isFetching||locked} onClick={()=>void library.refetch()}><RefreshCw size={15}/></button></div>
      {library.isError?<p role="alert">Could not load routines. Try refreshing.</p>:library.isLoading?<p>Loading…</p>:!saved.length&&<p>Routines saved in chat will appear here too.</p>}
      {saved.map(flow=><button className="wf-item" key={flow.id} disabled={locked||creating} aria-pressed={!creating&&active?.id===flow.id}
       onClick={()=>{reset();select(flow.id)}}><Flow size={18}/><span>{flow.name}<small>{flow.schedule&&flow.schedule.trigger+' · '}{flow.status==='saved'?flow.steps+(flow.steps===1?' step':' steps')+(flow.branches?' · conditional':''):'Needs review'}</small></span></button>)}
      {!!registered.length&&<><h2>Registered workflows</h2>{registered.map(x=><p key={x.id}>{x.name} · {x.steps} steps · {x.status}</p>)}</>}
    </section>
    <section className="wf-detail" aria-label="Workflow details">
     {creating?<><div className="wf-row"><h2>{preview?'Review steps':previous?'Edit routine':'New workflow'}</h2><button aria-label="Close editor" disabled={!!busy} onClick={()=>{reset();create(false)}}><X size={17}/></button></div>
       {preview?<><h3>{preview.name}</h3><Steps flow={preview}/><p>Windows will ask for approval to save. Saving won’t run these steps.</p>
       <div className="wf-actions"><button disabled={!!busy} onClick={()=>{setPreview(undefined);fail('')}}>Edit steps</button>
       <button className="wf-primary" disabled={!!busy} onClick={()=>void save(false)}>{previous?'Save changes':'Save routine'}</button></div></>:
       <form onSubmit={e=>{e.preventDefault();if(valid&&!busy)void save(true)}}>
        <label>Routine name<input value={name} disabled={!!busy||!!previous} maxLength={40} placeholder="Morning check" onChange={e=>setName(e.target.value)}/></label>
        <p>Use 2–40 characters, starting with a letter. Add one command per step or paste a sequence joined by “then”.</p>
        <datalist id="wf-samples">{samples.map(x=><option key={x} value={x}/>)}</datalist>
        <label>Run condition<select disabled={!!busy} value={condition} onChange={e=>setCondition(e.target.value)}>
         <option value="">Always run</option><option value="each-app">For each app</option>
         {library.data?.conditions?.map(c=><option key={c} value={c}>If {c}</option>)}
        </select></label>
        {looping?<>
          <label>Applications in order<input value={targets} disabled={!!busy} maxLength={230} placeholder="Editor, Studio" onChange={e=>setTargets(e.target.value)}/></label>
          <p>Separate two to four app names with commas. Aeris checks each step before moving on. Use up to twelve steps in total.</p>
          <datalist id="wf-controls">{['check Preview','select tab Details','verify Ready is visible','click Apply and verify Done appears'].map(x=><option key={x}>{x}</option>)}</datalist>
          <h3>Repeat in each app</h3>
          {fields(controls,setControls)}
        </>:<>
        {condition&&<h3>Then</h3>}
        {fields(rows,setRows)}
        {condition&&<><h3>Otherwise</h3>{fields(otherwise,setOtherwise,'Otherwise ')}</>}
        </>}
        <div className="wf-actions">
        <button className="wf-primary" disabled={!valid||!!busy}>Review steps</button></div>
        {sequence.length>850&&<p role="alert">Shorten the sequence to 850 characters.</p>}
       </form>}</>:active?<><div className="wf-row"><h3>{active.name}</h3><div className="wf-actions"><button disabled={locked||!active.command} onClick={()=>edit(active,true)}><Pencil size={15}/>Edit</button><button disabled={locked||!active.command} onClick={()=>edit(active)}><Copy size={15}/>Duplicate</button></div></div>
       {active.command?<><Steps flow={active}/><p>Say “Run routine {active.name}” or run it here.</p></>:<p>This command is no longer supported. Review it in chat with “List routines”.</p>}
       <div className="wf-actions"><button className="wf-primary" disabled={locked||!active.command} onClick={()=>void perform('Run routine '+active.name)}><Play size={15}/>Run routine</button>
       <button disabled={locked} onClick={()=>void perform('Remove routine '+active.name,'',true)}><Trash2 size={15}/>Remove</button></div>
       <RoutineSchedule key={active.id+active.schedule?.trigger} flow={active} locked={locked} send={text=>void perform(text)}/></>:
       !library.isLoading&&<div className="wf-empty"><FolderOpen size={34}/><h3>Start with a morning check</h3><p>Read PC health and show open tasks in one request.</p><button onClick={()=>{edit();setName('Morning check')}} disabled={locked}>Use these steps</button></div>}
       {error&&<p role="alert">{error}</p>}
       {busy?<div role="status">{busy}<WorkflowProgress run={running}/></div>:reply&&<div className="wf-output" role="status"><WorkflowProgress run={reply.workflow}/>{reply.choice?reply.reply.split('\n')[0]:reply.reply}
       {reply.choice&&<div className="wf-actions">{reply.choices?.map((x,i)=><button key={i} onClick={()=>void perform(String(i+1),reply.choice)}>{i+1}. {x}</button>)}<button onClick={()=>void perform('cancel',reply.choice)}>Cancel</button></div>}</div>}
    </section>
  </div>
 </div>
}
