import { classifyCommand } from "./capability_router";
import { createTask, persistTask } from "./task_service";
import { recordEvent } from "./event_service";
import type { AerisTask } from "../../../shared/contracts/task";
import type { Env } from "../types";

export type CognitivePhase =
  | "PERCEIVE"
  | "UNDERSTAND"
  | "RECALL"
  | "DEFINE_GOAL"
  | "READ_WORLD_STATE"
  | "IDENTIFY_CAPABILITIES"
  | "PLAN"
  | "SIMULATE"
  | "DECIDE"
  | "PERMISSION_CHECK"
  | "COMPILE_ACTIONS"
  | "EXECUTE"
  | "OBSERVE"
  | "VERIFY"
  | "LEARN";

export type PhaseEvidence = {
  phase: CognitivePhase;
  status: "observed" | "verified" | "failed" | "blocked" | "pending" | "not_required";
  evidence: Record<string, unknown>;
};

export type WorldState = {
  updated_at: string;
  cloud: {
    worker: "ready";
    d1: "ready" | "unconfigured";
    kv: "ready" | "unconfigured";
    queue: "ready" | "unconfigured";
    durable_objects: "ready" | "unconfigured";
  };
  edge: {
    online: boolean;
    devices: Array<Record<string, unknown>>;
  };
  providers: {
    groq: "configured" | "unconfigured";
    workers_ai: "configured" | "unconfigured";
  };
  counts: {
    open_tasks: number;
    recent_events: number;
    memories: number;
    workflows: number;
    mcp_connections: number;
  };
};

type EdgeDevicesPayload = {
  online?: boolean;
  devices?: Array<Record<string, unknown>>;
};

function now() {
  return new Date().toISOString();
}

async function safeCount(env: Env, sql: string) {
  if (!env.DB) return 0;
  try {
    const row = await env.DB.prepare(sql).first<{ count: number }>();
    return Number(row?.count || 0);
  } catch {
    return 0;
  }
}

async function readEdgeDevices(env: Env): Promise<EdgeDevicesPayload> {
  if (!env.AERIS_SESSION) return { online: false, devices: [] };
  try {
    const id = env.AERIS_SESSION.idFromName("primary");
    const stub = env.AERIS_SESSION.get(id);
    const response = await stub.fetch("https://aeris.session/edge/devices");
    if (!response.ok) return { online: false, devices: [] };
    return await response.json() as EdgeDevicesPayload;
  } catch {
    return { online: false, devices: [] };
  }
}

export async function readWorldState(env: Env): Promise<WorldState> {
  const edge = await readEdgeDevices(env);
  return {
    updated_at: now(),
    cloud: {
      worker: "ready",
      d1: env.DB ? "ready" : "unconfigured",
      kv: env.CACHE ? "ready" : "unconfigured",
      queue: env.AERIS_JOBS ? "ready" : "unconfigured",
      durable_objects: env.AERIS_SESSION ? "ready" : "unconfigured",
    },
    edge: {
      online: Boolean(edge.online),
      devices: edge.devices || [],
    },
    providers: {
      groq: env.GROQ_API_KEY ? "configured" : "unconfigured",
      workers_ai: env.AI ? "configured" : "unconfigured",
    },
    counts: {
      open_tasks: await safeCount(env, "SELECT COUNT(*) AS count FROM tasks WHERE status NOT IN ('SUCCESS', 'FAILED', 'BLOCKED', 'CANCELLED')"),
      recent_events: await safeCount(env, "SELECT COUNT(*) AS count FROM events"),
      memories: await safeCount(env, "SELECT COUNT(*) AS count FROM memories"),
      workflows: await safeCount(env, "SELECT COUNT(*) AS count FROM workflows"),
      mcp_connections: await safeCount(env, "SELECT COUNT(*) AS count FROM mcp_connections"),
    },
  };
}

export function compilePhaseEvidence(input: string, task: AerisTask, world: WorldState): PhaseEvidence[] {
  const intent = classifyCommand(input);
  const edgeBlocked = intent.requires_edge && !world.edge.online;
  const needsPermission = /\b(shutdown|shut down|restart|reboot|sleep|hibernate|delete|remove|send email|purchase|pay)\b/i.test(input);
  return [
    { phase: "PERCEIVE", status: "observed", evidence: { input_source: "api", chars: input.length } },
    { phase: "UNDERSTAND", status: "observed", evidence: { intent } },
    { phase: "RECALL", status: "pending", evidence: { available_memory_count: world.counts.memories } },
    { phase: "DEFINE_GOAL", status: "observed", evidence: { task_id: task.id } },
    { phase: "READ_WORLD_STATE", status: "observed", evidence: { edge_online: world.edge.online, devices: world.edge.devices.length } },
    { phase: "IDENTIFY_CAPABILITIES", status: "observed", evidence: { required_capabilities: intent.required_capabilities } },
    { phase: "PLAN", status: edgeBlocked ? "blocked" : "pending", evidence: { task_id: task.id, requires_edge: intent.requires_edge } },
    { phase: "SIMULATE", status: edgeBlocked ? "blocked" : "pending", evidence: { permission_required: needsPermission } },
    { phase: "DECIDE", status: edgeBlocked ? "blocked" : "pending", evidence: { status: task.status, reason: task.reason || null } },
    { phase: "PERMISSION_CHECK", status: needsPermission ? "pending" : "not_required", evidence: { permission_required: needsPermission } },
    { phase: "COMPILE_ACTIONS", status: edgeBlocked ? "blocked" : "pending", evidence: { environment: task.environment } },
    { phase: "EXECUTE", status: task.status === "EXECUTING" ? "pending" : task.status === "BLOCKED" ? "blocked" : "not_required", evidence: { status: task.status } },
    { phase: "OBSERVE", status: task.status === "EXECUTING" ? "pending" : "not_required", evidence: { observation_required: task.verification?.required || false } },
    { phase: "VERIFY", status: task.verification?.status === "not_applicable" ? "not_required" : "pending", evidence: { verification: task.verification } },
    { phase: "LEARN", status: "pending", evidence: { will_record_result_after_verification: true } },
  ];
}

export async function createCognitiveTask(env: Env, input: string) {
  const normalized = input.trim();
  const intent = classifyCommand(normalized);
  const world = await readWorldState(env);
  const blocked = intent.requires_edge && !world.edge.online;
  const task = createTask(
    normalized,
    blocked ? "BLOCKED" : intent.requires_edge ? "EXECUTING" : "ACCEPTED",
    intent.required_capabilities,
    blocked ? "WINDOWS_EDGE_OFFLINE" : undefined,
  );
  await persistTask(env, task);
  const phases = compilePhaseEvidence(normalized, task, world);
  await recordEvent(env, "cognitive.command.created", { input_chars: normalized.length, intent, phases }, "cloud", task.id);
  if (blocked) {
    await recordEvent(env, "task.blocked", { reason: "WINDOWS_EDGE_OFFLINE", loop: phases }, "cloud", task.id);
  }
  return { task, intent, world, phases };
}
