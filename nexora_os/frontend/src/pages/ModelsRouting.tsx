import LocalModelLab from './LocalModelLab'
import React, { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api } from '../lib/api'

export default function ModelsRouting() {
  const { data, isLoading } = useQuery({
    queryKey: ['models'],
    queryFn: api.getModels,
  })
  const { data: evaluations, refetch: refetchEvaluations } = useQuery({
    queryKey: ['model-evaluations'],
    queryFn: api.getModelEvaluations,
  })
  const [probeMessage, setProbeMessage] = useState('')

  const routes = data?.routes || []
  const providers = data?.provider_registry || []
  const capabilities = data?.capability_registry || []
  const localModels = data?.model_registry?.models || []
  const privacy = data?.privacy_policy || {}
  const recommendedStack = Object.values(data?.recommended_local_stack || {}) as any[]
  const setupRequirements = data?.setup_requirements || []
  const availableCapabilities = capabilities.filter((item: any) => item.status === 'AVAILABLE').length
  const installableCapabilities = capabilities.filter((item: any) => item.status === 'INSTALLABLE').length

  const tierColors: Record<string, string> = {
    local: 'text-tertiary bg-tertiary/10 border-tertiary/20',
    hybrid: 'text-secondary bg-secondary/10 border-secondary/20',
    cloud: 'text-primary bg-primary/10 border-primary/20',
  }

  const policyIcons: Record<string, string> = {
    'local-first': 'home',
    'policy-controlled': 'policy',
    'low-latency': 'speed',
    'strict-local': 'lock',
    'balanced': 'balance',
  }

  const runProbe = async (role: 'reasoning' | 'vision') => {
    setProbeMessage(`Running ${role} probe...`)
    try {
      const result = await api.evaluateModel(role)
      setProbeMessage(`${role}: ${result.state}. ${result.detail}`)
      await refetchEvaluations()
    } catch (error) {
      setProbeMessage(error instanceof Error ? error.message : String(error))
    }
  }

  return (
    <div className="flex flex-col gap-6 p-6">
      {/* Header */}
      <section className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-outline-variant/20 pb-4">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-headline-md font-headline-md text-on-surface font-semibold">Model Routing</h1>
          </div>
          <p className="text-body-sm font-body-sm text-on-surface-variant">Live local-first model, provider, quota, and capability routing</p>
        </div>
        <div className="flex items-center gap-2 text-label-sm font-label-sm text-tertiary bg-tertiary/10 border border-tertiary/20 px-3 py-1.5 rounded">
          <span className="w-2 h-2 rounded-full bg-tertiary animate-pulse"></span>
          {privacy.zero_cost_only ? 'Zero Cost Active' : 'Cost Policy Check'}
        </div>
      </section>

      {['localhost','127.0.0.1','[::1]'].includes(location.hostname)&&<LocalModelLab/>}

      <section className="border border-outline-variant/30 bg-surface-container-low/60 rounded-lg p-4">
        <div className="flex items-center justify-between gap-3 mb-3">
          <h2 className="text-body-md font-semibold text-on-surface">Local AERIS stack</h2>
          <span className="text-label-xs text-outline">No API key required</span>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {recommendedStack.map((item: any) => {
            const requirement = setupRequirements.find((row: any) => row.model === item.model)
            const ready = requirement?.status === 'READY'
            return (
              <div key={item.model} className="border border-outline-variant/20 rounded-lg px-3 py-3">
                <div className="flex items-center justify-between gap-3">
                  <span className="text-code-sm text-primary">{item.model}</span>
                  <span className={ready ? 'text-label-xs text-tertiary' : 'text-label-xs text-secondary'}>
                    {requirement?.status || 'CHECKING'}
                  </span>
                </div>
                <p className="text-label-xs text-outline mt-2">{item.reason}</p>
              </div>
            )
          })}
        </div>
      </section>

      <section className="border border-outline-variant/30 bg-surface-container-low/60 rounded-lg p-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <h2 className="text-body-md font-semibold text-on-surface">Measured capability evidence</h2>
            <p className="text-label-sm text-outline mt-1">A probe proves only its stated scope. It does not grant desktop control or model promotion.</p>
          </div>
          <div className="flex gap-2">
            <button onClick={() => runProbe('reasoning')} className="px-3 py-2 rounded-lg bg-primary/10 text-primary border border-primary/30 text-label-sm">Probe Groq reasoning</button>
            <button onClick={() => runProbe('vision')} className="px-3 py-2 rounded-lg bg-primary/10 text-primary border border-primary/30 text-label-sm">Probe local vision</button>
          </div>
        </div>
        {probeMessage && <p className="text-label-sm text-on-surface-variant mt-3">{probeMessage}</p>}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-2 mt-3">
          {(evaluations?.runs || []).slice(-4).reverse().map((run: any) => (
            <div key={`${run.provider}-${run.role}-${run.recorded_at}`} className="border border-outline-variant/20 rounded-lg px-3 py-2">
              <div className="flex justify-between gap-3"><span className="text-label-sm text-on-surface">{run.provider} {run.role}</span><span className="text-label-xs font-mono text-primary">{run.state}</span></div>
              <p className="text-label-xs text-outline mt-1">{run.detail} {run.latency_ms ? `${run.latency_ms} ms` : ''}</p>
            </div>
          ))}
          {!(evaluations?.runs || []).length && <p className="text-label-sm text-outline">No model has passed a probe in this runtime session.</p>}
        </div>
      </section>

      {/* Summary Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
        {[
          { label: 'Local Models', value: localModels.length, color: 'text-tertiary' },
          { label: 'Providers', value: providers.length, color: 'text-secondary' },
          { label: 'Ready Caps', value: availableCapabilities, color: 'text-primary' },
          { label: 'Installable', value: installableCapabilities, color: 'text-secondary' },
          { label: 'Total Routes', value: routes.length, color: 'text-primary' },
        ].map(({ label, value, color }) => (
          <div key={label} className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4 text-center">
            <p className={`text-display-sm font-display-sm ${color} font-bold`}>{value}</p>
            <p className="text-label-sm font-label-sm text-outline mt-1">{label}</p>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4">
          <h2 className="text-body-md font-semibold text-on-surface mb-3">Provider registry</h2>
          <div className="flex flex-col gap-2">
            {providers.map((provider: any) => (
              <div key={provider.id || provider.provider || provider.name} className="flex items-center justify-between gap-3 text-label-sm border border-outline-variant/20 rounded-lg px-3 py-2">
                <span className="text-on-surface">{provider.name || provider.provider || provider.id}</span>
                <span className={(provider.health === 'READY' || provider.status === 'READY' || provider.configured) ? 'text-tertiary' : 'text-outline'}>
                  {provider.health || provider.status || (provider.configured ? 'READY' : 'UNCONFIGURED')}
                </span>
              </div>
            ))}
            {providers.length === 0 && <p className="text-body-sm text-outline">No model providers reported by the cloud runtime.</p>}
          </div>
        </div>
        <div className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4">
          <h2 className="text-body-md font-semibold text-on-surface mb-3">Policy guardrails</h2>
          <div className="grid grid-cols-2 gap-2 text-label-sm">
            <span className="text-outline">Privacy</span>
            <span className="text-on-surface">{privacy.privacy_mode || 'LOCAL_PREFERRED'}</span>
            <span className="text-outline">Zero cost</span>
            <span className="text-on-surface">{String(privacy.zero_cost_only ?? true)}</span>
            <span className="text-outline">Auto acquire</span>
            <span className="text-on-surface">{privacy.auto_acquire || 'ASK_ALWAYS'}</span>
            <span className="text-outline">Paid usage</span>
            <span className="text-on-surface">{String(privacy.allow_paid_usage ?? false)}</span>
          </div>
        </div>
      </div>

      {/* Route Cards */}
      {isLoading ? (
        <div className="flex items-center justify-center py-20 text-outline">
          <span className="material-symbols-outlined animate-spin mr-2">progress_activity</span>
          Loading routes...
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {routes.map((route: any) => {
            const task = route.task || route.task_type || route.id || 'unknown'
            const tier = route.tier || (route.provider === 'windows-edge' ? 'local' : 'cloud')
            const policy = route.policy || (route.provider === 'windows-edge' ? 'local-first' : 'policy-controlled')
            return (
            <div key={task} className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4 flex flex-col gap-3 hover:border-outline-variant/40 transition-all">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <span className="material-symbols-outlined text-base text-outline">
                    {policyIcons[policy] || 'alt_route'}
                  </span>
                  <span className="text-body-md font-body-md text-on-surface font-medium capitalize">{String(task).replace(/[._-]/g, ' ')}</span>
                </div>
                <span className={`text-label-xs font-label-xs px-2 py-0.5 rounded border capitalize ${tierColors[tier] || 'text-outline bg-surface-container'}`}>
                  {tier}
                </span>
              </div>
              <div className="flex flex-col gap-1.5">
                <div className="flex items-center gap-2">
                  <span className="text-label-xs font-label-xs text-outline w-14">Model</span>
                  <span className="text-code-sm font-code-sm text-primary bg-surface-container px-2 py-0.5 rounded">{route.model || route.provider || 'unavailable'}</span>
                </div>
                <div className="flex items-center gap-2">
                  <span className="text-label-xs font-label-xs text-outline w-14">Policy</span>
                  <span className="text-label-xs font-label-xs text-on-surface-variant capitalize">{policy.replace(/-/g, ' ')}</span>
                </div>
                <div className="flex items-center gap-2">
                  <span className="text-label-xs font-label-xs text-outline w-14">Status</span>
                  <span className="text-label-xs font-label-xs text-on-surface-variant">{route.status || 'UNKNOWN'}</span>
                </div>
              </div>
              {route.reason && <p className="text-label-xs text-outline">{route.reason}</p>}
            </div>
          )})}
          {routes.length === 0 && (
            <div className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-6 text-center text-outline">
              No routes reported by the model router.
            </div>
          )}
        </div>
      )}
    </div>
  )
}
