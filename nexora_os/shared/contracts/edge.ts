export type EdgeDeviceStatus = "online" | "offline" | "degraded";

export type EdgeDevice = {
  id: string;
  name: string;
  status: EdgeDeviceStatus;
  capabilities: string[];
  last_seen_at?: string;
};

export type EdgeTaskAction = {
  type: string;
  target?: string;
  verify?: string;
  params?: Record<string, unknown>;
};

export type EdgeTask = {
  type: "edge.task";
  task_id: string;
  goal_id?: string;
  actions: EdgeTaskAction[];
};

