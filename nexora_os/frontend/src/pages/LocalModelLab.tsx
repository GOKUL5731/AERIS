import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { RefreshCw, ArrowUp } from 'lucide-react'

type Score = { role: string; passed: number; total: number; ms: number }
type LocalList = { available: boolean; chat?: string[]; models: {name:string; bytes:number; scores:Score[]}[] }
const roles: Record<string,string> = {MAIN:'Reasoning', FAST:'Quick replies', CODING:'Code'}

export default function LocalModelLab() {
  const [choice,choose]=useState('')
  const [prompt,write]=useState('')
  const [result,show]=useState('')
  const [busy,setBusy]=useState(false)
  const inventory=useQuery<LocalList>({
    queryKey:['local-chat-models'],
    queryFn:async()=>{
      const response=await fetch('/api/models/local-chat',{cache:'no-store'})
      if(!response.ok)throw Error('Model list unavailable')
      return response.json()
    },retry:false,refetchOnWindowFocus:false,
  })
  const models=inventory.data?.models||[]
  const chat=inventory.data?.chat||[]
  const selected=models.find(m=>m.name===choice)?.name||chat[0]||models[0]?.name
  async function run(){
    if(!selected||!prompt.trim()||busy)return
    setBusy(true)
    show('')
    try{
      const response=await fetch('/api/presence/turn',{method:'POST',headers:{'Content-Type':'application/json','X-Aeris':'live'},
        body:JSON.stringify({text:'Ask '+selected+' '+prompt.trim()})})
      const data=await response.json()
      if(!response.ok||data.model!==selected)throw Error(typeof data.detail==='string'?data.detail:'The selected model did not respond.')
      show(selected+' · '+data.reply)
    }catch(err){show(err instanceof Error?err.message:'Cannot connect to Aeris.')}
    finally{setBusy(false)}
  }
  return <section aria-label="Local chat models" className="border border-outline-variant/30 bg-surface-container-low/60 rounded-lg p-4">
    <div className="flex items-center justify-between gap-2">
      <h2 className="text-body-md font-semibold text-on-surface">Try a local model</h2>
      <button aria-label="Refresh local models" onClick={()=>void inventory.refetch()} disabled={busy||inventory.isFetching} className="p-2 text-primary"><RefreshCw size={17}/></button>
    </div>
    <p className="text-body-sm text-on-surface-variant mb-3">Runs on this PC. Selecting a model here only changes this test.</p>
    {inventory.isLoading?<p>Checking Ollama…</p>:!inventory.data?.available?<p role="alert">Start Ollama and refresh the model list.</p>:!models.length?<p>No compatible local chat models installed.</p>:<>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        {models.map(m=><button type="button" key={m.name} aria-pressed={selected===m.name} disabled={busy}
          onClick={()=>{choose(m.name);show('')}}
          className={'text-left rounded-lg border p-3 min-w-0 '+(selected===m.name?'border-primary bg-primary/10':'border-outline-variant/25')}>
          <span className="flex flex-wrap items-center justify-between gap-2"><strong className="text-on-surface break-all">{m.name}</strong><span className="text-label-sm text-primary">{m.name===chat[0]?'Default chat':m.name===chat[1]?'Chat backup':'Installed'}</span></span>
          <span className="block text-label-sm text-on-surface-variant mt-1">{(m.bytes/1e9).toFixed(1)} GB on disk</span>
          {m.scores.map(s=><span className="flex justify-between gap-2 text-label-sm mt-1" key={s.role}><span>{roles[s.role]||s.role}</span><span>{s.passed}/{s.total} · {s.ms} ms</span></span>)}
        </button>)}
      </div>
      <p className="text-label-sm text-on-surface-variant my-3">Scores show fixed questions passed and median response time after warm-up. Say “Benchmark my models” to refresh them.</p>
      <form className="flex items-center gap-2" onSubmit={e=>{e.preventDefault();void run()}}>
        <input className="rounded-lg border border-outline-variant/50 p-3 min-w-0 flex-1 bg-transparent text-on-surface" aria-label="Test message" value={prompt} disabled={busy} onChange={e=>write(e.target.value)} placeholder="Ask the selected model…" maxLength={1500}/>
        <button className="rounded-full bg-primary text-on-primary p-3 disabled:opacity-50" aria-label="Ask selected model" disabled={busy||!prompt.trim()}><ArrowUp size={18}/></button>
      </form>
      <div role="status" className="whitespace-pre-wrap break-words mt-3 text-body-sm">{busy?'Waiting for '+selected+'…':result}</div>
    </>}
  </section>
}

