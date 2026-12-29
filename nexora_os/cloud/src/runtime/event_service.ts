import type { AerisEvent } from "../../../shared/contracts/event";
import type { Env } from "../types";

export async function recordEvent(env: Env, topic: string, payload: Record<string, unknown>, source: AerisEvent["source"] = "cloud", taskId?: string, eventId?: string) {
  const event: AerisEvent = {
    id: eventId || `evt_${crypto.randomUUID()}`,
    topic,
    task_id: taskId,
    payload,
    source,
    created_at: new Date().toISOString(),
  };
  if (env.DB) {
    const inserted = await env.DB.prepare(
      "INSERT OR IGNORE INTO events (id, topic, task_id, source, payload, created_at) VALUES (?1, ?2, ?3, ?4, ?5, ?6)",
    )
      .bind(event.id, event.topic, event.task_id ?? null, event.source, JSON.stringify(event.payload), event.created_at)
      .run();
    if (inserted.meta.changes === 0) {
      // A retry must acknowledge the persisted event, including its original timestamp.
      const saved = await env.DB.prepare(
        "SELECT id, topic, task_id, source, payload, created_at FROM events WHERE id = ?1",
      ).bind(event.id).first<Omit<AerisEvent, "payload" | "task_id"> & { payload: string; task_id: string | null }>();
      if (!saved || saved.source !== source || saved.topic !== topic ||
          (saved.task_id ?? undefined) !== taskId || saved.payload !== JSON.stringify(payload)) {
        throw new Error("Event ID conflict");
      }
      return { ...saved, task_id: saved.task_id ?? undefined, payload: JSON.parse(saved.payload) };
    }
  }
  if (env.AERIS_JOBS) {
    await env.AERIS_JOBS.send({ type: "event.persisted", event });
  }
  return event;
}

