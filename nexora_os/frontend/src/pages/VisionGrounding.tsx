import React, { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api } from '../lib/api'

export default function VisionGrounding() {
  const [message, setMessage] = useState('')
  const [capturing, setCapturing] = useState(false)
  const { data } = useQuery({ queryKey: ['diagnostics'], queryFn: api.getDiagnostics, refetchInterval: 5000 })
  const { data: latest, refetch: refetchLatest } = useQuery({ queryKey: ['edge-screen-latest'], queryFn: api.getLatestScreen, refetchInterval: 5000 })
  const modules = data?.modules || []
  const edgeModule = modules.find((m: any) => m.name === 'Windows Edge' || m.module === 'edge')
  const isOnline = edgeModule?.status === 'online' || edgeModule?.alive
  const capture = latest?.capture
  const imageSrc = capture?.image ? `data:image/jpeg;base64,${capture.image}` : ''

  const triggerCapture = async () => {
    setCapturing(true)
    setMessage('')
    try {
      const result = await api.captureScreen()
      setMessage(result.message || `Capture ${result.status || 'queued'}.`)
      setTimeout(() => refetchLatest(), 2500)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setCapturing(false)
    }
  }

  return (
    <div className="flex flex-col gap-6 p-6">
      <section className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-outline-variant/20 pb-4">
        <div>
          <h1 className="text-headline-md font-headline-md text-on-surface font-semibold">Vision Grounding</h1>
          <p className="text-body-sm font-body-sm text-on-surface-variant">Real-time screen and camera semantic processing</p>
        </div>
        <span className={`text-label-xs font-label-xs px-3 py-1.5 rounded border ${isOnline ? 'bg-tertiary/10 text-tertiary border-tertiary/20' : 'bg-error/10 text-error border-error/20'}`}>
          {isOnline ? '● EDGE VISION ONLINE' : '● EDGE VISION OFFLINE'}
        </span>
      </section>

      <div className="grid grid-cols-1 xl:grid-cols-[minmax(0,1fr)_360px] gap-4">
        <div className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4 min-h-[420px] flex flex-col gap-3">
          <div className="flex items-center justify-between">
            <h2 className="text-headline-sm font-headline-sm text-on-surface">Latest Screen Observation</h2>
            <button
              onClick={triggerCapture}
              disabled={capturing}
              className="px-4 py-2 bg-primary/10 hover:bg-primary/20 disabled:opacity-50 text-primary border border-primary/30 rounded-lg text-label-sm font-label-sm transition-all"
              type="button"
            >
              {capturing ? 'Queueing...' : 'Trigger Screen Capture'}
            </button>
          </div>
          {imageSrc ? (
            <img src={imageSrc} alt="Latest AERIS desktop capture" className="w-full rounded-xl border border-outline-variant/20 object-contain bg-surface-container max-h-[620px]" />
          ) : (
            <div className="flex-1 rounded-xl border border-dashed border-outline-variant/30 bg-surface-container/50 flex flex-col items-center justify-center gap-3 text-on-surface-variant p-6 text-center">
              <span className="material-symbols-outlined text-5xl opacity-30">visibility</span>
              <p className="text-body-md font-body-md max-w-md">
                {latest?.message || 'No screen capture stored yet. Trigger a capture while Windows Edge is online.'}
              </p>
            </div>
          )}
          {message && <p className="text-body-sm text-on-surface-variant">{message}</p>}
        </div>

        <aside className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4 flex flex-col gap-3">
          <h2 className="text-headline-sm font-headline-sm text-on-surface">Pipeline Status</h2>
          <div className="grid grid-cols-2 gap-2 text-label-sm">
            <span className="text-outline">Windows Edge</span>
            <span className={isOnline ? 'text-primary' : 'text-error'}>{isOnline ? 'online' : 'offline'}</span>
            <span className="text-outline">Latest capture</span>
            <span className="text-on-surface">{capture?.updated_at ? new Date(capture.updated_at).toLocaleTimeString() : 'none'}</span>
            <span className="text-outline">Frame size</span>
            <span className="text-on-surface">{capture?.width && capture?.height ? `${capture.width}×${capture.height}` : 'unknown'}</span>
          </div>
          <p className="text-body-xs font-body-xs text-outline">
            AERIS uses the Windows Edge connector for real desktop screenshots. If offline, restart the local edge connector and try again.
          </p>
        </aside>
      </div>
    </div>
  )
}
