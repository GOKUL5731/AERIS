import React from 'react'
import { NavLink } from 'react-router-dom'
import { useWebSocket } from '../../hooks/useWebSocket'
import { useQuery } from '@tanstack/react-query'
import { api } from '../../lib/api'

interface NavItemProps {
  to: string
  icon: string
  label: string
  badge?: React.ReactNode
  onNavigate?: () => void
}

function NavItem({ to, icon, label, badge, onNavigate }: NavItemProps) {
  return (
    <NavLink
      to={to}
      onClick={onNavigate}
      className={({ isActive }) =>
        `flex items-center justify-between px-2.5 py-1.5 rounded text-sm transition-all ${
          isActive
            ? 'bg-primary-container/15 text-primary border-l-2 border-primary font-medium'
            : 'text-outline hover:text-on-surface hover:bg-surface-container-low border-l-2 border-transparent'
        }`
      }
    >
      <div className="flex items-center gap-3">
        <span className="material-symbols-outlined text-lg">{icon}</span>
        <span className="font-body-sm text-body-sm">{label}</span>
      </div>
      {badge && badge}
    </NavLink>
  )
}

function NavSection({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-1">
      <span className="px-2.5 py-1 font-label-xs text-label-xs text-outline uppercase tracking-widest font-semibold mb-1">
        {title}
      </span>
      <nav className="flex flex-col gap-0.5">
        {children}
      </nav>
    </div>
  )
}

export default function AppSidebar({ mobileOpen = false, onMobileClose }: { mobileOpen?: boolean; onMobileClose?: () => void }) {
  const { isConnected, recentEvents } = useWebSocket()
  const { data: agentData } = useQuery({ queryKey: ['agents'], queryFn: api.getAgents, refetchInterval: 5000 })
  const { data: wfData } = useQuery({ queryKey: ['workflows'], queryFn: api.getWorkflows, refetchInterval: 5000 })
  const { data: memData } = useQuery({ queryKey: ['memory'], queryFn: () => api.getMemory(undefined, 5), refetchInterval: 10000 })

  const agentCount = agentData?.total ?? 0
  const wfCount = wfData?.total ?? 0
  const memCount = memData?.total ?? 0
  const eventCount = recentEvents.length

  const sidebar = (
    <aside className="fixed left-0 top-14 bottom-0 w-[min(86vw,280px)] md:w-[230px] bg-background border-r border-outline-variant/20 flex flex-col justify-between z-40 overflow-y-auto">
      <div className="flex flex-col gap-6 p-4">
        <NavSection title="Workspace">
          <NavItem to="/" icon="grid_view" label="Mission Control" onNavigate={onMobileClose} />
          <NavItem to="/dialog" icon="chat_bubble" label="AERIS Dialog" onNavigate={onMobileClose} badge={
            <span className="w-1.5 h-1.5 rounded-full bg-primary"></span>
          } />
          <NavItem to="/tasks" icon="task_alt" label="Active Tasks" onNavigate={onMobileClose} badge={
            wfCount > 0 ? <span className="text-xs font-label-xs px-1.5 py-0.5 rounded bg-primary/10 text-primary">{wfCount}</span> : undefined
          } />
          <NavItem to="/brain" icon="psychology" label="Cognitive Brain" onNavigate={onMobileClose} />
        </NavSection>

        <NavSection title="Intelligence">
          <NavItem to="/agents" icon="cognition" label="Agents Swarm" onNavigate={onMobileClose} badge={
            agentCount > 0 ? <span className="text-xs font-label-xs px-1.5 py-0.5 rounded bg-surface-container-high text-outline">{agentCount}</span> : undefined
          } />
          <NavItem to="/memory" icon="memory" label="Memory Engine" onNavigate={onMobileClose} badge={
            memCount > 0 ? <span className="text-xs font-label-xs px-1.5 py-0.5 rounded bg-surface-container-high text-outline">{memCount}</span> : undefined
          } />
          <NavItem to="/graph" icon="hub" label="Knowledge Graph" onNavigate={onMobileClose} />
          <NavItem to="/learning" icon="auto_awesome_motion" label="Learning & Mastery" onNavigate={onMobileClose} />
          <NavItem to="/workflows" icon="account_tree" label="Workflows" onNavigate={onMobileClose} badge={
            wfCount > 0 ? <span className="text-xs font-label-xs px-1.5 py-0.5 rounded bg-surface-container-high text-outline">{wfCount}</span> : undefined
          } />
          <NavItem to="/media" icon="movie_edit" label="Image & Video" onNavigate={onMobileClose} />
        </NavSection>

        <NavSection title="Computer">
          <NavItem to="/twin" icon="desktop_windows" label="Digital Twin" onNavigate={onMobileClose} />
          <NavItem to="/apps" icon="apps" label="Applications" onNavigate={onMobileClose} />
          <NavItem to="/vision" icon="visibility" label="Vision Grounding" onNavigate={onMobileClose} />
          <NavItem to="/voice" icon="record_voice_over" label="Voice Runtime" onNavigate={onMobileClose} />
        </NavSection>

        <NavSection title="System">
          <NavItem to="/models" icon="alt_route" label="Model Routing" onNavigate={onMobileClose} />
          <NavItem to="/tools" icon="build" label="Tool Registry" onNavigate={onMobileClose} />
          <NavItem to="/mcp" icon="dns" label="MCP Servers" onNavigate={onMobileClose} />
          <NavItem to="/plugins" icon="extension" label="Plugins" onNavigate={onMobileClose} />
        </NavSection>

        <NavSection title="Advanced">
          <NavItem to="/security" icon="lock" label="Permissions & Security" onNavigate={onMobileClose} />
          <NavItem to="/diagnostics" icon="vital_signs" label="Diagnostics" onNavigate={onMobileClose} badge={
            eventCount > 0 ? <span className="text-xs font-label-xs px-1.5 py-0.5 rounded bg-primary/10 text-primary">{eventCount}</span> : undefined
          } />
          <NavItem to="/settings" icon="settings" label="Settings" onNavigate={onMobileClose} />
        </NavSection>
      </div>

      <div className="p-4 border-t border-outline-variant/20 mt-4">
        {/* Live connection badge */}
        <div className={`flex items-center gap-2 px-2.5 py-2 rounded-lg text-xs font-label-xs mb-2 ${
          isConnected ? 'bg-tertiary/5 text-tertiary' : 'bg-error/5 text-error'
        }`}>
          <span className={`w-1.5 h-1.5 rounded-full ${isConnected ? 'bg-tertiary animate-pulse' : 'bg-error'}`}></span>
          <span>{isConnected ? 'Backend Connected' : 'Backend Offline'}</span>
        </div>
      </div>
    </aside>
  )

  return (
    <>
      <div className="hidden md:block">{sidebar}</div>
      {mobileOpen && (
        <div className="md:hidden fixed inset-0 z-40" role="dialog" aria-modal="true" aria-label="Navigation menu">
          <button
            type="button"
            aria-label="Close navigation"
            className="absolute inset-0 bg-black/55"
            onClick={onMobileClose}
          />
          {sidebar}
        </div>
      )}
    </>
  )
}
