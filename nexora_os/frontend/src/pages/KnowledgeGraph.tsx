import React, { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api } from '../lib/api'

export default function KnowledgeGraph() {
  const [query, setQuery] = useState('')
  const [searchTerm, setSearchTerm] = useState('')

  const { data, isLoading } = useQuery({
    queryKey: ['knowledge', searchTerm],
    queryFn: () => api.searchKnowledge(searchTerm),
    refetchInterval: 10000,
  })

  const concepts = data?.concepts || []

  return (
    <div className="flex flex-col gap-6 p-6">
      {/* Header */}
      <section className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-outline-variant/20 pb-4">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-headline-md font-headline-md text-on-surface font-semibold">Knowledge Graph</h1>
            <span className="text-label-xs font-label-xs bg-surface-container-high text-primary/90 px-2 py-0.5 rounded font-mono">KG v2.0</span>
          </div>
          <p className="text-body-sm font-body-sm text-on-surface-variant">Semantic concept store with linked relationships</p>
        </div>
        <span className="text-label-xs font-label-xs px-3 py-1.5 bg-surface-container-low rounded border border-outline-variant/30 text-on-surface-variant">
          {data?.total || 0} concepts
        </span>
      </section>

      {/* Search */}
      <div className="flex gap-2">
        <div className="flex-1 flex items-center gap-2 bg-surface-container-low border border-outline-variant/30 rounded-lg px-3 py-2">
          <span className="material-symbols-outlined text-outline text-base">search</span>
          <input
            value={query}
            onChange={e => setQuery(e.target.value)}
            onKeyDown={e => e.key === 'Enter' && setSearchTerm(query)}
            placeholder="Search concepts..."
            className="flex-1 bg-transparent text-body-sm font-body-sm text-on-surface placeholder:text-outline focus:outline-none"
          />
        </div>
        <button
          onClick={() => setSearchTerm(query)}
          className="px-4 py-2 bg-primary/10 hover:bg-primary/20 text-primary border border-primary/30 rounded-lg text-label-sm font-label-sm transition-all"
        >
          Search
        </button>
        {searchTerm && (
          <button
            onClick={() => { setQuery(''); setSearchTerm('') }}
            className="px-3 py-2 text-outline hover:text-on-surface text-label-sm font-label-sm transition-colors"
          >
            Clear
          </button>
        )}
      </div>

      {/* Concepts */}
      {isLoading ? (
        <div className="flex items-center justify-center py-20 text-outline">
          <span className="material-symbols-outlined animate-spin mr-2">progress_activity</span>
          Loading knowledge...
        </div>
      ) : concepts.length === 0 ? (
        <div className="flex flex-col items-center justify-center py-20 gap-3 text-on-surface-variant">
          <span className="material-symbols-outlined text-4xl opacity-40">hub</span>
          <p className="text-body-md font-body-md">No concepts found</p>
          <p className="text-body-sm font-body-sm text-outline">Interact with AERIS to build the knowledge graph</p>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
          {concepts.map((concept) => (
            <div key={concept.id} className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4 flex flex-col gap-2">
              <div className="flex items-center justify-between">
                <span className="text-body-md font-body-md text-on-surface font-medium group-hover:text-primary transition-colors">
                  {concept.label || concept.id}
                </span>
              </div>
              <p className="text-body-sm font-body-sm text-on-surface-variant">{concept.node_type}</p>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
