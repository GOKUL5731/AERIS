import React from 'react'
import { useWebSocket } from '../../hooks/useWebSocket'
import {useNavigate} from 'react-router-dom'

export default function AppHeader({ onMenuClick }: { onMenuClick?: () => void }) {
  const { isConnected, metrics } = useWebSocket()
  const navigate = useNavigate()
  const localRuntime = ['127.0.0.1', 'localhost', '[::1]'].includes(window.location.hostname)

  const eventCount = metrics?.total_events ?? 0
  const errCount = metrics?.error_count ?? 0

  return (
    <header className="fixed top-0 left-0 right-0 h-14 z-50 bg-background/90 backdrop-blur-md border-b border-outline-variant/20 px-3 sm:px-6 flex items-center justify-between">
      <div className="flex items-center gap-3 sm:gap-6 min-w-0">
        <button
          type="button"
          onClick={onMenuClick}
          className="md:hidden p-2 -ml-1 rounded-lg text-outline hover:text-on-surface hover:bg-surface-container"
          aria-label="Open navigation"
        >
          <span className="material-symbols-outlined text-xl">menu</span>
        </button>
        <div className="flex items-center gap-2.5 shrink-0">
          <div className="w-7 h-7 rounded-lg bg-surface-container-high border border-primary/30 flex items-center justify-center shadow-[0_0_8px_rgba(162,255,249,0.2)]">
            <span className="w-2.5 h-2.5 rounded-full bg-primary shadow-[0_0_8px_rgba(162,255,249,0.7)]"></span>
          </div>
          <span className="font-headline-sm font-semibold tracking-wider text-on-surface">AERIS</span>
        </div>
        
        <div className="hidden sm:block h-4 w-px bg-outline-variant/30"></div>
        
        <div className="hidden sm:flex items-center gap-2 text-xs font-label-xs text-outline">
          <span>PROJECT</span>
          <span className="text-on-surface font-medium">{localRuntime ? 'Local Runtime' : 'Cloud Control Plane'}</span>
        </div>
      </div>
      
      <div className="flex items-center gap-2 sm:gap-4 min-w-0">
        {/* Live Connection Status */}
        <div role="status" aria-label={isConnected ? `${localRuntime ? 'Local' : 'Cloud'} connected` : 'Disconnected'} title={isConnected ? `${localRuntime ? 'Local' : 'Cloud'} connected` : 'Disconnected'} className={`flex items-center gap-2 px-2 sm:px-3 py-1 rounded-full border text-xs font-label-xs transition-all max-w-[46vw] sm:max-w-none ${
          isConnected 
            ? 'bg-surface-container-low border-outline-variant/30 text-tertiary' 
            : 'bg-error/5 border-error/20 text-error'
        }`}>
          <span className={`w-1.5 h-1.5 rounded-full ${isConnected ? 'bg-tertiary animate-pulse' : 'bg-error'}`}></span>
          <span className="sm:hidden">{isConnected ? (localRuntime ? 'Local' : 'Cloud') : 'Offline'}</span>
          <span className="hidden sm:inline truncate">{isConnected ? (localRuntime ? 'Local Connected' : 'Cloud Connected') : 'Disconnected'}</span>
        </div>
        
        {/* Live Telemetry */}
        <div className="hidden xl:flex items-center gap-space-sm bg-surface-container-low px-2.5 py-1 rounded border border-outline-variant/30 font-label-xs text-label-xs text-on-surface-variant">
          <div className="flex items-center gap-1">
            <span className="text-outline">EVENTS</span>
            <span className="text-on-surface font-semibold">{eventCount}</span>
          </div>
          <span className="text-outline-variant">•</span>
          <div className="flex items-center gap-1">
            <span className="text-outline">ERR</span>
            <span className={`font-semibold ${errCount > 0 ? 'text-error' : 'text-tertiary'}`}>{errCount}</span>
          </div>
        </div>

        <div className="flex items-center gap-2 pl-2">
          <button onClick={() => navigate('/settings')} className="hidden sm:block p-1.5 text-outline hover:text-on-surface transition-colors" title="Settings" aria-label="Settings">
            <span className="material-symbols-outlined text-lg">tune</span>
          </button>
          <div className="w-7 h-7 rounded-full bg-surface-container-high border border-outline-variant/40 flex items-center justify-center text-xs font-label-xs text-primary">
            LA
          </div>
        </div>
      </div>
    </header>
  )
}
