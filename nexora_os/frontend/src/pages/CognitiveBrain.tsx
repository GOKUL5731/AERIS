import React from 'react'
import { useQuery } from '@tanstack/react-query'
import { api } from '../lib/api'
import BrainNetwork from './BrainNetwork'

function Card({ title, icon, children }: { title: string; icon: string; children: React.ReactNode }) {
  return (
    <section className="bg-surface-container-low/70 border border-outline-variant/20 rounded-xl p-4">
      <div className="flex items-center gap-2 mb-3">
        <span className="material-symbols-outlined text-primary text-xl">{icon}</span>
        <h2 className="text-headline-sm font-headline-sm text-on-surface font-semibold">{title}</h2>
      </div>
      {children}
    </section>
  )
}

function Pill({ children, tone = 'primary' }: { children: React.ReactNode; tone?: 'primary' | 'error' | 'tertiary' | 'outline' }) {
  const colors = {
    primary: 'bg-primary/10 text-primary border-primary/20',
    error: 'bg-error/10 text-error border-error/20',
    tertiary: 'bg-tertiary/10 text-tertiary border-tertiary/20',
    outline: 'bg-surface-container text-outline border-outline-variant/30',
  }
  return <span className={`text-label-xs font-label-xs rounded-full border px-2 py-1 ${colors[tone]}`}>{children}</span>
}

export default function CognitiveBrain() {
  const { data, isLoading, error } = useQuery({
    queryKey: ['brainStatus'],
    queryFn: api.getBrainStatus,
    refetchInterval: 5000,
  })
  const activity = useQuery({ queryKey: ['brainEvents'], queryFn: api.getBrainEvents, refetchInterval: 5000, retry: false })
  const local = ['127.0.0.1', 'localhost', '[::1]'].includes(window.location.hostname)
  const runtimeActivity = useQuery({queryKey: ['runtimeBrainEvents'], queryFn: api.getRuntimeBrainEvents, enabled: local, refetchInterval: 5000, retry: false})
  const events = [...new Map([...(activity.data?.events || []), ...(runtimeActivity.data?.events || [])].map(event => [event.id, event])).values()]
    .sort((left, right) => new Date(left.created_at).getTime() - new Date(right.created_at).getTime()).slice(-80)

  if (isLoading) {
    return <div className="p-6 text-on-surface-variant">Loading Cognitive Brain...</div>
  }

  if (error) {
    return <div className="p-6 text-error">Could not load Cognitive Brain status: {error instanceof Error ? error.message : String(error)}</div>
  }

  const selected = data?.attention?.selected || []
  const ignored = data?.attention?.ignored || []
  const workspace = data?.global_workspace || {}
  const memory = data?.memory || {}
  const prediction = data?.prediction || {}
  const executive = data?.executive || {}
  const self = data?.self_model || {}
  const learning = data?.learning || {}
  const graph = data?.cognitive_graph || []

  return (
    <div className="flex flex-col gap-6 p-6">
      <header className="flex flex-col lg:flex-row lg:items-end justify-between gap-4 border-b border-outline-variant/20 pb-4">
        <div>
          <p className="text-label-sm font-label-sm text-primary uppercase tracking-[0.24em]">Artificial Brain Architecture</p>
          <h1 className="text-display-sm font-headline-md text-on-surface font-semibold">Cognitive Brain</h1>
          <p className="text-body-sm font-body-sm text-on-surface-variant max-w-3xl">
            AERIS is running an engineered cognitive loop: attend, remember, model the world, predict, decide, act, verify, learn, and consolidate. This page shows operational state, not fake consciousness.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Pill tone={data?.status === 'ACTIVE' ? 'tertiary' : 'error'}>{data?.status || 'UNKNOWN'}</Pill>
          <Pill tone="outline">{data?.updated_at ? new Date(data.updated_at).toLocaleTimeString() : 'not updated'}</Pill>
        </div>
      </header>

      <BrainNetwork events={events} status={activity.isError || (local && runtimeActivity.isError) ? 'EVENT STREAM PARTIAL' : activity.data?.status || 'LOADING'} />

      <Card title="Core Loop" icon="psychology">
        <div className="flex flex-wrap gap-2">
          {(data?.loop || []).map((phase: string, index: number) => (
            <React.Fragment key={phase}>
              <Pill tone="primary">{phase}</Pill>
              {index < data.loop.length - 1 && <span className="text-outline">→</span>}
            </React.Fragment>
          ))}
        </div>
      </Card>

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
        <Card title="Attention Router" icon="filter_center_focus">
          <div className="flex flex-col gap-3">
            {selected.map((event: any) => (
              <div key={event.id} className="rounded-lg border border-primary/20 bg-primary/5 p-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-label-sm font-label-sm text-primary">{event.source}</span>
                  <span className="font-mono text-label-xs text-on-surface-variant">priority {event.priority}</span>
                </div>
                <p className="text-body-sm font-body-sm text-on-surface mt-1">{event.summary}</p>
                <p className="text-label-xs font-label-xs text-outline mt-1">{event.reason}</p>
              </div>
            ))}
            {ignored.length > 0 && (
              <p className="text-label-xs font-label-xs text-outline">
                Ignored low-salience events: {ignored.map((event: any) => event.source).join(', ')}
              </p>
            )}
          </div>
        </Card>

        <Card title="Global Workspace" icon="hub">
          <div className="space-y-3">
            <div>
              <p className="text-label-xs font-label-xs text-outline uppercase tracking-wider">Current goal</p>
              <p className="text-body-md font-body-md text-on-surface">{workspace.current_goal}</p>
            </div>
            <div className="flex flex-wrap gap-2">
              {(workspace.relevant_tools || []).map((tool: string) => <Pill key={tool}>{tool}</Pill>)}
            </div>
            {(workspace.blockers || []).length > 0 && (
              <div className="rounded-lg bg-error/10 border border-error/20 p-3 text-body-sm font-body-sm text-error">
                {(workspace.blockers || []).join(' • ')}
              </div>
            )}
          </div>
        </Card>

        <Card title="Working Memory" icon="view_week">
          <div className="flex flex-col gap-2">
            <p className="text-label-xs font-label-xs text-outline">Capacity: {data?.working_memory?.capacity || 0} active slots</p>
            {(data?.working_memory?.items || []).map((item: any) => (
              <div key={item.slot} className="rounded-lg bg-surface-container border border-outline-variant/20 p-2">
                <div className="text-label-xs font-label-xs text-primary uppercase">{item.slot}</div>
                <div className="text-body-sm font-body-sm text-on-surface truncate">{typeof item.value === 'string' ? item.value : JSON.stringify(item.value)}</div>
                <div className="text-[10px] text-outline">expires: {item.expires}</div>
              </div>
            ))}
          </div>
        </Card>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
        <Card title="Memory Activation" icon="memory">
          <div className="grid gap-4 md:grid-cols-3">
            {(['episodic', 'semantic', 'procedural'] as const).map((kind) => (
              <div key={kind} className="space-y-2">
                <h3 className="text-label-sm font-label-sm text-primary capitalize">{kind}</h3>
                {(memory[kind] || []).slice(0, 4).map((item: any) => (
                  <div key={item.id} className="rounded-lg border border-outline-variant/20 bg-surface-container p-2">
                    <p className="text-body-xs font-body-sm text-on-surface line-clamp-3">{item.content}</p>
                    <p className="text-[10px] text-outline mt-1">relevance {item.relevance} • {item.why}</p>
                  </div>
                ))}
                {!(memory[kind] || []).length && <p className="text-label-xs font-label-xs text-outline">No active {kind} recall yet.</p>}
              </div>
            ))}
          </div>
        </Card>

        <Card title="World + Self Model" icon="public">
          <div className="grid gap-3 md:grid-cols-2">
            <div className="rounded-lg border border-outline-variant/20 p-3">
              <p className="text-label-xs font-label-xs text-outline uppercase">World state</p>
              <p className="text-body-sm font-body-sm text-on-surface">Edge: {data?.world_model?.edge?.online ? 'online' : 'offline'}</p>
              <p className="text-body-sm font-body-sm text-on-surface">Memories: {data?.world_model?.counts?.memories ?? 0}</p>
              <p className="text-body-sm font-body-sm text-on-surface">Tasks: {data?.world_model?.counts?.open_tasks ?? 0}</p>
            </div>
            <div className="rounded-lg border border-outline-variant/20 p-3">
              <p className="text-label-xs font-label-xs text-outline uppercase">Self model</p>
              <p className="text-body-sm font-body-sm text-on-surface">{self.version}</p>
              <p className="text-label-xs font-label-xs text-outline mt-1">{self.identity}</p>
            </div>
          </div>
          <div className="flex flex-wrap gap-2 mt-3">
            {(self.missing_capabilities || []).map((cap: string) => <Pill key={cap} tone="error">{cap}</Pill>)}
          </div>
        </Card>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
        <Card title="Prediction + Uncertainty" icon="online_prediction">
          <p className="text-body-sm font-body-sm text-on-surface">{prediction.next_expected_state}</p>
          <p className="text-label-xs font-label-xs text-outline mt-2">confidence {prediction.confidence}</p>
          <div className="space-y-2 mt-3">
            {(prediction.uncertainty || []).map((item: any) => (
              <div key={item.area} className="text-label-xs font-label-xs text-on-surface-variant">
                {item.area}: {item.confidence} — {item.reason}
              </div>
            ))}
          </div>
        </Card>

        <Card title="Executive + Safety" icon="admin_panel_settings">
          <p className="text-body-sm font-body-sm text-on-surface">{executive.decision}</p>
          <div className="space-y-2 mt-3">
            {(executive.inhibition || []).map((rule: any) => (
              <div key={rule.rule} className="flex items-start gap-2 text-body-sm font-body-sm">
                <span className={`mt-1 w-2 h-2 rounded-full ${rule.active ? 'bg-error' : 'bg-tertiary'}`} />
                <span className="text-on-surface-variant">{rule.rule}: {rule.reason}</span>
              </div>
            ))}
          </div>
        </Card>

        <Card title="Learning + Neural Lab" icon="model_training">
          <div className="grid grid-cols-3 gap-2 mb-3">
            <div><p className="text-headline-sm font-headline-sm text-primary">{learning.verified_experiences ?? 0}</p><p className="text-label-xs text-outline">verified</p></div>
            <div><p className="text-headline-sm font-headline-sm text-primary">{learning.concepts ?? 0}</p><p className="text-label-xs text-outline">concepts</p></div>
            <div><p className="text-headline-sm font-headline-sm text-primary">{learning.procedures ?? 0}</p><p className="text-label-xs text-outline">procedures</p></div>
          </div>
          {(learning.neural_modules || []).map((mod: any) => (
            <div key={mod.name} className="rounded-lg bg-surface-container border border-outline-variant/20 p-2 mb-2">
              <p className="text-body-sm font-body-sm text-on-surface">{mod.name}</p>
              <p className="text-label-xs font-label-xs text-outline">{mod.status} • {mod.purpose}</p>
            </div>
          ))}
        </Card>
      </div>

      <Card title="Cognitive Graph" icon="account_tree">
        <div className="grid gap-2 md:grid-cols-2 xl:grid-cols-3">
          {graph.map((edge: any, index: number) => (
            <div key={`${edge.from}-${edge.to}-${index}`} className="rounded-lg border border-outline-variant/20 bg-surface-container p-3">
              <div className="flex items-center justify-between gap-2">
                <p className="text-label-sm font-label-sm text-on-surface">{edge.from} → {edge.to}</p>
                <Pill tone={edge.status === 'blocked' ? 'error' : edge.status === 'pending' ? 'outline' : 'tertiary'}>{edge.status}</Pill>
              </div>
              <p className="text-label-xs font-label-xs text-outline mt-1">{edge.label}</p>
            </div>
          ))}
        </div>
      </Card>
    </div>
  )
}
