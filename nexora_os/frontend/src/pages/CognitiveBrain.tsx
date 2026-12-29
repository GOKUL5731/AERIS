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

  return (
    <div className="flex flex-col gap-6 p-6">
      <header className="flex flex-col lg:flex-row lg:items-end justify-between gap-4 border-b border-outline-variant/20 pb-4">
        <div>
          <p className="text-label-sm font-label-sm text-primary uppercase tracking-[0.24em]">Artificial Brain Architecture</p>
          <h1 className="text-display-sm font-headline-md text-on-surface font-semibold">Cognitive Brain</h1>
          <p className="text-body-sm font-body-sm text-on-surface-variant max-w-3xl">
            Follow the events behind planning, actions, verification and learning.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Pill tone={data?.status === 'ACTIVE' ? 'tertiary' : 'error'}>{data?.status || 'UNKNOWN'}</Pill>
          <Pill tone="outline">{data?.updated_at ? new Date(data.updated_at).toLocaleTimeString() : 'not updated'}</Pill>
        </div>
      </header>

      <BrainNetwork events={events} status={activity.isError || (local && runtimeActivity.isError) ? 'EVENT STREAM PARTIAL' : activity.data?.status || 'LOADING'} />
      {data?.status==='PARTIAL' && <p className="text-sm text-on-surface-variant">Some capabilities still need verification. The network shows activity recorded by Aeris.</p>}
      <Card title="Latest desktop request" icon="timeline">
        <ol className="flex gap-2 flex-wrap">
          {(data?.loop||[]).map((stage:string,i:number)=><li key={i} className="border border-outline-variant/40 rounded-lg px-3 py-2 text-sm text-on-surface"><span className="text-primary mr-2">{i+1}</span>{stage}</li>)}
        </ol>
        {!data?.loop?.length&&<p>Send a request from Home to see its steps here.</p>}
        <p className="mt-3 text-sm text-on-surface-variant">{data?.executive?.decision}</p>
      </Card>
      <div className="grid gap-4 md:grid-cols-2">
        <Card title="Workspace" icon="memory">
          <p>{data?.world_model?.counts?.open_tasks??'—'} open tasks · {data?.world_model?.counts?.memories??'—'} recent memories</p>
          <div className="my-3 flex gap-3 flex-wrap">{Object.entries(data?.memory_counts||{}).filter(([,n])=>Number(n)>0).map(([kind,n])=><span key={kind} className="text-sm text-on-surface-variant">{kind} · {String(n)}</span>)}</div>
          <a href="/memory" className="text-primary">Review memory →</a>
        </Card>
        <Card title="Learning" icon="model_training">
          <p>{data?.learning?.verified_experiences??'—'} verified outcomes · {data?.learning?.unverified_outcomes??'—'} unverified</p>
          <p className="my-3 text-sm text-on-surface-variant">{data?.learning?.neural_modules?.length??0} models in production</p>
          <a href="/improvement" className="text-primary">Review training →</a>
        </Card>
      </div>
    </div>
  )
}
