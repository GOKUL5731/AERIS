import type { AerisTask, TaskStatus } from "../../../shared/contracts/task";
import type { Env } from "../types";

function now() {
  return new Date().toISOString();
}

export function createTask(command: string, status: TaskStatus, requiredCapabilities: string[], reason?: string): AerisTask {
  const timestamp = now();
  const id = `task_${crypto.randomUUID()}`;
  return {
    id,
    command,
    status,
    created_at: timestamp,
    updated_at: timestamp,
    environment: "cloud",
    required_capabilities: requiredCapabilities,
    reason,
    verification: {
      required: status !== "BLOCKED",
      status: status === "BLOCKED" ? "not_applicable" : "not_started",
    },
  };
}

export async function persistTask(env: Env, task: AerisTask): Promise<void> {
  if (!env.DB) return;
  await env.DB.prepare(
    `INSERT INTO tasks (id, command, status, environment, required_capabilities, reason, verification_status, created_at, updated_at)
     VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9)`,
  )
    .bind(
      task.id,
      task.command,
      task.status,
      task.environment,
      JSON.stringify(task.required_capabilities),
      task.reason ?? null,
      task.verification?.status ?? "not_started",
      task.created_at,
      task.updated_at,
    )
    .run();
}

export async function getTask(env: Env, id: string): Promise<Record<string, unknown> | null> {
  if (!env.DB) return null;
  return env.DB.prepare("SELECT * FROM tasks WHERE id = ?1").bind(id).first<Record<string, unknown>>();
}

export async function updateTaskStatus(env: Env, id: string, status: string, verificationStatus = "not_started", reason?: string): Promise<void> {
  if (!env.DB) return;
  await env.DB.prepare(
    "UPDATE tasks SET status = ?1, verification_status = ?2, reason = COALESCE(?3, reason), updated_at = ?4 WHERE id = ?5",
  )
    .bind(status, verificationStatus, reason ?? null, new Date().toISOString(), id)
    .run();
}
