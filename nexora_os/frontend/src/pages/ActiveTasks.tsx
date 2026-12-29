import React from 'react'
import { useQuery } from '@tanstack/react-query'
import { api } from '../lib/api'

export default function ActiveTasks() {
  const { data: taskData } = useQuery({ queryKey: ['tasks'], queryFn: () => api.getTasks(40), refetchInterval: 3000 })
  const { data: wfData } = useQuery({ queryKey: ['workflows'], queryFn: api.getWorkflows, refetchInterval: 3000 })
  const { data: agentData } = useQuery({ queryKey: ['agents'], queryFn: api.getAgents, refetchInterval: 3000 })

  const tasks = taskData?.tasks || []
  const workflows = wfData?.workflows || []
  const agents = agentData?.agents || []
  
  const activeWorkflows = workflows.filter((w: any) => w.status === 'running')
  const activeAgents = agents.filter((a: any) => a.status === 'running' || a.status === 'active')
  const openTasks = tasks.filter((task: any) => !['SUCCESS', 'FAILED', 'BLOCKED', 'CANCELLED'].includes(String(task.status)))
  const blockedTasks = tasks.filter((task: any) => task.status === 'BLOCKED')

  const statusClass = (status: string) => {
    if (status === 'SUCCESS') return 'bg-tertiary/10 text-tertiary'
    if (status === 'FAILED' || status === 'BLOCKED') return 'bg-error/10 text-error'
    if (status === 'EXECUTING' || status === 'VERIFYING' || status === 'OBSERVING') return 'bg-primary/10 text-primary'
    return 'bg-secondary/10 text-secondary'
  }

  return (
    <div className="flex flex-col gap-6 p-6">
      <section className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-outline-variant/20 pb-4">
        <div>
          <h1 className="text-headline-md font-headline-md text-on-surface font-semibold">Active Tasks</h1>
          <p className="text-body-sm font-body-sm text-on-surface-variant">Live execution monitoring across all cognitive pipelines</p>
        </div>
        <div className="flex gap-2">
          <span className="text-label-xs font-label-xs px-3 py-1.5 bg-secondary/10 text-secondary rounded border border-secondary/20">
            {openTasks.length} Open Tasks
          </span>
          <span className="text-label-xs font-label-xs px-3 py-1.5 bg-error/10 text-error rounded border border-error/20">
            {blockedTasks.length} Blocked
          </span>
          <span className="text-label-xs font-label-xs px-3 py-1.5 bg-primary/10 text-primary rounded border border-primary/20">
            {activeWorkflows.length} Workflows
          </span>
          <span className="text-label-xs font-label-xs px-3 py-1.5 bg-tertiary/10 text-tertiary rounded border border-tertiary/20">
            {activeAgents.length} Agents
          </span>
        </div>
      </section>

      <section className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4 flex flex-col gap-3">
        <div className="flex items-center justify-between gap-3">
          <div>
            <h2 className="text-headline-sm font-headline-sm text-on-surface font-semibold">Canonical Task Runtime</h2>
            <p className="text-body-sm font-body-sm text-on-surface-variant">
              Real task records from D1. Success is only valid after verification passes.
            </p>
          </div>
          <span className="text-label-xs font-label-xs text-outline font-mono">{tasks.length} recent</span>
        </div>

        {tasks.length === 0 ? (
          <p className="text-body-sm font-body-sm text-outline p-4 bg-surface-container rounded-xl">No task records yet. Send a command in Dialog or call /api/runtime/command.</p>
        ) : (
          <div className="flex flex-col gap-2 max-h-[520px] overflow-y-auto pr-1">
            {tasks.map((task: any) => (
              <div key={task.id} className="bg-surface-container border border-outline-variant/20 rounded-xl p-3">
                <div className="flex flex-col md:flex-row md:items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="text-body-md font-body-md text-on-surface font-medium break-words">{task.command}</p>
                    <p className="text-label-xs font-label-xs text-outline font-mono mt-1">
                      {task.id} • {task.environment} • updated {task.updated_at ? new Date(task.updated_at).toLocaleString() : 'unknown'}
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-2 shrink-0">
                    <span className={`text-label-xs font-label-xs px-2 py-1 rounded font-mono ${statusClass(task.status)}`}>
                      {task.status}
                    </span>
                    <span className="text-label-xs font-label-xs px-2 py-1 rounded bg-surface-container-high text-on-surface-variant font-mono">
                      verify: {task.verification_status || 'unknown'}
                    </span>
                  </div>
                </div>
                <div className="flex flex-wrap gap-2 mt-3">
                  {(task.required_capabilities || []).map((cap: string) => (
                    <span key={cap} className="text-[10px] font-mono px-2 py-0.5 rounded bg-primary/10 text-primary">{cap}</span>
                  ))}
                  {task.reason && <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-error/10 text-error">{task.reason}</span>}
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="flex flex-col gap-3">
          <h2 className="text-headline-sm font-headline-sm text-on-surface font-semibold">Executing Workflows</h2>
          {activeWorkflows.length === 0 ? (
            <p className="text-body-sm font-body-sm text-outline p-4 bg-surface-container-low rounded-xl">No active workflows</p>
          ) : activeWorkflows.map((wf: any) => (
            <div key={wf.id} className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4 flex items-center justify-between">
              <div>
                <p className="text-body-md font-body-md text-on-surface font-medium">{wf.name}</p>
                <p className="text-label-sm font-label-sm text-outline">{wf.steps} steps</p>
              </div>
              <span className="text-label-xs font-label-xs px-2 py-0.5 rounded capitalize bg-primary/10 text-primary">
                {wf.status}
              </span>
            </div>
          ))}
        </div>

        <div className="flex flex-col gap-3">
          <h2 className="text-headline-sm font-headline-sm text-on-surface font-semibold">Running Agents</h2>
          {activeAgents.length === 0 ? (
            <p className="text-body-sm font-body-sm text-outline p-4 bg-surface-container-low rounded-xl">No active agents</p>
          ) : activeAgents.map((agent: any) => (
            <div key={agent.name} className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4 flex items-center justify-between">
              <div>
                <p className="text-body-md font-body-md text-on-surface font-medium">{agent.name}</p>
                <p className="text-label-sm font-label-sm text-outline capitalize">{agent.role}</p>
              </div>
              <span className="text-label-xs font-label-xs px-2 py-0.5 rounded capitalize bg-tertiary/10 text-tertiary">
                {agent.status}
              </span>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
