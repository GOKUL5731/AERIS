import {useState} from 'react'
import {Link} from 'react-router-dom'
import {ArrowUpRight,Palette} from 'lucide-react'

function Preference({name,label,choices}:{name:string;label:string;choices:string[][]}){
 const id='aeris-'+name
 const [value,setValue]=useState(localStorage.getItem(id)||choices[0][0])
 return <label className="os-setting">{label}
  <select value={value} onChange={e=>{setValue(e.target.value);localStorage.setItem(id,e.target.value)}}>
   {choices.map(([key,text])=><option key={key} value={key}>{text}</option>)}
  </select>
 </label>
}
export default function Settings(){
 return <div className="os-settings">
  <h1>Settings</h1><p>Changes are saved in this browser.</p>
  <section><h2>Appearance</h2>
   <button className="os-setting" onClick={()=>document.querySelector<HTMLButtonElement>('button[aria-label="Appearance"]')?.click()}>Theme, spacing and motion <Palette size={19}/></button>
  </section>
  <section><h2>Conversation</h2>
   <Preference name="person" label="Companion" choices={[['man','Kai'],['woman','Mira']]}/>
   <Preference name="language" label="Language" choices={[['auto','Match my language'],['english','English'],['tanglish','Tanglish']]}/>
   <Preference name="register" label="Style" choices={[['auto','Follow the conversation'],['professional','Professional'],['friendly','Friendly']]}/>
   <Link className="os-setting" to="/presence">Open Aeris Live <ArrowUpRight size={17}/></Link>
  </section>
  <section><h2>System</h2>
   <div className="os-setting">Current server <code>{location.host}</code></div>
   <Link className="os-setting" to="/models">Language models <ArrowUpRight size={17}/></Link>
   <Link className="os-setting" to="/voice">Voice and microphone <ArrowUpRight size={17}/></Link>
   <Link className="os-setting" to="/security">Permissions and security <ArrowUpRight size={17}/></Link>
  </section>
 </div>
}
