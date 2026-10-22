import { WorkflowEntrypoint } from "cloudflare:workers";
import type { Env } from "../types";

type WorkflowEvent = {
  payload?: Record<string, unknown>;
};

type WorkflowStep = {
  do: <T>(name: string, fn: () => Promise<T> | T) => Promise<T>;
};

export class AerisTaskWorkflow extends WorkflowEntrypoint<Env, Record<string, unknown>> {
  async run(event: WorkflowEvent, step: WorkflowStep) {
    const payload = event.payload ?? {};
    await step.do("validate-task-payload", async () => {
      if (!payload.task_id) {
        throw new Error("task_id is required");
      }
      return true;
    });
    return {
      status: "CREATED",
      task_id: payload.task_id,
      message: "Workflow scaffold accepted the task. Execution steps must be wired per capability.",
    };
  }
}
