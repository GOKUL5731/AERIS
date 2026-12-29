import {Check,ArrowRight,RefreshCw} from 'lucide-react'

type Score={passed:number,total:number,ms:number}
type Comparison={role:string,label:string,current:string|null,proposed:string|null,qualified:boolean,
 baseline:Score|null,candidate:Score|null,delta_ms:number|null}
type Review={active:number|null,latest:number|null,measured:number|null,roles:Comparison[],issues:string[],
 health:{model:string,role:string,calls:number,failures:number,consecutive:number}[],
 events:{time:number,action:string,reason:string}[],limit:number,can_apply:boolean}
type Props={review?:Review,available?:boolean,loading:boolean,busy:boolean,run:(task:string)=>Promise<void>}
function model(name:string|null,s:Score|null){
 return <div><b>{name||'Unavailable'}</b><small>{s?s.passed+'/'+s.total+' checks · '+s.ms+' ms':'No matching score'}</small></div>
}
export default function RoutingReview({review,available,loading,busy,run}:Props){
 return <section className="route-review" aria-label="Model selection">
  <h2>Model selection</h2>
  {loading&&!review?<p>Checking local models…</p>:!available?<p>Local models unavailable. Start Ollama and refresh.</p>:<>
   <p>{review?.active?'Active profile #'+review.active:'Using default model selection'}
    {review?.measured?' · Last benchmark '+new Date(review.measured*1000).toLocaleString():''}</p>
   {review?.issues.map(issue=><p key={issue}>{issue}</p>)}
   {review?.latest?<div className="route-table">
    <div className="route-head"><span>Task</span><span>Current</span><span>After applying</span></div>
    {review.roles.map(row=><div className="route-row" key={row.role}>
      <div><b>{row.label}</b><small>{!row.qualified?'Default selection':row.current===row.proposed?'Same model':
        row.delta_ms===null?'New selection':!row.delta_ms?'Same median':Math.abs(row.delta_ms)+' ms '+(row.delta_ms>0?'faster':'slower')}</small></div>
      {model(row.current,row.baseline)}
      <div className="route-next">{row.current===row.proposed?<Check size={15}/>:<ArrowRight size={15}/>}
       {model(row.proposed,row.candidate)}</div>
    </div>)}
   </div>:<p>Benchmark the installed models to compare speed and accuracy on fixed tasks.</p>}
   <p>Times are medians after warm-up. Only models passing every check for a task can override defaults. Windows asks before applying changes. {review?.limit??3} consecutive failures for one measured role restore the previous profile.</p>
   <div className="local-actions">
    <button disabled={busy} onClick={()=>run('Benchmark my models')}>Benchmark models <RefreshCw size={15}/></button>
    <button disabled={busy||!review?.can_apply} onClick={()=>run('Apply model recommendations')}>Apply recommendations</button>
    <button disabled={busy||!review?.active} onClick={()=>run('Rollback model selection')}>Restore previous</button>
   </div>
   {review?.health.map(h=><p key={h.role+h.model}>{h.role} · {h.model} · {h.calls} requests · {h.failures} failed · {h.consecutive} consecutive failures</p>)}
   {!!review?.events.length&&<details open={review.events[0].action==='automatic rollback'}>
    <summary>Recent changes · {review.events[0].action}</summary>
    {review.events.map((e,i)=><p key={i}>{new Date(e.time*1000).toLocaleString()} · {e.action} · {e.reason}</p>)}
   </details>}
  </>}
 </section>
}
