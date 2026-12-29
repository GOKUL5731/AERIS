import React, { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api } from '../lib/api'

export default function GenericModulePage({ title, icon, desc, targetType }: { title: string, icon: string, desc: string, targetType: string }) {
  const { data } = useQuery({ queryKey: ['connectors'], queryFn: api.getConnectors })
  const { data: pluginData, refetch: refetchPlugins } = useQuery({
    queryKey: ['plugins'],
    queryFn: api.getPlugins,
    enabled: targetType === 'plugins',
  })
  const { data: mcpData, refetch: refetchMcp } = useQuery({
    queryKey: ['mcpConnections'],
    queryFn: api.getMcpConnections,
    enabled: targetType === 'mcp',
  })
  const { data: mcpAccountData, refetch: refetchMcpAccounts } = useQuery({
    queryKey: ['mcpAccountStatus'],
    queryFn: api.getMcpAccountStatus,
    enabled: targetType === 'mcp',
  })
  const { data: googleSetup } = useQuery({
    queryKey: ['googleMcpSetup'],
    queryFn: api.getGoogleMcpSetup,
    enabled: targetType === 'mcp',
  })
  const [query, setQuery] = useState('')
  const [message, setMessage] = useState('')
  const connectors = data?.connectors || []
  const plugins = pluginData?.plugins || []
  const skills = pluginData?.skills || []
  const accounts = pluginData?.accounts || []
  const templates = mcpData?.templates || []
  const connections = mcpData?.connections || []
  const filteredTemplates = useMemo(() => {
    const needle = query.trim().toLowerCase()
    if (!needle) return templates
    return templates.filter((item: any) =>
      `${item.name} ${item.category} ${item.description} ${item.id}`.toLowerCase().includes(needle)
    )
  }, [query, templates])

  const registerTemplate = async (template: any) => {
    setMessage(`Registering ${template.name}...`)
    try {
      const result = await api.addMcpConnection({ template_id: template.id, name: template.name, scope: 'user' } as any)
      setMessage(`${result.name} ${result.existing ? 'updated' : 'added'} as ${result.status}. Add OAuth/API credentials before using live tools.`)
      refetchMcp()
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    }
  }

  const configureAll = async () => {
    setMessage('Configuring all MCP templates...')
    try {
      const result = await api.configureAllMcp()
      setMessage(`Configured ${result.configured} MCP templates, skipped ${result.skipped} already registered. Credentials are still required for live account access.`)
      refetchMcp()
      refetchMcpAccounts()
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    }
  }

  if (targetType === 'mcp') {
    return (
      <div className="flex flex-col gap-6 p-6">
        <section className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-outline-variant/20 pb-4">
          <div>
            <h1 className="text-headline-md font-headline-md text-on-surface font-semibold">{title}</h1>
            <p className="text-body-sm font-body-sm text-on-surface-variant">
              {desc}. {templates.length}+ templates available; credentials are required before external tools become live.
            </p>
          </div>
          <div className="text-label-sm font-label-sm text-primary bg-primary/10 border border-primary/20 px-3 py-1.5 rounded">
            {connections.length} registered · {templates.length} templates
          </div>
        </section>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <div className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4">
            <p className="text-label-xs font-label-xs text-outline uppercase tracking-wider">Featured</p>
            <p className="text-headline-sm font-headline-sm text-primary font-semibold">Gmail · Calendar · Drive · GitHub</p>
          </div>
          <div className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4">
            <p className="text-label-xs font-label-xs text-outline uppercase tracking-wider">Truth Status</p>
            <p className="text-body-sm font-body-sm text-on-surface-variant">Templates only until OAuth/API keys are configured.</p>
          </div>
          <div className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4">
            <p className="text-label-xs font-label-xs text-outline uppercase tracking-wider">Tool Schemas</p>
            <p className="text-headline-sm font-headline-sm text-tertiary font-semibold">{(templates.length || 0) * 4}+ planned</p>
          </div>
        </div>

        <section className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4">
          <div className="flex items-center justify-between gap-3 mb-3">
            <div>
              <h2 className="text-headline-sm font-headline-sm text-on-surface font-semibold">Account Bridge Status</h2>
              <p className="text-body-sm font-body-sm text-on-surface-variant">
                Your Codex app can have accounts connected, but AERIS Worker needs its own Cloudflare secrets before the web app can call those accounts directly.
              </p>
            </div>
            <button onClick={() => refetchMcpAccounts()} className="px-3 py-2 rounded-lg bg-primary/10 text-primary border border-primary/30 text-label-sm font-label-sm">
              Check accounts
            </button>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {(mcpAccountData?.accounts || []).map((account: any) => (
              <div key={account.id} className="bg-surface-container border border-outline-variant/20 rounded-lg p-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-body-md font-body-md text-on-surface font-medium">{account.name}</span>
                  <span className={`text-[10px] uppercase font-mono px-2 py-0.5 rounded ${account.runtime_status === 'READY' ? 'bg-primary/10 text-primary' : 'bg-error/10 text-error'}`}>
                    {account.runtime_status}
                  </span>
                </div>
                <p className="text-label-xs font-label-xs text-outline mt-1">{(account.services || []).join(' · ')}</p>
                <p className="text-body-xs font-body-xs text-on-surface-variant mt-2">{account.note}</p>
                <p className="text-[10px] font-mono text-outline mt-2">
                  Required secrets: {(account.required_worker_secrets || []).join(', ')}
                </p>
              </div>
            ))}
          </div>
        </section>

        {googleSetup && (
          <section className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4">
            <div className="flex items-start justify-between gap-3 mb-3">
              <div>
                <h2 className="text-headline-sm font-headline-sm text-on-surface font-semibold">Google Console Values</h2>
                <p className="text-body-sm font-body-sm text-on-surface-variant">
                  Paste these exact values into Google Cloud Console when creating the OAuth Web application.
                </p>
              </div>
              <div className="flex flex-col sm:flex-row items-end sm:items-center gap-2">
                <span className="text-[10px] uppercase font-mono px-2 py-1 rounded bg-error/10 text-error">{googleSetup.status}</span>
                <a
                  href="/api/oauth/google/start"
                  className="px-3 py-2 rounded-lg bg-primary text-surface text-label-sm font-label-sm"
                >
                  Connect Google
                </a>
              </div>
            </div>
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
              <div className="bg-surface-container border border-outline-variant/20 rounded-lg p-3">
                <p className="text-label-xs font-label-xs text-outline uppercase tracking-wider">Authorized JavaScript origin</p>
                <code className="block text-xs text-primary font-mono break-all mt-1">{googleSetup.authorized_javascript_origin}</code>
              </div>
              <div className="bg-surface-container border border-outline-variant/20 rounded-lg p-3">
                <p className="text-label-xs font-label-xs text-outline uppercase tracking-wider">Authorized redirect URI</p>
                <code className="block text-xs text-primary font-mono break-all mt-1">{googleSetup.redirect_uri}</code>
              </div>
            </div>
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-3 mt-3">
              <div className="bg-surface-container border border-outline-variant/20 rounded-lg p-3">
                <p className="text-label-xs font-label-xs text-outline uppercase tracking-wider">Enable APIs</p>
                <p className="text-body-xs font-body-xs text-on-surface-variant mt-1">{(googleSetup.apis_to_enable || []).join(' · ')}</p>
              </div>
              <div className="bg-surface-container border border-outline-variant/20 rounded-lg p-3">
                <p className="text-label-xs font-label-xs text-outline uppercase tracking-wider">Cloudflare secrets needed</p>
                <p className="text-body-xs font-body-xs text-on-surface-variant mt-1">{(googleSetup.cloudflare_secrets || []).join(' · ')}</p>
              </div>
            </div>
          </section>
        )}

        <div className="flex flex-col sm:flex-row gap-2">
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search MCP templates: gmail, drive, github, slack, database..."
            className="flex-1 bg-surface-container border border-outline-variant/40 rounded-lg px-3 py-2 text-body-sm font-body-sm outline-none focus:border-primary/60"
          />
          <button onClick={() => refetchMcp()} className="px-4 py-2 rounded-lg bg-primary/10 text-primary border border-primary/30 text-label-sm font-label-sm">
            Refresh
          </button>
          <button onClick={configureAll} className="px-4 py-2 rounded-lg bg-primary text-on-primary text-label-sm font-label-sm">
            Configure all
          </button>
        </div>
        {message && <p className="text-body-sm font-body-sm text-on-surface-variant">{message}</p>}

        {connections.length > 0 && (
          <section className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4">
            <h2 className="text-headline-sm font-headline-sm text-on-surface font-semibold mb-3">Registered MCP Connections</h2>
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
              {connections.map((connection: any) => (
                <div key={connection.id} className="bg-surface-container border border-outline-variant/20 rounded-lg p-3">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-body-md font-body-md text-on-surface font-medium">{connection.name}</span>
                    <span className="text-[10px] uppercase font-mono px-2 py-0.5 rounded bg-error/10 text-error">{connection.status}</span>
                  </div>
                  <p className="text-label-xs font-label-xs text-outline mt-1">{connection.scope || 'user'} scope</p>
                </div>
              ))}
            </div>
          </section>
        )}

        <section className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
          {filteredTemplates.map((template: any) => (
            <article key={template.id} className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4 flex flex-col gap-3">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <p className="text-label-xs font-label-xs text-primary uppercase tracking-wider">{template.category}</p>
                  <h2 className="text-title-md font-title-md text-on-surface font-semibold">{template.name}</h2>
                </div>
                <span className="text-[10px] uppercase font-mono px-2 py-0.5 rounded bg-surface-container-high text-outline border border-outline-variant/20">{template.auth}</span>
              </div>
              <p className="text-body-sm font-body-sm text-on-surface-variant">{template.description}</p>
              <div className="flex flex-wrap gap-1">
                {(template.tools || []).slice(0, 4).map((tool: string) => (
                  <span key={tool} className="text-[10px] font-mono bg-primary/10 text-primary rounded px-2 py-1">{tool}</span>
                ))}
              </div>
              <button
                onClick={() => registerTemplate(template)}
                className="mt-auto px-3 py-2 rounded-lg bg-primary/10 hover:bg-primary/20 text-primary border border-primary/30 text-label-sm font-label-sm"
              >
                Add template
              </button>
            </article>
          ))}
        </section>
      </div>
    )
  }

  if (targetType === 'apps') {
    return (
      <div className="flex flex-col gap-6 p-6">
        <section className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-outline-variant/20 pb-4">
          <div>
            <h1 className="text-headline-md font-headline-md text-on-surface font-semibold">{title}</h1>
            <p className="text-body-sm font-body-sm text-on-surface-variant">{desc}</p>
          </div>
          <span className="text-label-xs font-label-xs px-3 py-1.5 bg-primary/10 border border-primary/20 rounded text-primary">
            {connectors.filter((item: any) => item.health === 'online' || item.status === 'online').length} online / {connectors.length} registered
          </span>
        </section>

        <section className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
          {connectors.map((connector: any) => {
            const status = connector.health || connector.status || 'unknown'
            const online = status === 'online' || status === 'READY'
            return (
              <article key={connector.name || connector.id} className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4 flex flex-col gap-3">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <p className="text-label-xs font-label-xs text-outline uppercase tracking-wider">Connected App</p>
                    <h2 className="text-title-md font-title-md text-on-surface font-semibold">{connector.name || connector.id}</h2>
                  </div>
                  <span className={`text-[10px] uppercase font-mono px-2 py-1 rounded ${online ? 'bg-primary/10 text-primary' : 'bg-error/10 text-error'}`}>
                    {status}
                  </span>
                </div>
                <div className="flex flex-wrap gap-1">
                  {(connector.capabilities || []).map((capability: string) => (
                    <span key={capability} className="text-[10px] font-mono rounded bg-surface-container-high border border-outline-variant/20 px-2 py-1 text-on-surface-variant">
                      {capability}
                    </span>
                  ))}
                </div>
                <p className="text-body-xs font-body-xs text-outline">
                  {online ? 'Runtime connector is reachable from AERIS cloud.' : 'Connector is registered but not currently reachable.'}
                </p>
              </article>
            )
          })}
        </section>
      </div>
    )
  }

  if (targetType === 'plugins') {
    return (
      <div className="flex flex-col gap-6 p-6">
        <section className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-outline-variant/20 pb-4">
          <div>
            <h1 className="text-headline-md font-headline-md text-on-surface font-semibold">{title}</h1>
            <p className="text-body-sm font-body-sm text-on-surface-variant">Local procedure skills guide planning. They cannot run code or bypass desktop-control approval safeguards.</p>
          </div>
          <button onClick={() => refetchPlugins()} className="px-3 py-2 rounded-lg bg-primary/10 text-primary border border-primary/30 text-label-sm font-label-sm">
            Refresh plugins
          </button>
        </section>

        <section className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <div className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4">
            <p className="text-label-xs font-label-xs text-outline uppercase tracking-wider">Local skills</p>
            <p className="text-headline-sm font-headline-sm text-primary font-semibold">{skills.length} loaded</p>
          </div>
          <div className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4">
            <p className="text-label-xs font-label-xs text-outline uppercase tracking-wider">Ready</p>
            <p className="text-headline-sm font-headline-sm text-primary font-semibold">{pluginData?.skill_health?.ready ?? 0}</p>
          </div>
          <div className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4">
            <p className="text-label-xs font-label-xs text-outline uppercase tracking-wider">Partial</p>
            <p className="text-headline-sm font-headline-sm text-tertiary font-semibold">{pluginData?.skill_health?.partial ?? 0}</p>
          </div>
        </section>

        <section className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4">
          <div className="flex items-center justify-between gap-3 mb-3">
            <div>
              <h2 className="text-headline-sm font-headline-sm text-on-surface font-semibold">Installed local skills</h2>
              <p className="text-body-sm font-body-sm text-on-surface-variant">Only reviewed, data-only manifests are loaded. PARTIAL means AERIS will describe the limitation instead of claiming an unverified result.</p>
            </div>
          </div>
          {skills.length === 0 ? (
            <p className="text-body-sm font-body-sm text-on-surface-variant">No local skill manifests are available.</p>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
              {skills.map((skill: any) => (
                <article key={skill.id} className="bg-surface-container border border-outline-variant/20 rounded-lg p-3 flex flex-col gap-2">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <p className="text-label-xs font-label-xs text-primary uppercase tracking-wider">{skill.version}</p>
                      <h3 className="text-title-md font-title-md text-on-surface font-semibold">{skill.name}</h3>
                    </div>
                    <span className={`text-[10px] uppercase font-mono px-2 py-1 rounded ${skill.status === 'READY' ? 'bg-primary/10 text-primary' : 'bg-tertiary/10 text-tertiary'}`}>{skill.status}</span>
                  </div>
                  <p className="text-body-xs font-body-xs text-on-surface-variant">{skill.description}</p>
                  <div className="flex flex-wrap gap-1">
                    {(skill.capabilities || []).slice(0, 5).map((capability: string) => (
                      <span key={capability} className="text-[10px] font-mono rounded bg-surface-container-high border border-outline-variant/20 px-2 py-1 text-on-surface-variant">{capability}</span>
                    ))}
                  </div>
                  {skill.limitations?.[0] && <p className="text-[10px] font-mono text-outline">Limit: {skill.limitations[0]}</p>}
                </article>
              ))}
            </div>
          )}
        </section>

        <section className="grid grid-cols-1 lg:grid-cols-3 gap-3">
          {plugins.map((plugin: any) => (
            <article key={plugin.id || plugin.name} className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4 flex flex-col gap-3">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <p className="text-label-xs font-label-xs text-primary uppercase tracking-wider">{plugin.type || 'plugin'}</p>
                  <h2 className="text-title-md font-title-md text-on-surface font-semibold">{plugin.name}</h2>
                </div>
                <span className={`text-[10px] uppercase font-mono px-2 py-1 rounded ${plugin.status === 'AVAILABLE' || plugin.status === 'READY' ? 'bg-primary/10 text-primary' : 'bg-error/10 text-error'}`}>
                  {plugin.status}
                </span>
              </div>
              <div className="flex flex-wrap gap-1">
                {(plugin.capabilities || []).slice(0, 8).map((capability: string) => (
                  <span key={capability} className="text-[10px] font-mono rounded bg-surface-container-high border border-outline-variant/20 px-2 py-1 text-on-surface-variant">
                    {capability}
                  </span>
                ))}
              </div>
              {plugin.permission&&<p>{plugin.permission}</p>}
              {plugin.version&&<a href="/mcp" className="text-primary">Manage tools · v{plugin.installed||plugin.version} →</a>}
              {plugin.count != null && <p className="text-body-xs font-body-xs text-outline">{plugin.count} item(s) visible to the runtime.</p>}
            </article>
          ))}
        </section>

        <section className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4">
          <h2 className="text-headline-sm font-headline-sm text-on-surface font-semibold mb-3">External Account Readiness</h2>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {accounts.map((account: any) => (
              <div key={account.id} className="bg-surface-container border border-outline-variant/20 rounded-lg p-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-body-md font-body-md text-on-surface font-medium">{account.name}</span>
                  <span className={`text-[10px] uppercase font-mono px-2 py-0.5 rounded ${account.runtime_status === 'READY' ? 'bg-primary/10 text-primary' : 'bg-error/10 text-error'}`}>
                    {account.runtime_status}
                  </span>
                </div>
                <p className="text-body-xs font-body-xs text-on-surface-variant mt-2">{account.note}</p>
              </div>
            ))}
          </div>
        </section>
      </div>
    )
  }
  
  return (
    <div className="flex flex-col gap-6 p-6">
      <section className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-outline-variant/20 pb-4">
        <div>
          <h1 className="text-headline-md font-headline-md text-on-surface font-semibold">{title}</h1>
          <p className="text-body-sm font-body-sm text-on-surface-variant">{desc}</p>
        </div>
      </section>

      <div className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-8 flex flex-col items-center justify-center gap-4 text-on-surface-variant">
        <span className="material-symbols-outlined text-5xl opacity-30">{icon}</span>
        <h2 className="text-headline-sm font-headline-sm text-on-surface">No {title} Loaded</h2>
        <p className="text-body-md font-body-md max-w-md text-center">
          You currently have no external {title.toLowerCase()} attached to the cognitive core. You can configure them via the Python backend or CLI.
        </p>
      </div>
    </div>
  )
}
