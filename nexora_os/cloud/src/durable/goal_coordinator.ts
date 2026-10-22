import type { DurableGoal, GoalStatus } from "../../../shared/contracts/goal";

const identifier = /^[a-zA-Z0-9_-]{1,128}$/;

export class GoalCoordinator {
  private storage: DurableObjectStorage;

  constructor(storage: DurableObjectStorage) {
    this.storage = storage;
  }

  async get(id: string): Promise<DurableGoal | undefined> {
    return identifier.test(id) ? this.storage.get<DurableGoal>(`goal:${id}`) : undefined;
  }

  async resolve(sessionId: string, goalId?: string, newGoal = false): Promise<Response> {
    if (!identifier.test(sessionId) || (goalId && !identifier.test(goalId)) || (goalId && newGoal)) {
      return Response.json({ error: "Invalid session or goal selection" }, { status: 422 });
    }
    return this.storage.transaction(async (tx) => {
      const selectedId = goalId || (!newGoal ? await tx.get<string>(`active-goal:${sessionId}`) : undefined);
      const selected = selectedId ? await tx.get<DurableGoal>(`goal:${selectedId}`) : undefined;
      if (selected && selected.session_id !== sessionId) {
        return Response.json({ error: "Goal does not belong to this session" }, { status: 409 });
      }
      if (goalId && !selected) return Response.json({ error: "Goal not found" }, { status: 404 });
      if (selected?.status === "PAUSED") return Response.json({ goal: selected, error: "Resume this goal before adding work" }, { status: 409 });
      if (goalId && selected?.status !== "ACTIVE") return Response.json({ goal: selected, error: "Goal is closed" }, { status: 409 });
      if (selected?.status === "ACTIVE") return Response.json({ goal: selected });
      const now = new Date().toISOString();
      const goal: DurableGoal = { id: `goal_${crypto.randomUUID()}`, session_id: sessionId,
        status: "ACTIVE", revision: 1, task_count: 0, created_at: now, updated_at: now };
      await tx.put(`goal:${goal.id}`, goal);
      await tx.put(`active-goal:${sessionId}`, goal.id);
      return Response.json({ goal }, { status: 201 });
    });
  }

  async transition(id: string, operation: string): Promise<Response> {
    const targets: Record<string, GoalStatus> = { pause: "PAUSED", resume: "ACTIVE", cancel: "CANCELLED", complete: "COMPLETED" };
    const status = targets[operation];
    if (!status) return Response.json({ error: "Unknown goal operation" }, { status: 422 });
    return this.storage.transaction(async (tx) => {
      const goal = await tx.get<DurableGoal>(`goal:${id}`);
      if (!goal) return Response.json({ error: "Goal not found" }, { status: 404 });
      if (goal.status === status) return Response.json({ goal });
      if (goal.status === "CANCELLED" || goal.status === "COMPLETED") {
        return Response.json({ error: "Closed goals cannot be resumed", goal }, { status: 409 });
      }
      if (status === "COMPLETED") {
        const tasks = await tx.list<Record<string, unknown>>({ prefix: `goal-task:${id}:` });
        if (!tasks.size || [...tasks.values()].some(task => task.status !== "SUCCESS")) {
          return Response.json({ error: "All goal tasks require verified success before completion", goal }, { status: 409 });
        }
      }
      const next = { ...goal, status, revision: goal.revision + 1, updated_at: new Date().toISOString() };
      await tx.put(`goal:${id}`, next);
      return Response.json({ goal: next });
    });
  }

  async attach(id: string, taskId: string, status: string): Promise<void> {
    await this.storage.transaction(async (tx) => {
      const goal = await tx.get<DurableGoal>(`goal:${id}`);
      if (!goal) throw new Error("Goal not found");
      const key = `goal-task:${id}:${taskId}`;
      const prior = await tx.get<{ status: string }>(key);
      if (prior?.status === status) return;
      if (prior?.status === "SUCCESS" || prior?.status === "CANCELLED") return;
      await tx.put(key, { task_id: taskId, status, updated_at: new Date().toISOString() });
      await tx.put(`goal:${id}`, { ...goal, revision: goal.revision + 1,
        task_count: goal.task_count + (prior ? 0 : 1), last_task_id: taskId,
        last_task_status: status, updated_at: new Date().toISOString() });
    });
  }

  async handle(request: Request): Promise<Response> {
    const url = new URL(request.url);
    if (request.method === "POST" && url.pathname === "/goals/resolve") {
      const body = await request.json() as { session_id?: unknown; goal_id?: unknown; new_goal?: unknown };
      if (body.goal_id !== undefined && typeof body.goal_id !== "string") return Response.json({ error: "Invalid goal_id" }, { status: 422 });
      return this.resolve(String(body.session_id || "default"), body.goal_id, body.new_goal === true);
    }
    const match = url.pathname.match(/^\/goals\/([a-zA-Z0-9_-]{1,128})(?:\/(pause|resume|cancel|complete|tasks))?$/);
    if (!match) return Response.json({ error: "Goal route not found" }, { status: 404 });
    if (request.method === "POST" && match[2] && match[2] !== "tasks") return this.transition(match[1], match[2]);
    if (request.method === "GET") {
      const goal = await this.get(match[1]);
      if (!goal) return Response.json({ error: "Goal not found" }, { status: 404 });
      const tasks = await this.storage.list({ prefix: `goal-task:${goal.id}:`, limit: 200 });
      return Response.json({ goal, tasks: [...tasks.values()] });
    }
    return Response.json({ error: "Method not allowed" }, { status: 405 });
  }
}
