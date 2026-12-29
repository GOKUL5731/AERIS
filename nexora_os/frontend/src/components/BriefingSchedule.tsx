import {useState} from 'react'
import {useQuery} from '@tanstack/react-query'
import {CalendarClock, History} from 'lucide-react'

const days=['daily','weekdays','every monday','every tuesday','every wednesday','every thursday','every friday','every saturday','every sunday']
export type ScheduleInfo={name:string;schedulable?:boolean;schedule?:string|null;latest?:{slot:string;running:number}}
type Report<T>={date:string;started:number;result:T|null}
type Props<T>={graph:ScheduleInfo;paused:boolean;refresh:()=>Promise<unknown>;request:<R>(path:string,body?:object)=>Promise<R>;display:(date:string,result:T)=>void}

export default function BriefingSchedule<T>({graph,paused,refresh,request,display}:Props<T>){
 const [editing,setEditing]=useState(false)
 const [history,setHistory]=useState(false)
 const [day,clock]=graph.schedule?.split(' at ')||['daily','09:00']
 const [cadence,setCadence]=useState(day)
 const [time,setTime]=useState(clock)
 const [error,setError]=useState('')
 const [busy,setBusy]=useState(false)
 const base='briefing/'+encodeURIComponent(graph.name)
 const past=useQuery({queryKey:['briefing-reports',graph.name,graph.latest?.slot,graph.latest?.running],enabled:history,
   queryFn:()=>request<{reports:Report<T>[]}>(base+'/reports')})
 async function save(rule:string|null){
   setBusy(true);setError('')
   try{
     await request(base+'/schedule',{rule})
     await refresh()
     setEditing(false)
   }catch(e){setError(e instanceof Error?e.message:'Could not save schedule.')}
   finally{setBusy(false)}
 }
 return <div className="briefing-timer">
   <div className="wf-actions">
     {graph.schedulable&&<button type="button" aria-expanded={editing} onClick={()=>{setCadence(day);setTime(clock);setEditing(!editing);setError('')}} disabled={busy}>
       <CalendarClock size={16}/>{graph.schedule||'Schedule'}
     </button>}
     {graph.latest&&<button type="button" aria-expanded={history} onClick={()=>setHistory(!history)}><History size={16}/>Reports · {graph.latest.running?'Running':graph.latest.slot}</button>}
   </div>
   {paused&&graph.schedule&&<p>Background automations are paused on this PC.</p>}
   {editing&&<form onSubmit={e=>{e.preventDefault();void save(cadence+' at '+time)}}>
     <div className="wf-actions">
       <label>Repeat<select value={cadence} onChange={e=>setCadence(e.target.value)}>{days.map(d=><option key={d} value={d}>{d[0].toUpperCase()+d.slice(1)}</option>)}</select></label>
       <label>PC time<input type="time" required value={time} onChange={e=>setTime(e.target.value)}/></label>
     </div>
     <p>Runs while Aeris is open or in the Windows tray. Missed runs catch up the same day. The last seven reports stay on this PC.</p>
     <div className="wf-actions">
       <button className="wf-primary" disabled={busy||!time}>Save schedule</button>
       {graph.schedule&&<button type="button" disabled={busy} onClick={()=>void save(null)}>Turn off schedule</button>}
     </div>
   </form>}
   {error&&<p role="alert">{error}</p>}
   {history&&<div className="wf-actions">
     {past.isLoading&&<p>Loading reports…</p>}
     {past.isError&&<p role="alert">Could not load reports.</p>}
     {past.data?.reports.map(r=><button key={r.date} disabled={!r.result} onClick={()=>r.result&&display(r.date,r.result)}>
       {r.date} · {new Date(r.started*1000).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'})}{!r.result?' · Running':''}
     </button>)}
   </div>}
 </div>
}
