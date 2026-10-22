import type { EdgeDevice } from "../../../shared/contracts/edge";
import type { Env } from "../types";
import { GoalCoordinator } from "./goal_coordinator.ts";

type Client = WebSocket;

async function taskFingerprint(task: Record<string, unknown>): Promise<string> {
  const bytes = new TextEncoder().encode(JSON.stringify({ actions: task.actions,
    command: task.command, goal_id: task.goal_id, goal: task.goal, desired_state: task.desired_state }));
  return [...new Uint8Array(await crypto.subtle.digest("SHA-256", bytes))].map(byte => byte.toString(16).padStart(2, "0")).join("");
}

export class AerisSession {
  private clients = new Set<Client>();
  private readonly state: DurableObjectState;
  private readonly env: Env;
  private readonly goals: GoalCoordinator;

  constructor(state: DurableObjectState, env: Env) {
    this.state = state;
    this.env = env;
    this.goals = new GoalCoordinator(state.storage);
  }

  async fetch(request: Request): Promise<Response> {
    const url = new URL(request.url);
    if (url.pathname.startsWith("/goals/")) {
      const response = await this.goals.handle(request);
      if (response.ok && request.method === "POST") {
        const result = await response.clone().json() as { goal?: unknown };
        this.broadcast({ type: "event", topic: "goal.updated", payload: result });
      }
      return response;
    }
    if (url.pathname.endsWith("/ws")) {
      return this.handleWebSocket();
    }
    if (url.pathname.endsWith("/edge/emergency-status") && request.method === "GET") {
      const goalId = url.searchParams.get("goal_id");
      const goal = goalId ? await this.goals.get(goalId) : undefined;
      return Response.json({ active: await this.state.storage.get<boolean>("emergency-stop") === true,
        ...(goalId ? { goal_id: goalId, goal_status: goal?.status ?? "UNKNOWN" } : {}) });
    }
    if (url.pathname.endsWith("/edge/emergency-stop") && request.method === "POST") {
      const body = await request.json() as { active?: unknown };
      const active = body.active === true;
      await this.state.storage.put("emergency-stop", active);
      if (active) {
        const tasks = await this.state.storage.list<Record<string, unknown>>({ prefix: "edge-task:" });
        for (const [key, task] of tasks) {
          if (task.status === "queued" || task.status === "claimed") {
            await this.state.storage.put(key, { ...task, status: "cancelled", cancelled_at: new Date().toISOString() });
          }
        }
      }
      this.broadcast({ type: "event", topic: "edge.emergency_stop", payload: { active } });
      return Response.json({ ok: true, active });
    }
    if (request.method === "POST" && url.pathname.endsWith("/edge/enqueue")) {
      if (await this.state.storage.get<boolean>("emergency-stop") === true) {
        return Response.json({ ok: false, status: "BLOCKED", reason: "EMERGENCY_STOP" }, { status: 423 });
      }
      const task = await request.json() as Record<string, unknown>;
      const id = String(task.task_id || crypto.randomUUID());
      const fingerprint = await taskFingerprint(task);
      const existing = await this.state.storage.get<Record<string, unknown>>(`edge-task:${id}`)
        || await this.state.storage.get<Record<string, unknown>>(`edge-task-history:${id}`);
      if (existing) {
        const previousFingerprint = existing.fingerprint || await taskFingerprint(existing);
        if (previousFingerprint !== fingerprint) {
          return Response.json({ error: "Task ID reused with different content" }, { status: 409 });
        }
        return Response.json({ ok: true, task_id: id, duplicate: true });
      }
      if (task.goal_id) {
        const goal = await this.goals.get(String(task.goal_id));
        if (goal?.status !== "ACTIVE") return Response.json({ error: "Goal is not active" }, { status: 409 });
        await this.goals.attach(goal.id, id, "QUEUED");
      }
      await this.state.storage.put(`edge-task:${id}`, {
        ...task,
        fingerprint,
        task_id: id,
        status: "queued",
        queued_at: new Date().toISOString(),
      });
      this.broadcast({ type: "event", topic: "edge.task.queued", payload: { task_id: id } });
      return Response.json({ ok: true, task_id: id });
    }
    if (request.method === "GET" && url.pathname.endsWith("/edge/tasks/next")) {
      if (await this.state.storage.get<boolean>("emergency-stop") === true) {
        return Response.json({ task: null, status: "BLOCKED", reason: "EMERGENCY_STOP" });
      }
      const tasks = await this.state.storage.list<Record<string, unknown>>({ prefix: "edge-task:" });
      const staleClaimCutoff = Date.now() - 120_000;
      const protocol = Number(url.searchParams.get("protocol_version") || 1);
      let upgradeRequired = false;
      for (const [key, task] of tasks) {
        if (Number(task.protocol_version || 1) > protocol) {
          upgradeRequired = true;
          continue;
        }
        if (task.goal_id) {
          const goal = await this.goals.get(String(task.goal_id));
          if (goal?.status !== "ACTIVE") continue;
        }
        const claimedAt = typeof task.claimed_at === "string" ? Date.parse(task.claimed_at) : 0;
        const staleClaim = task.status === "claimed" && (!claimedAt || claimedAt < staleClaimCutoff);
        if (task.status === "queued" || staleClaim) {
          const claimed: Record<string, unknown> = { ...task, status: "claimed", claimed_at: new Date().toISOString() };
          await this.state.storage.put(key, claimed);
          this.broadcast({ type: "event", topic: "edge.task.claimed", payload: { task_id: claimed.task_id } });
          return Response.json({ task: claimed });
        }
      }
      return Response.json({ task: null, ...(upgradeRequired ? { status: "BLOCKED", reason: "CONNECTOR_UPGRADE_REQUIRED" } : {}) });
    }
    if (request.method === "POST" && url.pathname.endsWith("/edge/tasks/complete")) {
      const result = await request.json() as Record<string, unknown>;
      const id = String(result.task_id || "");
      if (id) {
        const key = `edge-task:${id}`;
        const task = await this.state.storage.get<Record<string, unknown>>(key);
        if (task?.goal_id) {
          const verification = result.verification as Record<string, unknown> | undefined;
          const success = result.ok === true && verification?.verified === true;
          await this.goals.attach(String(task.goal_id), id, success ? "SUCCESS" : String(result.status || "FAILED"));
        }
        const verification = result.verification as Record<string, unknown> | undefined;
        if (task && result.status === "BLOCKED" && verification?.error_type === "GOAL_PAUSED") {
          await this.state.storage.put(key, { ...task, status: "queued" });
        } else {
          if (task) await this.state.storage.put(`edge-task-history:${id}`, {
            fingerprint: task.fingerprint || await taskFingerprint(task), status: result.status,
            completed_at: new Date().toISOString() });
          await this.state.storage.delete(key);
        }
      }
      this.broadcast({ type: "event", topic: "edge.task.completed", payload: result });
      return Response.json({ ok: true });
    }
    if (request.method === "POST" && url.pathname.endsWith("/edge/register")) {
      const body = (await request.json()) as Partial<EdgeDevice>;
      const device: EdgeDevice = {
        id: body.id || crypto.randomUUID(),
        name: body.name || "Windows Edge",
        status: "online",
        capabilities: body.capabilities || ["WINDOWS_EDGE"],
        last_seen_at: new Date().toISOString(),
      };
      await this.state.storage.put(`device:${device.id}`, device);
      this.broadcast({ topic: "edge.connected", payload: device });
      return Response.json(device);
    }
    if (request.method === "GET" && url.pathname.endsWith("/edge/devices")) {
      const devices = await this.listDevices();
      return Response.json({ devices, online: devices.some((device) => device.status === "online") });
    }
    return Response.json({ ok: false, status: "NOT_FOUND", path: url.pathname, method: request.method }, { status: 404 });
  }

  private async handleWebSocket(): Promise<Response> {
    const pair = new WebSocketPair();
    const [client, server] = Object.values(pair);
    server.accept();
    this.clients.add(server);
    const devices = await this.listDevices();
    const edgeOnline = devices.some((device) => device.status === "online");
    server.send(JSON.stringify({
      type: "snapshot",
      modules: [
        { name: "AERIS Cloud Worker", status: "online", detail: "Cloud control plane" },
        {
          name: "Windows Edge",
          status: edgeOnline ? "online" : "offline",
          detail: edgeOnline ? `${devices.filter((device) => device.status === "online").length} device connected` : "No edge device connected",
        },
        { name: "Groq", status: "unconfigured", detail: "GROQ_API_KEY is not configured" },
      ],
      metrics: { total_events: 0, error_count: 0 },
    }));
    server.addEventListener("message", (event) => {
      if (event.data === "ping") {
        server.send(JSON.stringify({ type: "pong" }));
      }
    });
    server.addEventListener("close", () => this.clients.delete(server));
    server.addEventListener("error", () => this.clients.delete(server));
    return new Response(null, { status: 101, webSocket: client });
  }

  private async listDevices(): Promise<EdgeDevice[]> {
    const rows = await this.state.storage.list<EdgeDevice>({ prefix: "device:" });
    const cutoff = Date.now() - 45_000;
    return [...rows.values()].map((device) => {
      const lastSeen = device.last_seen_at ? Date.parse(device.last_seen_at) : 0;
      return lastSeen >= cutoff ? device : { ...device, status: "offline" as const };
    });
  }

  private broadcast(message: Record<string, unknown>) {
    for (const client of this.clients) {
      try {
        client.send(JSON.stringify(message));
      } catch {
        this.clients.delete(client);
      }
    }
  }
}
