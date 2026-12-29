import {useState} from 'react'
import {Clock,ChevronDown} from 'lucide-react'
import type {Workflow} from '../types'

const days=['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday']
const apps=['Notepad','Paint','Chrome','Edge','VLC','VS Code']
type Props={flow:Workflow,locked:boolean,send:(command:string)=>void}
export default function RoutineSchedule({flow,locked,send}:Props){
 const saved=flow.schedule
 const trigger=saved?.trigger||'daily at 09:00'
 const [when,setWhen]=useState(trigger.startsWith('when ')?'application':trigger.startsWith('at ')?'startup':trigger.split(' at ')[0])
 const [at,setAt]=useState(trigger.split(' at ')[1]||'09:00')
 const [app,setApp]=useState(apps.find(name=>trigger===('when '+name.toLowerCase()+' opens'))||apps[0])
 const byTime=!['application','startup'].includes(when)
 const rule=byTime?when+' at '+at:when==='startup'?'at Windows startup':'when '+app+' opens'
 return <section className="wf-schedule" aria-label="Schedule routine">
   <h2><Clock size={17}/>{saved?'Scheduled '+trigger:'Schedule'}</h2>
   <p>Runs on this PC while Aeris and background automations are on. Supports health checks, briefings, tasks, notes and reminders.</p>
   <div className="wf-times">
    <label>Trigger<select value={when} disabled={locked} onChange={e=>setWhen(e.target.value)}>
      <option value="daily">Daily</option><option value="weekdays">Weekdays</option>
      {days.map(d=><option key={d} value={'every '+d.toLowerCase()}>Every {d}</option>)}
      <option value="startup">Windows startup</option>
      <option value="application">App opens</option>
    </select></label>
    {byTime&&<label>Local time<input type="time" value={at} disabled={locked} onChange={e=>setAt(e.target.value)}/></label>}
    {when==='application'&&<label>Application<select value={app} disabled={locked} onChange={e=>setApp(e.target.value)}>
     {apps.map(a=><option key={a}>{a}</option>)}</select></label>}
   </div>
   <div className="wf-actions">
    <button type="button" disabled={locked||!flow.command||(byTime&&!at)||saved?.trigger.toLowerCase()===rule.toLowerCase()}
     onClick={()=>send('Schedule routine '+flow.name+' '+rule)}>{saved?'Change schedule':'Set schedule'}</button>
    {saved&&<button type="button" disabled={locked} onClick={()=>send('Unschedule routine '+flow.name)}>Cancel schedule</button>}
   </div>
   {saved&&<>
    <p>Editing this routine, changing its schedule or cancelling it clears the last five reports. Editing also stops scheduled runs.</p>
    {!saved.runs.length?<small>Waiting for the first run.</small>:saved.runs.map((run,i)=>
      <details key={run.time+i}><summary><ChevronDown size={15}/>{run.time} · {run.state} · Attempt {run.attempt}</summary>
       <div className="wf-output">{run.result}</div></details>)}
    {saved.runs.some(r=>r.state==='failed')&&<button disabled={locked} onClick={()=>send('Retry scheduled routine '+flow.name)}>Retry last failure</button>}
   </>}
 </section>
}
