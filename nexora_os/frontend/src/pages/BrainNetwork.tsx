import { Component, type ReactNode, useEffect, useMemo, useState } from 'react'
import { Canvas, useThree } from '@react-three/fiber'
import { Html, OrbitControls } from '@react-three/drei'
import { Minus, Plus, RotateCcw } from 'lucide-react'

export type BrainEvent = {
  id: string
  topic: string
  task_id: string | null
  source: string
  created_at: string
  goal_id?: string | null
  status?: string
  metadata?: Record<string, string | number | boolean | null>
}

const modules = [
  { id: 'goal', label: 'Goal', position: [-4.2, 0.8, 0] },
  { id: 'perception', label: 'Perception', position: [-2.8, -1, 0.5] },
  { id: 'memory', label: 'Memory', position: [-1.2, 1.4, -0.4] },
  { id: 'model', label: 'Models', position: [0.1, -0.8, 0.8] },
  { id: 'planner', label: 'Planner', position: [1.5, 1.2, 0] },
  { id: 'safety', label: 'Safety', position: [2.8, -0.7, -0.3] },
  { id: 'action', label: 'Action', position: [4.1, 0.9, 0.4] },
  { id: 'feedback', label: 'Feedback', position: [2.7, 2.3, -0.5] },
] as const

function moduleFor(topic: string): string {
  const value = topic.toLowerCase()
  if (/verif|result|feedback|fail|success|finished/.test(value)) return 'feedback'
  if (/security|permission|stop|block|confirm/.test(value)) return 'safety'
  if (/action|tool|execute|click|type/.test(value)) return 'action'
  if (/screen|vision|observ|window|ocr|edge.connected/.test(value)) return 'perception'
  if (/memory|recall|knowledge|learn/.test(value)) return 'memory'
  if (/model|provider|infer|token/.test(value)) return 'model'
  if (/plan|decision|route|intent/.test(value)) return 'planner'
  return 'goal'
}

function Graph({ active, focus, zoom, onSelect, onFailure }: { active: string | null; focus: string | null; zoom: number; onSelect: (id: string) => void; onFailure: () => void }) {
  const { camera, size, invalidate } = useThree()
  const target = modules.find(item => item.id === focus)?.position || [0, 0.6, 0] as const
  useEffect(() => {
    const distance = focus ? 4 : Math.max(6, 5.5 / Math.max(size.width / size.height, 0.4))
    camera.position.set(target[0], target[1], target[2] + distance / Math.pow(1.4, zoom))
    camera.lookAt(target[0], target[1], target[2])
    camera.updateProjectionMatrix()
    invalidate()
  }, [camera, size.width, size.height, focus, zoom, target[0], target[1], target[2], invalidate])
  const { gl } = useThree()
  useEffect(() => {
    const lost = (event: Event) => { event.preventDefault(); onFailure() }
    gl.domElement.addEventListener('webglcontextlost', lost)
    return () => gl.domElement.removeEventListener('webglcontextlost', lost)
  }, [gl, onFailure])
  return <>
    <ambientLight intensity={1.3} />
    {modules.slice(0, -1).map((item, index) => {
      const next = modules[index + 1]
      return <line key={`${item.id}-${next.id}`}>
        <bufferGeometry>
          <bufferAttribute attach="attributes-position" args={[new Float32Array([...item.position, ...next.position]), 3]} count={2} itemSize={3} />
        </bufferGeometry>
        <lineBasicMaterial color="#406470" transparent opacity={0.55} />
      </line>
    })}
    {modules.map((item) => <group key={item.id} position={item.position}>
      <mesh onClick={() => onSelect(item.id)}>
        <sphereGeometry args={[active === item.id ? 0.4 : 0.32, 24, 16]} />
        <meshStandardMaterial color={active === item.id ? '#92f5df' : '#3a808a'} emissive={active === item.id ? '#247968' : '#10282b'} emissiveIntensity={active === item.id ? 0.6 : 0.15} />
      </mesh>
      <Html center position={[0, -0.55, 0]} style={{ pointerEvents: 'none', color: '#c7e9ea', fontSize: 12, whiteSpace: 'nowrap' }}>{item.label}</Html>
    </group>)}
    <OrbitControls target={[target[0], target[1], target[2]]} enablePan enableZoom minDistance={1.2} maxDistance={28} enableDamping={false} />
  </>
}

class CanvasBoundary extends Component<{children: ReactNode; fallback: ReactNode}, {failed: boolean}> {
  state = { failed: false }
  static getDerivedStateFromError() { return { failed: true } }
  render() { return this.state.failed ? this.props.fallback : this.props.children }
}

export default function BrainNetwork({ events, status }: { events: BrainEvent[]; status: string }) {
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [selectedModule, setSelectedModule] = useState<string | null>(null)
  const [zoom, setZoom] = useState(0)
  const [contextLost, setContextLost] = useState(false)
  const [clock, setClock] = useState(Date.now())
  useEffect(() => { const timer = setInterval(() => setClock(Date.now()), 1000); return () => clearInterval(timer) }, [])
  const webgl = useMemo(() => {
    try { return !!document.createElement('canvas').getContext('webgl2') } catch { return false }
  }, [])
  const latest = events.at(-1)
  const age = latest ? clock - new Date(latest.created_at).getTime() : Infinity
  const liveEvent = latest && age >= 0 && age < 30000 ? latest : null
  const selected = events.find((event) => event.id === selectedId)
    || (selectedModule ? [...events].reverse().find(event => moduleFor(event.topic) === selectedModule) : liveEvent)
  const module = selectedModule || (selected ? moduleFor(selected.topic) : null)
  const recent = events.slice(-15).reverse()
  const fallback = <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 py-6">
    {modules.map(item => <button type="button" key={item.id} aria-pressed={module === item.id} className={`border p-3 text-left ${module === item.id ? 'border-primary text-primary' : 'border-outline-variant text-on-surface'}`} onClick={() => { setSelectedModule(item.id); setSelectedId(null) }}>{item.label}</button>)}
  </div>

  return <section aria-label="Functional brain activity" className="border-y border-outline-variant/30 bg-[#0b1519] -mx-6 px-6 py-5">
    <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
      <h2 className="text-lg font-semibold text-on-surface">Functional network</h2>
      <span className="text-xs text-on-surface-variant">{status === 'READY' ? `${events.length} recorded events` : status}</span>
    </div>
    <div className="flex flex-wrap justify-between gap-2 mb-2">
      <div className="flex flex-wrap gap-1" aria-label="Brain modules">
        {modules.map(item => <button type="button" key={item.id} aria-pressed={selectedModule === item.id} onClick={() => { setSelectedModule(item.id); setSelectedId(null); setZoom(0) }} className={`px-2 py-1 text-xs border-b ${selectedModule === item.id ? 'border-primary text-primary' : 'border-transparent text-on-surface-variant'}`}>{item.label}</button>)}
      </div>
      <div className="flex gap-1">
        <button type="button" aria-label="Zoom out" title="Zoom out" disabled={zoom <= -1} onClick={() => setZoom(value => value - 1)} className="p-2 text-on-surface disabled:opacity-30"><Minus size={16} /></button>
        <button type="button" aria-label="Zoom in" title="Zoom in" disabled={zoom >= 3} onClick={() => setZoom(value => value + 1)} className="p-2 text-on-surface disabled:opacity-30"><Plus size={16} /></button>
        <button type="button" aria-label="Reset brain view" title="Reset view" onClick={() => { setZoom(0); setSelectedId(null); setSelectedModule(null) }} className="p-2 text-on-surface"><RotateCcw size={16} /></button>
      </div>
    </div>
    {webgl && !contextLost ? <CanvasBoundary fallback={fallback}><div className="w-full h-[320px] md:h-[380px]" aria-hidden="true">
      <Canvas frameloop="demand" camera={{ position: [0, 0, 12], fov: 55 }} dpr={[1, 2]}>
        <Graph active={selected ? moduleFor(selected.topic) : null} focus={selectedModule} zoom={zoom} onSelect={(id) => { setSelectedModule(id); setSelectedId(null); setZoom(0) }} onFailure={() => setContextLost(true)} />
      </Canvas>
    </div></CanvasBoundary> : fallback}
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(230px,300px)] border-t border-outline-variant/30 pt-4">
      <div className="min-w-0">
        <p className="text-xs text-on-surface-variant mb-2">Event replay</p>
        {recent.length ? <div className="flex gap-2 overflow-x-auto pb-2">
          {recent.map((event) => <button key={event.id} onClick={() => { setSelectedId(event.id); setSelectedModule(null) }} className={`shrink-0 max-w-48 border px-3 py-2 text-left text-xs ${selected?.id === event.id ? 'border-primary text-primary' : 'border-outline-variant text-on-surface-variant'}`} title={event.topic}>
            <span className="block truncate">{event.topic}</span>
            <span className="block opacity-70">{new Date(event.created_at).toLocaleTimeString()}</span>
          </button>)}
        </div> : <p className="text-sm text-on-surface-variant">No recorded activity. Modules are idle.</p>}
      </div>
      <div className="text-xs text-on-surface-variant min-w-0">
        <p className="text-on-surface font-semibold mb-2">{module ? modules.find((item) => item.id === module)?.label : 'Select a module or event'}</p>
        {selected ? <dl className="grid grid-cols-[65px_minmax(0,1fr)] gap-y-1 [overflow-wrap:anywhere]">
          <dt>Event</dt><dd>{selected.topic}</dd>
          <dt>Source</dt><dd>{selected.source}</dd>
          <dt>Task</dt><dd>{selected.task_id || 'none'}</dd>
          <dt>Goal</dt><dd>{selected.goal_id || selected.metadata?.goal_id || 'none'}</dd>
          <dt>Status</dt><dd>{selected.status || selected.metadata?.status || (selected.metadata?.verified === true ? 'verified' : 'observed')}</dd>
          <dt>Time</dt><dd>{new Date(selected.created_at).toLocaleString()}</dd>
          {Object.entries(selected.metadata || {}).filter(([key]) => !['goal_id', 'status'].includes(key)).map(([key, value]) =>
            <div key={key} className="contents"><dt>{key.replace(/_/g, ' ')}</dt><dd>{String(value)}</dd></div>)}
        </dl> : <p>{module ? 'No recorded event for this module.' : 'No current event.'}</p>}
      </div>
    </div>
  </section>
}
