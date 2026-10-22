import React from 'react'
import { useQuery } from '@tanstack/react-query'
import { api } from '../lib/api'

export default function ToolsRegistry() {
  const { data, isLoading } = useQuery({
    queryKey: ['connectors'],
    queryFn: api.getConnectors,
    refetchInterval: 10000,
  })

  const connectors = data?.connectors || []

  const permColors: Record<string, string> = {
    read: 'text-tertiary bg-tertiary/10',
    write: 'text-secondary bg-secondary/10',
    execute: 'text-primary bg-primary/10',
    admin: 'text-error bg-error/10',
  }

  const connectorIcons: Record<string, string> = {
    filesystem: 'folder',
    terminal: 'terminal',
    browser: 'language',
    phone_bridge: 'phone_android',
    camera: 'photo_camera',
    microphone: 'mic',
    network: 'wifi',
  }

  return (
    <div className="flex flex-col gap-6 p-6">
      {/* Header */}
      <section className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-outline-variant/20 pb-4">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-headline-md font-headline-md text-on-surface font-semibold">Tool & Connector Registry</h1>
            <span className="text-label-xs font-label-xs bg-surface-container-high text-primary/90 px-2 py-0.5 rounded font-mono">TOOLS v1.2</span>
          </div>
          <p className="text-body-sm font-body-sm text-on-surface-variant">Registered system connectors and their permissions</p>
        </div>
        <span className="text-label-xs font-label-xs px-3 py-1.5 bg-surface-container-low rounded border border-outline-variant/30 text-on-surface-variant">
          {connectors.length} connectors
        </span>
      </section>

      {/* Connector Cards */}
      {isLoading ? (
        <div className="flex items-center justify-center py-20 text-outline">
          <span className="material-symbols-outlined animate-spin mr-2">progress_activity</span>
          Loading connectors...
        </div>
      ) : connectors.length === 0 ? (
        <div className="flex flex-col items-center justify-center py-20 gap-3 text-on-surface-variant">
          <span className="material-symbols-outlined text-4xl opacity-40">build</span>
          <p className="text-body-md font-body-md">No connectors registered</p>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {connectors.map((conn: any) => (
            <div key={conn.name} className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4 flex flex-col gap-3">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <div className="w-9 h-9 rounded-lg bg-surface-container border border-outline-variant/30 flex items-center justify-center">
                    <span className="material-symbols-outlined text-base text-outline">
                      {connectorIcons[conn.name] || 'extension'}
                    </span>
                  </div>
                  <div>
                    <p className="text-body-md font-body-md text-on-surface font-medium capitalize">{conn.name.replace(/_/g, ' ')}</p>
                    <span className={`text-label-xs font-label-xs inline-flex items-center gap-1 ${conn.status === 'active' ? 'text-tertiary' : 'text-outline'}`}>
                      <span className={`w-1.5 h-1.5 rounded-full ${conn.status === 'active' ? 'bg-tertiary' : 'bg-outline'}`}></span>
                      {conn.status}
                    </span>
                  </div>
                </div>
                <span className={`text-label-xs font-label-xs px-2 py-0.5 rounded capitalize ${permColors[conn.permission_level] || 'text-outline bg-surface-container'}`}>
                  {conn.permission_level}
                </span>
              </div>
              {conn.capabilities?.length > 0 && (
                <div className="flex flex-wrap gap-1">
                  {conn.capabilities.map((cap: string) => (
                    <span key={cap} className="text-label-xs font-label-xs px-2 py-0.5 bg-surface-container border border-outline-variant/20 rounded text-on-surface-variant">
                      {cap}
                    </span>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
