import type { TaskStatus } from "./task";

export type IntentResult = {
  intent: string;
  confidence: number;
  requires_edge: boolean;
  required_capabilities: string[];
  risk: "low" | "medium" | "high";
};

export type CommandRequest = {
  input: string;
  context?: Record<string, unknown>;
};

export type CommandResponse = {
  task_id: string;
  status: TaskStatus;
  intent: IntentResult;
  message: string;
  reason?: string;
};

