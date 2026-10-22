import React, { useState, useRef, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import {ArrowUp, Mic, Scan} from 'lucide-react'

export default function CommandBar() {
  const [input, setInput] = useState('')
  const navigate = useNavigate()
  const [isLoading, setIsLoading] = useState(false)
  const inputRef = useRef<HTMLInputElement>(null)
  useEffect(() => {
    const focusCommand = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault(); inputRef.current?.focus()
      }
    }
    window.addEventListener('keydown', focusCommand)
    return () => window.removeEventListener('keydown', focusCommand)
  }, [])

  const handleSubmit = async (e?: React.FormEvent) => {
    if (e) e.preventDefault()
    const text = input.trim()
    if (!text || isLoading) return
    setInput('')

    // If looks like a navigation command, handle it
    const nav = detectNavCommand(text)
    if (nav) { navigate(nav); return }

    setIsLoading(true)
    navigate('/dialog', {state: {aerisCommand: {id: crypto.randomUUID(), text}}})
  }

  return (
    <div className="fixed bottom-0 left-0 md:left-[230px] right-0 z-50 pointer-events-none p-2 sm:p-4 flex flex-col items-center gap-2">
      {/* Active Context indicator */}
      <div className="pointer-events-auto w-full max-w-4xl bg-surface-container-high/95 backdrop-blur-md border border-primary/20 px-3 py-1.5 rounded-lg flex items-center justify-between shadow-[0_4px_16px_rgba(0,0,0,0.5)]">
        <div className="flex items-center gap-2 min-w-0">
          <span className={`w-2 h-2 rounded-full ${isLoading ? 'bg-yellow-400 animate-pulse' : 'bg-primary animate-pulse'}`}></span>
          <span className="font-label-xs text-label-xs text-primary font-medium uppercase tracking-wider shrink-0">
            {isLoading ? 'Processing...' : 'Command channel:'}
          </span>
          <span className="font-code-sm text-code-sm text-on-surface truncate">
            {isLoading ? 'Opening Dialog' : 'Idle'}
          </span>
        </div>
        <div className="hidden sm:flex items-center gap-1.5">
        </div>
      </div>

      {/* Input Bar */}
      <div className="pointer-events-auto w-full max-w-4xl bg-surface-container/90 backdrop-blur-xl border border-outline-variant/40 rounded-xl p-2 flex items-center gap-2 shadow-[0_8px_32px_rgba(0,0,0,0.7)]">
        <div className="flex items-center gap-1.5 pl-2">
          <span className="text-primary font-code-md text-code-md font-bold">›</span>
        </div>
        
        <form onSubmit={handleSubmit} className="flex-1 flex min-w-0">
          <input 
            ref={inputRef}
            aria-label="Command"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); handleSubmit() } }}
            className="flex-1 min-w-0 w-full bg-transparent border-none text-on-surface placeholder:text-outline text-[16px] sm:text-body-sm font-body-sm px-2 focus:outline-none focus:ring-0" 
            placeholder="Ask AERIS..." 
            type="text"
            disabled={isLoading}
          />
        </form>

        <div className="flex items-center gap-1 pr-1 shrink-0">
          <button onClick={() => navigate('/vision')} className="hidden sm:grid p-1.5 rounded-lg hover:bg-surface-container-high text-on-surface-variant hover:text-on-surface transition-colors" title="Open vision" aria-label="Open vision" type="button">
            <Scan size={17} />
          </button>
          <button onClick={() => navigate('/voice')} className="p-1.5 rounded-lg hover:bg-surface-container-high text-on-surface-variant hover:text-primary transition-colors" title="Open voice" aria-label="Open voice" type="button">
            <Mic size={17} />
          </button>
          <button 
            onClick={() => handleSubmit()}
            disabled={!input.trim() || isLoading}
            className="p-1.5 rounded-lg bg-primary hover:bg-primary-fixed text-surface font-bold flex items-center justify-center transition-colors disabled:opacity-40" 
            type="button"
            title="Send command"
            aria-label="Send command"
          >
            <ArrowUp size={17} />
          </button>
        </div>
      </div>
    </div>
  )
}

function detectNavCommand(text: string): string | null {
  const t = text.toLowerCase().trim()
  const map: Record<string, string> = {
    'agents': '/agents', 'agent': '/agents',
    'memory': '/memory', 'memories': '/memory',
    'workflows': '/workflows', 'workflow': '/workflows',
    'knowledge': '/graph', 'graph': '/graph',
    'diagnostics': '/diagnostics', 'diagnostic': '/diagnostics',
    'settings': '/settings',
    'models': '/models', 'model': '/models',
    'tools': '/tools',
    'vision': '/vision',
    'voice': '/voice',
    'tasks': '/tasks',
    'dialog': '/dialog', 'chat': '/dialog',
    'home': '/', 'mission': '/',
  }
  for (const [k, v] of Object.entries(map)) {
    if (t === k || t === `go to ${k}` || t === `open ${k}` || t === `show ${k}`) return v
  }
  return null
}
