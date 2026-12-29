import './workflowProgress.css'

export type RunProgress={
  total:number; verified:number; app:number; apps:number
  state:'running'|'waiting'|'completed'|'cancelled'|'stopped'
  checking:boolean
}

export function runLabel(run:RunProgress){
  return (run.apps>1?'App '+run.app+' of '+run.apps+' · ':'')+run.verified+' of '+run.total+' steps verified'
}

export default function WorkflowProgress({run}:{run?:RunProgress}){
  if(!run)return null
  const remaining=run.total-run.verified
  const state={running:'In progress',waiting:'Waiting for you',completed:'Complete',cancelled:'Cancelled',stopped:'Stopped'}[run.state]
  const detail=run.checking?'The last action still needs verification.':
    remaining>0&&run.state!=='running'&&run.state!=='waiting'
      ? (remaining===1?'1 step remains unverified.':remaining+' steps remain unverified.'):''
  return <span className="run-progress" data-state={run.state}>
    <span>{state} · {runLabel(run)}</span>
    <progress aria-label="Verified steps" value={run.verified} max={run.total}/>
    {detail&&<span>{detail}</span>}
  </span>
}
