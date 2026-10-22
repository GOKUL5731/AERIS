import React, { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api } from '../lib/api'
import { OctagonX, RotateCcw } from 'lucide-react'

export default function PermissionsSecurity() {
  const [stopBusy, setStopBusy] = useState(false)
  const [stopError, setStopError] = useState('')
  const { data: stopState, refetch: refetchStop, isError: stopStatusError } = useQuery({
    queryKey: ['emergency-stop'], queryFn: api.getEmergencyStatus, refetchInterval: 3000,
  })
  const updateStop = async (active: boolean) => {
    if (!active && !window.confirm('Resume AERIS computer actions?')) return
    setStopBusy(true)
    setStopError('')
    try {
      const result = await (active ? api.activateEmergencyStop() : api.clearEmergencyStop())
      if (!result.ok || result.active !== active) throw new Error('The stop state could not be verified.')
      await refetchStop()
    } catch (error) {
      setStopError(error instanceof Error ? error.message : String(error))
    } finally {
      setStopBusy(false)
    }
  }
  const { data: agentData, isLoading: agentsLoading } = useQuery({
    queryKey: ['agents'],
    queryFn: api.getAgents,
  })
  const { data: connData, isLoading: connLoading } = useQuery({
    queryKey: ['connectors'],
    queryFn: api.getConnectors,
  })

  const agents = agentData?.agents || []
  const connectors = connData?.connectors || []
  const isLoading = agentsLoading || connLoading

  const permBadge = (level: string) => {
    const map: Record<string, string> = {
      read: 'text-tertiary bg-tertiary/10',
      write: 'text-secondary bg-secondary/10',
      execute: 'text-primary bg-primary/10',
      admin: 'text-error bg-error/10',
    }
    return map[level] || 'text-outline bg-surface-container'
  }

  return (
    <div className="flex flex-col gap-6 p-6">
      {/* Header */}
      <section className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-outline-variant/20 pb-4">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-headline-md font-headline-md text-on-surface font-semibold">Permissions & Security</h1>
            <span className="text-label-xs font-label-xs bg-error-container/40 text-error px-2 py-0.5 rounded font-mono">AUDIT</span>
          </div>
          <p className="text-body-sm font-body-sm text-on-surface-variant">Access controls and security policy for agents and connectors</p>
        </div>
      </section>

      <section className="border border-outline-variant/30 bg-surface-container-low p-4 rounded-lg flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-headline-sm text-on-surface font-semibold">Computer control</h2>
          <p className="text-body-sm text-on-surface-variant">
            {stopStatusError ? 'Stop state unavailable' : stopState?.active ? 'Emergency stop active. New actions and queued tasks are blocked.' : 'Actions enabled'}
          </p>
          {stopError && <p role="alert" className="text-body-sm text-error mt-1">{stopError}</p>}
        </div>
        <button type="button" disabled={stopBusy || stopStatusError || !stopState} onClick={() => updateStop(!stopState?.active)}
          className={`inline-flex items-center gap-2 px-4 py-2 rounded border disabled:opacity-50 ${stopState?.active ? 'border-primary text-primary' : 'border-error text-error'}`}>
          {stopState?.active ? <RotateCcw size={16} /> : <OctagonX size={16} />}
          {stopState?.active ? 'Resume actions' : 'Emergency stop'}
        </button>
      </section>

      {isLoading ? (
        <div className="flex items-center justify-center py-20 text-outline">
          <span className="material-symbols-outlined animate-spin mr-2">progress_activity</span>
          Loading security data...
        </div>
      ) : (
        <div className="flex flex-col gap-6">
          {/* Agent Permissions */}
          <div className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4">
            <h2 className="text-headline-sm font-headline-sm text-on-surface font-semibold mb-4">Agent Permission Matrix</h2>
            {agents.length === 0 ? (
              <p className="text-body-sm font-body-sm text-outline text-center py-4">No agents registered</p>
            ) : (
              <table className="w-full text-left">
                <thead>
                  <tr className="border-b border-outline-variant/20">
                    <th className="pb-2 text-label-xs font-label-xs text-outline uppercase tracking-wider">Agent</th>
                    <th className="pb-2 text-label-xs font-label-xs text-outline uppercase tracking-wider">Role</th>
                    <th className="pb-2 text-label-xs font-label-xs text-outline uppercase tracking-wider">Type</th>
                    <th className="pb-2 text-label-xs font-label-xs text-outline uppercase tracking-wider">Permissions</th>
                    <th className="pb-2 text-label-xs font-label-xs text-outline uppercase tracking-wider">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {agents.map((agent: any) => (
                    <tr key={agent.name} className="border-b border-outline-variant/10 last:border-0">
                      <td className="py-2 text-body-sm font-body-sm text-on-surface font-medium">{agent.name}</td>
                      <td className="py-2 text-body-sm font-body-sm text-on-surface-variant capitalize">{agent.role}</td>
                      <td className="py-2 text-label-xs font-label-xs text-outline capitalize">{agent.type}</td>
                      <td className="py-2">
                        <div className="flex flex-wrap gap-1">
                          {(agent.permissions || ['read']).map((p: string) => (
                            <span key={p} className={`text-label-xs font-label-xs px-1.5 py-0.5 rounded ${permBadge(p)}`}>{p}</span>
                          ))}
                        </div>
                      </td>
                      <td className="py-2">
                        <span className={`text-label-xs font-label-xs ${agent.status === 'active' || agent.status === 'running' ? 'text-tertiary' : 'text-outline'}`}>
                          {agent.status}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>

          {/* Connector Security */}
          <div className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4">
            <h2 className="text-headline-sm font-headline-sm text-on-surface font-semibold mb-4">Connector Security Level</h2>
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
              {connectors.map((conn: any) => (
                <div key={conn.name} className="bg-surface-container border border-outline-variant/20 rounded-lg p-3 flex flex-col gap-1">
                  <span className="text-body-sm font-body-sm text-on-surface capitalize">{conn.name.replace(/_/g, ' ')}</span>
                  <span className={`text-label-xs font-label-xs px-2 py-0.5 rounded w-fit capitalize ${permBadge(conn.permission_level)}`}>
                    {conn.permission_level}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
