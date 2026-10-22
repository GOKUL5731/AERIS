export type AerisEvent = {
  id: string;
  topic: string;
  task_id?: string;
  payload: Record<string, unknown>;
  source: "cloud" | "edge" | "local" | "provider" | "frontend";
  created_at: string;
};

