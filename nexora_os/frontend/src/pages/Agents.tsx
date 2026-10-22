import React, { useState } from 'react';
import { useAgents } from '../hooks/useAgents';

export default function Agents() {
  const { agents, isLoading } = useAgents();
  const [selectedAgent, setSelectedAgent] = useState<any>(null);
  const [message, setMessage] = useState('');

  const runningAgents = agents.filter((a: any) => ['running', 'active', 'online'].includes(a.status));
  const standbyAgents = agents.filter((a: any) => !['running', 'active', 'online'].includes(a.status));

  const activeAgent = selectedAgent || (runningAgents.length > 0 ? runningAgents[0] : agents[0]);

  return (
    <div className="flex flex-col w-full gap-space-lg text-on-surface py-2">
      {/* MINIMAL HEADER */}
      <section className="flex flex-col sm:flex-row sm:items-center justify-between gap-space-md border-b border-outline-variant/20 pb-space-md">
        <div className="flex flex-col gap-1">
          <div className="flex items-center gap-space-sm">
            <h1 className="font-headline-md text-headline-md text-on-surface font-semibold tracking-tight">Agent Fleet Orchestration</h1>
            <span className="font-label-xs text-label-xs bg-surface-container-high text-primary/90 px-2 py-0.5 rounded font-mono">SWARM v4.8</span>
          </div>
          <p className="font-body-sm text-body-sm text-on-surface-variant">Autonomous delegation topology & runtime execution</p>
        </div>
        <div className="flex items-center gap-space-sm">
          <div className="flex items-center gap-2 text-label-sm font-label-sm text-on-surface-variant bg-surface-container-low px-3 py-1.5 rounded border border-outline-variant/20">
            <span className={`w-2 h-2 rounded-full ${runningAgents.length > 0 ? 'bg-primary animate-pulse' : 'bg-outline'}`}></span>
            <span>{runningAgents.length} Running</span>
            <span className="text-outline-variant">/</span>
            <span className="text-outline">{agents.length} Allocated</span>
          </div>
          <button
            onClick={() => setMessage('Cloud agent creation is not enabled yet. Current live agents are registered from the cloud runtime and Windows Edge connector.')}
            className="flex items-center gap-1.5 bg-primary/10 hover:bg-primary/20 text-primary border border-primary/30 px-3 py-1.5 rounded font-label-sm text-label-sm font-medium transition-all"
            type="button"
          >
            <span className="material-symbols-outlined text-sm">add</span>
            <span>New Agent</span>
          </button>
        </div>
      </section>
      {message && <p className="text-body-sm text-on-surface-variant px-1">{message}</p>}
      
      {/* SLEEK TOPOLOGY VISUALIZER */}
      <section className="bg-surface-container-low/60 rounded-xl p-space-lg border border-outline-variant/20 overflow-x-auto">
        <div className="flex items-center justify-between mb-4">
          <span className="font-label-xs text-label-xs text-outline uppercase tracking-wider font-semibold">Swarm Structure</span>
          <span className="font-label-xs text-label-xs text-primary/80 font-mono">Collaborative Supervision Model</span>
        </div>
        <div className="flex gap-space-md items-center min-w-max">
          {/* Root Node */}
          <div className="bg-surface-container rounded-lg p-space-md border border-primary/30 shadow-sm flex flex-col gap-2 relative min-w-[200px]">
            <div className="flex items-center justify-between">
              <span className="font-label-xs text-label-xs text-primary font-mono font-medium">SUPERVISOR</span>
              <span className="w-2 h-2 rounded-full bg-primary animate-pulse"></span>
            </div>
            <div>
              <div className="font-headline-sm text-headline-sm font-semibold text-on-surface">AERIS Core</div>
              <div className="font-label-xs text-label-xs text-on-surface-variant font-mono">System Router</div>
            </div>
          </div>
          {/* Edges */}
          {runningAgents.length > 0 && (
            <div className="w-8 h-px bg-primary/40 mx-2"></div>
          )}
          {/* Agent Nodes */}
          {runningAgents.map((agent: any, idx: number) => {
            const colors = ['primary', 'secondary', 'tertiary'];
            const color = colors[idx % colors.length];
            return (
              <React.Fragment key={agent.name}>
                <div 
                  onClick={() => setSelectedAgent(agent)}
                  className={`bg-surface-container-low rounded-lg p-space-md border border-outline-variant/30 flex flex-col gap-2 hover:border-${color}/40 transition-colors cursor-pointer min-w-[180px] ${activeAgent?.name === agent.name ? `border-${color}/60 ring-1 ring-${color}/30` : ''}`}
                >
                  <div className="flex items-center justify-between">
                    <span className="font-label-xs text-label-xs text-outline font-mono uppercase">{agent.type || 'RUNTIME'}</span>
                    <span className={`w-1.5 h-1.5 rounded-full bg-${color} ${['running', 'active', 'online'].includes(agent.status) ? 'animate-pulse' : ''}`}></span>
                  </div>
                  <div>
                    <div className="font-headline-sm text-headline-sm font-medium text-on-surface">{agent.name}</div>
                    <div className="font-label-xs text-label-xs text-on-surface-variant font-mono truncate">{agent.role || 'General Task'}</div>
                  </div>
                </div>
                {idx < runningAgents.length - 1 && <div className="w-4 h-px bg-outline-variant/30 mx-1"></div>}
              </React.Fragment>
            );
          })}
          {runningAgents.length === 0 && (
            <span className="text-on-surface-variant text-sm font-mono italic">No active agents to display in topology.</span>
          )}
        </div>
      </section>

      {/* MAIN CONTENT: AGENT WORKSPACE + TELEMETRY INSPECTOR */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-space-lg items-start">
        {/* AGENT CARDS (lg:col-span-8) */}
        <div className="lg:col-span-8 flex flex-col gap-space-md">
          {isLoading ? (
            <div className="p-8 text-center text-outline">Loading agents...</div>
          ) : agents.length === 0 ? (
            <div className="p-8 text-center text-outline border border-outline-variant/20 rounded-xl border-dashed">
              No agents deployed. Start a task to spawn agents.
            </div>
          ) : (
            runningAgents.map((agent: any, idx: number) => {
              const colors = ['primary', 'secondary', 'tertiary'];
              const color = colors[idx % colors.length];
              const isSelected = activeAgent?.name === agent.name;
              
              return (
                <div 
                  key={agent.name}
                  onClick={() => setSelectedAgent(agent)}
                  className={`bg-surface-container-low/70 rounded-xl p-space-lg border flex flex-col gap-space-md transition-all shadow-sm cursor-pointer
                    ${isSelected ? `border-${color}/50 ring-1 ring-${color}/20` : `border-${color}/20 hover:border-${color}/40`}`}
                >
                  <div className="flex items-start justify-between">
                    <div className="flex items-center gap-space-sm">
                      <div className={`w-9 h-9 rounded-lg bg-surface-container-high flex items-center justify-center text-${color} border border-outline-variant/30`}>
                        <span className="material-symbols-outlined text-lg">
                          {agent.id === 'windows-edge' ? 'desktop_windows' : 'cloud'}
                        </span>
                      </div>
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="font-headline-sm text-headline-sm font-semibold text-on-surface">{agent.name}</span>
                          <span className="font-label-xs text-label-xs text-outline font-mono">{agent.type || 'RUNTIME'}</span>
                        </div>
                        <span className="font-body-sm text-body-sm text-on-surface-variant">{agent.role || 'Task Executor'}</span>
                      </div>
                    </div>
                    <div className={`flex items-center gap-1.5 bg-${color}/10 text-${color} border border-${color}/20 px-2.5 py-1 rounded-full font-label-xs text-label-xs font-mono`}>
                      <span className={`w-1.5 h-1.5 rounded-full bg-${color} ${agent.status === 'running' ? 'animate-pulse' : ''}`}></span>
                      <span>{agent.status.toUpperCase()}</span>
                    </div>
                  </div>
                  
                  {(agent.permissions || agent.tools || []).length > 0 && (
                    <div className="bg-surface-container/60 rounded-lg p-space-md border border-outline-variant/20 flex flex-col gap-1.5">
                      <span className="font-label-xs text-label-xs text-outline uppercase tracking-wider font-semibold">Capabilities</span>
                      <div className="flex flex-wrap gap-2 pt-1">
                        {(agent.permissions || agent.tools || []).map((p: string) => (
                          <span key={p} className="text-xs bg-surface-container-high px-2 py-0.5 rounded border border-outline-variant/20 font-mono text-on-surface-variant">{p}</span>
                        ))}
                      </div>
                    </div>
                  )}
                  
                  <div className="flex items-center justify-between pt-1 text-on-surface-variant">
                    <div className="flex items-center gap-space-md font-code-sm text-code-sm">
                      <span className={`text-${color} font-mono`}>{agent.health?.status || 'healthy'}</span>
                      {agent.health?.uptime && (
                        <>
                          <span className="text-outline-variant">•</span>
                          <span className="text-outline font-mono">Up {Math.floor(agent.health.uptime)}s</span>
                        </>
                      )}
                    </div>
                    <div className="flex items-center gap-space-xs">
                      <button className="px-3 py-1 rounded bg-surface-container hover:bg-surface-container-high text-on-surface text-label-sm font-label-sm border border-outline-variant/30 transition-colors" type="button">Inspect</button>
                    </div>
                  </div>
                </div>
              );
            })
          )}
        </div>
        
        {/* RIGHT TELEMETRY INSPECTOR (lg:col-span-4) */}
        <div className="lg:col-span-4 flex flex-col gap-space-md">
          {activeAgent ? (
            <div className="bg-surface-container-low/70 rounded-xl p-space-lg border border-outline-variant/20 flex flex-col gap-space-lg sticky top-6">
              {/* Header */}
              <div className="flex items-center justify-between border-b border-outline-variant/20 pb-3">
                <div className="flex items-center gap-2">
                  <span className="material-symbols-outlined text-primary text-base">analytics</span>
                  <span className="font-headline-sm text-headline-sm font-semibold text-on-surface">Inspector</span>
                </div>
                <span className="font-label-xs text-label-xs bg-primary/10 text-primary px-2 py-0.5 rounded font-mono truncate max-w-[120px]">{activeAgent.name}</span>
              </div>
              {/* Essential Metrics */}
              <div className="flex flex-col gap-4">
                <div className="flex items-center justify-between">
                  <span className="font-body-sm text-body-sm text-on-surface-variant">Type</span>
                  <span className="font-label-xs text-label-xs text-on-surface font-mono uppercase">{activeAgent.type || 'Runtime'}</span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="font-body-sm text-body-sm text-on-surface-variant">Status</span>
                  <span className="font-code-sm text-code-sm text-primary font-mono">{activeAgent.status}</span>
                </div>
                {activeAgent.health && (
                  <div className="flex items-center justify-between">
                    <span className="font-body-sm text-body-sm text-on-surface-variant">Uptime</span>
                    <span className="font-code-sm text-code-sm text-on-surface font-mono">{Math.floor(activeAgent.health.uptime || 0)}s</span>
                  </div>
                )}
                <div className="flex items-center justify-between">
                  <span className="font-body-sm text-body-sm text-on-surface-variant">Role</span>
                  <span className="font-code-sm text-code-sm text-on-surface font-mono truncate max-w-[160px]">{activeAgent.role || 'N/A'}</span>
                </div>
                {(activeAgent.tools || activeAgent.permissions || []).length > 0 && (
                  <div className="flex flex-col gap-2">
                    <span className="font-body-sm text-body-sm text-on-surface-variant">Tools</span>
                    <div className="flex flex-wrap gap-1">
                      {(activeAgent.tools || activeAgent.permissions || []).map((tool: string) => (
                        <span key={tool} className="text-[10px] font-mono bg-primary/10 text-primary rounded px-2 py-1">{tool}</span>
                      ))}
                    </div>
                  </div>
                )}
              </div>
              {/* Clean Action Bar */}
              <div className="pt-2 border-t border-outline-variant/20 flex flex-col gap-2">
                <button
                  onClick={() => setMessage(`${activeAgent.name} is ${activeAgent.status}. Tools: ${(activeAgent.tools || activeAgent.permissions || []).join(', ') || 'none reported'}.`)}
                  className="w-full py-2 px-3 rounded-lg bg-surface-container hover:bg-surface-container-high text-on-surface text-label-sm font-label-sm font-medium border border-outline-variant/30 transition-colors flex items-center justify-center gap-1.5"
                  type="button"
                >
                  <span className="material-symbols-outlined text-sm text-primary">tune</span>
                  <span>Configure Agent</span>
                </button>
              </div>
            </div>
          ) : (
            <div className="bg-surface-container-low/30 rounded-xl p-space-lg border border-outline-variant/10 text-center text-outline text-sm">
              Select an agent to view telemetry.
            </div>
          )}

          {/* Standby Minimal List */}
          {standbyAgents.length > 0 && (
            <div className="bg-surface-container-low/50 rounded-xl p-space-md border border-outline-variant/20 flex flex-col gap-2">
              <span className="font-label-xs text-label-xs text-outline uppercase tracking-wider font-semibold px-1">Standby Pool ({standbyAgents.length})</span>
              {standbyAgents.slice(0, 5).map((agent: any) => (
                <div key={agent.name} className="flex items-center justify-between p-2 rounded hover:bg-surface-container-high/40 transition-colors cursor-pointer" onClick={() => setSelectedAgent(agent)}>
                  <div className="flex items-center gap-2">
                    <span className="w-1.5 h-1.5 rounded-full bg-outline"></span>
                    <span className="font-body-sm text-body-sm text-on-surface-variant truncate max-w-[140px]">{agent.name}</span>
                  </div>
                  <button className="text-label-xs font-label-xs text-primary/80 hover:text-primary font-mono" type="button">Deploy</button>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
