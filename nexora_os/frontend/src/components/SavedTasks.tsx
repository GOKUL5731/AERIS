import React,{useState} from 'react'

export type SavedTask={number:string,app:string,steps:number,parts:string[],expires:number}

export default function SavedTasks({tasks,disabled,send}:{tasks:SavedTask[],disabled:boolean,send:(command:string)=>void}){
  const [removing,setRemoving]=useState('')
  return <section className="saved-desktop" aria-label="Saved desktop tasks">
    <strong>Saved on this PC</strong>
    {tasks.map(task=>{
      const expiry=new Date(task.expires*1000)
      const expired=expiry.getTime()<=Date.now()
      return <div className="saved-entry" key={task.number}>
        <details>
          <summary>{task.app} · {task.steps} {task.steps===1?'step':'steps'} left</summary>
          <ol>{task.parts.map((part,i)=><li key={i}>{part}</li>)}</ol>
        </details>
        <div className="saved-meta">#{task.number} · {expired?'Expired':'Expires '+expiry.toLocaleString(undefined,{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'})}</div>
        <div className="saved-actions">
          {removing===task.number?<>
            <span>Remove this saved plan?</span>
            <button type="button" disabled={disabled} onClick={()=>setRemoving('')}>Keep</button>
            <button type="button" disabled={disabled||expired} onClick={()=>send('Forget saved desktop task '+task.number)}>Remove</button>
          </>:<>
            <button type="button" disabled={disabled||expired} onClick={()=>send('Resume saved desktop task '+task.number)}>Review windows</button>
            <button type="button" disabled={disabled||expired} onClick={()=>setRemoving(task.number)}>Forget</button>
          </>}
        </div>
      </div>
    })}
  </section>
}
