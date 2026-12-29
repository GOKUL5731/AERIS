import {useState} from 'react'
import {Play,ShieldCheck,ChevronDown} from 'lucide-react'

type Tool={name:string,argument:string,granted:boolean,enabled:boolean,schema:unknown}
type Server={name:string,id:string,installed:string|null,enabled:boolean,version:string,status:string,
 permission:string,timeout:number,checked:string|null,health:string,tools:Tool[]}
type Props={servers:Server[],run:(command:string)=>Promise<void>,busy:boolean}
const labels:Record<string,string>={memory_status:'Memory usage',cpu_status:'CPU load',disk_status:'Free disk space',
 repository_info:'Repository details',find_repositories:'Repository search'}
const status:Record<string,string>={READY:'Enabled',AVAILABLE:'Available',DISABLED:'Disabled',UPDATE:'Update needed',ERROR:'Check failed'}

export default function ServerControls({servers,run,busy}:Props){
 const [values,setValues]=useState<Record<string,string>>({})
 return <div className="mcp-list">
 {servers.map(server=>{
   const id=server.id
   const updated=server.status!=='UPDATE'
   const action=(verb:string)=>void run(verb+' '+id+' plugin')
   return <section key={id} aria-label={server.name} className="mcp-server">
    <div className="mcp-heading"><h2>{server.name}</h2>
     <span data-state={server.status}>{status[server.status]}</span>
     <small>v{server.installed||server.version}</small></div>
    <p className="mcp-access"><ShieldCheck size={16}/>{server.permission}</p>
    <div className="mcp-buttons">
     {!server.installed?<button disabled={busy} onClick={()=>action('Install')}>Install {id} plugin</button>:<>
      {updated&&<button disabled={busy} onClick={()=>action(server.enabled?'Disable':'Enable')}>{server.enabled?'Disable':'Enable'} server</button>}
      {server.enabled&&<button disabled={busy} onClick={()=>action('Test')}>Test connection</button>}
      <button disabled={busy} onClick={()=>action('Update')}>{updated?'Recheck version':'Update to v'+server.version}</button>
      <button disabled={busy} onClick={()=>action('Remove')}>Remove</button>
      {updated&&<label>Timeout <select disabled={busy} value={server.timeout} onChange={e=>void run('Set '+id+' timeout '+e.target.value)}>
       {[10,20,30,60].map(n=><option key={n} value={n}>{n}s</option>)}</select></label>}
     </>}
    </div>
    {server.checked&&<p>Last check · {server.health} · {new Date(server.checked).toLocaleString()}</p>}
    {server.tools.map(tool=>{
      const value=values[tool.name]?.trim()||''
      const cmd=id+' tool '+tool.name
      return <div className="mcp-tool" key={tool.name}>
       <div><b>{labels[tool.name]||tool.name}</b><code>{tool.name}</code></div>
       {tool.argument&&tool.enabled&&<input aria-label={tool.argument} placeholder={tool.argument==='topic'?'Public topic':'owner/repository'}
        maxLength={tool.argument==='topic'?80:140} value={values[tool.name]||''}
        onChange={e=>setValues({...values,[tool.name]:e.target.value})}/>}
       {server.enabled&&<div className="mcp-buttons">
        <button disabled={busy} onClick={()=>void run((tool.granted?'Disable ':'Enable ')+cmd)}>{tool.granted?'Disable':'Enable'} tool</button>
        {tool.enabled&&<button aria-label={'Run '+tool.name} disabled={busy||!!tool.argument&&!value}
         onClick={()=>void run(('Run '+cmd+' '+value).trim())}><Play size={13}/> Run</button>}
       </div>}
       {!!tool.schema&&<details><summary><ChevronDown size={13}/>Input schema</summary>
        <pre>{JSON.stringify(tool.schema,null,2)}</pre></details>}
      </div>
    })}
   </section>
 })}
 </div>
}
