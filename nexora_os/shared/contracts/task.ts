export type TaskStatus =
  | "ACCEPTED"
  | "PARSED"
  | "PLANNED"
  | "WAITING_PERMISSION"
  | "EXECUTING"
  | "OBSERVING"
  | "VERIFYING"
  | "SUCCESS"
  | "FAILED"
  | "BLOCKED"
  | "DEGRADED"
  | "CANCELLED";

export type CapabilityStatus =
  | "NOT_STARTED"
  | "UI_ONLY"
  | "BACKEND_ONLY"
  | "PARTIAL"
  | "CONNECTED"
  | "UNIT_TESTED"
  | "INTEGRATION_TESTED"
  | "LIVE_TESTED"
  | "VERIFIED"
  | "DEGRADED"
  | "BLOCKED";

export type AerisTask = {
  id: string;
  command: string;
  status: TaskStatus;
  created_at: string;
  updated_at: string;
  environment: "cloud" | "edge" | "local" | "hybrid";
  required_capabilities: string[];
  reason?: string;
  verification?: {
    required: boolean;
    status: "not_started" | "pending" | "passed" | "failed" | "not_applicable";
    evidence?: Record<string, unknown>;
  };
};

