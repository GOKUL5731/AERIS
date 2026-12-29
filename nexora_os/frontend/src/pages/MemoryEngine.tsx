import React, { useState, useEffect, useRef } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api } from '../lib/api'
import {localTime} from '../lib/time'
import {Download, Pencil, Trash2, Save, X} from 'lucide-react'

export default function MemoryEngine() {
  const [activeTab, setActiveTab] = useState('working')
  const [search, setSearch] = useState('')
  const [editing, setEditing] = useState<any>(null)
  const [draft, setDraft] = useState('')
  const [busy, setBusy] = useState(false)
  const [operationError, setOperationError] = useState('')
  const correctionDialog = useRef<HTMLDialogElement>(null)
  useEffect(() => { if (editing && !correctionDialog.current?.open) correctionDialog.current?.showModal() }, [editing])
  const local = ['127.0.0.1', 'localhost', '[::1]'].includes(location.hostname)
  async function mutate(operation: () => Promise<unknown>) {
    setBusy(true); setOperationError('')
    try { await operation(); setEditing(null); await refetch() }
    catch (err) { setOperationError(err instanceof Error ? err.message : 'Memory operation failed') }
    finally { setBusy(false) }
  }

  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ['memory', activeTab],
    queryFn: () => api.getMemory(activeTab),
    refetchInterval: 5000,
  })

  const entries = data?.entries || []
  const filtered = entries.filter((e: any) =>
    !search || JSON.stringify(e).toLowerCase().includes(search.toLowerCase())
  )

  const tabs = ['working', 'episodic', 'semantic', 'procedural']
  const tabColors: Record<string, string> = {
    working: 'text-primary border-primary',
    episodic: 'text-secondary border-secondary',
    semantic: 'text-tertiary border-tertiary',
    procedural: 'text-error border-error',
  }

  return (
    <div className="flex flex-col gap-6 p-6">
      {/* Header */}
      <section className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-outline-variant/20 pb-4">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-headline-md font-headline-md text-on-surface font-semibold">Memory Engine</h1>
          </div>
          <p className="text-body-sm font-body-sm text-on-surface-variant">Cognitive memory store across all types</p>
        </div>
        <div className="flex items-center gap-2">
          {local && <a href="/api/memory/export" download="aeris-memory.json" aria-label="Export memory" title="Export memory" className="p-2"><Download size={18}/></a>}
          <button aria-label="Refresh" title="Refresh memory" onClick={() => refetch()} className="flex items-center gap-1.5 bg-surface-container-low hover:bg-surface-container text-on-surface-variant border border-outline-variant/30 px-3 py-1.5 rounded text-label-sm font-label-sm transition-all">
            <span aria-hidden="true" className="material-symbols-outlined text-sm">refresh</span>
            Refresh
          </button>
          <span className="text-label-xs font-label-xs px-2 py-1 bg-surface-container rounded border border-outline-variant/20 text-on-surface-variant">
            {entries.length} entries
          </span>
        </div>
      </section>

      {/* Memory Type Tabs */}
      <div className="flex flex-wrap items-center gap-1 bg-surface-container-low/50 p-1 rounded-lg border border-outline-variant/20 w-fit max-w-full">
        {tabs.map(tab => (
          <button
            key={tab}
            onClick={() => setActiveTab(tab)}
            className={`px-4 py-1.5 rounded-md text-label-sm font-label-sm capitalize transition-all border-b-2 ${
              activeTab === tab
                ? `bg-surface-container ${tabColors[tab]} border-current font-semibold`
                : 'text-outline border-transparent hover:text-on-surface-variant'
            }`}
          >
            {tab}
          </button>
        ))}
      </div>

      {/* Search */}
      <div className="flex items-center gap-2 bg-surface-container-low border border-outline-variant/30 rounded-lg px-3 py-2 w-full max-w-md">
        <span className="material-symbols-outlined text-outline text-base">search</span>
        <input
          value={search}
          aria-label="Search memory"
          onChange={e => setSearch(e.target.value)}
          placeholder="Search memory entries..."
          className="flex-1 bg-transparent text-body-sm font-body-sm text-on-surface placeholder:text-outline focus:outline-none"
        />
      </div>

      {/* Memory Entries */}
      {operationError && <p role="alert" className="text-sm text-error">{operationError}</p>}
      {isError ? <p role="alert" className="text-sm text-error">{error instanceof Error ? error.message : 'Memory unavailable'}</p> : isLoading ? (
        <div className="flex items-center justify-center py-20 text-outline">
          <span className="material-symbols-outlined animate-spin text-2xl mr-2">progress_activity</span>
          Loading memory...
        </div>
      ) : filtered.length === 0 ? (
        <div className="flex flex-col items-center justify-center py-20 gap-3 text-on-surface-variant">
          <span className="material-symbols-outlined text-4xl opacity-40">memory</span>
          <p className="text-body-md font-body-md">No {activeTab} memory entries found</p>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
          {filtered.map((entry: any, i: number) => (
            <div key={entry.id || i} className="bg-surface-container-low/60 border border-outline-variant/20 rounded-lg p-4 flex flex-col gap-2 hover:border-outline-variant/40 transition-all">
              <div className="flex items-start justify-between gap-2">
                <span className={`text-label-xs font-label-xs px-2 py-0.5 rounded capitalize ${tabColors[activeTab]} bg-current/10`}>
                  {entry.memory_type || entry.type || activeTab}
                </span>
                <span className="text-label-xs font-label-xs text-outline font-mono">
                  {localTime(entry.timestamp ?? entry.created_at)}
                </span>
              </div>
              <p className="text-body-sm font-body-sm text-on-surface leading-relaxed line-clamp-3">
                {typeof entry.content === 'string' ? entry.content : JSON.stringify(entry.content)}
              </p>
              {local && <div className="flex gap-2">
                <button aria-label="Correct memory" title="Correct memory" disabled={busy || ['local_execution', 'browser_execution'].includes(entry.metadata?.source)} onClick={() => {setEditing(entry); setDraft(entry.content)}} className="p-2 disabled:opacity-30"><Pencil size={16}/></button>
                <button aria-label="Delete memory" title="Delete memory" disabled={busy} onClick={() => {if (window.confirm('Delete this memory and its correction history?')) void mutate(() => api.deleteMemory(entry.id))}} className="p-2 disabled:opacity-30"><Trash2 size={16}/></button>
              </div>}
              {entry.metadata && (
                <div className="flex flex-wrap gap-1 mt-1">
                  {Object.entries(entry.metadata).slice(0, 3).map(([k, v]) => (
                    <span key={k} className="text-label-xs font-label-xs px-1.5 py-0.5 bg-surface-container rounded text-outline font-mono max-w-full break-all">
                      {k}: {(typeof v === 'object' ? JSON.stringify(v) : String(v)).slice(0, 40)}
                    </span>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
      {editing && <dialog ref={correctionDialog} aria-labelledby="memory-correction-title" onCancel={event => {if (busy) event.preventDefault(); else setEditing(null)}} className="bg-transparent p-4 w-full max-w-2xl backdrop:bg-black/70 text-on-surface">
        <form className="bg-surface-container border border-outline-variant rounded-lg p-4 w-full max-w-xl flex flex-col gap-3" onSubmit={event => {event.preventDefault(); void mutate(() => api.correctMemory(editing.id, draft, editing.content))}}>
          <h2 id="memory-correction-title">Correct Memory</h2>
          <textarea aria-label="Corrected content" autoFocus required maxLength={20000} value={draft} onChange={event => setDraft(event.target.value)} className="bg-surface-container-low p-3 min-h-40 w-full"/>
          {operationError && <p role="alert">{operationError}</p>}
          <div className="flex justify-end gap-3">
            <button type="button" disabled={busy} onClick={() => setEditing(null)} aria-label="Cancel correction" title="Cancel"><X size={20}/></button>
            <button type="submit" disabled={busy || !draft.trim()} aria-label="Save correction" title="Save correction"><Save size={20}/></button>
          </div>
        </form>
      </dialog>}
    </div>
  )
}
