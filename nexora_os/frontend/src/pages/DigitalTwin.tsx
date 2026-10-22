import React, { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { AERISApi } from '../api/client'
import { api } from '../lib/api'

export default function DigitalTwin() {
  const [command, setCommand] = useState('')
  const [remoteText, setRemoteText] = useState('')
  const [screenStatus, setScreenStatus] = useState('')
  const [commandStatus, setCommandStatus] = useState('')
  const [remoteStatus, setRemoteStatus] = useState('')

  const { data: diagnostics } = useQuery({
    queryKey: ['cloudDiagnostics'],
    queryFn: api.getDiagnostics,
    refetchInterval: 3000,
  })

  const { data: edgeDevices } = useQuery({
    queryKey: ['edgeDevices'],
    queryFn: AERISApi.edgeDevices,
    refetchInterval: 5000,
  })

  const { data: screen, refetch: refetchScreen, isFetching: screenFetching } = useQuery({
    queryKey: ['edgeScreenLatest'],
    queryFn: AERISApi.edgeScreenLatest,
    refetchInterval: 4000,
  })

  const devices = Array.isArray(edgeDevices?.devices) ? edgeDevices.devices : []
  const onlineDevices = devices.filter((device: any) => {
    const status = String(device.status || device.state || '').toLowerCase()
    return status.includes('online') || status.includes('ready') || device.online === true
  })
  const cloudOnline = diagnostics?.worker === 'ready' || diagnostics?.status === 'ready'
  const screenImage = useMemo(() => {
    const image = screen?.capture?.image
    return image ? `data:image/jpeg;base64,${image}` : ''
  }, [screen])

  const captureScreen = async () => {
    setScreenStatus('Requesting Windows screenshot...')
    try {
      const result = await AERISApi.edgeScreenCapture()
      setScreenStatus(String(result.message || 'Screenshot queued. Waiting for Edge agent result...'))
      window.setTimeout(() => refetchScreen(), 2500)
    } catch (err) {
      setScreenStatus(err instanceof Error ? err.message : String(err))
    }
  }

  const sendCommand = async (event: React.FormEvent) => {
    event.preventDefault()
    const value = command.trim()
    if (!value) return
    setCommandStatus('Sending command to AERIS...')
    try {
      const result = await AERISApi.cloudChat(value)
      setCommandStatus(String(result.response || result.text || 'Command sent.'))
      setCommand('')
      if (/screenshot|screen|capture/i.test(value)) {
        window.setTimeout(() => refetchScreen(), 2500)
      }
    } catch (err) {
      setCommandStatus(err instanceof Error ? err.message : String(err))
    }
  }

  const clickScreen = async (event: React.MouseEvent<HTMLImageElement> | React.TouchEvent<HTMLImageElement>) => {
    if (!screen?.capture?.width || !screen?.capture?.height) return
    const image = event.currentTarget
    const rect = image.getBoundingClientRect()
    const point = 'touches' in event ? event.changedTouches[0] : event
    if (!point) return
    const x = Math.round(((point.clientX - rect.left) / rect.width) * screen.capture.width)
    const y = Math.round(((point.clientY - rect.top) / rect.height) * screen.capture.height)
    setRemoteStatus(`Clicking your PC at ${x}, ${y}...`)
    try {
      const result = await AERISApi.edgeRemoteClick(x, y)
      setRemoteStatus(String(result.message || 'Click sent to your PC.'))
      window.setTimeout(() => refetchScreen(), 1800)
    } catch (err) {
      setRemoteStatus(err instanceof Error ? err.message : String(err))
    }
  }

  const movePointerCenter = async () => {
    if (!screen?.capture?.width || !screen?.capture?.height) return
    const x = Math.round(screen.capture.width / 2)
    const y = Math.round(screen.capture.height / 2)
    setRemoteStatus('Moving your pointer to the middle of the screen...')
    try {
      const result = await AERISApi.edgeRemoteMove(x, y)
      setRemoteStatus(String(result.message || 'Pointer move sent to your PC.'))
      window.setTimeout(() => refetchScreen(), 1800)
    } catch (err) {
      setRemoteStatus(err instanceof Error ? err.message : String(err))
    }
  }

  const typeOnPc = async (event: React.FormEvent) => {
    event.preventDefault()
    const text = remoteText.trim()
    if (!text) return
    setRemoteStatus('Typing on your PC...')
    try {
      const result = await AERISApi.edgeRemoteType(text)
      setRemoteStatus(String(result.message || 'Text sent to your PC.'))
      setRemoteText('')
      window.setTimeout(() => refetchScreen(), 1800)
    } catch (err) {
      setRemoteStatus(err instanceof Error ? err.message : String(err))
    }
  }

  return (
    <div className="flex flex-col gap-6 p-6">
      <section className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-outline-variant/20 pb-4">
        <div>
          <h1 className="text-headline-md font-headline-md text-on-surface font-semibold">Digital Twin</h1>
          <p className="text-body-sm font-body-sm text-on-surface-variant">Live computer state mirroring and application control</p>
        </div>
        <div className={`flex items-center gap-2 text-label-sm font-label-sm px-3 py-1.5 rounded border ${onlineDevices.length ? 'text-primary bg-primary/10 border-primary/20' : 'text-error bg-error/10 border-error/20'}`}>
          <span className={`w-2 h-2 rounded-full ${onlineDevices.length ? 'bg-primary animate-pulse' : 'bg-error'}`}></span>
          {onlineDevices.length ? 'Windows Edge Online' : 'Windows Edge Offline'}
        </div>
      </section>

      <div className="bg-surface-container-low/60 border border-primary/20 rounded-xl p-4 flex flex-col gap-4">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
          <div>
            <h2 className="text-headline-sm font-headline-sm text-on-surface font-semibold">Mobile Screen Bridge</h2>
            <p className="text-body-sm font-body-sm text-on-surface-variant">
              View the latest verified desktop screenshot and send Windows commands from your phone browser.
            </p>
          </div>
          <button
            type="button"
            onClick={captureScreen}
            disabled={screenFetching}
            className="px-4 py-2 rounded-lg bg-primary/15 hover:bg-primary/25 text-primary border border-primary/30 text-label-sm font-label-sm disabled:opacity-50"
          >
            {screenFetching ? 'Refreshing…' : 'Refresh Screen'}
          </button>
        </div>

        <div className="rounded-xl overflow-hidden border border-outline-variant/30 bg-black min-h-[220px] flex items-center justify-center">
          {screenImage ? (
            <img
              src={screenImage}
              alt="Latest Windows desktop capture"
              onClick={clickScreen}
              onTouchEnd={clickScreen}
              className="w-full h-auto object-contain cursor-crosshair select-none touch-manipulation"
            />
          ) : (
            <div className="text-center text-on-surface-variant p-8">
              <span className="material-symbols-outlined text-5xl opacity-40">screen_share</span>
              <p className="mt-2 text-body-sm font-body-sm">{screen?.message || 'No screen capture yet. Tap Refresh Screen.'}</p>
            </div>
          )}
        </div>

        <div className="flex flex-col md:flex-row md:items-center justify-between gap-2 text-label-xs font-label-xs text-outline">
          <span>{screen?.capture?.updated_at ? `Last capture: ${screen.capture.updated_at}` : 'Waiting for first capture'}</span>
          <span>{screen?.capture?.width && screen?.capture?.height ? `${screen.capture.width}×${screen.capture.height}` : screenStatus}</span>
        </div>

        <div className="grid gap-3 md:grid-cols-[1fr_auto]">
          <form onSubmit={typeOnPc} className="flex flex-col sm:flex-row gap-2">
            <input
              value={remoteText}
              onChange={(event) => setRemoteText(event.target.value)}
              placeholder="Type on the focused PC app from your phone..."
              className="flex-1 bg-surface-container border border-outline-variant/40 rounded-lg px-3 py-2 text-body-sm font-body-sm outline-none focus:border-primary/60"
            />
            <button
              type="submit"
              disabled={!remoteText.trim()}
              className="px-4 py-2 rounded-lg bg-tertiary text-on-tertiary text-label-sm font-label-sm disabled:opacity-50"
            >
              Type on PC
            </button>
          </form>
          <button
            type="button"
            onClick={movePointerCenter}
            disabled={!screenImage}
            className="px-4 py-2 rounded-lg bg-surface-container-high hover:bg-surface-container border border-outline-variant/30 text-on-surface text-label-sm font-label-sm disabled:opacity-50"
          >
            Move Pointer Center
          </button>
        </div>
        {remoteStatus && <p className="text-body-sm font-body-sm text-primary">{remoteStatus}</p>}
        <p className="text-label-xs font-label-xs text-outline">
          Phone control: tap the screenshot to click that exact place on your PC, then refresh to see the updated screen. This is safe screenshot + command control, not high-FPS video streaming yet.
        </p>

        <form onSubmit={sendCommand} className="flex flex-col sm:flex-row gap-2">
          <input
            value={command}
            onChange={(event) => setCommand(event.target.value)}
            placeholder="From mobile: open Gmail, move mouse 500 300, click, take screenshot..."
            className="flex-1 bg-surface-container border border-outline-variant/40 rounded-lg px-3 py-2 text-body-sm font-body-sm outline-none focus:border-primary/60"
          />
          <button
            type="submit"
            disabled={!command.trim()}
            className="px-4 py-2 rounded-lg bg-primary text-on-primary text-label-sm font-label-sm disabled:opacity-50"
          >
            Send
          </button>
        </form>
        {commandStatus && <p className="text-body-sm font-body-sm text-on-surface-variant">{commandStatus}</p>}
        <p className="text-label-xs font-label-xs text-outline">
          Mobile-safe mode: this page uses Cloud Worker endpoints only. Window/app details require the Windows Edge agent to upload observations or screenshots.
        </p>
      </div>

      {/* System State */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        {[
          { label: 'Cloud API', value: cloudOnline ? 'Active' : 'Offline', color: cloudOnline ? 'text-tertiary' : 'text-error', icon: 'cloud_done' },
          { label: 'Edge Devices', value: devices.length, color: 'text-primary', icon: 'devices' },
          { label: 'Online Edge', value: onlineDevices.length, color: onlineDevices.length ? 'text-tertiary' : 'text-error', icon: 'desktop_windows' },
          { label: 'Screen Bridge', value: screenImage ? 'Ready' : 'Waiting', color: screenImage ? 'text-tertiary' : 'text-outline', icon: 'screen_share' },
        ].map(({ label, value, color, icon }) => (
          <div key={label} className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4">
            <div className="flex items-center gap-2 mb-2">
              <span className={`material-symbols-outlined text-base ${color}`}>{icon}</span>
              <span className="text-label-xs font-label-xs text-outline uppercase tracking-wider">{label}</span>
            </div>
            <p className={`text-headline-sm font-headline-sm ${color} font-semibold capitalize`}>{String(value)}</p>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Edge Devices */}
        <div className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4 flex flex-col gap-3">
          <h2 className="text-headline-sm font-headline-sm text-on-surface font-semibold mb-2">Connected Edge Devices</h2>
          <div className="flex flex-col gap-2 max-h-[400px] overflow-y-auto pr-2">
            {devices.length === 0 ? (
              <p className="text-body-sm font-body-sm text-outline p-4 text-center">
                No Windows Edge device is registered right now. Start the agent with scripts/start-edge-agent.ps1, then refresh this page.
              </p>
            ) : (
              devices.map((device: any, i: number) => (
                <div key={String(device.device_id || i)} className="flex flex-col p-3 rounded-lg border border-outline-variant/20 bg-surface-container">
                  <div className="flex items-center justify-between gap-3">
                    <span className="text-body-md font-body-md text-on-surface font-medium truncate" title={String(device.device_id || device.name || '')}>
                      {String(device.device_id || device.name || 'Windows device')}
                    </span>
                    <span className={`text-[10px] uppercase font-mono px-2 py-0.5 rounded ${onlineDevices.includes(device) ? 'bg-primary/20 text-primary' : 'bg-error/20 text-error'}`}>
                      {String(device.status || device.state || (device.online ? 'online' : 'registered'))}
                    </span>
                  </div>
                  <span className="text-label-xs font-label-xs text-outline font-mono truncate">
                    Last seen: {String(device.updated_at || device.last_seen || 'unknown')}
                  </span>
                </div>
              ))
            )}
          </div>
        </div>

        {/* Command Help */}
        <div className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4 flex flex-col gap-3">
          <h2 className="text-headline-sm font-headline-sm text-on-surface font-semibold mb-2">Mobile Control Commands</h2>
          <div className="grid gap-2 text-body-sm font-body-sm text-on-surface-variant">
            {[
              'open notepad and write about Python',
              'open gmail',
              'open chrome and search Python',
              'take screenshot',
              'minimize all windows',
              'close all apps',
            ].map((example) => (
              <button
                key={example}
                type="button"
                onClick={() => setCommand(example)}
                className="text-left p-3 rounded-lg border border-outline-variant/20 bg-surface-container hover:bg-surface-container-high transition-colors"
              >
                {example}
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}
