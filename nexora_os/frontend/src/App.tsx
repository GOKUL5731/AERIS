import LocalWorkspace from './pages/LocalWorkspace'
import React, { useState } from 'react'
import { Routes, Route, Navigate, useLocation } from 'react-router-dom'
import AppHeader from './components/layout/AppHeader'
import AppSidebar from './components/layout/AppSidebar'
import CommandBar from './components/layout/CommandBar'

import MissionControl from './pages/MissionControl'
import Dialog from './pages/Dialog'
import Agents from './pages/Agents'
import MemoryEngine from './pages/MemoryEngine'
import Workflows from './pages/Workflows'
import ModelsRouting from './pages/ModelsRouting'
import KnowledgeGraph from './pages/KnowledgeGraph'
import DigitalTwin from './pages/DigitalTwin'
import ToolsRegistry from './pages/ToolsRegistry'
import Learning from './pages/Learning'
import PermissionsSecurity from './pages/PermissionsSecurity'
import Diagnostics from './pages/Diagnostics'
import Settings from './pages/Settings'

import ActiveTasks from './pages/ActiveTasks'
import VisionGrounding from './pages/VisionGrounding'
import VoiceRuntime from './pages/VoiceRuntime'
import GenericModulePage from './pages/GenericModulePage'
import MediaStudio from './pages/MediaStudio'
import CognitiveBrain from './pages/CognitiveBrain'
import Applications from './pages/Applications'
const Presence = React.lazy(() => import('./pages/Presence'))

export default function App() {
  const [mobileNavOpen, setMobileNavOpen] = useState(false)
  const location = useLocation()
  const local=['localhost','127.0.0.1','[::1]'].includes(window.location.hostname)
  const home=location.pathname==='/'&&new URLSearchParams(location.search).get('view')!=='overview'
  const hideGlobalCommandBar = ['/', '/dialog', '/presence'].includes(location.pathname)

  return (
    <div className={'os-shell flex flex-col min-h-screen bg-surface text-on-surface overflow-x-hidden'+(home?' os-focus':hideGlobalCommandBar?'':' os-with-dock')}>
      <AppHeader onMenuClick={() => setMobileNavOpen(true)} />

      <div className="flex flex-1 pt-14 min-w-0">
        <AppSidebar mobileOpen={mobileNavOpen} onMobileClose={() => setMobileNavOpen(false)} />

        <main key={location.pathname} className={`flex-1 md:ml-[230px] ${hideGlobalCommandBar ? 'pb-0' : 'pb-28'} min-w-0 bg-surface-container-lowest text-on-surface`}>
          <Routes>
            {/* Core */}
            <Route path="/" element={home?<React.Suspense fallback="Loading Aeris…"><Presence home/></React.Suspense>:<MissionControl />} />
            <Route path="/dialog" element={<Dialog />} />
            <Route path="/presence" element={<React.Suspense fallback="Loading Aeris…"><Presence /></React.Suspense>} />
            <Route path="/tasks" element={<ActiveTasks />} />
            <Route path="/brain" element={<CognitiveBrain />} />

            {/* Intelligence */}
            <Route path="/agents" element={<Agents />} />
            <Route path="/memory" element={<MemoryEngine />} />
            <Route path="/graph" element={<KnowledgeGraph />} />
            <Route path="/learning" element={<Learning />} />
            <Route path="/workflows" element={<Workflows />} />
            <Route path="/media" element={<MediaStudio />} />

            {/* Computer */}
            <Route path="/twin" element={local?<LocalWorkspace key="twin" panel="twin"/>:<DigitalTwin />} />
            <Route path="/apps" element={<Applications />} />
            <Route path="/vision" element={local?<LocalWorkspace key="vision" panel="vision"/>:<VisionGrounding />} />
            <Route path="/voice" element={<VoiceRuntime />} />

            {/* System */}
            <Route path="/models" element={<ModelsRouting />} />
            <Route path="/tools" element={<ToolsRegistry />} />
            <Route path="/mcp" element={local?<LocalWorkspace key="mcp" panel="mcp"/>:<GenericModulePage title="MCP Servers" icon="dns" desc="Model Context Protocol endpoints" targetType="mcp" />} />
            <Route path="/plugins" element={<GenericModulePage title="Plugins" icon="extension" desc="Third-party extensions" targetType="plugins" />} />

            {/* Advanced */}
            <Route path="/improvement" element={local?<LocalWorkspace key="improvement" panel="improvement"/>:<GenericModulePage title="Self-Improvement" icon="auto_graph" desc="Optimization and fine-tuning" targetType="improvement" />} />
            <Route path="/dev" element={local?<LocalWorkspace key="dev" panel="dev"/>:<GenericModulePage title="Dev Center" icon="code" desc="Developer SDK and API access" targetType="dev" />} />
            <Route path="/security" element={<PermissionsSecurity />} />
            <Route path="/diagnostics" element={<Diagnostics />} />
            <Route path="/settings" element={<Settings />} />

            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </main>
      </div>

      {!hideGlobalCommandBar && <CommandBar />}
    </div>
  )
}
