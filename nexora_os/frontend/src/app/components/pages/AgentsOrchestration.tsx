import React from 'react';

export default function AgentsOrchestration() {
  return (
    <section className="g2-orchestration">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-space-md border-b border-outline-variant/20 pb-space-md">
        <div className="flex flex-col gap-1">
          <div className="flex items-center gap-space-sm">
            <h1 className="font-headline-md text-headline-md text-on-surface font-semibold tracking-tight">Agent Fleet Orchestration</h1>
            <span className="font-label-xs text-label-xs bg-surface-container-high text-primary/90 px-2 py-0.5 rounded font-mono">SWARM v4.8</span>
          </div>
          <p className="font-body-sm text-body-sm text-on-surface-variant">Autonomous delegation topology &amp; runtime execution</p>
        </div>
        <div className="flex items-center gap-space-sm">
          <div className="flex items-center gap-2 text-label-sm font-label-sm text-on-surface-variant bg-surface-container-low px-3 py-1.5 rounded border border-outline-variant/20">
            <span className="w-2 h-2 rounded-full bg-primary animate-pulse" />
            <span>3 Running</span>
            <span className="text-outline-variant">/</span>
            <span className="text-outline">6 Allocated</span>
          </div>
          <button className="flex items-center gap-1.5 bg-primary/10 hover:bg-primary/20 text-primary border border-primary/30 px-3 py-1.5 rounded font-label-sm text-label-sm font-medium transition-all" type="button">
            <span className="material-symbols-outlined text-sm">add</span>
            <span>New Agent</span>
          </button>
        </div>
      </div>
      {/* Topology Visualizer */}
      <section className="bg-surface-container-low/60 rounded-xl p-space-lg border border-outline-variant/20">
        <div className="flex items-center justify-between mb-4">
          <span className="font-label-xs text-label-xs text-outline uppercase tracking-wider font-semibold">Swarm Structure</span>
          <span className="font-label-xs text-label-xs text-primary/80 font-mono">Collaborative Supervision Model</span>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-4 gap-space-md items-center">
          {/* Root Node */}
          <div className="bg-surface-container rounded-lg p-space-md border border-primary/30 shadow-sm flex flex-col gap-2 relative">
            <div className="flex items-center justify-between">
              <span className="font-label-xs text-label-xs text-primary font-mono font-medium">SUPERVISOR</span>
              <span className="w-2 h-2 rounded-full bg-primary animate-pulse" />
            </div>
            <div>
              <div className="font-headline-sm text-headline-sm font-semibold text-on-surface">AERIS Core</div>
              <div className="font-label-xs text-label-xs text-on-surface-variant font-mono">Qwen-72B Router</div>
            </div>
          </div>
          {/* Leaf 1 */}
          <div className="bg-surface-container-low rounded-lg p-space-md border border-outline-variant/30 flex flex-col gap-2 hover:border-primary/40 transition-colors">
            <div className="flex items-center justify-between">
              <span className="font-label-xs text-label-xs text-outline font-mono">BACKEND</span>
              <span className="w-1.5 h-1.5 rounded-full bg-primary" />
            </div>
            <div>
              <div className="font-headline-sm text-headline-sm font-medium text-on-surface">Codex</div>
              <div className="font-label-xs text-label-xs text-on-surface-variant font-mono">DeepSeek-Coder</div>
            </div>
          </div>
          {/* Leaf 2 */}
          <div className="bg-surface-container-low rounded-lg p-space-md border border-outline-variant/30 flex flex-col gap-2 hover:border-secondary/40 transition-colors">
            <div className="flex items-center justify-between">
              <span className="font-label-xs text-label-xs text-outline font-mono">FRONTEND</span>
              <span className="w-1.5 h-1.5 rounded-full bg-secondary" />
            </div>
            <div>
              <div className="font-headline-sm text-headline-sm font-medium text-on-surface">Cursor</div>
              <div className="font-label-xs text-label-xs text-on-surface-variant font-mono">Claude-3.5-Sonnet</div>
            </div>
          </div>
          {/* Leaf 3 */}
          <div className="bg-surface-container-low rounded-lg p-space-md border border-outline-variant/30 flex flex-col gap-2 hover:border-tertiary/40 transition-colors">
            <div className="flex items-center justify-between">
              <span className="font-label-xs text-label-xs text-outline font-mono">SECURITY</span>
              <span className="w-1.5 h-1.5 rounded-full bg-tertiary" />
            </div>
            <div>
              <div className="font-headline-sm text-headline-sm font-medium text-on-surface">Security Module</div>
              <div className="font-label-xs text-label-xs text-on-surface-variant font-mono">Guardrail v2</div>
            </div>
          </div>
        </div>
      </section>
    </section>
  );
}
