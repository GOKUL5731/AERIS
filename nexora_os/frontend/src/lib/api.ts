import { Agent, AgentSpec, ChatMessage, Connector, KnowledgeConcept, MemoryEntry, ModelRoute, Workflow } from '../types'

const BASE_URL = '/api'

export type BrowserObservation = {
  ok: boolean; error?: string; session_id?: string; observation_id?: string; origin?: string; title?: string;
  controls?: Array<{id: number; tag: string; label: string; protected: boolean}>;
  verification?: {verified: boolean; method: string};
  artifact?: {filename: string; content: string; sha256: string};
}

type BrainActivity = {events: Array<{id: string; topic: string; task_id: string | null; source: string; created_at: string; goal_id?: string | null; status?: string; metadata?: Record<string, string | number | boolean | null>}>; status: string; next_cursor: string}

async function fetchApi<T>(endpoint: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(`${BASE_URL}${endpoint}`, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      ...options.headers,
    },
  })
  if (!response.ok) {
    const payload = await response.json().catch(() => null)
    const detail = payload?.error?.message || payload?.error || payload?.message || payload?.detail
    throw new Error(`Request failed (${response.status}): ${typeof detail === 'string' ? detail : response.statusText || 'Service unavailable'}`)
  }
  return response.json()
}

export const api = {
  browserStatus: () => fetchApi<{status: string; runtime_discovered: boolean; session_count: number; supported_actions?: string[]; sessions: Array<{session_id: string; goal_id: string; origins: string[]; state: string}>}>('/browser/status'),
  createGoal: (objective: string) => fetchApi<{goal: {id: string; status: string}}>('/goals', {
    method: 'POST', body: JSON.stringify({objective, session_id: 'browser-workspace'}),
  }),
  createBrowserSession: (goal_id: string, url: string, origins: string[], visible: boolean) =>
    fetchApi<BrowserObservation>('/browser/sessions', {method: 'POST', body: JSON.stringify({goal_id, url, origins, visible, approved: true})}),
  browserAction: (session: string, action: string, params: Record<string, unknown> = {}) =>
    fetchApi<BrowserObservation>(`/browser/sessions/${encodeURIComponent(session)}/actions`, {method: 'POST', body: JSON.stringify({action, ...params})}),
  closeBrowserSession: (session: string) => fetchApi<{ok: boolean}>(`/browser/sessions/${encodeURIComponent(session)}`, {method: 'DELETE'}),
  // Chat
  chatCapabilities: () => fetchApi<{version: number; execution_modes: string[]}>('/chat/capabilities'),
  chat: async (text: string, session_id: string = "default", goal: { goal_id?: string; new_goal?: boolean; execution_mode?: 'auto' | 'answer' | 'desktop'; reference_image_path?: string } = {}, signal?: AbortSignal) => 
    fetchApi<any>('/chat', {
      method: 'POST',
      body: JSON.stringify({ text, session_id, source: 'text', ...goal }),
      signal,
    }),
  uploadReferenceImage: (name: string, data_url: string) => fetchApi<{ok: boolean; reference_image_path: string; name: string}>('/reference-images', {
    method: 'POST', body: JSON.stringify({name, data_url}),
  }),
  getGoal: (id: string) => fetchApi<{goal: {id: string; status: string; task_count: number; last_task_status?: string; can_complete?: boolean; current_blocker?: string; waiting_for?: {reason: string; capabilities: string[]; safe_to_replan: boolean}}; tasks: Array<{task_id: string; status: string}>; execution?: {runs: Array<{id: string; state: string; next_step: number; in_flight: number | null}>; resources: Array<{name: string; run_id: string}>}}>(`/goals/${encodeURIComponent(id)}`),
  retryGoal: (id: string) => fetchApi<{status: string; result: {message?: string; status?: string; waiting_for?: {reason: string}}}>(`/goals/${encodeURIComponent(id)}/retry`, {method: 'POST'}),
  resumeRun: (goalId: string, runId: string) =>
    fetchApi<{status: string; result: {message?: string}}>(`/goals/${encodeURIComponent(goalId)}/runs/${encodeURIComponent(runId)}/resume`, {method: 'POST'}),
  updateGoal: (id: string, operation: 'pause' | 'resume' | 'cancel' | 'complete') =>
    fetchApi<{goal: {id: string; status: string}}>(`/goals/${encodeURIComponent(id)}/${operation}`, { method: 'POST' }),

  // Agents
  getAgents: () => fetchApi<{agents: Agent[], total: number}>('/agents'),
  createAgent: (spec: AgentSpec) => 
    fetchApi<any>('/agents', { method: 'POST', body: JSON.stringify(spec) }),

  // Memory
  correctMemory: (id: string, content: string, expected_content: string) =>
    fetchApi(`/memory/entries/${encodeURIComponent(id)}`, {method: 'PATCH', body: JSON.stringify({content, expected_content})}),
  deleteMemory: (id: string) => fetchApi(`/memory/entries/${encodeURIComponent(id)}`, {method: 'DELETE'}),
  getMemory: (type?: string, limit: number = 50) => 
    fetchApi<{entries: MemoryEntry[], total: number}>(`/memory?limit=${limit}${type ? `&memory_type=${type}` : ''}`),
  getConversations: (session_id: string = "default", limit: number = 20) =>
    fetchApi<{turns: any[], session_id: string}>(`/memory/conversations?session_id=${encodeURIComponent(session_id)}&limit=${limit}`),

  // Workflows
  getWorkflows: () => fetchApi<{workflows: Workflow[], total: number, conditions: string[]}>('/workflows'),
  createWorkflow: (text: string, name:string, preview=false, previous?:string) =>
    fetchApi<{workflow:Workflow;reply?:string}>('/workflows', { method: 'POST', body: JSON.stringify({ text, name, preview, previous }) }),
  getTasks: (limit: number = 50) => fetchApi<any>(`/tasks?limit=${limit}`),
  getAutomations: () => fetchApi<any>('/automations'),
  createAutomation: (prompt: string, schedule: string = 'manual') =>
    fetchApi<any>('/automations', { method: 'POST', body: JSON.stringify({ prompt, schedule }) }),

  // Knowledge
  searchKnowledge: (query: string = "") => 
    fetchApi<{concepts: KnowledgeConcept[], total: number}>(`/knowledge?query=${encodeURIComponent(query)}`),
  learnFromInternet: (topic: string, url: string = "") =>
    fetchApi<any>('/learning/internet', {
      method: 'POST',
      body: JSON.stringify({ topic, url }),
    }),
  getLearningSessions: () => fetchApi<{sessions: any[], total: number, status: string}>('/learning/sessions'),
  searchMemory: (query: string, limit: number = 10) =>
    fetchApi<any>('/memory/search', { method: 'POST', body: JSON.stringify({ query, limit }) }),

  // Models
  getModels: () => fetchApi<{
    routes: ModelRoute[],
    model_registry?: any,
    provider_registry?: any[],
    capability_registry?: any[],
    privacy_policy?: any,
    quota_state?: any,
    role_assignments?: Record<string, any>,
    recommended_local_stack?: Record<string, any>,
    setup_requirements?: any[],
  }>('/models'),
  getProviders: () => fetchApi<any>('/providers'),
  getCapabilities: () => fetchApi<any>('/capabilities'),
  getModelEvaluations: () => fetchApi<any>('/model-evaluations'),
  evaluateModel: (role: 'reasoning' | 'vision', provider: string = 'GROQ') =>
    fetchApi<any>(`/model-evaluations/${role}?provider=${encodeURIComponent(provider)}`, { method: 'POST', body: '{}' }),
  getResearchGoals: () => fetchApi<any>('/research-goals'),

  // Connectors
  getConnectors: () => fetchApi<{connectors: Connector[], total: number}>('/connectors'),
  getPlugins: () => fetchApi<any>('/plugins'),
  getMcpConnections: () => fetchApi<any>('/mcp'),
  getMcpAccountStatus: () => fetchApi<any>('/mcp/account-status'),
  getGoogleMcpSetup: () => fetchApi<any>('/mcp/google/setup'),
  addMcpConnection: (connection: { name: string; template_id?: string; scope?: string; url?: string; command?: string; metadata?: Record<string, unknown> }) =>
    fetchApi<any>('/mcp', { method: 'POST', body: JSON.stringify(connection) }),
  configureAllMcp: () => fetchApi<any>('/mcp/configure-all', { method: 'POST', body: JSON.stringify({}) }),

  // Voice
  getVoiceTranscribeStatus: () => fetchApi<any>('/voice/transcribe', { method: 'POST', body: JSON.stringify({ mode: 'status' }) }),
  getVoiceSpeakStatus: () => fetchApi<any>('/voice/speak', { method: 'POST', body: JSON.stringify({ mode: 'status' }) }),

  // Media generation
  generateMedia: (prompt: string, kind: 'image' | 'video' = 'image') =>
    fetchApi<any>('/media/generate', { method: 'POST', body: JSON.stringify({ prompt, kind }) }),

  // Diagnostics
  getDiagnostics: () => fetchApi<any>('/diagnostics'),
  getEmergencyStatus: () => fetchApi<{active: boolean}>('/security/emergency-status'),
  activateEmergencyStop: () => fetchApi<{ok: boolean, active: boolean}>('/security/emergency-stop', { method: 'POST', body: '{}' }),
  clearEmergencyStop: () => fetchApi<{ok: boolean, active: boolean}>('/security/emergency-stop/clear', { method: 'POST', body: '{}' }),
  getRuntimeState: () => fetchApi<any>('/runtime/state'),
  getBrainStatus: () => fetchApi<any>('/brain/status'),
  getBrainEvents: () => fetchApi<BrainActivity>('/brain/events?limit=80&source=edge'),
  getRuntimeBrainEvents: () => fetchApi<BrainActivity>('/brain/events?limit=80&source=runtime'),
  getLatestScreen: () => fetchApi<any>('/edge/screen/latest'),
  captureScreen: () => fetchApi<any>('/edge/screen/capture', { method: 'POST', body: JSON.stringify({ session_id: 'dashboard' }) }),
}
