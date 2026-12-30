export interface SystemMetrics {
  total_events: number;
  error_count: number;
  subscriber_count: number;
  topic_count: number;
  ws_clients: number;
}

export interface ModuleHealth {
  module: string;
  status: string;
  alive: boolean;
}

export interface Agent {
  agent_id?: string;
  tools?: string[];
  name: string;
  role: string;
  status: string;
  type: string;
  permissions?: string[];
  health?: any;
}

export interface AgentSpec {
  name: string;
  role: string;
  permissions: string[];
}

export interface MemoryEntry {
  id: string;
  type: string;
  content: string;
  timestamp: string;
  metadata?: any;
}

export interface Workflow {
  loop?: {apps:string[];body:string};
  schedule?:{trigger:string; runs:{time:string;state:string;attempt:number;result:string}[]};
  condition?: string;
  branches?: {yes: Workflow; no: Workflow};
  kind?: 'registered' | 'routine';
  command?: string;
  nodes?: {group:string; title:string; expected:string}[];
  id: string;
  name: string;
  steps: number;
  status: string;
}

export interface KnowledgeConcept {
  id: string;
  label: string;
  node_type: string;
  metadata: string | Record<string, unknown>;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  timestamp: string;
  intent?: string;
  route?: string;
  execution_result?: any;
}

export interface ModelRoute {
  task: string;
  model: string;
  tier: string;
  policy: string;
  provider?: string;
  status?: string;
  reason?: string;
}

export interface Connector {
  name: string;
  capabilities: string[];
  permission_level: string;
  status: string;
}
