import {useEffect,useRef,useState} from 'react'
import {Flame,Palette,Check,X,Moon,Sun,Waves} from 'lucide-react'

const themes=[{key:'ember',label:'Ember',icon:Flame},{key:'arc',label:'Arc blue',icon:Moon},{key:'ocean',label:'Ocean',icon:Waves},{key:'day',label:'Daylight',icon:Sun}]
const chatSizes=['14','16','18','20']
function chatSize(){const size=localStorage.getItem('aeris.chatSize');return size&&chatSizes.includes(size)?size:'14'}
export function applyAppearance(){
 const root=document.documentElement
 root.style.setProperty('--chat-text',chatSize()+'px')
 root.dataset.theme=themes.find(t=>t.key===localStorage.getItem('aeris.theme'))?.key||'ember'
 root.classList.toggle('dark',root.dataset.theme!=='day')
 root.classList.toggle('os-still',localStorage.getItem('aeris.motion')==='off')
 root.classList.toggle('os-dense',localStorage.getItem('aeris.density')==='compact')
}
export default function Appearance(){
 const ref=useRef<HTMLDialogElement>(null)
 const [theme,setTheme]=useState(themes.find(t=>t.key===localStorage.getItem('aeris.theme'))?.key||'ember')
 const [still,setStill]=useState(localStorage.getItem('aeris.motion')==='off')
 const [size,setSize]=useState(chatSize)
 const [compact,setCompact]=useState(localStorage.getItem('aeris.density')==='compact')
 useEffect(()=>{
  localStorage.setItem('aeris.chatSize',size)
  localStorage.setItem('aeris.theme',theme)
  localStorage.setItem('aeris.motion',still?'off':'on')
  localStorage.setItem('aeris.density',compact?'compact':'normal')
  applyAppearance()
 },[theme,still,compact,size])
 return <>
 <button title="Appearance" aria-label="Appearance" onClick={()=>ref.current?.showModal()}><Palette size={19}/></button>
 <dialog ref={ref} className="os-palette os-appearance" aria-label="Appearance" onClick={e=>{if(e.target===ref.current)ref.current.close()}}>
 <form method="dialog"><strong>Appearance</strong><button aria-label="Close appearance"><X size={18}/></button></form>
 <div>{themes.map(({key,label,icon:Icon})=><button key={key} aria-pressed={theme===key} onClick={()=>setTheme(key)}><Icon size={18}/>{label}<span className={'swatch '+key}/>{theme===key&&<Check size={17}/>}</button>)}
 <label>Chat text size<select value={size} onChange={event=>setSize(event.target.value)}>
   {chatSizes.map((value,index)=><option key={value} value={value}>{['Small','Standard','Large','Extra large'][index]}</option>)}
 </select></label>
 <label>Compact layout<input type="checkbox" checked={compact} onChange={e=>setCompact(e.target.checked)}/></label>
 <label>Reduce motion<input type="checkbox" checked={still} onChange={e=>setStill(e.target.checked)}/></label>
 </div>
 </dialog></>
}
