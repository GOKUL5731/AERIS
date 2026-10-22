import { routeRequest } from "./api/router";
import { AerisSession } from "./durable/aeris_session";
import { AerisTaskWorkflow } from "./workflows/aeris_task_workflow";
import { handleQueue } from "./queues/jobs";
import type { Env } from "./types";

export { AerisSession, AerisTaskWorkflow };

export default {
  fetch(request: Request, env: Env) {
    return routeRequest(request, env);
  },
  queue(batch: MessageBatch, env: Env) {
    return handleQueue(batch, env);
  },
  scheduled(_event: ScheduledEvent, _env: Env, ctx: ExecutionContext) {
    ctx.waitUntil(Promise.resolve());
  },
};

