import React, {useState} from 'react'
import {useQuery} from '@tanstack/react-query'
import {ArrowRight, Check, Download, Globe, Loader2, RefreshCw, Shield, X} from 'lucide-react'
import {api, BrowserObservation} from '../lib/api'
import GenericModulePage from './GenericModulePage'

export default function Applications() {
  const [tab, setTab] = useState<'browser' | 'registry'>('browser')
  const [url, setUrl] = useState('')
  const [objective, setObjective] = useState('')
  const [approved, setApproved] = useState(false)
  const [visible, setVisible] = useState(false)
  const [session, setSession] = useState('')
  const [observation, setObservation] = useState<BrowserObservation | null>(null)
  const [selected, setSelected] = useState<number | null>(null)
  const [draft, setDraft] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [verified, setVerified] = useState(false)
  const status = useQuery({queryKey: ['browser-status'], queryFn: api.browserStatus, retry: false, refetchInterval: 10000})
  let origin = ''
  try { const parsed = new URL(url); if (/^https?:$/.test(parsed.protocol)) origin = parsed.origin } catch {}
  const run = async (operation: () => Promise<void>) => {
    if (busy) return
    setBusy(true); setError('')
    try { await operation() } catch (failure) { setError(failure instanceof Error ? failure.message : String(failure)) }
    finally { setBusy(false) }
  }
  const accept = (result: BrowserObservation) => {
    if (!result.ok) throw new Error(result.error || 'Browser operation did not verify')
    setObservation(result); setSelected(null); setVerified(false)
  }
  const open = () => run(async () => {
    const goal = await api.createGoal(objective.trim())
    const result = await api.createBrowserSession(goal.goal.id, url, [origin], visible)
    if (!result.ok || !result.session_id) throw new Error(result.error || 'Browser session unavailable')
    setSession(result.session_id); accept(result)
    await status.refetch()
  })
  const refresh = () => run(async () => accept(await api.browserAction(session, 'observe')))
  const fill = () => run(async () => {
    const result = await api.browserAction(session, 'fill', {observation_id: observation?.observation_id, control_id: selected, text: draft})
    if (!result.ok || result.verification?.verified !== true) throw new Error(result.error || 'Draft readback did not match')
    accept(await api.browserAction(session, 'observe'))
    setVerified(true)
  })
  const close = () => run(async () => {
    await api.closeBrowserSession(session)
    setSession(''); setObservation(null); setSelected(null); setDraft(''); setVerified(false)
    await status.refetch()
  })
  const exportDraft = () => run(async () => {
    const result = await api.browserAction(session, 'export', {observation_id: observation?.observation_id, control_id: selected, text: draft})
    if (!result.ok || result.verification?.verified !== true || !result.artifact) throw new Error(result.error || 'Draft export did not verify')
    const bytes = new TextEncoder().encode(result.artifact.content)
    const hash = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes)), value => value.toString(16).padStart(2, '0')).join('')
    if (hash !== result.artifact.sha256) throw new Error('Export checksum mismatch')
    const download = URL.createObjectURL(new Blob([bytes], {type: 'application/json'}))
    const link = document.createElement('a')
    link.href = download; link.download = 'aeris-draft.json'; link.click()
    setTimeout(() => URL.revokeObjectURL(download), 1000)
    accept(await api.browserAction(session, 'observe'))
  })
  return <div className="p-4 sm:p-6 space-y-5 min-w-0">
    <header className="flex flex-wrap items-center justify-between gap-3 border-b border-outline-variant/20 pb-4">
      <h1 className="text-2xl font-semibold">Applications</h1>
      <span className="text-xs font-mono text-outline">{status.isPending ? 'CHECKING' : status.isError ? 'LOCAL BACKEND UNAVAILABLE' : status.data?.status}</span>
    </header>
    <div role="tablist" aria-label="Application views" className="flex gap-1 border-b border-outline-variant/20">
      {(['browser', 'registry'] as const).map(value => <button key={value} role="tab" aria-selected={tab === value} onClick={() => setTab(value)} className={`px-4 py-2 text-sm border-b-2 ${tab === value ? 'border-primary text-primary' : 'border-transparent text-outline'}`}>{value === 'browser' ? 'Browser workspace' : 'Registry'}</button>)}
    </div>
    {tab === 'registry' ? <GenericModulePage title="Application registry" icon="apps" desc="Registered application connections" targetType="apps" /> : <>
      {!session && !!status.data?.sessions?.length && <section aria-label="Existing browser sessions" className="border-b border-outline-variant/20 pb-4 space-y-2">
        <h2 className="text-sm font-semibold">Existing sessions</h2>
        {status.data.sessions.map(row => <div key={row.session_id} className="flex items-center gap-3 text-sm min-w-0">
          <span className="flex-1 min-w-0 break-all">{row.origins.join(', ')}</span><span className="text-xs text-outline">{row.state}</span>
          <button title="Inspect session" aria-label="Inspect session" disabled={busy || row.state !== 'OPEN'} onClick={() => run(async () => {accept(await api.browserAction(row.session_id, 'observe')); setSession(row.session_id)})} className="p-2 disabled:opacity-40"><ArrowRight size={16} /></button>
          <button title="Close session" aria-label="Close session" disabled={busy} onClick={() => run(async () => {await api.closeBrowserSession(row.session_id); await status.refetch()})} className="p-2 disabled:opacity-40"><X size={16} /></button>
        </div>)}
      </section>}
      {!session ? <form onSubmit={event => {event.preventDefault(); if (approved && origin && objective.trim()) open()}} className="max-w-2xl space-y-4">
        <label className="block text-sm space-y-2"><span>Goal</span><input required maxLength={4000} value={objective} onChange={event => setObjective(event.target.value)} className="w-full p-3 rounded border border-outline-variant/30 bg-surface-container" /></label>
        <label className="block text-sm space-y-2"><span>URL</span><input required type="url" maxLength={2048} value={url} onChange={event => {setUrl(event.target.value); setApproved(false)}} className="w-full p-3 rounded border border-outline-variant/30 bg-surface-container" /></label>
        <label className="flex items-start gap-2 text-sm break-all"><input type="checkbox" checked={approved} disabled={!origin} onChange={event => setApproved(event.target.checked)} className="mt-1 shrink-0" /><span>Approve origin {origin || '(no origin selected)'}</span></label>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={visible} onChange={event => setVisible(event.target.checked)} />Visible isolated browser</label>
        <button type="submit" disabled={busy || !approved || !origin || !objective.trim() || !status.data?.runtime_discovered} className="inline-flex items-center gap-2 px-4 py-2 rounded bg-primary text-surface disabled:opacity-40">{busy ? <Loader2 size={16} className="animate-spin" /> : <Globe size={16} />}Open session</button>
      </form> : <section aria-label="Browser session" className="space-y-4">
        <div className="flex flex-wrap justify-between gap-3 border-b border-outline-variant/20 pb-3">
          <div className="min-w-0"><h2 className="font-semibold break-words">{observation?.title || 'Browser session'}</h2><p className="text-xs text-outline break-all">{observation?.origin}</p></div>
          <div className="flex gap-2 items-start"><button title="Refresh observation" aria-label="Refresh observation" onClick={refresh} disabled={busy} className="p-2 border border-outline-variant/30 rounded disabled:opacity-40"><RefreshCw size={17} /></button><button title="Close session" aria-label="Close session" onClick={close} disabled={busy} className="p-2 border border-outline-variant/30 rounded disabled:opacity-40"><X size={17} /></button></div>
        </div>
        <div className="flex items-center gap-2 text-xs text-outline"><Shield size={14} />ISOLATED DRAFT · SUBMISSIONS DISABLED</div>
        {status.data?.supported_actions?.includes('export') && <button aria-label="Export selected draft" title="Export selected draft" onClick={exportDraft} disabled={busy || selected === null} className="p-2 border border-outline-variant/30 rounded disabled:opacity-40"><Download size={18}/></button>}
        <div className="grid md:grid-cols-2 gap-5">
          <div className="min-w-0 space-y-2"><h3 className="text-sm font-semibold">Observed fields</h3>{!observation?.controls?.length && <p className="text-sm text-outline">No visible editable fields</p>}{observation?.controls?.map(control => <button key={control.id} disabled={busy || control.protected} onClick={() => {setSelected(control.id); setVerified(false)}} aria-pressed={selected === control.id} className={`w-full flex items-center justify-between gap-2 text-left p-3 rounded border text-sm break-words ${selected === control.id ? 'border-primary bg-primary/10' : 'border-outline-variant/20'} disabled:opacity-40`}><span className="min-w-0 break-words">{control.label || `Field ${control.id + 1}`}</span>{control.protected && <Shield size={14} className="shrink-0" />}</button>)}</div>
          <div className="min-w-0 space-y-3"><label className="block text-sm space-y-2"><span>Draft value</span><textarea value={draft} maxLength={10000} onChange={event => {setDraft(event.target.value); setVerified(false)}} rows={7} disabled={busy || selected === null} className="w-full resize-y p-3 rounded border border-outline-variant/30 bg-surface-container disabled:opacity-40" /></label><button onClick={fill} disabled={busy || selected === null} className="inline-flex items-center gap-2 px-4 py-2 rounded bg-primary text-surface disabled:opacity-40">{busy ? <Loader2 size={16} className="animate-spin" /> : <ArrowRight size={16} />}Fill draft</button>{verified && <p role="status" className="flex items-center gap-2 text-sm text-primary"><Check size={16} />Exact readback verified</p>}</div>
        </div>
      </section>}
      {error && <p role="alert" className="text-sm text-error break-words">{error}</p>}
    </>}
  </div>
}
