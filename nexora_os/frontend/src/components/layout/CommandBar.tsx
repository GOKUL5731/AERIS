import React, { useState, useRef, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import {ArrowUp, Mic, Scan} from 'lucide-react'

export default function CommandBar({inline=false}:{inline?:boolean}) {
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
    <div className={inline?'os-input-inline':'os-dock'}>
      <form className="os-command" onSubmit={handleSubmit}>
        <input ref={inputRef} value={input} aria-label="Command" placeholder="Ask Aeris anything…" autoComplete="off"
          onChange={e=>setInput(e.target.value)} disabled={isLoading}/>
        {!input&&<kbd>Ctrl K</kbd>}
        <button type="button" aria-label="Open vision" title="Vision" onClick={()=>navigate('/vision')}><Scan size={18}/></button>
        <button type="button" aria-label="Open voice" title="Voice" onClick={()=>navigate('/voice')}><Mic size={18}/></button>
        <button type="submit" aria-label="Send command" disabled={!input.trim()||isLoading}><ArrowUp size={20}/></button>
      </form>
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
    'live':'/presence','aeris live':'/presence','media':'/media','home': '/', 'mission': '/',
  }
  for (const [k, v] of Object.entries(map)) {
    if (t === k || t === `go to ${k}` || t === `open ${k}` || t === `show ${k}`) return v
  }
  return null
}
