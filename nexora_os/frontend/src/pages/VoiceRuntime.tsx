import React from 'react'
import { useQuery } from '@tanstack/react-query'
import { api } from '../lib/api'

export default function VoiceRuntime() {
  const { data } = useQuery({ queryKey: ['diagnostics'], queryFn: api.getDiagnostics, refetchInterval: 5000 })
  const modules = data?.modules || []
  const voiceModule = modules.find((m: any) => m.module === 'voice' || m.module === 'voice_loop')
  const isOnline = voiceModule?.alive

  return (
    <div className="flex flex-col gap-6 p-6">
      <section className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-outline-variant/20 pb-4">
        <div>
          <h1 className="text-headline-md font-headline-md text-on-surface font-semibold">Voice Runtime</h1>
          <p className="text-body-sm font-body-sm text-on-surface-variant">Continuous listening and TTS synthesis</p>
        </div>
        <span className={`text-label-xs font-label-xs px-3 py-1.5 rounded border ${isOnline ? 'bg-tertiary/10 text-tertiary border-tertiary/20' : 'bg-error/10 text-error border-error/20'}`}>
          {isOnline ? '● LISTENING' : '● MICROPHONE MUTED'}
        </span>
      </section>

      <div className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-8 flex flex-col items-center justify-center gap-4 text-on-surface-variant">
        <span className="material-symbols-outlined text-5xl opacity-30">graphic_eq</span>
        <h2 className="text-headline-sm font-headline-sm text-on-surface">Audio Processing</h2>
        <p className="text-body-md font-body-md max-w-md text-center">
          Wake word detection and VAD (Voice Activity Detection) are configured globally. Check system settings to adjust microphone sensitivity.
        </p>
      </div>
    </div>
  )
}
