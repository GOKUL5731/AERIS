export type ProviderHealth =
  | "UNCONFIGURED"
  | "READY"
  | "RATE_LIMITED"
  | "QUOTA_EXHAUSTED"
  | "AUTH_FAILED"
  | "DEGRADED"
  | "OFFLINE";

export type ProviderDescriptor = {
  id: string;
  name: string;
  health: ProviderHealth;
  capabilities: string[];
  models?: Array<{ id: string; capabilities?: string[] }>;
  reason?: string;
};

