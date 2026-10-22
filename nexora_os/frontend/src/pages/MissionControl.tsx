import React from 'react'
import { useWebSocket } from '../hooks/useWebSocket'
import { useQuery } from '@tanstack/react-query'
import { api } from '../lib/api'

export default function MissionControl() {
  const { isConnected, recentEvents, modules, metrics } = useWebSocket()
  const { data: agentData } = useQuery({ queryKey: ['agents'], queryFn: api.getAgents, refetchInterval: 4000 })
  const { data: wfData } = useQuery({ queryKey: ['workflows'], queryFn: api.getWorkflows, refetchInterval: 4000 })
  const { data: diagData } = useQuery({ queryKey: ['diagnostics'], queryFn: api.getDiagnostics, refetchInterval: 5000 })
  const { data: runtimeState } = useQuery({ queryKey: ['runtimeState'], queryFn: api.getRuntimeState, refetchInterval: 5000 })

  const agents = agentData?.agents || []
  const workflows = wfData?.workflows || []
  const runningAgents = agents.filter((a: any) => ['running', 'active', 'online'].includes(a.status))
  const activeWfs = workflows.filter((w: any) => w.status === 'running' || w.status === 'ready')
  const totalEvents = runtimeState?.world?.counts?.recent_events ?? diagData?.event_bus?.total_events ?? metrics?.total_events ?? 0
  const edgeOnline = runtimeState?.world?.edge?.online === true
  const localOnly = ['LOCAL_ONLY', 'LOCAL_HOSTED'].includes(runtimeState?.mode)
  const runtimeConnected = isConnected || Boolean(runtimeState)
  const runtimeLoop = runtimeState?.loop || []

  // Use real recent events from WebSocket, fallback to empty
  const displayEvents = recentEvents.slice(0, 6)

  return (
    <div className="flex flex-col gap-10 p-6">
      {/* 1. PRIMARY HERO OBJECTIVE CARD */}
      <section className="p-8 rounded-2xl bg-surface-container-low/70 border border-outline-variant/20 shadow-sm relative overflow-hidden backdrop-blur-sm">
        <div className="flex flex-col gap-6">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div className="flex items-center gap-3">
              <span className="font-mono text-xs uppercase text-primary tracking-wider font-semibold">System Status</span>
              <span className="text-outline/40">•</span>
              <span className="text-outline font-mono text-xs">AERIS-CORE</span>
            </div>
            <div className="flex items-center gap-2">
              <span className={`flex items-center gap-2 px-3 py-1.5 rounded-lg text-xs font-mono border ${localOnly ? 'bg-primary/10 text-primary border-primary/30' : runtimeConnected ? 'bg-tertiary/10 text-tertiary border-tertiary/30' : 'bg-error/10 text-error border-error/30'}`}>
                <span className={`w-1.5 h-1.5 rounded-full ${localOnly || runtimeConnected ? 'bg-tertiary' : 'bg-error'}`}></span>
                {localOnly ? runtimeState?.mode === 'LOCAL_HOSTED' ? 'Local Runtime' : 'Local Only' : runtimeConnected ? 'Runtime Online' : 'Runtime Offline'}
              </span>
              <span className={`flex items-center gap-2 px-3 py-1.5 rounded-lg text-xs font-mono border ${edgeOnline ? 'bg-primary/10 text-primary border-primary/30' : localOnly ? 'bg-surface-container text-outline border-outline-variant/30' : 'bg-error/10 text-error border-error/30'}`}>
                <span className={`w-1.5 h-1.5 rounded-full ${edgeOnline ? 'bg-primary' : 'bg-outline'}`}></span>
                {edgeOnline ? 'Desktop Ready' : localOnly ? 'Desktop Unavailable' : 'Edge Offline'}
              </span>
            </div>
          </div>
          <div>
            <h1 className="font-display-sm text-2xl md:text-3xl font-normal text-on-surface tracking-tight leading-snug">
              AERIS Cognitive Operating System
            </h1>
            <p className="text-on-surface-variant text-sm mt-1.5 font-light">
              Autonomous execution engine — {runningAgents.length} agents live, {activeWfs.length} workflows active, {totalEvents} events processed
            </p>
          </div>

          {/* Live System Stats */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4 pt-2">
            {[
              { label: 'Agents Online', value: `${runningAgents.length}/${agents.length}`, color: 'text-primary', icon: 'cognition' },
              { label: 'Runtime Loop', value: runtimeLoop.length ? `${runtimeLoop.length} phases` : '—', color: 'text-secondary', icon: 'route' },
              { label: 'Events Processed', value: totalEvents.toString(), color: 'text-tertiary', icon: 'hub' },
              { label: 'Open Tasks', value: String(runtimeState?.world?.counts?.open_tasks ?? activeWfs.length), color: 'text-primary', icon: 'task_alt' },
            ].map(stat => (
              <div key={stat.label} className="flex flex-col p-3.5 rounded-xl bg-surface-container/40 border border-outline-variant/15 gap-2">
                <div className="flex items-center gap-2">
                  <span className={`material-symbols-outlined text-base ${stat.color}`}>{stat.icon}</span>
                  <span className="text-xs text-outline">{stat.label}</span>
                </div>
                <span className={`text-2xl font-mono font-bold ${stat.color}`}>{stat.value}</span>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* 1B. CANONICAL RUNTIME LOOP */}
      <section className="p-6 rounded-2xl bg-surface-container-low/70 border border-outline-variant/20">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-5">
          <div>
            <span className="text-xs font-mono uppercase tracking-wider text-primary font-semibold">Canonical Runtime</span>
            <h2 className="text-headline-sm font-headline-sm text-on-surface font-semibold mt-1">PERCEIVE → VERIFY → LEARN</h2>
          </div>
          <span className="text-[11px] font-mono text-outline">
            Updated {runtimeState?.world?.updated_at ? new Date(runtimeState.world.updated_at).toLocaleTimeString() : '—'}
          </span>
        </div>
        <div className="grid grid-cols-2 md:grid-cols-5 xl:grid-cols-8 gap-2">
          {(runtimeLoop.length ? runtimeLoop : ['PERCEIVE', 'UNDERSTAND', 'PLAN', 'EXECUTE', 'VERIFY']).map((phase: string, index: number) => (
            <div key={phase} className="rounded-xl border border-outline-variant/20 bg-surface-container/50 p-3">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[10px] font-mono text-outline">{String(index + 1).padStart(2, '0')}</span>
                <span className="w-1.5 h-1.5 rounded-full bg-primary/80"></span>
              </div>
              <p className="text-[11px] font-mono text-on-surface mt-2 truncate" title={phase}>{phase}</p>
            </div>
          ))}
        </div>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mt-5">
          {[
            ['D1', runtimeState?.world?.cloud?.d1],
            ['KV', runtimeState?.world?.cloud?.kv],
            ['Queue', runtimeState?.world?.cloud?.queue],
            ['Groq', runtimeState?.world?.providers?.groq],
          ].map(([label, value]) => (
            <div key={label} className="flex items-center justify-between rounded-lg bg-surface-container/40 border border-outline-variant/10 px-3 py-2">
              <span className="text-xs text-outline">{label}</span>
              <span className={`text-[11px] font-mono uppercase ${value === 'ready' || value === 'configured' ? 'text-tertiary' : 'text-outline'}`}>{String(value || 'unknown')}</span>
            </div>
          ))}
        </div>
      </section>

      {/* 2. TELEMETRY + ACTIVITY */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
        {/* Cognitive Orbit / Module Health */}
        <section className="lg:col-span-5 p-7 rounded-2xl bg-surface-container-low/70 border border-outline-variant/20 flex flex-col justify-between">
          <div className="flex items-center justify-between mb-4">
            <div className="flex items-center gap-2">
              <span className="w-1.5 h-1.5 rounded-full bg-primary"></span>
              <span className="text-xs font-mono uppercase tracking-wider text-on-surface font-medium">Module Health</span>
            </div>
            <span className="text-[11px] font-mono text-outline">
              {modules.length} modules loaded
            </span>
          </div>

          {modules.length > 0 ? (
            <div className="flex flex-col gap-2">
              {modules.slice(0, 8).map((mod: any) => (
                <div key={mod.module} className="flex items-center justify-between px-3 py-2 rounded-lg bg-surface-container/40 border border-outline-variant/10">
                  <div className="flex items-center gap-2">
                    <span className={`w-1.5 h-1.5 rounded-full ${mod.alive ? 'bg-tertiary' : 'bg-error'}`}></span>
                    <span className="text-xs text-on-surface font-mono">{mod.module}</span>
                  </div>
                  <span className={`text-[11px] font-mono ${mod.alive ? 'text-tertiary' : 'text-error'}`}>
                    {mod.status || (mod.alive ? 'running' : 'stopped')}
                  </span>
                </div>
              ))}
            </div>
          ) : (
            <div className="relative w-full h-56 flex items-center justify-center my-2">
              <svg className="w-56 h-56" fill="none" viewBox="0 0 240 240" xmlns="http://www.w3.org/2000/svg">
                <circle cx="120" cy="120" r="96" stroke="#252a33" strokeDasharray="3 3" strokeWidth="1.2"></circle>
                <circle cx="120" cy="120" r="68" stroke="#1b2028" strokeWidth="1"></circle>
                <path d="M 120 24 A 96 96 0 0 1 216 120" opacity="0.85" stroke="#4ce8e1" strokeLinecap="round" strokeWidth="2"></path>
                <circle cx="120" cy="120" fill="#171c24" opacity="0.9" r="28" stroke="#4ce8e1" strokeWidth="1.5"></circle>
                <circle cx="120" cy="120" fill="#a2fff9" opacity="0.9" r="10"></circle>
                <text fill="#859492" fontFamily="JetBrains Mono" fontSize="8" textAnchor="middle" x="120" y="130">OFFLINE</text>
              </svg>
            </div>
          )}

          <div className="pt-4 border-t border-outline-variant/15 flex items-center justify-between text-xs font-mono text-outline">
            <span>WebSocket</span>
            <span className={isConnected ? 'text-tertiary' : 'text-error'}>
              {isConnected ? 'Live Stream Active' : 'Reconnecting...'}
            </span>
          </div>
        </section>

        {/* Live Activity Feed */}
        <section className="lg:col-span-7 p-7 rounded-2xl bg-surface-container-low/70 border border-outline-variant/20 flex flex-col justify-between">
          <div className="flex items-center justify-between mb-5">
            <div className="flex items-center gap-2">
              <span className="material-symbols-outlined text-sm text-outline">hourglass_empty</span>
              <span className="text-xs font-mono uppercase tracking-wider text-on-surface font-medium">Live Event Stream</span>
            </div>
            <span className="text-xs font-mono text-outline">
              {isConnected ? <span className="text-tertiary">● Live</span> : <span className="text-error">○ Offline</span>}
            </span>
          </div>

          <div className="space-y-4 flex-1">
            {displayEvents.length > 0 ? displayEvents.map((evt: any, i: number) => (
              <div key={i} className="flex items-start gap-4">
                <span className="text-[11px] font-mono text-outline/80 mt-0.5 shrink-0">
                  {new Date(evt.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
                </span>
                <div className={`w-1.5 h-1.5 rounded-full mt-1.5 shrink-0 ${
                  evt.topic?.includes('error') ? 'bg-error' : 
                  evt.topic?.includes('started') ? 'bg-tertiary' : 
                  evt.topic?.includes('cognitive') ? 'bg-primary' : 'bg-secondary'
                }`}></div>
                <div className="flex flex-col flex-1">
                  <span className="text-xs text-on-surface font-medium">{evt.topic || 'system.event'}</span>
                  <span className="text-[11px] text-outline font-mono mt-0.5">
                    {evt.source || 'system'} • {typeof evt.payload === 'object' ? JSON.stringify(evt.payload).slice(0, 60) : String(evt.payload || '')}
                  </span>
                </div>
              </div>
            )) : (
              <>
                {[
                  { time: '--:--', color: 'bg-tertiary', title: 'Cognitive Core Started', detail: 'All modules initialized and ready' },
                  { time: '--:--', color: 'bg-primary', title: 'NLP Pipeline Active', detail: 'Language understanding online' },
                  { time: '--:--', color: 'bg-secondary', title: 'Memory Engine Ready', detail: 'Cognitive database connected' },
                  { time: '--:--', color: 'bg-outline', title: 'Agents Registered', detail: 'Planner, Workflow, Voice agents running' },
                ].map((item, i) => (
                  <div key={i} className="flex items-start gap-4 opacity-40">
                    <span className="text-[11px] font-mono text-outline/80 mt-0.5 shrink-0">{item.time}</span>
                    <div className={`w-1.5 h-1.5 rounded-full ${item.color} mt-1.5 shrink-0`}></div>
                    <div className="flex flex-col flex-1">
                      <span className="text-xs text-on-surface font-medium">{item.title}</span>
                      <span className="text-[11px] text-outline font-mono mt-0.5">{item.detail}</span>
                    </div>
                  </div>
                ))}
              </>
            )}
          </div>

          <div className="pt-5 mt-4 border-t border-outline-variant/15 flex items-center justify-between text-xs text-outline">
            <span className="font-mono text-[11px]">Audit trail append-only active</span>
            <span className="text-on-surface-variant font-mono text-[11px]">{recentEvents.length} in buffer</span>
          </div>
        </section>
      </div>

      {/* 3. AGENTS QUICK VIEW */}
      {agents.length > 0 && (
        <section className="p-6 rounded-2xl bg-surface-container-low/70 border border-outline-variant/20">
          <div className="flex items-center justify-between mb-5">
            <span className="text-xs font-mono uppercase tracking-wider text-on-surface font-medium">Active Agents</span>
            <span className="text-[11px] font-mono text-outline">{agents.length} registered</span>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
            {agents.slice(0, 6).map((agent: any) => (
              <div key={agent.name} className="flex items-center gap-3 p-3 rounded-xl bg-surface-container/40 border border-outline-variant/10">
                <span className={`w-2 h-2 rounded-full ${
                  agent.status === 'running' || agent.status === 'active' ? 'bg-tertiary animate-pulse' : 'bg-outline'
                }`}></span>
                <div className="flex flex-col">
                  <span className="text-xs text-on-surface font-medium">{agent.name}</span>
                  <span className="text-[11px] text-outline font-mono capitalize">{agent.role} • {agent.status}</span>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  )
}
