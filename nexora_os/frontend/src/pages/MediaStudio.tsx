import React, { useState } from 'react'
import { api } from '../lib/api'

export default function MediaStudio() {
  const [kind, setKind] = useState<'image' | 'video'>('image')
  const [prompt, setPrompt] = useState('A futuristic AERIS desktop assistant interface, cinematic teal lighting')
  const [result, setResult] = useState<any>(null)
  const [loading, setLoading] = useState(false)

  const generate = async () => {
    if (!prompt.trim() || loading) return
    setLoading(true)
    setResult(null)
    try {
      setResult(await api.generateMedia(prompt.trim(), kind))
    } catch (error) {
      setResult({ ok: false, status: 'API_ERROR', message: error instanceof Error ? error.message : String(error) })
    } finally {
      setLoading(false)
    }
  }

  const imageSrc = result?.image ? `data:${result.mime_type || 'image/png'};base64,${result.image}` : ''

  return (
    <main className="p-4 sm:p-6 max-w-6xl mx-auto flex flex-col gap-5">
      <section className="border-b border-outline-variant/20 pb-4">
        <p className="text-label-xs font-label-xs text-primary uppercase tracking-widest">Create</p>
        <h1 className="text-headline-md font-headline-md text-on-surface font-semibold">Image & Video Generation</h1>
        <p className="text-body-sm font-body-sm text-on-surface-variant max-w-3xl">
          Generate media from prompts when a real provider is enabled. AERIS will show zero-cost/provider status instead of pretending a file was created.
        </p>
      </section>

      <section className="grid grid-cols-1 lg:grid-cols-[minmax(0,420px)_1fr] gap-4">
        <div className="bg-surface-container-low/60 border border-outline-variant/20 rounded-2xl p-4 flex flex-col gap-4">
          <div className="grid grid-cols-2 gap-2" role="tablist" aria-label="Media type">
            {(['image', 'video'] as const).map((item) => (
              <button
                key={item}
                type="button"
                onClick={() => setKind(item)}
                className={`rounded-xl px-3 py-2 text-label-sm font-label-sm border transition-colors ${
                  kind === item
                    ? 'bg-primary text-surface border-primary'
                    : 'bg-surface-container text-on-surface-variant border-outline-variant/30'
                }`}
              >
                {item === 'image' ? 'Image' : 'Video'}
              </button>
            ))}
          </div>

          <label className="flex flex-col gap-2">
            <span className="text-label-sm font-label-sm text-on-surface">Prompt</span>
            <textarea
              value={prompt}
              onChange={(event) => setPrompt(event.target.value)}
              className="min-h-36 rounded-xl bg-surface-container border border-outline-variant/30 p-3 text-[16px] sm:text-body-sm text-on-surface outline-none focus:border-primary/70 resize-y"
              placeholder="Describe the image or video you want..."
            />
          </label>

          <button
            type="button"
            onClick={generate}
            disabled={!prompt.trim() || loading}
            className="rounded-xl bg-primary text-surface px-4 py-3 text-label-md font-label-md font-semibold disabled:opacity-50"
          >
            {loading ? 'Checking provider...' : `Generate ${kind}`}
          </button>

          <div className="rounded-xl bg-surface-container border border-outline-variant/20 p-3">
            <p className="text-label-xs font-label-xs text-outline uppercase tracking-wider">Safety</p>
            <p className="text-body-xs font-body-xs text-on-surface-variant mt-1">
              With ZERO_COST_ONLY enabled, AERIS saves the request and blocks paid generation until you explicitly enable a provider.
            </p>
          </div>
        </div>

        <div className="bg-surface-container-low/60 border border-outline-variant/20 rounded-2xl p-4 min-h-[360px] flex flex-col gap-3">
          <div className="flex items-center justify-between gap-3">
            <h2 className="text-title-md font-title-md text-on-surface font-semibold">Output</h2>
            {result?.status && (
              <span className={`text-[10px] uppercase font-mono px-2 py-1 rounded ${result.ok ? 'bg-primary/10 text-primary' : 'bg-error/10 text-error'}`}>
                {result.status}
              </span>
            )}
          </div>

          {imageSrc ? (
            <img src={imageSrc} alt={prompt} className="w-full rounded-xl border border-outline-variant/20 object-contain bg-surface-container" />
          ) : (
            <div className="flex-1 rounded-xl border border-dashed border-outline-variant/30 bg-surface-container/50 flex items-center justify-center p-6 text-center">
              <div>
                <span className="material-symbols-outlined text-5xl text-outline">movie_edit</span>
                <p className="text-body-sm font-body-sm text-on-surface-variant mt-2">
                  {result?.message || 'Generated media or provider status will appear here.'}
                </p>
                {result?.prompt && <p className="text-[11px] font-mono text-outline mt-3">Prompt: {result.prompt}</p>}
              </div>
            </div>
          )}
        </div>
      </section>
    </main>
  )
}
