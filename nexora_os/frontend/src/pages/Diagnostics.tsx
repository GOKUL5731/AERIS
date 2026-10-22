import React from 'react'
import { useQuery } from '@tanstack/react-query'
import { useWebSocket } from '../hooks/useWebSocket'
import { api } from '../lib/api'

export default function Diagnostics() {
  const { isConnected, metrics, modules, recentEvents } = useWebSocket()
  const { data, isLoading } = useQuery({
    queryKey: ['diagnostics'],
    queryFn: api.getDiagnostics,
    refetchInterval: 3000,
  })
  const { data: runtimeState } = useQuery({
    queryKey: ['runtimeState'],
    queryFn: api.getRuntimeState,
    refetchInterval: 5000,
  })

  const diag = data || {}
  const modList = modules.length > 0 ? modules : (diag.modules || [])

  return (
    <div className="flex flex-col gap-6 p-6">
      {/* Header */}
      <section className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-outline-variant/20 pb-4">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-headline-md font-headline-md text-on-surface font-semibold">Diagnostics & Health</h1>
            <span className={`text-label-xs font-label-xs px-2 py-0.5 rounded font-mono ${isConnected ? 'text-tertiary bg-tertiary/10' : 'text-error bg-error/10'}`}>
              {isConnected ? '● LIVE' : '● OFFLINE'}
            </span>
          </div>
          <p className="text-body-sm font-body-sm text-on-surface-variant">System health, event bus stats, and runtime diagnostics</p>
        </div>
      </section>

      {/* Live Metrics Row */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        {[
          { label: 'Total Events', value: metrics?.total_events ?? diag.event_bus?.total_events ?? 0, icon: 'bolt', color: 'text-primary' },
          { label: 'Subscribers', value: metrics?.subscriber_count ?? diag.event_bus?.subscribers ?? 0, icon: 'groups', color: 'text-secondary' },
          { label: 'Topics', value: metrics?.topic_count ?? diag.event_bus?.topics ?? 0, icon: 'tag', color: 'text-tertiary' },
          { label: 'WS Clients', value: metrics?.ws_clients ?? 0, icon: 'wifi', color: 'text-primary' },
        ].map(({ label, value, icon, color }) => (
          <div key={label} className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4 flex flex-col gap-2">
            <div className="flex items-center gap-2">
              <span className={`material-symbols-outlined text-base ${color}`}>{icon}</span>
              <span className="text-label-xs font-label-xs text-outline uppercase tracking-wider">{label}</span>
            </div>
            <p className={`text-display-sm font-display-sm ${color} font-bold`}>{value}</p>
          </div>
        ))}
      </div>

      {/* Canonical Runtime World State */}
      <div className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4">
        <div className="flex items-center justify-between gap-3 mb-4">
          <h2 className="text-headline-sm font-headline-sm text-on-surface font-semibold">Canonical Runtime World State</h2>
          <span className="text-label-xs font-label-xs text-outline font-mono">
            {runtimeState?.world?.updated_at ? new Date(runtimeState.world.updated_at).toLocaleString() : 'not loaded'}
          </span>
        </div>
        <div className="grid grid-cols-2 md:grid-cols-5 gap-2">
          {[
            ['Edge', runtimeState?.world?.edge?.online ? 'online' : 'offline'],
            ['Devices', runtimeState?.world?.edge?.devices?.length ?? 0],
            ['Open Tasks', runtimeState?.world?.counts?.open_tasks ?? 0],
            ['Memories', runtimeState?.world?.counts?.memories ?? 0],
            ['MCP', runtimeState?.world?.counts?.mcp_connections ?? 0],
          ].map(([label, value]) => (
            <div key={label} className="p-3 rounded-lg bg-surface-container border border-outline-variant/20">
              <span className="text-label-xs font-label-xs text-outline uppercase tracking-wider">{label}</span>
              <p className="text-body-md font-body-md text-on-surface font-mono mt-1">{String(value)}</p>
            </div>
          ))}
        </div>
        <div className="flex flex-wrap gap-2 mt-4">
          {(runtimeState?.loop || []).map((phase: string) => (
            <span key={phase} className="px-2 py-1 rounded bg-primary/10 text-primary text-[10px] font-mono">
              {phase}
            </span>
          ))}
        </div>
      </div>

      {/* Module Health */}
      <div className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4">
        <h2 className="text-headline-sm font-headline-sm text-on-surface font-semibold mb-4">Module Status</h2>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-2">
          {modList.map((mod: any, i: number) => (
            <div key={i} className="flex items-center gap-2 p-2 rounded-lg bg-surface-container border border-outline-variant/20">
              <span className={`w-2 h-2 rounded-full flex-shrink-0 ${mod.alive ? 'bg-tertiary' : 'bg-error'}`}></span>
              <span className="text-body-sm font-body-sm text-on-surface-variant capitalize truncate">{mod.module}</span>
            </div>
          ))}
        </div>
      </div>

      {/* Recent Events */}
      <div className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4">
        <h2 className="text-headline-sm font-headline-sm text-on-surface font-semibold mb-4">
          Live Event Stream
          {isConnected && <span className="ml-2 w-2 h-2 rounded-full bg-tertiary animate-pulse inline-block"></span>}
        </h2>
        <div className="flex flex-col gap-1 max-h-72 overflow-y-auto">
          {(recentEvents.length > 0 ? recentEvents : diag.recent_events || []).map((evt: any, i: number) => (
            <div key={i} className="flex items-center gap-3 py-1.5 border-b border-outline-variant/10 last:border-0">
              <span className="text-label-xs font-label-xs text-outline font-mono flex-shrink-0 w-16">
                {evt.timestamp ? new Date(evt.timestamp).toLocaleTimeString('en-GB', { hour12: false }) : '—'}
              </span>
              <span className="text-code-sm font-code-sm text-primary truncate">{evt.topic}</span>
              <span className="text-label-xs font-label-xs text-outline ml-auto flex-shrink-0">{evt.source}</span>
            </div>
          ))}
          {recentEvents.length === 0 && !diag.recent_events?.length && (
            <p className="text-body-sm font-body-sm text-outline text-center py-4">No events yet — start interacting with AERIS</p>
          )}
        </div>
      </div>
    </div>
  )
}
