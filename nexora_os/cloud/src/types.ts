export type Env = {
  ASSETS?: Fetcher;
  DB?: D1Database;
  CACHE?: KVNamespace;
  AI?: Ai;
  AERIS_SESSION?: DurableObjectNamespace;
  AERIS_WORKFLOW?: unknown;
  AERIS_JOBS?: Queue;
  GROQ_API_KEY?: string;
  GROQ_MODEL?: string;
  GOOGLE_CLIENT_ID?: string;
  GOOGLE_CLIENT_SECRET?: string;
  GOOGLE_REFRESH_TOKEN?: string;
  GITHUB_TOKEN?: string;
  GMAIL_REFRESH_TOKEN?: string;
  GOOGLE_DRIVE_REFRESH_TOKEN?: string;
  GOOGLE_CALENDAR_REFRESH_TOKEN?: string;
  GOOGLE_CONTACTS_REFRESH_TOKEN?: string;
  AERIS_ENV?: string;
  ZERO_COST_ONLY?: string;
  MEDIA_GENERATION_ENABLED?: string;
  WORKERS_AI_MODEL?: string;
  WORKERS_AI_VISION_MODEL?: string;
  WORKERS_AI_EMBED_MODEL?: string;
  WORKERS_AI_IMAGE_MODEL?: string;
  ACCESS_TEAM_DOMAIN?: string;
  ACCESS_AUD?: string;
  ACCESS_OWNER_EMAIL?: string;
  EDGE_ACCESS_CLIENT_ID?: string;
  EDGE_DEVICE_ID?: string;
  EDGE_DEVICE_TOKEN?: string;
};

export type JsonValue = string | number | boolean | null | JsonValue[] | { [key: string]: JsonValue };

export type RouteContext = {
  request: Request;
  env: Env;
  params: Record<string, string>;
  requestId: string;
};
