import React, { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { api } from '../lib/api'

export default function Workflows() {
  const [newWorkflow, setNewWorkflow] = useState('')
  const [creating, setCreating] = useState(false)
  const queryClient = useQueryClient()

  const { data, isLoading, refetch } = useQuery({
    queryKey: ['workflows'],
    queryFn: api.getWorkflows,
    refetchInterval: 5000,
  })

  const createMutation = useMutation({
    mutationFn: (text: string) => api.createWorkflow(text),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['workflows'] })
      setNewWorkflow('')
      setCreating(false)
    },
  })

  const workflows = data?.workflows || []

  const statusColors: Record<string, string> = {
    ready: 'text-tertiary bg-tertiary/10',
    running: 'text-primary bg-primary/10',
    failed: 'text-error bg-error/10',
    complete: 'text-secondary bg-secondary/10',
  }

  return (
    <div className="flex flex-col gap-6 p-6">
      {/* Header */}
      <section className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-outline-variant/20 pb-4">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-headline-md font-headline-md text-on-surface font-semibold">Workflows</h1>
            <span className="text-label-xs font-label-xs bg-surface-container-high text-primary/90 px-2 py-0.5 rounded font-mono">WF v2.1</span>
          </div>
          <p className="text-body-sm font-body-sm text-on-surface-variant">Orchestrated multi-step task automation</p>
        </div>
        <button
          onClick={() => setCreating(true)}
          className="flex items-center gap-1.5 bg-primary/10 hover:bg-primary/20 text-primary border border-primary/30 px-3 py-1.5 rounded text-label-sm font-label-sm font-medium transition-all"
        >
          <span className="material-symbols-outlined text-sm">add</span>
          New Workflow
        </button>
      </section>

      {/* Create Workflow */}
      {creating && (
        <div className="bg-surface-container-low border border-primary/30 rounded-xl p-4 flex flex-col gap-3">
          <p className="text-body-sm font-body-sm text-on-surface">Describe the workflow in natural language:</p>
          <textarea
            value={newWorkflow}
            onChange={e => setNewWorkflow(e.target.value)}
            rows={3}
            placeholder="e.g. 'Read the latest emails, summarize them, and create tasks for action items'"
            className="bg-surface-container border border-outline-variant/30 rounded-lg px-3 py-2 text-body-sm font-body-sm text-on-surface placeholder:text-outline focus:outline-none focus:border-primary/50 resize-none"
          />
          <div className="flex gap-2">
            <button
              onClick={() => newWorkflow.trim() && createMutation.mutate(newWorkflow)}
              disabled={createMutation.isPending}
              className="px-4 py-1.5 bg-primary text-surface rounded text-label-sm font-label-sm font-semibold hover:bg-primary-fixed-dim transition-colors disabled:opacity-50"
            >
              {createMutation.isPending ? 'Creating...' : 'Create Workflow'}
            </button>
            <button onClick={() => setCreating(false)} className="px-4 py-1.5 text-on-surface-variant hover:text-on-surface text-label-sm font-label-sm transition-colors">
              Cancel
            </button>
          </div>
        </div>
      )}

      {/* Workflow List */}
      {isLoading ? (
        <div className="flex items-center justify-center py-20 text-outline">
          <span className="material-symbols-outlined animate-spin mr-2">progress_activity</span>
          Loading workflows...
        </div>
      ) : workflows.length === 0 ? (
        <div className="flex flex-col items-center justify-center py-20 gap-3 text-on-surface-variant">
          <span className="material-symbols-outlined text-4xl opacity-40">account_tree</span>
          <p className="text-body-md font-body-md">No workflows yet</p>
          <p className="text-body-sm font-body-sm text-outline">Create one using natural language above</p>
        </div>
      ) : (
        <div className="flex flex-col gap-3">
          {workflows.map((wf: any) => (
            <div key={wf.id} className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4 flex items-center justify-between gap-4 hover:border-outline-variant/40 transition-all">
              <div className="flex items-center gap-3 min-w-0">
                <div className="w-8 h-8 rounded-lg bg-surface-container border border-outline-variant/30 flex items-center justify-center flex-shrink-0">
                  <span className="material-symbols-outlined text-base text-outline">account_tree</span>
                </div>
                <div className="min-w-0">
                  <p className="text-body-md font-body-md text-on-surface font-medium truncate">{wf.name}</p>
                  <p className="text-label-sm font-label-sm text-outline">{wf.steps} steps</p>
                </div>
              </div>
              <div className="flex items-center gap-2 flex-shrink-0">
                <span className={`text-label-xs font-label-xs px-2 py-0.5 rounded capitalize ${statusColors[wf.status] || 'text-outline bg-surface-container'}`}>
                  {wf.status}
                </span>
                <button className="p-1.5 hover:bg-surface-container rounded text-outline hover:text-on-surface transition-colors">
                  <span className="material-symbols-outlined text-sm">play_arrow</span>
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
