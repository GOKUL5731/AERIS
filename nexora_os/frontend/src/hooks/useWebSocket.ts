import { useState, useEffect, useCallback } from 'react'
import { ModuleHealth, SystemMetrics } from '../types'

interface WebSocketState {
  isConnected: boolean
  metrics: SystemMetrics | null
  modules: ModuleHealth[]
  recentEvents: any[]
  error: string | null
}

function defaultRuntimeWebSocketUrl() {
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${protocol}//${window.location.host}/ws/runtime`
}

export function useWebSocket(url: string = defaultRuntimeWebSocketUrl()) {
  const [state, setState] = useState<WebSocketState>({
    isConnected: false,
    metrics: null,
    modules: [],
    recentEvents: [],
    error: null,
  })

  useEffect(() => {
    let ws: WebSocket
    let reconnectTimeout: ReturnType<typeof setTimeout>
    let pingInterval: ReturnType<typeof setInterval>

    const connect = () => {
      try {
        ws = new WebSocket(url)

        ws.onopen = () => {
          setState(s => ({ ...s, isConnected: true, error: null }))
          // Keepalive ping
          pingInterval = setInterval(() => {
            if (ws.readyState === WebSocket.OPEN) {
              ws.send('ping')
            }
          }, 30000)
        }

        ws.onmessage = (event) => {
          try {
            const data = JSON.parse(event.data)
            
            if (data.type === 'pong') return

            if (data.type === 'snapshot') {
              setState(s => ({
                ...s,
                modules: data.modules || [],
                metrics: data.metrics || null,
              }))
            } else if (data.type === 'event') {
              setState(s => {
                const newEvents = [data, ...s.recentEvents].slice(0, 50)
                return { ...s, recentEvents: newEvents }
              })
            }
          } catch (e) {
            console.error('WebSocket message parsing error', e)
          }
        }

        ws.onclose = () => {
          setState(s => ({ ...s, isConnected: false }))
          clearInterval(pingInterval)
          // Exponential backoff reconnect could be added here, for now constant 2s
          reconnectTimeout = setTimeout(connect, 2000)
        }

        ws.onerror = (error) => {
          setState(s => ({ ...s, error: 'WebSocket connection error' }))
          ws.close()
        }

      } catch (error) {
        setState(s => ({ ...s, error: String(error) }))
        reconnectTimeout = setTimeout(connect, 2000)
      }
    }

    connect()

    return () => {
      clearInterval(pingInterval)
      clearTimeout(reconnectTimeout)
      if (ws) {
        ws.onclose = null
        ws.close()
      }
    }
  }, [url])

  return state
}
