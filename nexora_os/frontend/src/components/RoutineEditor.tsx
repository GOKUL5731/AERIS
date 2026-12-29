import {useState} from 'react'
import {ArrowDown, ArrowUp, Plus, Trash2, X} from 'lucide-react'

const options=['System health','Check performance','List Windows services','Daily briefing','List tasks','List reminders','List notes','Open Calculator','Open Notepad','Open Paint','Open File Explorer','Wi-Fi status','Bluetooth status','Add task','Remember','Remind me in 25 minutes to']
type Node={action:string, value:string}
const node=(action:string):Node=>({action,value:''})
const hasValue=(action:string)=>options.slice(-3).includes(action)

export default function RoutineEditor({close,draft}:{close:()=>void,draft:(command:string)=>void}){
  const [name,setName]=useState('work mode')
  const [nodes,setNodes]=useState([node('System health'),node('List tasks')])
  const commands=nodes.map(({action,value})=>hasValue(action)?action+' '+value.trim():action)
  const sequence=commands.join(' then ')
  const valid=/^[a-z][a-z0-9 -]{1,39}$/i.test(name.trim())&&sequence.length<=850&&nodes.every(({action,value})=>
    !hasValue(action)||Boolean(value.trim()&&!/\bthen\b/i.test(value)))
  function move(i:number,j:number){
    const next=[...nodes]
    next.splice(j,0,...next.splice(i,1))
    setNodes(next)
  }
  function change(i:number,next:Node){setNodes(nodes.map((n,k)=>k===i?next:n))}
  return <div className="style-sheet routine-builder" role="dialog" aria-label="Build workflow" onKeyDown={e=>{if(e.key==='Escape')close()}}>
    <button onClick={close} aria-label="Close editor"><X/></button>
    <h3>Build workflow</h3>
    <label>When I say<input autoFocus value={name} maxLength={40} onChange={e=>setName(e.target.value)} /></label>
    <p>Run up to five actions in order. Use a name that starts with a letter and has at least two characters.</p>
    <ol>{nodes.map(({action,value},i)=><li key={i}>
      <div><strong>{i+1}</strong><select aria-label={'Action '+(i+1)} value={action} onChange={e=>change(i,node(e.target.value))}>
        {options.map(x=><option key={x}>{x}</option>)}
      </select>
      <button aria-label={'Move step '+(i+1)+' up'} disabled={!i} onClick={()=>move(i,i-1)}><ArrowUp/></button>
      <button aria-label={'Move step '+(i+1)+' down'} disabled={i===nodes.length-1} onClick={()=>move(i,i+1)}><ArrowDown/></button>
      <button aria-label={'Remove step '+(i+1)} disabled={nodes.length===1} onClick={()=>setNodes(nodes.filter((_,k)=>k!==i))}><Trash2/></button></div>
      {hasValue(action)&&<input aria-label={'Text for step '+(i+1)} placeholder="Text without the word “then”" maxLength={140} value={value} onChange={e=>change(i,{action,value:e.target.value})}/>}
    </li>)}</ol>
    <button disabled={nodes.length>=5} onClick={()=>setNodes([...nodes,node('List reminders')])}><Plus/>Add step</button>
    <p>{sequence}</p>
    <button className="routine-draft" disabled={!valid} onClick={()=>draft('Save routine '+name.trim()+': '+sequence)}>Review in chat</button>
    <p>Send the draft to save. Say “Run routine {name}” to start it.</p>
  </div>
}
