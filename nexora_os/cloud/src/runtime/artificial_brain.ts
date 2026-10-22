import { classifyCommand } from "./capability_router";
import { readWorldState, type WorldState } from "./cognitive_runtime";
import type { Env } from "../types";

type BrainStatus = "ACTIVE" | "PARTIAL" | "BLOCKED";

type BrainEvent = {
  id: string;
  source: string;
  summary: string;
  priority: number;
  novelty: number;
  urgency: number;
  relevance: number;
  confidence: number;
  goal_relevance: number;
  selected: boolean;
  reason: string;
};

type MemoryActivation = {
  id: string;
  type: string;
  content: string;
  relevance: number;
  why: string;
  timestamp: string;
};

type BrainSnapshot = {
  status: BrainStatus;
  updated_at: string;
  loop: string[];
  attention: {
    selected: BrainEvent[];
    ignored: BrainEvent[];
    salience_policy: string[];
  };
  global_workspace: {
    current_goal: string;
    current_task: string;
    active_context: string[];
    relevant_tools: string[];
    active_agents: string[];
    blockers: string[];
  };
  working_memory: {
    capacity: number;
    items: Array<{ slot: string; value: unknown; expires: string }>;
  };
  memory: {
    episodic: MemoryActivation[];
    semantic: MemoryActivation[];
    procedural: MemoryActivation[];
    consolidation: {
      status: "IDLE" | "NEEDS_RUN";
      duplicate_risk: number;
      stale_fact_policy: string;
      decay_policy: string;
    };
  };
  world_model: WorldState & {
    object_permanence: Array<{ object: string; state: "visible" | "hidden" | "minimized" | "closed" | "unknown"; confidence: number }>;
  };
  self_model: {
    identity: string;
    version: string;
    capabilities: string[];
    missing_capabilities: string[];
    permissions: string[];
    resource_limits: string[];
    recent_failures: string[];
  };
  prediction: {
    next_expected_state: string;
    confidence: number;
    uncertainty: Array<{ area: string; confidence: number; reason: string }>;
  };
  executive: {
    active_goal: string;
    inhibition: Array<{ rule: string; active: boolean; reason: string }>;
    decision: string;
    permission_required: boolean;
  };
  learning: {
    verified_experiences: number;
    concepts: number;
    procedures: number;
    knowledge_gaps: string[];
    neural_modules: Array<{
      name: string;
      architecture: string;
      purpose: string;
      status: "EXPERIMENTAL" | "VALIDATED" | "ACTIVE" | "DEGRADED" | "ROLLED_BACK";
      evaluation_score: number | null;
    }>;
  };
  cognitive_graph: Array<{ from: string; to: string; label: string; status: "observed" | "verified" | "failed" | "blocked" | "pending" }>;
};

function now() {
  return new Date().toISOString();
}

async function safeRows<T = Record<string, unknown>>(env: Env, sql: string, ...bindings: unknown[]): Promise<T[]> {
  if (!env.DB) return [];
  try {
    const result = await env.DB.prepare(sql).bind(...bindings).all<T>();
    return result.results || [];
  } catch {
    return [];
  }
}

async function safeCount(env: Env, sql: string) {
  const rows = await safeRows<{ count: number }>(env, sql);
  return Number(rows[0]?.count || 0);
}

function scoreEvent(source: string, summary: string, base: Partial<BrainEvent> = {}): BrainEvent {
  const lower = summary.toLowerCase();
  const urgency = lower.includes("stop") || lower.includes("emergency") ? 1 : Number(base.urgency ?? 0.35);
  const relevance = Number(base.relevance ?? (lower.includes("aeris") || lower.includes("task") ? 0.8 : 0.45));
  const novelty = Number(base.novelty ?? 0.5);
  const goal = Number(base.goal_relevance ?? relevance);
  const confidence = Number(base.confidence ?? 0.82);
  const priority = Math.min(1, (urgency * 0.32) + (relevance * 0.28) + (novelty * 0.14) + (goal * 0.2) + ((1 - confidence) * 0.06));
  return {
    id: `evt_${source}_${Math.abs(summary.split("").reduce((acc, char) => acc + char.charCodeAt(0), 0))}`,
    source,
    summary,
    priority: Number(priority.toFixed(2)),
    novelty,
    urgency,
    relevance,
    confidence,
    goal_relevance: goal,
    selected: priority >= 0.55,
    reason: priority >= 0.55 ? "selected for global workspace" : "kept outside deep reasoning",
  };
}

function parseMeta(value: unknown): Record<string, unknown> {
  if (typeof value !== "string") return {};
  try {
    const parsed = JSON.parse(value);
    return parsed && typeof parsed === "object" ? parsed as Record<string, unknown> : {};
  } catch {
    return {};
  }
}

function activation(row: Record<string, unknown>, relevance: number, why: string): MemoryActivation {
  return {
    id: String(row.id || ""),
    type: String(row.memory_type || "semantic"),
    content: String(row.content || ""),
    relevance,
    why,
    timestamp: String(row.created_at || ""),
  };
}

function inferGoal(events: Array<Record<string, unknown>>, memories: Array<Record<string, unknown>>) {
  const recentCommand = events.find((event) => String(event.type || "").includes("command") || String(event.type || "").includes("task"));
  if (recentCommand?.payload) {
    const meta = parseMeta(recentCommand.payload);
    const input = String(meta.input || meta.command || meta.goal || "").trim();
    if (input) return input;
  }
  const recentMemory = memories.find((memory) => String(memory.memory_type || "").includes("conversation"));
  const text = String(recentMemory?.content || "").replace(/^User asked:\s*/i, "").trim();
  return text || "Keep AERIS ready, truthful, and responsive.";
}

function recordedPhase(events: Array<Record<string, unknown>>, topics: string[]): "observed" | "verified" | "failed" | "blocked" | "pending" {
  const event = events.find(row => topics.includes(String(row.type)));
  if (!event) return "pending";
  const meta = parseMeta(event.payload);
  if (meta.status === "failed" || String(event.type).endsWith("failed")) return "failed";
  if (meta.status === "blocked") return "blocked";
  return meta.verified === true ? "verified" : "observed";
}

export async function readArtificialBrain(env: Env): Promise<BrainSnapshot> {
  const world = await readWorldState(env);
  const [recentEvents, recentMemories, failedTasks] = await Promise.all([
    safeRows(env, "SELECT id, topic AS type, payload, source, task_id, created_at FROM events ORDER BY created_at DESC LIMIT 12"),
    safeRows(env, "SELECT id, content, memory_type, metadata, created_at FROM memories ORDER BY created_at DESC LIMIT 24"),
    safeRows(env, "SELECT id, command, reason, updated_at FROM tasks WHERE status = 'FAILED' OR status = 'BLOCKED' ORDER BY updated_at DESC LIMIT 5"),
  ]);
  const activeGoal = inferGoal(recentEvents, recentMemories);
  const intent = classifyCommand(activeGoal);
  const attentionCandidates = [
    scoreEvent("user", activeGoal, { urgency: 0.78, relevance: 0.95, goal_relevance: 1, confidence: 0.88 }),
    scoreEvent("edge", world.edge.online ? "Windows Edge is online" : "Windows Edge is offline", {
      urgency: world.edge.online ? 0.35 : 0.72,
      relevance: intent.requires_edge ? 0.96 : 0.55,
      goal_relevance: intent.requires_edge ? 0.95 : 0.45,
      confidence: 0.96,
    }),
    scoreEvent("provider", world.providers.groq === "configured" ? "Groq provider configured" : "Live Groq generation is unconfigured", {
      urgency: world.providers.groq === "configured" ? 0.25 : 0.62,
      relevance: 0.8,
      goal_relevance: 0.72,
      confidence: 0.93,
    }),
    scoreEvent("memory", `${world.counts.memories} memories available for recall`, { urgency: 0.3, relevance: 0.68, goal_relevance: 0.65 }),
    scoreEvent("health", `Cloud worker ready, D1 ${world.cloud.d1}, KV ${world.cloud.kv}`, { urgency: 0.3, relevance: 0.58, goal_relevance: 0.5 }),
  ];
  const selected = attentionCandidates.filter((event) => event.selected).sort((a, b) => b.priority - a.priority);
  const ignored = attentionCandidates.filter((event) => !event.selected);
  const episodic = recentMemories.filter((memory) => ["conversation", "assistant_response", "vision", "screen"].includes(String(memory.memory_type))).slice(0, 5)
    .map((row, index) => activation(row, Number((0.91 - index * 0.08).toFixed(2)), "recent task episode"));
  const semantic = recentMemories.filter((memory) => ["semantic", "learning", "preference"].includes(String(memory.memory_type))).slice(0, 5)
    .map((row, index) => activation(row, Number((0.86 - index * 0.07).toFixed(2)), "concept or user fact"));
  const procedural = recentMemories.filter((memory) => String(memory.memory_type).includes("procedure") || /how to|procedure|verified/i.test(String(memory.content))).slice(0, 5)
    .map((row, index) => activation(row, Number((0.82 - index * 0.06).toFixed(2)), "possible reusable procedure"));
  const blockerList = [
    ...(world.edge.online ? [] : ["Windows Edge connector offline for PC actions"]),
    ...(world.providers.groq === "configured" ? [] : ["Live Groq generation unconfigured"]),
  ];
  const permissionRequired = /\b(shutdown|restart|sleep|hibernate|delete|remove|pay|purchase|send email)\b/i.test(activeGoal);
  const confidence = world.edge.online || !intent.requires_edge ? 0.78 : 0.44;
  const verifiedExperiences = 0;
  const concepts = await safeCount(env, "SELECT COUNT(*) AS count FROM knowledge_nodes");
  const procedures = await safeCount(env, "SELECT COUNT(*) AS count FROM memories WHERE memory_type = 'procedural'");
  const status: BrainStatus = "PARTIAL";
  return {
    status,
    updated_at: now(),
    loop: [
      "SENSATION",
      "ATTENTION",
      "WORKING_MEMORY",
      "RECALL",
      "WORLD_MODEL",
      "REASONING",
      "PREDICTION",
      "EXECUTIVE_CONTROL",
      "DECISION",
      "ACTION",
      "FEEDBACK",
      "LEARNING",
      "CONSOLIDATION",
    ],
    attention: {
      selected,
      ignored,
      salience_policy: ["user relevance", "goal relevance", "risk", "novelty", "urgency", "expected usefulness", "uncertainty"],
    },
    global_workspace: {
      current_goal: activeGoal,
      current_task: intent.intent || "monitor",
      active_context: selected.map((event) => event.summary),
      relevant_tools: intent.required_capabilities,
      active_agents: ["executive", "memory", "world-model", intent.requires_edge ? "computer" : "dialog"],
      blockers: blockerList,
    },
    working_memory: {
      capacity: 7,
      items: [
        { slot: "goal", value: activeGoal, expires: "on goal change" },
        { slot: "intent", value: intent.intent, expires: "after decision" },
        { slot: "edge_online", value: world.edge.online, expires: "next health observation" },
        { slot: "provider_groq", value: world.providers.groq, expires: "next provider check" },
        { slot: "required_capabilities", value: intent.required_capabilities, expires: "after action compile" },
        { slot: "blockers", value: blockerList, expires: "after blocker clears" },
        { slot: "memory_activation", value: episodic.length + semantic.length + procedural.length, expires: "after response" },
      ],
    },
    memory: {
      episodic,
      semantic,
      procedural,
      consolidation: {
        status: world.counts.memories > 100 ? "NEEDS_RUN" : "IDLE",
        duplicate_risk: world.counts.memories > 100 ? 0.35 : 0.08,
        stale_fact_policy: "mark stale facts before lowering retrieval rank; do not silently delete critical user/project data",
        decay_policy: "temporary low-value memories lose retrieval weight before deletion",
      },
    },
    world_model: {
      ...world,
      object_permanence: [
        { object: "AERIS Cloud Worker", state: "visible", confidence: 0.98 },
        { object: "Windows Edge Connector", state: world.edge.online ? "visible" : "unknown", confidence: world.edge.online ? 0.9 : 0.55 },
        { object: "Current browser tab", state: "visible", confidence: 0.78 },
      ],
    },
    self_model: {
      identity: "AERIS artificial cognitive architecture; not human consciousness",
      version: "0.3.0-neural-brain",
      capabilities: [
        "selective attention",
        "bounded working memory",
        "persistent world-state snapshot",
        "episodic/semantic/procedural memory views",
        "prediction and prediction-error hooks",
        "task event recording",
        "Windows Edge action verification when connected",
        "permission-aware task inhibition",
        "Cloudflare Worker + D1 + KV + Durable Object runtime",
      ],
      missing_capabilities: [
        ...(world.providers.groq === "configured" ? [] : ["configured live LLM provider"]),
        ...(world.edge.online ? [] : ["online Windows Edge connector"]),
        "verified cloud-connected neural policy",
        "full model-driven application planning",
        "continuous high-FPS remote desktop streaming",
      ],
      permissions: ["user authority", "safety supervisor", "destructive actions require confirmation"],
      resource_limits: ["event-driven heartbeat; no continuous deep reasoning", "cloud Worker does not move the user's mouse without the Windows Edge connector"],
      recent_failures: failedTasks.map((task) => `${String(task.command || task.id)}: ${String(task.reason || "failed")}`),
    },
    prediction: {
      next_expected_state: intent.requires_edge
        ? (world.edge.online ? "Edge task should execute and return observed verification." : "PC action will remain blocked until Edge reconnects.")
        : "Cloud response should complete without PC action.",
      confidence,
      uncertainty: [
        { area: "intent", confidence: 0.84, reason: "deterministic classifier plus recent context" },
        { area: "target", confidence: intent.requires_edge && !world.edge.online ? 0.42 : 0.74, reason: intent.requires_edge ? "desktop state depends on Edge observation" : "no desktop target needed" },
        { area: "tool", confidence: world.edge.online || !intent.requires_edge ? 0.78 : 0.35, reason: world.edge.online ? "Edge online" : "Edge offline or not required" },
        { area: "knowledge", confidence: world.counts.memories ? 0.7 : 0.35, reason: `${world.counts.memories} memories in D1` },
      ],
    },
    executive: {
      active_goal: activeGoal,
      inhibition: [
        { rule: "block stale desktop actions", active: intent.requires_edge && !world.edge.online, reason: "Windows Edge must be online for verified PC control" },
        { rule: "require confirmation for destructive/power actions", active: permissionRequired, reason: "user authority and safety supervisor" },
        { rule: "do not expose hidden chain-of-thought", active: true, reason: "show operational summaries only" },
      ],
      decision: blockerList.length ? "continue with cloud reasoning and report blockers truthfully" : "ready to act through selected capability path",
      permission_required: permissionRequired,
    },
    learning: {
      verified_experiences: verifiedExperiences,
      concepts,
      procedures,
      knowledge_gaps: [
        ...(world.providers.groq === "configured" ? [] : ["LLM provider secret missing or unconfigured"]),
        ...(world.edge.online ? [] : ["Need fresh Edge observation for PC state"]),
        ...(procedures ? [] : ["No verified procedural memory stored yet"]),
      ],
      neural_modules: [
        { name: "ActionPolicyNetwork", architecture: "local linear candidate", purpose: "evaluate desktop action ranking", status: "EXPERIMENTAL", evaluation_score: null },
        { name: "SuccessPredictor", architecture: "local linear candidate", purpose: "estimate verified action success", status: "EXPERIMENTAL", evaluation_score: null },
        { name: "FailureClassifier", architecture: "local linear candidate", purpose: "classify observed failure modes", status: "EXPERIMENTAL", evaluation_score: null },
      ],
    },
    cognitive_graph: [
      { from: "Sensory Input", to: "AttentionRouter", label: "screen observation", status: recordedPhase(recentEvents, ["edge.observation.recorded"]) },
      { from: "AttentionRouter", to: "GlobalWorkspace", label: "selected context", status: recordedPhase(recentEvents, ["attention.selected"]) },
      { from: "GlobalWorkspace", to: "WorkingMemory", label: "active slots", status: recordedPhase(recentEvents, ["working_memory.updated"]) },
      { from: "WorkingMemory", to: "Memory Recall", label: "memory retrieval", status: recordedPhase(recentEvents, ["memory.recalled"]) },
      { from: "Memory Recall", to: "WorldModel", label: "state update", status: recordedPhase(recentEvents, ["world.updated"]) },
      { from: "WorldModel", to: "Prediction", label: "model inference", status: recordedPhase(recentEvents, ["model.inference.completed"]) },
      { from: "Prediction", to: "Executive", label: "action decision", status: recordedPhase(recentEvents, ["decision.recorded"]) },
      { from: "Executive", to: "SafetySupervisor", label: "permission check", status: recordedPhase(recentEvents, ["security.preflight"]) },
      { from: "SafetySupervisor", to: "ActionSystem", label: "action attempt", status: recordedPhase(recentEvents, ["edge.action.started", "edge.action.verified", "edge.action.failed"]) },
      { from: "ActionSystem", to: "Learning", label: "outcome verification", status: recordedPhase(recentEvents, ["verification.passed", "verification.failed"]) },
    ],
  };
}
