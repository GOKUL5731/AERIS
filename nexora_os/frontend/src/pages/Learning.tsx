import React, { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api } from '../lib/api'
import type { KnowledgeConcept } from '../types'
import {Download, LoaderCircle} from 'lucide-react'

export default function Learning() {
  const [topic, setTopic] = useState('')
  const [url, setUrl] = useState('')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)

  const { data, refetch, isError, error } = useQuery({
    queryKey: ['knowledge-all'],
    queryFn: () => api.searchKnowledge(''),
    refetchInterval: 10000,
  })
  const { data: sessions, refetch: refetchSessions } = useQuery({
    queryKey: ['learning-sessions'],
    queryFn: api.getLearningSessions,
    refetchInterval: 10000,
  })

  const concepts = data?.concepts || []
  const conceptConfidence = (concept: KnowledgeConcept): number | null => {
    if (typeof concept?.metadata === 'string') {
      try {
        const parsed = JSON.parse(concept.metadata)
        if (typeof parsed.confidence === 'number') return parsed.confidence
      } catch {}
    }
    if (typeof concept?.metadata === 'object' && concept.metadata && typeof concept.metadata.confidence === 'number') {
      return concept.metadata.confidence
    }
    return null
  }
  const scored = concepts.map(conceptConfidence).filter((value): value is number => value !== null)

  const learnInternet = async () => {
    if (!topic.trim() && !url.trim()) {
      setMessage('Enter a topic or URL for AERIS to learn.')
      return
    }
    setBusy(true)
    setMessage('')
    try {
      const result = await api.learnFromInternet(topic.trim(), url.trim())
      setMessage(result.message || `Learned ${result.domain || topic || url}.`)
      setTopic('')
      setUrl('')
      await Promise.all([refetch(), refetchSessions()])
    } catch (error: any) {
      setMessage(error?.message || 'Internet learning failed.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex flex-col gap-6 p-6">
      <section className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-outline-variant/20 pb-4">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-headline-md font-headline-md text-on-surface font-semibold">Learning & Mastery</h1>
          </div>
          <p className="text-body-sm font-body-sm text-on-surface-variant">Continuous skill acquisition and knowledge mastery tracking</p>
        </div>
        <span className="text-label-xs font-label-xs px-3 py-1.5 bg-surface-container-low rounded border border-outline-variant/30 text-on-surface-variant">
          {concepts.length} entries stored
        </span>
      </section>

      <section className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4">
        <div className="flex flex-col gap-3">
          <div>
            <h2 className="text-headline-sm font-headline-sm text-on-surface font-semibold">Learn From Internet</h2>
            <p className="text-body-sm font-body-sm text-outline">Fetch a topic summary or URL, extract concepts, and write memory into AERIS.</p>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <input
              value={topic}
              aria-label="Learning topic"
              onChange={e => setTopic(e.target.value)}
              placeholder="Topic, e.g. neural action policy"
              className="bg-surface-container border border-outline-variant/30 rounded-lg px-3 py-2 text-body-sm text-on-surface placeholder:text-outline focus:outline-none focus:border-primary"
            />
            <input
              value={url}
              aria-label="Source URL"
              onChange={e => setUrl(e.target.value)}
              placeholder="Optional URL"
              className="bg-surface-container border border-outline-variant/30 rounded-lg px-3 py-2 text-body-sm text-on-surface placeholder:text-outline focus:outline-none focus:border-primary"
            />
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <button
              onClick={learnInternet}
              disabled={busy}
              className="flex items-center gap-2 bg-primary text-on-primary disabled:opacity-50 px-4 py-2 rounded-lg text-label-sm font-label-sm"
            >
              {busy ? <LoaderCircle size={18} className="animate-spin"/> : <Download size={18}/>}
              {busy ? 'Retrieving...' : 'Store Source'}
            </button>
            {message && <span className="text-body-sm text-on-surface-variant">{message}</span>}
          </div>
        </div>
      </section>

      {/* Progress Stats */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {[
          { label: 'Stored Entries', value: concepts.length, icon: 'lightbulb', color: 'text-primary', max: 100 },
          { label: 'Reported Confidence', value: scored.length ? Math.round(scored.reduce((sum, value) => sum + value, 0) / scored.length * 100) : 'N/A', icon: 'trending_up', color: 'text-tertiary', max: 100, suffix: scored.length ? '%' : '' },
          { label: 'Source Records', value: sessions?.total ?? 0, icon: 'school', color: 'text-secondary', max: 10 },
        ].map(({ label, value, icon, color, max, suffix }) => (
          <div key={label} className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4">
            <div className="flex items-center gap-2 mb-3">
              <span className={`material-symbols-outlined text-base ${color}`}>{icon}</span>
              <span className="text-label-xs font-label-xs text-outline uppercase tracking-wider">{label}</span>
            </div>
            <p className={`text-display-sm font-display-sm ${color} font-bold mb-2`}>{value}{suffix || ''}</p>
            <div className="w-full h-1 bg-surface-container rounded-full overflow-hidden">
              <div className={`h-full bg-current ${color} rounded-full`} style={{ width: `${typeof value === 'number' ? Math.min(100, (value / max) * 100) : 0}%` }}></div>
            </div>
          </div>
        ))}
      </div>

      {/* Recent Concepts */}
      <div className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4">
        <h2 className="text-headline-sm font-headline-sm text-on-surface font-semibold mb-4">Stored Knowledge</h2>
        {isError ? (
          <p role="alert" className="text-body-sm text-error py-8">{error instanceof Error ? error.message : 'Knowledge could not be loaded.'}</p>
        ) : concepts.length === 0 ? (
          <p className="text-body-sm font-body-sm text-outline text-center py-8">No concepts yet — interact with AERIS to learn</p>
        ) : (
          <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-2">
            {concepts.slice(0, 20).map((c) => (
              <div key={c.id} className="bg-surface-container border border-outline-variant/20 rounded-lg px-3 py-2 flex items-center justify-between gap-2">
                <span className="min-w-0 text-body-sm font-body-sm text-on-surface truncate">{c.label || c.id}
                  {c.node_type === 'source_excerpt' && <small className="block text-outline">Source excerpt</small>}
                </span>
                {typeof c.metadata === 'object' && typeof c.metadata.source === 'string' && c.metadata.source.startsWith('https://') && <a href={c.metadata.source} target="_blank" rel="noopener noreferrer" className="text-primary text-xs" aria-label={`Source for ${c.label}`}>Source</a>}
                {conceptConfidence(c) !== null && <span className="text-label-xs font-label-xs text-tertiary font-mono flex-shrink-0">{(conceptConfidence(c)! * 100).toFixed(0)}%</span>}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
