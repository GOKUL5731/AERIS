import { classifyCommand } from "../runtime/capability_router";
import { compileOpenWorldPlan } from "../runtime/open_world_planner";
import { createCognitiveTask, readWorldState } from "../runtime/cognitive_runtime";
import { readArtificialBrain } from "../runtime/artificial_brain";
import { createTask, getTask, persistTask, updateTaskStatus } from "../runtime/task_service";
import { recordEvent } from "../runtime/event_service";
import { groqProviderStatus, groqChat } from "../providers/groq";
import type { Env, RouteContext } from "../types";
import { authorizeRequest } from "../security/access";
import type { DurableGoal } from "../../../shared/contracts/goal";

type Handler = (ctx: RouteContext) => Promise<Response> | Response;
type EdgeContext = {
  lastTarget?: string;
  lastCommand?: string;
  lastTaskId?: string;
  lastTopic?: string;
  lastMode?: string;
  goal_id?: string;
  updated_at?: string;
};

type EdgePlan = {
  actions: Array<Record<string, unknown>>;
  target?: string;
  usedContext?: boolean;
};

type UserProfile = {
  user_name?: string;
  updated_at?: string;
};

type VisionObservation = {
  summary: string;
  labels: string[];
  counts: Record<string, number>;
  task_id?: string;
  updated_at: string;
};

type ScreenCapture = {
  image?: string;
  width?: number;
  height?: number;
  task_id?: string;
  updated_at: string;
  summary?: string;
};

type MemoryRow = {
  id?: string;
  content?: string;
  memory_type?: string;
  metadata?: string | Record<string, unknown>;
  created_at?: string;
};

type McpTemplate = {
  id: string;
  name: string;
  category: string;
  auth: "oauth" | "api_key" | "token" | "none" | "local";
  status: "AVAILABLE_TEMPLATE";
  description: string;
  tools: string[];
  setup: string;
};

const jsonHeaders = { "Content-Type": "application/json; charset=utf-8" };
const STOP_WORDS = new Set([
  "about", "after", "again", "anything", "because", "before", "being", "could", "every",
  "and", "for", "from", "have", "into", "learn", "like", "make", "more", "that",
  "the", "this", "want", "what", "when", "where", "which", "will", "with", "would",
  "your", "aeris", "remember",
]);

const MCP_FEATURED: McpTemplate[] = [
  { id: "gmail", name: "Gmail", category: "Google", auth: "oauth", status: "AVAILABLE_TEMPLATE", description: "Read, search, draft, label, and organize Gmail messages after Google OAuth.", tools: ["gmail.search", "gmail.read", "gmail.draft", "gmail.labels"], setup: "Connect Google OAuth with Gmail scopes." },
  { id: "google-calendar", name: "Google Calendar", category: "Google", auth: "oauth", status: "AVAILABLE_TEMPLATE", description: "Create events, inspect availability, and manage calendars after OAuth.", tools: ["calendar.list", "calendar.create", "calendar.update", "calendar.freebusy"], setup: "Connect Google OAuth with Calendar scopes." },
  { id: "google-drive", name: "Google Drive", category: "Google", auth: "oauth", status: "AVAILABLE_TEMPLATE", description: "Search files, read docs metadata, and manage Drive resources after OAuth.", tools: ["drive.search", "drive.read", "drive.upload", "drive.share"], setup: "Connect Google OAuth with Drive scopes." },
  { id: "github", name: "GitHub", category: "Developer", auth: "token", status: "AVAILABLE_TEMPLATE", description: "Work with repositories, issues, pull requests, commits, and workflows.", tools: ["github.repo.search", "github.issue.create", "github.pr.review", "github.actions"], setup: "Add GitHub OAuth app or fine-grained token." },
  { id: "slack", name: "Slack", category: "Communication", auth: "oauth", status: "AVAILABLE_TEMPLATE", description: "Search channels, summarize threads, and draft messages after workspace OAuth.", tools: ["slack.search", "slack.thread.read", "slack.message.draft"], setup: "Connect Slack OAuth app." },
  { id: "notion", name: "Notion", category: "Knowledge", auth: "oauth", status: "AVAILABLE_TEMPLATE", description: "Search pages, update databases, and create notes in Notion.", tools: ["notion.search", "notion.page.create", "notion.database.query"], setup: "Connect Notion integration token or OAuth." },
  { id: "linear", name: "Linear", category: "Project Management", auth: "api_key", status: "AVAILABLE_TEMPLATE", description: "Create issues, inspect cycles, and update project status.", tools: ["linear.issue.create", "linear.issue.search", "linear.project.update"], setup: "Add Linear API key." },
  { id: "jira", name: "Jira", category: "Project Management", auth: "api_key", status: "AVAILABLE_TEMPLATE", description: "Search tickets, create issues, and update workflows.", tools: ["jira.issue.search", "jira.issue.create", "jira.transition"], setup: "Add Atlassian site URL and API token." },
  { id: "github-enterprise", name: "GitHub Enterprise", category: "Developer", auth: "token", status: "AVAILABLE_TEMPLATE", description: "GitHub MCP template for self-hosted enterprise domains.", tools: ["github.enterprise.repo", "github.enterprise.pr"], setup: "Add enterprise host and token." },
  { id: "filesystem-local", name: "Local Filesystem", category: "Local", auth: "local", status: "AVAILABLE_TEMPLATE", description: "Read and write approved local workspace files through a local MCP server.", tools: ["file.read", "file.write", "file.search"], setup: "Run local filesystem MCP with a safe allowlist." },
];

const MCP_GROUPS: Record<string, string[]> = {
  Google: ["Google Docs", "Google Sheets", "Google Slides", "Google Tasks", "Google Keep", "Google Photos", "Google Meet", "Google Contacts", "Google Forms", "Google Analytics", "Google Search Console", "Google Ads"],
  Microsoft: ["Outlook Mail", "Outlook Calendar", "OneDrive", "SharePoint", "Microsoft Teams", "Microsoft To Do", "Microsoft Planner", "Excel Online", "Word Online", "PowerPoint Online", "Azure DevOps", "Azure Storage"],
  Developer: ["GitLab", "Bitbucket", "Docker Hub", "NPM", "PyPI", "Vercel", "Netlify", "Render", "Railway", "Cloudflare", "Sentry", "PostHog", "Datadog", "New Relic", "Grafana", "Prometheus", "PagerDuty", "Opsgenie"],
  Database: ["Supabase", "Firebase", "PostgreSQL", "MySQL", "SQLite", "MongoDB", "Redis", "Elasticsearch", "Pinecone", "Weaviate", "Qdrant", "Chroma", "Neo4j", "Airtable"],
  Communication: ["Discord", "Telegram", "WhatsApp Business", "Twilio", "SendGrid", "Mailchimp", "Brevo", "Intercom", "Zendesk", "Freshdesk", "HubSpot", "Salesforce"],
  Productivity: ["Asana", "Trello", "ClickUp", "Monday", "Todoist", "Evernote", "Obsidian", "Coda", "Dropbox Paper", "Confluence", "Miro", "Figma", "Canva"],
  Storage: ["Dropbox", "Box", "S3", "Cloudflare R2", "Backblaze B2", "Wasabi", "DigitalOcean Spaces", "FTP", "SFTP", "WebDAV"],
  AI: ["OpenAI", "Anthropic", "Groq", "Gemini", "Mistral", "Perplexity", "Ollama", "Hugging Face", "Replicate", "Stability AI", "ElevenLabs", "Deepgram"],
  Finance: ["Stripe", "PayPal", "Razorpay", "Plaid", "QuickBooks", "Xero", "Shopify", "WooCommerce", "Square", "Chargebee"],
  Data: ["BigQuery", "Snowflake", "Databricks", "Redshift", "DuckDB", "MotherDuck", "dbt", "Metabase", "Tableau", "Power BI"],
};

function slugify(value: string) {
  return value.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/(^-|-$)/g, "");
}

function mcpTemplates(): McpTemplate[] {
  const generated = Object.entries(MCP_GROUPS).flatMap(([category, names]) => names.map((name) => {
    const id = slugify(name);
    const isLocal = ["SQLite", "DuckDB", "Ollama", "Obsidian"].includes(name);
    const auth: McpTemplate["auth"] = isLocal
      ? "local"
      : ["FTP", "SFTP", "WebDAV", "PostgreSQL", "MySQL", "MongoDB", "Redis", "Elasticsearch"].includes(name)
        ? "api_key"
        : "oauth";
    return {
      id,
      name,
      category,
      auth,
      status: "AVAILABLE_TEMPLATE" as const,
      description: `${name} MCP connector template. Register it, then add the required credentials before tools become live.`,
      tools: [`${id}.search`, `${id}.read`, `${id}.create`, `${id}.update`],
      setup: auth === "local" ? "Run the local MCP server and add its command or URL." : "Add OAuth/API credentials in a secure secret store.",
    };
  }));
  const byId = new Map<string, McpTemplate>();
  for (const template of [...MCP_FEATURED, ...generated]) byId.set(template.id, template);
  return [...byId.values()].sort((a, b) => a.category.localeCompare(b.category) || a.name.localeCompare(b.name));
}

function json(data: unknown, init: ResponseInit = {}) {
  return new Response(JSON.stringify(data, null, 2), {
    ...init,
    headers: { ...jsonHeaders, ...(init.headers ?? {}) },
  });
}

function html(body: string, init: ResponseInit = {}) {
  return new Response(body, {
    ...init,
    headers: { "Content-Type": "text/html; charset=utf-8", ...(init.headers ?? {}) },
  });
}

function sessionStub(env: Env) {
  if (!env.AERIS_SESSION) return null;
  const id = env.AERIS_SESSION.idFromName("primary");
  return env.AERIS_SESSION.get(id);
}

async function sessionFetch(env: Env, path: string, init?: RequestInit) {
  const stub = sessionStub(env);
  if (!stub) return null;
  try {
    return await stub.fetch(new Request(`https://aeris.session${path}`, init));
  } catch (error) {
    return json({
      ok: false,
      status: "FAILED",
      error: "AERIS_SESSION request failed",
      detail: error instanceof Error ? error.message : String(error),
    }, { status: 502 });
  }
}

function now() {
  return new Date().toISOString();
}

function rowLimit(request: Request, fallback = 50, max = 100) {
  const url = new URL(request.url);
  const value = Number(url.searchParams.get("limit") || fallback);
  return Math.max(1, Math.min(max, Number.isFinite(value) ? value : fallback));
}

function keywords(text: string, limit = 8) {
  const seen = new Set<string>();
  return text
    .toLowerCase()
    .replace(/[^a-z0-9+#.\s-]/g, " ")
    .split(/\s+/)
    .map((token) => token.trim())
    .filter((token) => token.length > 2 && !STOP_WORDS.has(token))
    .filter((token) => {
      if (seen.has(token)) return false;
      seen.add(token);
      return true;
    })
    .slice(0, limit);
}

function normalizeMemoryRows(rows: unknown[] = []) {
  return rows.map((row) => {
    const item = row as MemoryRow;
    const rawMetadata = item.metadata;
    let metadata: Record<string, unknown> = {};
    if (typeof rawMetadata === "string" && rawMetadata.trim()) {
      try {
        const parsed = JSON.parse(rawMetadata);
        metadata = parsed && typeof parsed === "object" ? parsed as Record<string, unknown> : {};
      } catch {
        metadata = { raw: rawMetadata };
      }
    } else if (rawMetadata && typeof rawMetadata === "object") {
      metadata = rawMetadata as Record<string, unknown>;
    }
    return {
      ...item,
      metadata,
      timestamp: item.created_at,
      summary: item.content,
      type: item.memory_type || "semantic",
    };
  });
}

function learningDomain(input: string) {
  const direct = input.match(/\b(?:learn|study|teach me|explain|remember|improve(?: my)? memory(?: about)?)\s+(?:about\s+)?([a-z0-9+# ._-]{2,80})/i);
  if (direct?.[1]) {
    return direct[1]
      .replace(/\b(?:and\s+)?remember\s+(?:it|this|that)?\b/gi, "")
      .replace(/\b(?:please|for me)\b/gi, "")
      .replace(/[?.!,]+$/g, "")
      .replace(/\s+/g, " ")
      .trim();
  }
  const tokens = keywords(input, 4);
  return tokens.length ? tokens.join(" ") : "general";
}

function isLearningIntent(input: string) {
  return /\b(learn|study|teach me|explain|remember|memory|improve)\b/i.test(input);
}

function isGreeting(input: string) {
  return /^(hi|hello|hey|yo|good\s+(morning|afternoon|evening))[\s!.]*$/i.test(input.trim());
}

function isQuestion(input: string) {
  return /\?$/.test(input.trim()) || /^(what|why|how|when|where|who|which|can|could|should|is|are|do|does|did)\b/i.test(input.trim());
}

function normalizedInput(input: string) {
  return input
    .toLowerCase()
    .replace(/\bmee+\b/g, "me")
    .replace(/\bnote\s+pad\b/g, "notepad")
    .replace(/\bu\b/g, "you")
    .replace(/\br\b/g, "are")
    .replace(/\s+/g, " ")
    .trim();
}

function edgeContextKey(conversationId: string) {
  return `edge-context:${conversationId || "default"}`;
}

function normalizeCommandText(input: string) {
  return input
    .replace(/\bnote\s+pad\b/gi, "notepad")
    .replace(/\bgoogle\s+and\s+search\b/gi, "google search")
    .replace(/\bopen\s+google\s+and\s+search\b/gi, "open google search")
    .replace(/\s+/g, " ")
    .trim();
}

async function getEdgeContext(env: Env, conversationId: string): Promise<EdgeContext> {
  if (!env.CACHE) return {};
  const raw = await env.CACHE.get(edgeContextKey(conversationId));
  if (!raw) return {};
  try {
    return JSON.parse(raw) as EdgeContext;
  } catch {
    return {};
  }
}

async function saveEdgeContext(env: Env, conversationId: string, context: EdgeContext) {
  if (!env.CACHE) return;
  await env.CACHE.put(edgeContextKey(conversationId), JSON.stringify(context), {
    expirationTtl: 60 * 60 * 6,
  });
}

function userProfileKey(conversationId: string) {
  return `user-profile:${conversationId || "default"}`;
}

async function getUserProfile(env: Env, conversationId: string): Promise<UserProfile> {
  if (!env.CACHE) return {};
  const raw = await env.CACHE.get(userProfileKey(conversationId));
  if (!raw) return {};
  try {
    return JSON.parse(raw) as UserProfile;
  } catch {
    return {};
  }
}

async function saveUserProfile(env: Env, conversationId: string, profile: UserProfile) {
  if (!env.CACHE) return;
  await env.CACHE.put(userProfileKey(conversationId), JSON.stringify(profile), {
    expirationTtl: 60 * 60 * 24 * 365,
  });
}

function cleanProfileName(value: string) {
  return value
    .replace(/\b(?:please|from now on|now|ok|okay)\b/gi, "")
    .replace(/[?.!,]+$/g, "")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, 40);
}

function parseUserNameUpdate(input: string) {
  const patterns = [
    /\b(?:change|set|update)\s+my\s+name\s+(?:as|to)\s+([a-z0-9 _.-]{2,40})\b/i,
    /\b(?:my\s+name\s+is|call\s+me|remember\s+my\s+name\s+as)\s+([a-z0-9 _.-]{2,40})\b/i,
  ];
  for (const pattern of patterns) {
    const match = input.match(pattern);
    if (match?.[1]) {
      const name = cleanProfileName(match[1]);
      if (name) return name;
    }
  }
  return null;
}

function isUserNameQuestion(input: string) {
  const normalized = normalizedInput(input);
  return /\b(what\s+is\s+my\s+name|who\s+am\s+i|do\s+you\s+know\s+my\s+name|my\s+name\??)\b/i.test(normalized);
}

function visionObservationKey() {
  return "vision:last-observation";
}

function screenCaptureKey() {
  return "screen:last-capture";
}

function conversationContextKey(conversationId: string) {
  return `conversation-context:${conversationId || "default"}`;
}

async function getConversationContext(env: Env, conversationId: string): Promise<EdgeContext> {
  if (!env.CACHE) return {};
  const raw = await env.CACHE.get(conversationContextKey(conversationId));
  if (!raw) return {};
  try {
    return JSON.parse(raw) as EdgeContext;
  } catch {
    return {};
  }
}

async function saveConversationContext(env: Env, conversationId: string, context: EdgeContext) {
  if (!env.CACHE) return;
  await env.CACHE.put(conversationContextKey(conversationId), JSON.stringify(context), {
    expirationTtl: 60 * 60 * 12,
  });
}

async function getLastVisionObservation(env: Env): Promise<VisionObservation | null> {
  if (!env.CACHE) return null;
  const raw = await env.CACHE.get(visionObservationKey());
  if (!raw) return null;
  try {
    return JSON.parse(raw) as VisionObservation;
  } catch {
    return null;
  }
}

async function saveVisionObservation(env: Env, observation: VisionObservation) {
  if (!env.CACHE) return;
  await env.CACHE.put(visionObservationKey(), JSON.stringify(observation), {
    expirationTtl: 60 * 60 * 6,
  });
}

async function getLastScreenCapture(env: Env): Promise<ScreenCapture | null> {
  if (!env.CACHE) return null;
  const raw = await env.CACHE.get(screenCaptureKey());
  if (!raw) return null;
  try {
    return JSON.parse(raw) as ScreenCapture;
  } catch {
    return null;
  }
}

async function saveScreenCapture(env: Env, capture: ScreenCapture) {
  if (!env.CACHE) return;
  await env.CACHE.put(screenCaptureKey(), JSON.stringify(capture), {
    expirationTtl: 60 * 60 * 2,
  });
}

function isIdentityQuestion(input: string) {
  const normalized = normalizedInput(input);
  return /\b(what\s+is\s+your\s+name|who\s+are\s+you|what\s+are\s+you\s+called|your\s+name\??)\b/i.test(normalized);
}

function isNameCorrection(input: string) {
  const normalized = normalizedInput(input);
  return /\b(your\s+name\s+is|you\s+are\s+called|call\s+yourself)\s+aeris\b/i.test(normalized);
}

function isVisionQuestion(input: string) {
  const normalized = normalizedInput(input);
  return (
    /\b(can|could|do|are)\s+you\s+(see|seeing|watch|watching|view|viewing)\s+(me|my\s+screen|screen|camera|webcam)\b/i.test(normalized)
    || /\b(see|watch|view)\s+(me|my\s+screen|screen|camera|webcam)\b/i.test(normalized)
  );
}

function isCameraAnswerQuestion(input: string) {
  const normalized = normalizedInput(input);
  return (
    /\b(what|tell|describe|answer)\b.*\b(see|seeing|camera|webcam|visible|in\s+front)\b/i.test(normalized)
    || /\bwhat\s+do\s+you\s+see\b/i.test(normalized)
    || /\bsee\s+and\s+tell\b/i.test(normalized)
    || /\banswer\s+by\s+(?:the\s+)?(?:opened\s+)?camera\b/i.test(normalized)
  );
}

function isScreenShareQuestion(input: string) {
  const normalized = normalizedInput(input);
  return /\b(screenshot|screen\s*shot|capture\s+(?:my\s+)?screen|share\s+(?:my\s+)?screen|show\s+(?:my\s+)?screen|view\s+(?:my\s+)?screen|mobile\s+browser)\b/i.test(normalized);
}

function powerAction(input: string) {
  const normalized = normalizedInput(input);
  if (/\b(shutdown|shut\s*down|power\s*off|turn\s*off)\b/i.test(normalized)) return "shutdown";
  if (/\b(restart|reboot)\b/i.test(normalized)) return "restart";
  if (/\bsleep\b/i.test(normalized)) return "sleep";
  if (/\bhibernate|hybernate\b/i.test(normalized)) return "hibernate";
  if (/\b(log\s*out|sign\s*out)\b/i.test(normalized)) return "logoff";
  return "";
}

function hasPowerConfirmation(input: string) {
  return /\b(confirm|yes\s+confirm|execute\s+now|do\s+it\s+now)\b/i.test(normalizedInput(input));
}

function requestedTopic(input: string) {
  const patterns = [
    /\b(?:talk|write|tell me|explain|describe|give me)\s+(?:about\s+)?(.+)/i,
    /\bwhat\s+is\s+(.+)/i,
    /\bwho\s+is\s+(.+)/i,
  ];
  for (const pattern of patterns) {
    const match = input.match(pattern);
    if (match?.[1]) {
      return match[1]
        .replace(/\b(?:please|for me|in detail|briefly)\b/gi, "")
        .replace(/[?.!,]+$/g, "")
        .replace(/\s+/g, " ")
        .trim();
    }
  }
  const tokens = keywords(input, 5);
  return tokens.join(" ") || "something useful";
}

function isContinuationOnly(input: string) {
  const normalized = normalizedInput(input);
  return (
    /^(continue|go on|next|do it|do that|same|again|more|yes|ok|okay|and then|after that)\b/i.test(normalized)
    || /\b(it|that|this|same thing|previous|last one|current task|opened app)\b/i.test(normalized)
  );
}

function contextualInput(input: string, context: EdgeContext = {}) {
  if (!context.lastTopic || !isContinuationOnly(input)) return input;
  return `${input}\n\nContext from previous user command: ${context.lastTopic}. Continue that topic/task instead of treating this as a new unrelated request.`;
}

function isMediaGenerationIntent(input: string) {
  return /\b(generate|create|make)\b.*\b(image|picture|photo|art|video|clip|movie)\b|\b(image|video)\s+generation\b/i.test(normalizedInput(input));
}

function mediaKind(input: string) {
  return /\b(video|clip|movie)\b/i.test(input) ? "video" : "image";
}

function mediaPrompt(input: string) {
  return input
    .replace(/\b(generate|create|make)\b/gi, "")
    .replace(/\b(an?|the)?\s*(image|picture|photo|art|video|clip|movie)\s*(of|about|for)?\b/gi, "")
    .replace(/\s+/g, " ")
    .trim() || "a clean futuristic AERIS assistant concept";
}

function escapeSvgText(value: string) {
  return value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function zeroCostSvgRender(prompt: string) {
  const title = escapeSvgText(prompt.slice(0, 92));
  const words = keywords(prompt, 8);
  const chips = words.length ? words : ["aeris", "concept", "render"];
  const chipMarkup = chips.slice(0, 6).map((word, index) => {
    const x = 110 + (index % 3) * 255;
    const y = 620 + Math.floor(index / 3) * 54;
    return `<g><rect x="${x}" y="${y}" width="210" height="34" rx="8" fill="#122731" stroke="#51f2e7" opacity="0.78"/><text x="${x + 16}" y="${y + 23}" fill="#bcfff8" font-family="JetBrains Mono, monospace" font-size="15">${escapeSvgText(word.toUpperCase())}</text></g>`;
  }).join("");
  return `<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="768" viewBox="0 0 1024 768">
  <defs>
    <linearGradient id="bg" x1="0" x2="1" y1="0" y2="1"><stop stop-color="#071018"/><stop offset="0.48" stop-color="#0d1f2a"/><stop offset="1" stop-color="#142a32"/></linearGradient>
    <radialGradient id="core" cx="50%" cy="42%" r="44%"><stop stop-color="#8cfbf3" stop-opacity="0.95"/><stop offset="0.34" stop-color="#36d7ce" stop-opacity="0.55"/><stop offset="1" stop-color="#071018" stop-opacity="0"/></radialGradient>
    <filter id="glow"><feGaussianBlur stdDeviation="7" result="blur"/><feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
  </defs>
  <rect width="1024" height="768" fill="url(#bg)"/>
  <path d="M80 132h864M80 516h864M136 84v600M888 84v600" stroke="#254b55" stroke-width="1" opacity="0.55"/>
  <circle cx="512" cy="330" r="230" fill="url(#core)" filter="url(#glow)"/>
  <circle cx="512" cy="330" r="122" fill="none" stroke="#b8fff8" stroke-width="2" opacity="0.85"/>
  <circle cx="512" cy="330" r="78" fill="#071018" stroke="#51f2e7" stroke-width="3"/>
  <path d="M512 214v-76M512 446v76M396 330h-76M704 330h-76M430 248l-54-54M594 412l54 54M594 248l54-54M430 412l-54 54" stroke="#8cfbf3" stroke-width="3" stroke-linecap="round" opacity="0.82"/>
  <text x="80" y="88" fill="#8cfbf3" font-family="JetBrains Mono, monospace" font-size="15" letter-spacing="4">AERIS ZERO-COST CONCEPT RENDER</text>
  <text x="80" y="570" fill="#eefcff" font-family="Space Grotesk, Arial, sans-serif" font-size="32" font-weight="700">${title}</text>
  ${chipMarkup}
  <text x="80" y="720" fill="#86aeb7" font-family="JetBrains Mono, monospace" font-size="13">Generated locally by the Worker as SVG. No paid image model was called.</text>
</svg>`;
}

function base64FromText(value: string) {
  const bytes = new TextEncoder().encode(value);
  let binary = "";
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary);
}

async function generateMediaResponse(env: Env, input: string) {
  const kind = mediaKind(input);
  const prompt = mediaPrompt(input);
  const zeroCost = env.ZERO_COST_ONLY !== "false" && env.MEDIA_GENERATION_ENABLED !== "true";
  if (kind === "video") {
    return {
      ok: false,
      status: zeroCost ? "BLOCKED_BY_ZERO_COST_MODE" : "NEEDS_VIDEO_PROVIDER",
      kind,
      prompt,
      message: zeroCost
        ? "Video generation is not run because AERIS is in zero-cost mode. Enable a paid video provider before generating clips."
        : "Video generation needs a configured video model/provider and storage pipeline before I can return real video.",
    };
  }
  if (zeroCost) {
    const svg = zeroCostSvgRender(prompt);
    return {
      ok: true,
      status: "READY_ZERO_COST_RENDER",
      kind,
      prompt,
      model: "aeris-zero-cost-svg-renderer",
      image: base64FromText(svg),
      mime_type: "image/svg+xml",
      message: "Generated a real zero-cost SVG concept render. Workers AI image generation remains disabled until MEDIA_GENERATION_ENABLED is true.",
    };
  }
  if (!env.AI) {
    return {
      ok: false,
      status: "UNCONFIGURED",
      kind,
      prompt,
      message: "Workers AI binding is not configured, so I cannot generate a real image yet.",
    };
  }
  try {
    const imageModel = env.WORKERS_AI_IMAGE_MODEL || "@cf/black-forest-labs/flux-1-schnell";
    const result = await env.AI.run(imageModel as Parameters<Ai["run"]>[0], { prompt }) as unknown;
    if (result instanceof ReadableStream) {
      const response = new Response(result);
      const buffer = await response.arrayBuffer();
      const bytes = Array.from(new Uint8Array(buffer));
      let binary = "";
      for (const byte of bytes) binary += String.fromCharCode(byte);
      return {
        ok: true,
        status: "READY",
        kind,
        prompt,
        model: imageModel,
        image: btoa(binary),
        mime_type: "image/png",
        message: "Generated a real image with Workers AI.",
      };
    }
    return {
      ok: true,
      status: "READY",
      kind,
      prompt,
      model: imageModel,
      result,
      message: "Workers AI returned an image-generation result.",
    };
  } catch (error) {
    return {
      ok: false,
      status: "FAILED",
      kind,
      prompt,
      message: error instanceof Error ? error.message : String(error),
    };
  }
}

function deterministicLearningAnswer(input: string, memories: Array<{ content?: string }> = []) {
  const domain = learningDomain(input);
  const recalled = memories
    .map((item) => item.content)
    .filter(Boolean)
    .slice(0, 3);
  const memoryLine = recalled.length
    ? `I found related memory: ${recalled.join(" | ")}`
    : "I do not have much prior memory on this yet, so I am starting a fresh learning track.";
  return [
    `I studied your request about ${domain} and saved it to AERIS memory.`,
    memoryLine,
    `Learning track: 1) basics and vocabulary, 2) practical examples, 3) mistakes to avoid, 4) follow-up questions from you, 5) memory updates after each answer.`,
    `Ask me anything about ${domain}; I will use stored conversation memory first, then improve the knowledge graph with new facts from the exchange.`,
  ].join("\n\n");
}

function genericDetailedAnswer(topic: string, input: string) {
  const cleanTopic = topic || requestedTopic(input) || "that";
  return [
    `Here’s a useful way to think about ${cleanTopic}.`,
    "",
    `${cleanTopic} is the main thing you’re asking about, so I’ll break it down into the idea, how it works, and what you can do next.`,
    "",
    `1. What it means: ${cleanTopic} is a topic or task that can be understood better by separating the basic concept from the practical action you want.`,
    `2. How to approach it: start with the goal, identify the important parts, then test one small step instead of trying everything at once.`,
    `3. Example: if you ask about a programming topic, I can explain the concept, show code, point out common mistakes, and then continue with exercises or write it into Notepad if you ask.`,
    "",
    "If you want, I can continue with a deeper explanation, a step-by-step guide, an example, or code.",
  ].join("\n");
}

function deterministicKnowledgeAnswer(
  input: string,
  memories: Array<{ content?: string }> = [],
  profile: UserProfile = {},
  lastVision: VisionObservation | null = null,
) {
  const topic = requestedTopic(input);
  const normalized = topic.toLowerCase();
  const memoryHint = "";

  if (isGreeting(input)) {
    return [
      "Hey! I’m here and ready.",
      "",
      "You can talk to me like a normal AI assistant: ask a question, tell me to explain something, ask me to continue the previous task, or give me a Windows command like “open Gmail” or “write this in Notepad.”",
      "",
      "I’ll try to understand the intent first, then either answer with useful detail or perform the computer action through the Windows connector.",
    ].join("\n");
  }

  if (isNameCorrection(input)) {
    return "Got it — my name is AERIS. I saved that preference so future replies use the correct identity.";
  }

  if (isUserNameQuestion(input)) {
    return profile.user_name
      ? `Your name is ${profile.user_name}.`
      : "I do not know your name yet. Tell me “my name is ...” or “change my name to ...” and I will remember it.";
  }

  if (isIdentityQuestion(input)) {
    return [
      "I’m AERIS — your cloud-connected desktop assistant.",
      "",
      "I can answer questions, remember useful context, help you study topics, create workflows, and control your Windows PC when the Edge connector is running.",
      "",
      "Think of me as a chat assistant plus a computer-control layer: I can explain things like an AI model, then take actions like opening apps, typing, searching, or managing windows when you ask.",
    ].join("\n");
  }

  if (isCameraAnswerQuestion(input) && lastVision) {
    return `${lastVision.summary} I saved this camera observation at ${lastVision.updated_at}.`;
  }

  if (isVisionQuestion(input)) {
    return "I can help with vision, but I need the Windows Edge connector and camera/vision module online first. Once they’re connected, ask me things like “what do you see?” and I’ll answer from the camera.";
  }

  if (/^talk about something$/i.test(input.trim()) || /^something$/i.test(input.trim())) {
    return "Sure. Let’s talk about Python: it is a beginner-friendly programming language used for automation, web apps, data science, AI, and scripting. A good way to learn it is to start with variables, loops, functions, lists, dictionaries, then build small projects like a calculator, file organizer, or chatbot.";
  }

  if (/\bpython\b/i.test(topic) || /\bpython\b/i.test(input)) {
    return [
      "Python is a high-level programming language designed to be readable and practical.",
      "You can use it for automation, backend APIs, AI tools, data analysis, web scraping, desktop scripts, and many everyday computer tasks.",
      "Core ideas to learn first: variables, data types, conditions, loops, functions, lists, dictionaries, files, exceptions, modules, classes, and virtual environments.",
      "A simple learning path is: write small scripts, solve small problems, then build real projects like a notes app, task automator, or API server.",
    ].join("\n") + memoryHint;
  }

  if (isQuestion(input)) {
    return genericDetailedAnswer(topic, input) + memoryHint;
  }

  return [
    `I understand this as a request about ${topic}.`,
    "",
    "I’ll keep it in the current conversation context, so you can continue naturally with follow-ups like “continue”, “make it shorter”, “give example code”, or “do that in Notepad.”",
    "",
    "If you meant this as a PC command, say the target app or action clearly — for example, “open Chrome and search Python tutorials” or “open Notepad and write about Python.”",
  ].join("\n") + memoryHint;
}

function textForWriting(input: string) {
  const literal = input.match(/\b(?:write|type)\s+(.+)$/i)?.[1]?.trim();
  if (literal && !/^(?:about|a\s+(?:program|script)|(?:python|javascript)\s+(?:code|program|script))\b/i.test(literal)) {
    return literal.replace(/^["']([\s\S]*)["']$/, "$1");
  }
  const topic = requestedTopic(input.replace(/\b(open|launch|start)\s+[a-z0-9 ._-]+/i, ""));
  if (/\bpython\b/i.test(input) && /\b(code|program|script)\b/i.test(input) && /\b(add|join|concat|combine)\b/i.test(input) && /\bstring(s)?\b/i.test(input)) {
    return [
      "# Python code to add two strings",
      "",
      "first_string = \"Hello\"",
      "second_string = \"World\"",
      "",
      "# Add / concatenate the strings with a space between them",
      "result = first_string + \" \" + second_string",
      "",
      "print(result)",
      "",
      "# Output: Hello World",
    ].join("\n");
  }
  if (/\bpython\b/i.test(input) && /\b(code|program|script)\b/i.test(input)) {
    return [
      "# Python example",
      "",
      "def main():",
      "    message = \"Hello from Python\"",
      "    print(message)",
      "",
      "if __name__ == \"__main__\":",
      "    main()",
    ].join("\n");
  }
  if (/\bpython\b/i.test(topic) || /\bpython\b/i.test(input)) {
    return "Python is a powerful and easy-to-read programming language. It is used for automation, web development, artificial intelligence, data analysis, and building useful tools. Beginners like Python because its syntax is simple and close to English.";
  }
  return `Notes about ${topic}: start with the main idea, write the key points, add one example, then summarize what matters most.`;
}

function plainTextFromHtml(value: string) {
  return value
    .replace(/<script[\s\S]*?<\/script>/gi, " ")
    .replace(/<style[\s\S]*?<\/style>/gi, " ")
    .replace(/<[^>]+>/g, " ")
    .replace(/&nbsp;/g, " ")
    .replace(/&amp;/g, "&")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, "\"")
    .replace(/&#39;/g, "'")
    .replace(/\s+/g, " ")
    .trim();
}

async function fetchInternetLearningSource(topic: string, sourceUrl = "") {
  if (sourceUrl) {
    const url = new URL(sourceUrl);
    const host = url.hostname.toLowerCase();
    if (url.protocol !== "https:" || host === "localhost" || host.endsWith(".local") ||
        /^\d+\.\d+\.\d+\.\d+$/.test(host) || host.includes(":")) {
      throw new Error("Use a public HTTPS source URL.");
    }
    const response = await fetch(url.toString(), {
      signal: AbortSignal.timeout(10000),
      redirect: "error",
      headers: {
        "User-Agent": "AERIS-LearningBot/1.0 (+https://aeris-cloud.aeris-cloud.workers.dev)",
        "Accept": "text/html,text/plain,application/json",
      },
    });
    if (!response.ok) throw new Error(`Source fetch failed: HTTP ${response.status}`);
    const contentType = response.headers.get("content-type") || "";
    if (!/(text\/html|text\/plain|application\/json)/i.test(contentType)) {
      throw new Error("Source must be HTML, plain text, or JSON.");
    }
    const contentLength = Number(response.headers.get("content-length") || 0);
    if (contentLength > 250_000) throw new Error("Source is too large to learn safely.");
    const raw = await response.text();
    if (raw.length > 250_000) throw new Error("Source is too large to learn safely.");
    const text = contentType.includes("application/json")
      ? JSON.stringify(JSON.parse(raw), null, 2)
      : plainTextFromHtml(raw);
    return {
      title: url.hostname,
      url: url.toString(),
      text: text.slice(0, 12000),
      source: "url",
    };
  }

  const cleanTopic = topic.trim() || "artificial intelligence";
  const wikiUrl = `https://en.wikipedia.org/api/rest_v1/page/summary/${encodeURIComponent(cleanTopic)}`;
  try {
    const response = await fetch(wikiUrl, { signal: AbortSignal.timeout(8000), headers: { "Accept": "application/json" } });
    if (response.ok) {
      const payload = await response.json() as Record<string, unknown>;
      const title = String(payload.title || cleanTopic);
      const extract = String(payload.extract || "");
      if (extract) {
        return {
          title,
          url: String(payload.content_urls && typeof payload.content_urls === "object"
            ? ((payload.content_urls as Record<string, Record<string, string>>).desktop?.page || wikiUrl)
            : wikiUrl),
          text: extract,
          source: "wikipedia_summary",
        };
      }
    }
  } catch { /* Continue with other public sources. */ }

  const searchUrl = new URL("https://en.wikipedia.org/w/api.php");
  searchUrl.search = new URLSearchParams({
    action: "query", generator: "search", gsrsearch: cleanTopic, gsrlimit: "1",
    prop: "extracts", exintro: "1", explaintext: "1", format: "json",
  }).toString();
  try {
    const response = await fetch(searchUrl, { signal: AbortSignal.timeout(8000), headers: { "Accept": "application/json" } });
    if (response.ok) {
      const payload = await response.json() as { query?: { pages?: Record<string, { title?: string; extract?: string }> } };
      const page = Object.values(payload.query?.pages || {})[0];
      if (page?.extract?.trim()) {
        return {
          title: page.title || cleanTopic,
          url: `https://en.wikipedia.org/wiki/${encodeURIComponent((page.title || cleanTopic).replace(/ /g, "_"))}`,
          text: page.extract,
          source: "wikipedia_search",
        };
      }
    }
  } catch { /* Continue with the final source. */ }

  try {
    const duckUrl = `https://api.duckduckgo.com/?q=${encodeURIComponent(cleanTopic)}&format=json&no_html=1&skip_disambig=1`;
    const duck = await fetch(duckUrl, { signal: AbortSignal.timeout(8000), headers: { "Accept": "application/json" } });
    if (duck.ok) {
      const payload = await duck.json() as Record<string, unknown>;
      const abstract = String(payload.AbstractText || payload.Heading || "");
      if (abstract) return {
        title: String(payload.Heading || cleanTopic),
        url: String(payload.AbstractURL || duckUrl),
        text: abstract,
        source: "duckduckgo_instant_answer",
      };
    }
  } catch { /* Report a useful failure after all sources are tried. */ }
  throw new Error("No sourced summary was available. Try a specific public HTTPS article URL.");
}

function buildLearnedSummary(topic: string, source: { title: string; text: string; url: string; source: string }) {
  const sentences = source.text
    .split(/(?<=[.!?])\s+/)
    .map((sentence) => sentence.trim())
    .filter(Boolean)
    .slice(0, 5);
  const concepts = keywords(`${topic} ${source.title} ${source.text}`, 12);
  return {
    summary: sentences.join(" ").slice(0, 1800) || source.text.slice(0, 1800),
    concepts,
    source_title: source.title,
    source_url: source.url,
    source_type: source.source,
  };
}

function edgeTarget(input: string) {
  if (/\ball\s+windows?\b/i.test(input) || /\ball\s+window\b/i.test(input)) return "all_windows";
  const known = input.match(/\b(notepad|calculator|calc|chrome|edge|explorer|vscode)\b/i);
  if (known?.[1]) return known[1].toLowerCase();
  const appMatch = input.match(/\b(?:open|launch|start|focus|click|move(?: my)? pointer to|manage)\s+(?:the\s+)?([a-z0-9 ._-]+)/i);
  let target = appMatch?.[1]?.trim() || "";
  target = target
    .replace(/^(and|then)\s+/i, "")
    .replace(/\s+(and|then|by|with|using|will)\s+.*$/i, "")
    .replace(/\b(app|application|window|tab|in\s+chrome|in\s+edge|browser)\b/gi, "")
    .trim();
  if (/^(the|current|same)?\s*$/i.test(target) || /\b(action|process|task)\b/i.test(target)) return "";
  return target;
}

function shouldContinuePreviousTarget(input: string) {
  const normalized = normalizedInput(input);
  return (
    /\b(it|that|there|same\s+(app|window)|current\s+(app|window)|opened\s+(app|window))\b/i.test(normalized)
    || /^(write|type|click|focus|maximize|minimize|restore|close|manage|press)\b/i.test(normalized)
    || /\b(write|type)\s+(about\s+)?[a-z0-9+# ._-]+$/i.test(normalized)
  );
}

function contextAwareEdgeTarget(input: string, context: EdgeContext = {}) {
  const explicitTarget = edgeTarget(input);
  if (explicitTarget) return { target: explicitTarget, usedContext: false };
  if (shouldContinuePreviousTarget(input) && context.lastTarget) {
    return { target: context.lastTarget, usedContext: true };
  }
  return { target: "", usedContext: false };
}

async function askWorkersAi(env: Env, input: string, memories: Array<{ content?: string }> = [], conversationId?: string) {
  if (!env.AI && !env.GROQ_API_KEY) return null;
  try {
    const history = env.DB && conversationId ? await env.DB.prepare(
      "SELECT role, content FROM messages WHERE conversation_id = ?1 ORDER BY created_at DESC, rowid DESC LIMIT 12",
    ).bind(conversationId).all<{ role: string; content: string }>() : null;
    const turns = (history?.results || []).reverse()
      .filter(turn => turn.role === "user" || turn.role === "assistant")
      .map(turn => ({ role: turn.role, content: turn.content.slice(0, 4000) }));
    // The current user message has already been persisted by chat().
    if (turns.at(-1)?.role === "user") turns.pop();
    const memoryContext = memories
      .map((item) => item.content)
      .filter(Boolean)
      .slice(0, 3)
      .join("\n");
    const messages = [
        {
          role: "system",
          content: "You are AERIS, a warm and practical AI assistant with desktop-control abilities. Understand the user's intent before answering. Reply like a capable conversational AI: give useful detail, structure, examples, and next steps when the user asks a question or asks to learn something. For PC commands, explain what you understood and what action you will take in plain language. Do not expose internal statuses like ACCEPTED, EXECUTING, task IDs, routing, providers, or verification unless the user asks for diagnostics. Avoid one-line replies unless the user asks for a short answer.",
        },
        ...(memoryContext ? [{ role: "system", content: `Relevant saved memory:\n${memoryContext}` }] : []),
        ...turns,
        { role: "user", content: input },
      ];
    const groqReply = await groqChat(env, messages);
    if (groqReply) return groqReply;
    if (!env.AI) return null;
    const model = env.WORKERS_AI_MODEL || "@cf/zai-org/glm-4.7-flash";
    const result = await env.AI.run(model as Parameters<Ai["run"]>[0], {
      messages,
      max_tokens: 800,
    }) as { response?: string; result?: { response?: string } };
    return String(result?.response || result?.result?.response || "").trim() || null;
  } catch {
    return null;
  }
}

async function saveMessage(env: Env, conversationId: string, role: string, content: string, provider = "aeris-cloud", model = "deterministic-memory") {
  if (!env.DB || !content.trim()) return;
  const timestamp = now();
  await env.DB.prepare(
    `INSERT OR IGNORE INTO conversations (id, title, created_at, updated_at)
     VALUES (?1, ?2, ?3, ?4)`,
  ).bind(conversationId, "AERIS Dialog", timestamp, timestamp).run();
  await env.DB.prepare(
    "UPDATE conversations SET updated_at = ?1 WHERE id = ?2",
  ).bind(timestamp, conversationId).run();
  await env.DB.prepare(
    `INSERT INTO messages (id, conversation_id, role, content, provider, model, created_at)
     VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)`,
  ).bind(`msg_${crypto.randomUUID()}`, conversationId, role, content, provider, model, timestamp).run();
}

async function addMemory(env: Env, content: string, memoryType = "semantic", metadata: Record<string, unknown> = {}) {
  if (!env.DB || !content.trim()) return null;
  const id = `mem_${crypto.randomUUID()}`;
  await env.DB.prepare(
    `INSERT INTO memories (id, content, memory_type, metadata, created_at)
     VALUES (?1, ?2, ?3, ?4, ?5)`,
  ).bind(id, content.trim(), memoryType, JSON.stringify(metadata), now()).run();
  return id;
}

async function addKnowledgeConcepts(env: Env, domain: string, concepts: string[], source: string, metadata: Record<string, unknown> = {}) {
  if (!env.DB) return [];
  const created: string[] = [];
  for (const concept of concepts) {
    const clean = concept.trim().slice(0, 90);
    if (!clean) continue;
    const id = `concept_${clean.replace(/[^a-z0-9]+/gi, "_").toLowerCase()}`;
    await env.DB.prepare(
      `INSERT OR IGNORE INTO knowledge_nodes (id, label, node_type, metadata)
       VALUES (?1, ?2, ?3, ?4)`,
    ).bind(id, clean, "concept", JSON.stringify({ domain, source, ...metadata })).run();
    created.push(clean);
  }
  return created;
}

async function searchMemories(env: Env, query: string, limit = 5) {
  if (!env.DB || !query.trim()) return [];
  const tokens = keywords(query, 6);
  if (!tokens.length) return [];
  const clauses = tokens.map((_, index) => `LOWER(content) LIKE ?${index + 1}`).join(" OR ");
  const bindings = tokens.map((token) => `%${token}%`);
  const rows = await env.DB.prepare(
    `SELECT id, content, memory_type, metadata, created_at FROM memories
     WHERE ${clauses}
     ORDER BY created_at DESC
     LIMIT ${Math.max(1, Math.min(20, limit))}`,
  ).bind(...bindings).all();
  return rows.results ?? [];
}

async function learnFromTurn(env: Env, input: string, conversationId: string, taskId: string) {
  if (!env.DB) return { memories: [], learning_session_id: null, concepts: [] };
  const domain = learningDomain(input);
  const related = await searchMemories(env, input, 5);
  const concepts = keywords(`${domain} ${input}`, 10);
  await addMemory(env, `Working context: ${input}`, "working", { conversationId, taskId, domain, source: "chat", volatile: true });
  await addMemory(env, `User asked: ${input}`, "conversation", { conversationId, taskId, domain, source: "chat" });
  let sessionId: string | null = null;
  if (isLearningIntent(input)) {
    sessionId = `learn_${crypto.randomUUID()}`;
    await env.DB.prepare(
      `INSERT INTO learning_sessions (id, domain, goal, status, result, created_at, updated_at)
       VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)`,
    ).bind(
      sessionId,
      domain,
      input,
      "ACTIVE",
      JSON.stringify({ related_memory_count: related.length, concepts }),
      now(),
      now(),
    ).run();
    await addMemory(env, `Learning focus: ${domain}. Goal: ${input}`, "learning", { conversationId, taskId, sessionId, concepts });
    await addMemory(env, `Semantic memory: ${domain} relates to ${concepts.join(", ")}.`, "semantic", { conversationId, taskId, sessionId, domain, source: "learning" });
    await addMemory(env, `Procedure for learning ${domain}: gather source data, extract concepts, store semantic memory, ask follow-up questions, and update neural policy after verification.`, "procedural", { conversationId, taskId, sessionId, domain, source: "learning" });
    await addKnowledgeConcepts(env, domain, concepts, "learning", { sessionId });
  }
  return { memories: related, learning_session_id: sessionId, concepts };
}

async function health(ctx: RouteContext) {
  let d1 = "unconfigured";
  if (ctx.env.DB) {
    try {
      await ctx.env.DB.prepare("SELECT 1").first();
      d1 = "ready";
    } catch {
      d1 = "degraded";
    }
  }
  const providers = groqProviderStatus(ctx.env);
  const devicesResponse = await sessionFetch(ctx.env, "/edge/devices");
  const devices = devicesResponse ? await devicesResponse.json() as { online?: boolean } : { online: false };
  return json({
    status: d1 === "degraded" ? "degraded" : "ready",
    worker: "ready",
    d1,
    durable_objects: ctx.env.AERIS_SESSION ? "ready" : "unconfigured",
    workflows: ctx.env.AERIS_WORKFLOW ? "ready" : "unconfigured",
    queue: ctx.env.AERIS_JOBS ? "ready" : "unconfigured",
    kv: ctx.env.CACHE ? "ready" : "unconfigured",
    groq: providers.health.toLowerCase(),
    windows_edge: devices.online ? "online" : "offline",
    version: "0.1.0",
  });
}

async function identity(ctx: RouteContext) {
  return json({
    instance_id: "aeris-cloud-primary",
    backend_version: "0.1.0",
    pid: 0,
    started_at: null,
    git_commit: "unknown",
    environment: "cloud",
    request_id: ctx.requestId,
  });
}

async function runtimeState(ctx: RouteContext) {
  return json({
    status: "READY",
    loop: [
      "PERCEIVE",
      "UNDERSTAND",
      "RECALL",
      "DEFINE_GOAL",
      "READ_WORLD_STATE",
      "IDENTIFY_CAPABILITIES",
      "PLAN",
      "SIMULATE",
      "DECIDE",
      "PERMISSION_CHECK",
      "COMPILE_ACTIONS",
      "EXECUTE",
      "OBSERVE",
      "VERIFY",
      "LEARN",
    ],
    world: await readWorldState(ctx.env),
  });
}

async function brainStatus(ctx: RouteContext) {
  return json(await readArtificialBrain(ctx.env));
}

async function neuralStatus(ctx: RouteContext) {
  const brain = await readArtificialBrain(ctx.env);
  return json({
    ok: true,
    status: "PARTIAL",
    version: brain.self_model.version,
    modules: brain.learning.neural_modules,
    continuous_application_mode: {
      status: "PARTIAL",
      features: [
        "active app/session carryover",
        "screen observation between actions",
        "Chrome account-selection continuation",
        "Canva browser-workspace planning",
        "coding-agent workspace fallback",
        "alternate recovery after failed action",
      ],
    },
    safety: {
      deterministic_supervisor: true,
      protected_actions_require_confirmation: true,
      mouse_and_keyboard_require_windows_edge_connector: true,
    },
    world: brain.world_model,
    request_id: ctx.requestId,
  });
}

async function brainEvents(ctx: RouteContext) {
  if (!ctx.env.DB) return json({ events: [], status: "UNCONFIGURED", reason: "D1 binding is unavailable" }, { status: 503 });
  const url = new URL(ctx.request.url);
  const after = url.searchParams.get("after") || "";
  const [afterTime, afterId = ""] = after.split("|", 2);
  const limit = Math.max(1, Math.min(100, Number(url.searchParams.get("limit") || 60)));
  const query = after
    ? ctx.env.DB.prepare("SELECT id, topic, task_id, source, payload, created_at FROM events WHERE created_at > ?1 OR (created_at = ?1 AND id > ?2) ORDER BY created_at ASC, id ASC LIMIT ?3").bind(afterTime, afterId, limit)
    : ctx.env.DB.prepare("SELECT id, topic, task_id, source, payload, created_at FROM events ORDER BY created_at DESC, id DESC LIMIT ?1").bind(limit);
  const rows = await query.all<Record<string, unknown>>();
  const events = (rows.results || []).map((row) => ({
    id: String(row.id || ""),
    topic: String(row.topic || ""),
    task_id: row.task_id ? String(row.task_id) : null,
    source: String(row.source || "cloud"),
    created_at: String(row.created_at || ""),
    metadata: brainEventMetadata(row.payload),
  }));
  if (!after) events.reverse();
  const latest = events.at(-1);
  return json({ events, status: "READY", next_cursor: latest ? `${latest.created_at}|${latest.id}` : after });
}

function brainEventMetadata(payload: unknown): Record<string, unknown> {
  let parsed: Record<string, unknown> = {};
  try { parsed = typeof payload === "string" ? JSON.parse(payload) : {}; } catch { return {}; }
  if (!parsed || typeof parsed !== "object") return {};
  const allowed = ["goal_id", "ordinal", "action", "input_sent", "verified", "method", "error_type", "status", "sequence", "observation_id", "provider", "model", "latency_ms"];
  return Object.fromEntries(allowed.filter(key => ["string", "number", "boolean"].includes(typeof parsed[key]))
    .map(key => [key, typeof parsed[key] === "string" ? String(parsed[key]).slice(0, 160) : parsed[key]]));
}

async function runtimeCommand(ctx: RouteContext) {
  const body = await ctx.request.json().catch(() => ({})) as { input?: string; text?: string };
  const input = normalizeCommandText(String(body.input ?? body.text ?? "").trim());
  if (!input) return json({ error: "input is required" }, { status: 422 });
  const result = await createCognitiveTask(ctx.env, input);
  return json({
    task_id: result.task.id,
    status: result.task.status,
    intent: result.intent,
    world: result.world,
    phases: result.phases,
    message: result.task.status === "BLOCKED"
      ? "AERIS understood the goal, but execution is blocked by the current world state."
      : "AERIS created a canonical cognitive task. Execution and verification remain separate from acceptance.",
    reason: result.task.reason,
  }, { status: result.task.status === "BLOCKED" ? 409 : 202 });
}

async function commands(ctx: RouteContext) {
  const body = await ctx.request.json().catch(() => ({})) as { input?: string; text?: string; session_id?: string; goal_id?: string; new_goal?: boolean; context?: Record<string, unknown> };
  const input = normalizeCommandText(String(body.input ?? body.text ?? "").trim());
  if (!input) return json({ error: "input is required" }, { status: 422 });
  const conversationId = body.session_id || "default";
  let edgeContext = await getEdgeContext(ctx.env, conversationId);
  const intent = classifyCommand(input, edgeContext);
  let goal: DurableGoal | undefined;
  if (intent.requires_edge) {
    const selected = await resolveExecutionGoal(ctx.env, conversationId, body.goal_id, body.new_goal === true);
    if (selected instanceof Response) return selected;
    goal = selected;
    if (edgeContext.goal_id !== goal.id) edgeContext = await getEdgeContext(ctx.env, goal.id);
  }
  const devicesResponse = await sessionFetch(ctx.env, "/edge/devices");
  const devices = devicesResponse ? await devicesResponse.json() as { online?: boolean } : { online: false };
  const blocked = intent.requires_edge && !devices.online;
  const acceptedEdge = intent.requires_edge && devices.online;
  const task = createTask(
    input,
    blocked ? "BLOCKED" : "ACCEPTED",
    intent.required_capabilities,
    blocked ? "WINDOWS_EDGE_OFFLINE" : undefined,
  );
  await persistTask(ctx.env, task);
  await recordEvent(ctx.env, "command.received", { input, intent }, "cloud", task.id);
  if (blocked) {
    await recordEvent(ctx.env, "task.blocked", { reason: "WINDOWS_EDGE_OFFLINE" }, "cloud", task.id);
  }
  if (acceptedEdge) {
    const plan = await enqueueEdgeTask(ctx.env, task.id, input, edgeContext, {}, goal?.id);
    if (plan.target && plan.target !== "all_windows") {
      await saveEdgeContext(ctx.env, conversationId, {
        lastTarget: plan.target,
        lastCommand: input,
        lastTaskId: task.id,
        goal_id: goal?.id,
        updated_at: now(),
      });
      if (goal) await saveEdgeContext(ctx.env, goal.id, { lastTarget: plan.target, lastCommand: input, lastTaskId: task.id, goal_id: goal.id, updated_at: now() });
    }
    await recordEvent(ctx.env, "edge.task.queued", { input, session_id: conversationId, plan }, "cloud", task.id);
  }
  return json({
    task_id: task.id,
    goal_id: goal?.id,
    status: task.status,
    intent,
    message: blocked
      ? "Windows Edge is offline, so this command is blocked instead of reported as complete."
      : acceptedEdge
        ? "Command was queued for Windows Edge. Success will only be recorded after Edge reports verification."
      : "Command accepted by AERIS Cloud. Execution and verification are separate states.",
    reason: task.reason,
  }, { status: blocked ? 409 : 202 });
}

async function tasks(ctx: RouteContext) {
  if (!ctx.env.DB) return json({ tasks: [], total: 0, status: "UNCONFIGURED", reason: "D1 binding is not configured" });
  const limit = rowLimit(ctx.request, 50, 100);
  const url = new URL(ctx.request.url);
  const status = url.searchParams.get("status");
  const rows = status
    ? await ctx.env.DB.prepare(
      `SELECT id, command, status, environment, required_capabilities, reason, verification_status, created_at, updated_at
       FROM tasks WHERE status = ?1 ORDER BY updated_at DESC LIMIT ?2`,
    ).bind(status, limit).all()
    : await ctx.env.DB.prepare(
      `SELECT id, command, status, environment, required_capabilities, reason, verification_status, created_at, updated_at
       FROM tasks ORDER BY updated_at DESC LIMIT ?1`,
    ).bind(limit).all();
  const tasks = (rows.results ?? []).map((row: Record<string, unknown>) => ({
    ...row,
    required_capabilities: typeof row.required_capabilities === "string"
      ? JSON.parse(String(row.required_capabilities || "[]"))
      : row.required_capabilities,
  }));
  return json({ tasks, total: tasks.length, status: "READY" });
}

async function chat(ctx: RouteContext) {
  const body = await ctx.request.json().catch(() => ({})) as { text?: string; input?: string; session_id?: string; goal_id?: string; new_goal?: boolean };
  const input = normalizeCommandText(String(body.text ?? body.input ?? "").trim());
  if (!input) return json({ error: "text is required" }, { status: 422 });
  const conversationId = body.session_id || "default";
  let edgeContext = await getEdgeContext(ctx.env, conversationId);
  const conversationContext = await getConversationContext(ctx.env, conversationId);
  const profile = await getUserProfile(ctx.env, conversationId);
  const lastVision = await getLastVisionObservation(ctx.env);
  const userNameUpdate = parseUserNameUpdate(input);
  const intent = classifyCommand(input, edgeContext);
  let goal: DurableGoal | undefined;
  if (intent.requires_edge) {
    const selected = await resolveExecutionGoal(ctx.env, conversationId, body.goal_id, body.new_goal === true);
    if (selected instanceof Response) return selected;
    goal = selected;
    if (edgeContext.goal_id !== goal.id) edgeContext = await getEdgeContext(ctx.env, goal.id);
  }
  const devicesResponse = await sessionFetch(ctx.env, "/edge/devices");
  const devices = devicesResponse ? await devicesResponse.json() as { online?: boolean } : { online: false };
  const blocked = intent.requires_edge && !devices.online;
  const acceptedEdge = intent.requires_edge && devices.online;
  const task = createTask(
    input,
    blocked ? "BLOCKED" : "ACCEPTED",
    intent.required_capabilities,
    blocked ? "WINDOWS_EDGE_OFFLINE" : undefined,
  );
  await persistTask(ctx.env, task);
  await saveMessage(ctx.env, conversationId, "user", input);
  const effectiveInput = contextualInput(input, conversationContext);
  const learning = await learnFromTurn(ctx.env, effectiveInput, conversationId, task.id);
  await recordEvent(ctx.env, "command.received", { input, intent, session_id: conversationId, learning }, "cloud", task.id);
  if (blocked) {
    await recordEvent(ctx.env, "task.blocked", { reason: "WINDOWS_EDGE_OFFLINE" }, "cloud", task.id);
  }
  if (acceptedEdge) {
    const plan = await enqueueEdgeTask(ctx.env, task.id, input, edgeContext, profile, goal?.id);
    if (plan.target && plan.target !== "all_windows") {
      await saveEdgeContext(ctx.env, conversationId, {
        lastTarget: plan.target,
        lastCommand: input,
        lastTaskId: task.id,
        goal_id: goal?.id,
        updated_at: now(),
      });
      if (goal) await saveEdgeContext(ctx.env, goal.id, { lastTarget: plan.target, lastCommand: input, lastTaskId: task.id, goal_id: goal.id, updated_at: now() });
    }
    await recordEvent(ctx.env, "edge.task.queued", { input, session_id: conversationId, plan }, "cloud", task.id);
  }

  let text: string;
  if (!blocked && !acceptedEdge && isMediaGenerationIntent(input)) {
    const media = await generateMediaResponse(ctx.env, input);
    text = media.ok
      ? `I generated the ${media.kind}: ${media.prompt}`
      : `${media.message} Prompt saved: “${media.prompt}”.`;
  } else if (!blocked && !acceptedEdge && userNameUpdate) {
    const updatedProfile = { ...profile, user_name: userNameUpdate, updated_at: now() };
    await saveUserProfile(ctx.env, conversationId, updatedProfile);
    await addMemory(ctx.env, `User name preference changed to: ${userNameUpdate}`, "preference", {
      conversationId,
      taskId: task.id,
      field: "user_name",
    });
    text = `Got it — I’ll call you ${userNameUpdate} from now on.`;
  } else if (!blocked && !acceptedEdge && isUserNameQuestion(input)) {
    text = profile.user_name
      ? `Your name is ${profile.user_name}.`
      : "I do not know your name yet. Tell me “my name is ...” or “change my name to ...” and I will remember it.";
  } else if (blocked) {
    text = edgeBlockedAnswer(input, task.reason);
  } else if (acceptedEdge) {
    text = edgeQueuedAnswer(input, edgeContext, lastVision);
  } else if (isLearningIntent(input)) {
    text = await askWorkersAi(ctx.env, effectiveInput, learning.memories as Array<{ content?: string }>, conversationId)
      || "I saved your request, but the AI model is unavailable right now. I couldn’t generate a lesson. Please check the model connection and try again.";
  } else if (
    isGreeting(effectiveInput)
    || isNameCorrection(effectiveInput)
    || isUserNameQuestion(effectiveInput)
    || isIdentityQuestion(effectiveInput)
    || isVisionQuestion(effectiveInput)
    || /^talk about something$/i.test(effectiveInput.trim())
    || /^something$/i.test(effectiveInput.trim())
  ) {
    text = deterministicKnowledgeAnswer(effectiveInput, learning.memories as Array<{ content?: string }>, profile, lastVision);
  } else {
    text = await askWorkersAi(ctx.env, effectiveInput, learning.memories as Array<{ content?: string }>, conversationId)
      || "I couldn’t reach the AI model to answer that. Please check the model connection and try again. Your message is saved.";
  }

  await saveMessage(ctx.env, conversationId, "assistant", text);
  await saveConversationContext(ctx.env, conversationId, {
    ...conversationContext,
    lastCommand: input,
    lastTopic: requestedTopic(input),
    lastMode: acceptedEdge ? "edge" : isMediaGenerationIntent(input) ? "media" : "chat",
    updated_at: now(),
  });
  if (!blocked && !acceptedEdge) {
    await addMemory(ctx.env, `AERIS answered: ${text.slice(0, 500)}`, "assistant_response", {
      conversationId,
      taskId: task.id,
      learning_session_id: learning.learning_session_id,
    });
  }

  return json({
    id: task.id,
    text,
    response: text,
    task_id: task.id,
    goal_id: goal?.id,
    memory: {
      saved: Boolean(ctx.env.DB),
      related_count: learning.memories.length,
      learning_session_id: learning.learning_session_id,
      concepts: learning.concepts,
    },
    execution_result: {
      status: task.status,
      reason: task.reason,
      intent,
      verification: task.verification,
    },
  });
}

async function mediaGenerate(ctx: RouteContext) {
  const body = await ctx.request.json().catch(() => ({})) as { prompt?: string; kind?: string; type?: string };
  const prompt = String(body.prompt || "").trim();
  if (!prompt) return json({ error: "prompt is required" }, { status: 422 });
  const kind = String(body.kind || body.type || "image").toLowerCase().includes("video") ? "video" : "image";
  const result = await generateMediaResponse(ctx.env, `generate ${kind} ${prompt}`);
  return json(result, { status: result.ok ? 200 : 202 });
}

async function taskById(ctx: RouteContext) {
  const task = await getTask(ctx.env, ctx.params.id);
  if (!task) return json({ error: "task not found" }, { status: 404 });
  return json({ task });
}

async function providers(ctx: RouteContext) {
  return json({
    providers: [
      groqProviderStatus(ctx.env),
      {
        id: "workers-ai",
        name: "Cloudflare Workers AI",
        health: ctx.env.AI ? "READY" : "UNCONFIGURED",
        capabilities: ["chat", "embeddings", "classification"],
      },
    ],
  });
}

async function agents(ctx: RouteContext) {
  const devicesResponse = await sessionFetch(ctx.env, "/edge/devices");
  const devices = devicesResponse ? await devicesResponse.json() as { online?: boolean } : { online: false };
  return json({
    agents: [
      { id: "cloud-command-gateway", name: "Cloud Command Gateway", status: "online", tools: ["command.route", "task.record"] },
      { id: "windows-edge", name: "Windows Edge", status: devices.online ? "online" : "offline", tools: ["application.open", "keyboard.type"] },
    ],
    total: 2,
  });
}

async function memory(ctx: RouteContext) {
  if (!ctx.env.DB) return json({ entries: [], items: [], total: 0, count: 0 });
  const url = new URL(ctx.request.url);
  const limit = rowLimit(ctx.request);
  const memoryType = url.searchParams.get("memory_type");
  const query = url.searchParams.get("query") || "";
  if (query.trim()) {
    const entries = normalizeMemoryRows(await searchMemories(ctx.env, query, limit));
    return json({ entries, items: entries, total: entries.length, count: entries.length, query });
  }
  const effectiveType = memoryType === "working" ? "" : memoryType;
  const rows = effectiveType
    ? await ctx.env.DB.prepare("SELECT id, content, memory_type, metadata, created_at FROM memories WHERE memory_type = ?1 ORDER BY created_at DESC LIMIT ?2").bind(effectiveType, limit).all()
    : await ctx.env.DB.prepare("SELECT id, content, memory_type, metadata, created_at FROM memories ORDER BY created_at DESC LIMIT ?1").bind(limit).all();
  const entries = normalizeMemoryRows(rows.results ?? []);
  return json({ entries, items: entries, total: entries.length, count: entries.length });
}

async function memoryConversations(ctx: RouteContext) {
  if (!ctx.env.DB) return json({ turns: [], session_id: "default" });
  const url = new URL(ctx.request.url);
  const sessionId = url.searchParams.get("session_id") || "default";
  const limit = rowLimit(ctx.request, 20, 100);
  const rows = await ctx.env.DB.prepare(
    `SELECT id, role, content, provider, model, created_at FROM messages
     WHERE conversation_id = ?1
     ORDER BY created_at DESC
     LIMIT ?2`,
  ).bind(sessionId, limit).all();
  return json({ turns: (rows.results ?? []).reverse(), session_id: sessionId });
}

async function workflows(ctx: RouteContext) {
  if (!ctx.env.DB) {
    return json({
      workflows: [
        { id: "aeris-task-workflow", name: "AERIS Task Workflow", enabled: true, last_status: "CONNECTED", step_count: 1 },
      ],
      total: 1,
    });
  }
  const rows = await ctx.env.DB.prepare("SELECT id, name, status, definition, created_at, updated_at FROM workflows ORDER BY updated_at DESC LIMIT 50").all();
  const saved = rows.results ?? [];
  return json({
    workflows: [
      { id: "aeris-task-workflow", name: "AERIS Task Workflow", status: "CONNECTED", enabled: true, step_count: 1 },
      ...saved,
    ],
    total: saved.length + 1,
  });
}

async function createWorkflow(ctx: RouteContext) {
  const body = await ctx.request.json().catch(() => ({})) as { text?: string; name?: string; steps?: unknown[]; trigger?: string };
  const text = String(body.text || body.name || "Untitled workflow").trim();
  const id = `workflow_${crypto.randomUUID()}`;
  const definition = {
    trigger: body.trigger || "manual",
    steps: Array.isArray(body.steps) && body.steps.length ? body.steps : keywords(text, 5).map((token, index) => ({
      id: `step_${index + 1}`,
      action: index === 0 ? "understand_request" : "execute_or_remember",
      target: token,
    })),
    source: "api",
  };
  if (ctx.env.DB) {
    await ctx.env.DB.prepare(
      `INSERT INTO workflows (id, name, status, definition, created_at, updated_at)
       VALUES (?1, ?2, ?3, ?4, ?5, ?6)`,
    ).bind(id, text, "CREATED", JSON.stringify(definition), now(), now()).run();
    await recordEvent(ctx.env, "workflow.created", { id, name: text, definition }, "cloud", id);
  }
  return json({
    id,
    name: text,
    status: "CREATED",
    definition,
    message: "Workflow recorded in D1. Execution is explicit: AERIS will not claim success until steps are run and verified.",
  }, { status: 202 });
}

async function knowledge(ctx: RouteContext) {
  if (!ctx.env.DB) return json({ concepts: [], total: 0, status: "UNCONFIGURED" });
  const url = new URL(ctx.request.url);
  const query = url.searchParams.get("query") || "";
  const limit = rowLimit(ctx.request, 50, 100);
  const rows = query.trim()
    ? await ctx.env.DB.prepare(
      "SELECT id, label, node_type, metadata FROM knowledge_nodes WHERE LOWER(label) LIKE ?1 ORDER BY label LIMIT ?2",
    ).bind(`%${query.toLowerCase()}%`, limit).all()
    : await ctx.env.DB.prepare("SELECT id, label, node_type, metadata FROM knowledge_nodes ORDER BY label LIMIT ?1").bind(limit).all();
  const concepts = rows.results ?? [];
  return json({ concepts, total: concepts.length, status: "READY" });
}

async function internetLearn(ctx: RouteContext) {
  if (!ctx.env.DB) return json({ ok: false, status: "UNCONFIGURED", error: "D1 database binding is unavailable." }, { status: 503 });
  const body = await ctx.request.json().catch(() => ({})) as { topic?: string; query?: string; url?: string; goal?: string };
  const rawTopic = String(body.topic || body.query || body.goal || "").trim();
  const topic = rawTopic ? learningDomain(rawTopic) : "";
  const sourceUrl = String(body.url || "").trim();
  if (!topic && !sourceUrl) return json({ ok: false, error: "topic or url is required" }, { status: 422 });
  try {
    const source = await fetchInternetLearningSource(topic || sourceUrl, sourceUrl);
    const learned = buildLearnedSummary(topic || source.title, source);
    const domain = learningDomain(topic || source.title);
    const sessionId = `learn_${crypto.randomUUID()}`;
    const timestamp = now();
    await ctx.env.DB.prepare(
      `INSERT INTO learning_sessions (id, domain, goal, status, result, created_at, updated_at)
       VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)`,
    ).bind(
      sessionId,
      domain,
      topic || source.title,
      "PASSED",
      JSON.stringify(learned),
      timestamp,
      timestamp,
    ).run();
    const metadata = { sessionId, domain, source: learned.source_type, source_url: learned.source_url, concepts: learned.concepts };
    const memoryIds = [
      await addMemory(ctx.env, `Working memory: learned ${domain} from ${learned.source_title}.`, "working", metadata),
      await addMemory(ctx.env, `Semantic memory from internet about ${domain}: ${learned.summary}`, "semantic", metadata),
      await addMemory(ctx.env, `Procedural memory: when asked about ${domain}, recall source ${learned.source_title}, explain key concepts ${learned.concepts.slice(0, 6).join(", ")}, then update memory after user feedback.`, "procedural", metadata),
      await addMemory(ctx.env, `Episodic memory: AERIS learned ${domain} from internet source ${learned.source_url} at ${timestamp}.`, "episodic", metadata),
    ].filter(Boolean);
    const concepts = await addKnowledgeConcepts(ctx.env, domain, learned.concepts, "internet", metadata);
    await recordEvent(ctx.env, "learning.internet.completed", { domain, concepts, source: learned.source_url, memoryIds }, "cloud", sessionId);
    return json({
      ok: true,
      status: "PASSED",
      session_id: sessionId,
      domain,
      source: { title: learned.source_title, url: learned.source_url, type: learned.source_type },
      summary: learned.summary,
      concepts,
      memories_created: memoryIds.length,
      message: `AERIS learned ${domain} from internet data and stored working, semantic, episodic, and procedural memory.`,
    }, { status: 201 });
  } catch (error) {
    return json({
      ok: false,
      status: "FAILED",
      error: error instanceof Error ? error.message : String(error),
    }, { status: 502 });
  }
}

async function learningSessions(ctx: RouteContext) {
  if (!ctx.env.DB) return json({ sessions: [], total: 0, status: "UNCONFIGURED" });
  const rows = await ctx.env.DB.prepare(
    "SELECT id, domain, goal, status, result, created_at FROM learning_sessions ORDER BY created_at DESC LIMIT 50",
  ).all();
  const count = await ctx.env.DB.prepare("SELECT COUNT(*) AS total FROM learning_sessions WHERE status = 'PASSED'").first<{ total: number }>();
  return json({ sessions: rows.results ?? [], total: count?.total ?? 0, status: "READY" });
}

async function models(ctx: RouteContext) {
  const devicesResponse = await sessionFetch(ctx.env, "/edge/devices");
  const devices = devicesResponse ? await devicesResponse.json() as { online?: boolean } : { online: false };
  const recommendedLocalStack = {
    main: {
      model: "qwen3.5:4b",
      roles: ["chat", "reasoning", "coding", "tools", "vision", "ocr", "computer_use"],
      reason: "Multimodal tool-capable local model selected for the AERIS Windows Edge hardware.",
      license: "Apache-2.0",
      official_source: "https://ollama.com/library/qwen3.5",
    },
    embedding: {
      model: "qwen3-embedding:0.6b",
      roles: ["memory", "semantic_search", "code_retrieval"],
      reason: "Dedicated multilingual local embeddings for durable memory retrieval.",
      license: "Apache-2.0",
      official_source: "https://ollama.com/library/qwen3-embedding",
    },
  };
  return json({
    routes: [
      {
        task_type: "cloud.reasoning",
        provider: groqProviderStatus(ctx.env).health === "READY" ? "groq" : ctx.env.AI ? "cloudflare-workers-ai" : "unavailable",
        model: groqProviderStatus(ctx.env).health === "READY" ? (ctx.env.GROQ_MODEL || "openai/gpt-oss-20b") : (ctx.env.WORKERS_AI_MODEL || "@cf/zai-org/glm-4.7-flash"),
        status: groqProviderStatus(ctx.env).health === "READY" || ctx.env.AI ? "READY" : "UNCONFIGURED",
      },
      { task_type: "cloud.open.reasoning", provider: "cloudflare-workers-ai", model: ctx.env.WORKERS_AI_MODEL || "@cf/zai-org/glm-4.7-flash", status: ctx.env.AI ? "READY" : "UNCONFIGURED" },
      { task_type: "cloud.vision", provider: "cloudflare-workers-ai", model: ctx.env.WORKERS_AI_VISION_MODEL || "@cf/qwen/qwen3.8-27b", status: ctx.env.AI ? "READY" : "UNCONFIGURED" },
      { task_type: "cloud.embedding", provider: "cloudflare-workers-ai", model: ctx.env.WORKERS_AI_EMBED_MODEL || "@cf/qwen/qwen3-embedding-0.6b", status: ctx.env.AI ? "READY" : "UNCONFIGURED" },
      { task_type: "edge.control", provider: "windows-edge", status: devices.online ? "ONLINE" : "OFFLINE" },
    ],
    provider_registry: [
      {
        provider: "CLOUDFLARE_WORKERS_AI",
        name: "Cloudflare Workers AI",
        kind: "cloud",
        configured: Boolean(ctx.env.AI),
        status: ctx.env.AI ? "READY" : "UNCONFIGURED",
        free_tier_status: "FREE_ALLOCATION_LIMITED",
        capabilities: ["chat", "reasoning", "tool_calling", "vision", "embeddings", "image_generation"],
      },
      groqProviderStatus(ctx.env),
    ],
    capability_registry: [
      { id: "GENERATION", status: groqProviderStatus(ctx.env).health === "READY" ? "AVAILABLE" : "UNCONFIGURED" },
      { id: "WINDOWS_EDGE", status: devices.online ? "AVAILABLE" : "OFFLINE" },
    ],
    recommended_local_stack: recommendedLocalStack,
    setup_requirements: Object.values(recommendedLocalStack).map((item) => ({
      component: item.model.includes("embedding") ? "embedding" : "main",
      model: item.model,
      status: devices.online ? "VERIFY_ON_EDGE" : "EDGE_OFFLINE",
      action: `ollama pull ${item.model}`,
    })),
  });
}

async function capabilities(ctx: RouteContext) {
  const devicesResponse = await sessionFetch(ctx.env, "/edge/devices");
  const devices = devicesResponse ? await devicesResponse.json() as { online?: boolean } : { online: false };
  return json({
    capabilities: [
      { id: "GENERATION", status: groqProviderStatus(ctx.env).health === "READY" ? "AVAILABLE" : "UNCONFIGURED" },
      { id: "WINDOWS_EDGE", status: devices.online ? "AVAILABLE" : "OFFLINE" },
      { id: "EVENT_PERSISTENCE", status: ctx.env.DB ? "AVAILABLE" : "UNCONFIGURED" },
      { id: "LEARNING_MEMORY", status: ctx.env.DB ? "AVAILABLE" : "UNCONFIGURED" },
      { id: "WORKFLOW_CREATION", status: ctx.env.DB ? "AVAILABLE" : "UNCONFIGURED" },
      { id: "MCP_REGISTRY", status: ctx.env.DB ? "AVAILABLE" : "UNCONFIGURED" },
      { id: "BROWSER_STT_TTS", status: "AVAILABLE" },
    ],
  });
}

async function connectors(ctx: RouteContext) {
  const devicesResponse = await sessionFetch(ctx.env, "/edge/devices");
  const devices = devicesResponse ? await devicesResponse.json() as { online?: boolean } : { online: false };
  return json({
    connectors: [
      { name: "Cloudflare Worker", health: "online", capabilities: ["api", "events", "d1"] },
      { name: "Windows Edge", health: devices.online ? "online" : "offline", capabilities: ["desktop-control", "vision.open", "vision.describe", "object.detect"] },
    ],
    total: 2,
    available: 1,
  });
}

async function plugins(ctx: RouteContext) {
  const templates = mcpTemplates();
  const runtimeAccounts = await mcpRuntimeAccountStatus(ctx.env);
  const skillsResponse = await skills(ctx);
  const skillsPayload = await skillsResponse.json().catch(() => ({})) as { skills?: unknown[] };
  const readyAccounts = runtimeAccounts.filter((item) => item.runtime_status === "READY");
  return json({
    status: "READY",
    plugins: [
      {
        id: "mcp-template-registry",
        name: "MCP Template Registry",
        status: "AVAILABLE",
        type: "registry",
        capabilities: ["connector.templates", "oauth.setup", "tool.schemas"],
        count: templates.length,
      },
      {
        id: "codex-skill-pack",
        name: "AERIS Skill Pack",
        status: "AVAILABLE",
        type: "skills",
        capabilities: ["memory-learning", "workflow-builder", "edge-control"],
        count: skillsPayload.skills?.length ?? 0,
      },
      {
        id: "worker-oauth-bridge",
        name: "Worker OAuth Bridge",
        status: readyAccounts.length ? "READY" : "NEEDS_SECRETS",
        type: "account-bridge",
        capabilities: runtimeAccounts.flatMap((account) => account.services),
        count: readyAccounts.length,
      },
    ],
    templates: templates.slice(0, 24),
    accounts: runtimeAccounts,
    truth: "Plugins are exposed as runtime registries/templates. External accounts still need Worker secrets or OAuth before live tools run.",
  });
}

async function diagnostics(ctx: RouteContext) {
  const healthResponse = await health(ctx);
  const healthJson = await healthResponse.json() as Record<string, unknown>;
  return json({
    status: healthJson,
    modules: [
      { name: "Worker", status: "online" },
      { name: "D1", status: healthJson.d1 },
      { name: "Durable Objects", status: healthJson.durable_objects },
      { name: "Groq", status: healthJson.groq },
      { name: "Windows Edge", status: healthJson.windows_edge },
    ],
  });
}

async function edgeDevices(ctx: RouteContext) {
  const response = await sessionFetch(ctx.env, "/edge/devices");
  if (!response) return json({ devices: [], online: false, reason: "AERIS_SESSION binding is not configured" });
  return response;
}

async function emergencyStatus(ctx: RouteContext) {
  const goalId = new URL(ctx.request.url).searchParams.get("goal_id");
  const response = await sessionFetch(ctx.env, `/edge/emergency-status${goalId ? `?goal_id=${encodeURIComponent(goalId)}` : ""}`);
  return response ?? json({ ok: false, status: "UNCONFIGURED" }, { status: 503 });
}

async function emergencyStop(ctx: RouteContext) {
  const response = await sessionFetch(ctx.env, "/edge/emergency-stop", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ active: true }),
  });
  if (response?.ok) await recordEvent(ctx.env, "security.emergency_stop", { active: true }, "frontend");
  return response ?? json({ ok: false, status: "UNCONFIGURED" }, { status: 503 });
}

async function emergencyClear(ctx: RouteContext) {
  const response = await sessionFetch(ctx.env, "/edge/emergency-stop", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ active: false }),
  });
  if (response?.ok) await recordEvent(ctx.env, "security.emergency_stop", { active: false }, "frontend");
  return response ?? json({ ok: false, status: "UNCONFIGURED" }, { status: 503 });
}

async function edgeRegister(ctx: RouteContext) {
  const body = await ctx.request.json().catch(() => ({})) as { id?: string };
  if (body.id !== ctx.request.headers.get("X-AERIS-Device-ID")) {
    return json({ ok: false, error: "Device ID mismatch" }, { status: 403 });
  }
  const response = await sessionFetch(ctx.env, "/edge/register", {
    method: "POST",
    body: JSON.stringify(body),
    headers: { "Content-Type": "application/json" },
  });
  if (!response) return json({ error: "AERIS_SESSION binding is not configured" }, { status: 503 });
  if (!response.ok) return json({
    ok: false,
    status: "FAILED",
    error: "Edge registration failed",
    detail: await response.text().catch(() => ""),
  }, { status: response.status || 502 });
  return response;
}

async function edgeNextTask(ctx: RouteContext) {
  const protocol = new URL(ctx.request.url).searchParams.get("protocol_version") === "2" ? 2 : 1;
  const response = await sessionFetch(ctx.env, `/edge/tasks/next?protocol_version=${protocol}`);
  if (!response) return json({ task: null, reason: "AERIS_SESSION binding is not configured" }, { status: 503 });
  if (response.ok) {
    const delivery = await response.clone().json() as { task?: { task_id?: string } };
    if (delivery.task?.task_id) await updateTaskStatus(ctx.env, delivery.task.task_id, "EXECUTING");
  }
  return response;
}

async function edgeTaskResult(ctx: RouteContext) {
  const body = await ctx.request.json().catch(() => ({})) as {
    task_id?: string;
    ok?: boolean;
    status?: string;
    verification?: Record<string, unknown>;
    message?: string;
    results?: Array<Record<string, unknown>>;
    brain_events?: Array<Record<string, unknown>>;
  };
  const taskId = String(body.task_id || "");
  if (!taskId) return json({ error: "task_id is required" }, { status: 422 });
  const priorTask = await getTask(ctx.env, taskId);
  if (!priorTask) return json({ error: "Unknown task" }, { status: 404 });
  if (priorTask.status === "SUCCESS" || priorTask.status === "CANCELLED") {
    return json({ ok: true, task_id: taskId, status: priorTask.status, duplicate: true });
  }
  const verified = body.ok === true && body.verification?.verified === true;
  const resultStatus = verified ? "SUCCESS" : body.status === "CANCELLED" ? "CANCELLED" : body.status === "BLOCKED" ? "BLOCKED" : "FAILED";
  const eventTopics = new Set(["task.started", "observation.recorded", "model.inference.completed", "model.unavailable", "action.started", "action.verified", "action.failed", "task.finished"]);
  for (const entry of Array.isArray(body.brain_events) ? body.brain_events.slice(0, 100) : []) {
    const topic = String(entry.topic || "");
    if (!eventTopics.has(topic) || !Number.isSafeInteger(entry.sequence) || Number(entry.sequence) < 1) continue;
    const metadata = brainEventMetadata(JSON.stringify(entry.metadata));
    await recordEvent(ctx.env, `edge.${topic}`, { ...metadata,
      sequence: entry.sequence, ordinal: typeof entry.ordinal === "number" ? entry.ordinal : null,
      goal_id: typeof entry.goal_id === "string" ? entry.goal_id.slice(0, 128) : null,
      status: ["pending", "observed", "verified", "failed", "blocked"].includes(String(entry.status)) ? entry.status : "pending",
    }, "edge", taskId, `edge_${taskId}_${entry.sequence}`);
  }
  await updateTaskStatus(ctx.env, taskId, resultStatus, verified ? "passed" : "failed", body.message);
  const visionResult = (body.results || []).find((item) => item.action === "vision.describe" && item.ok);
  if (visionResult) {
    const observation: VisionObservation = {
      summary: String(visionResult.summary || "The camera returned an observation, but no summary was provided."),
      labels: Array.isArray(visionResult.labels) ? visionResult.labels.map(String) : [],
      counts: typeof visionResult.counts === "object" && visionResult.counts ? visionResult.counts as Record<string, number> : {},
      task_id: taskId,
      updated_at: now(),
    };
    await saveVisionObservation(ctx.env, observation);
    await addMemory(ctx.env, `Camera observation: ${observation.summary}`, "vision", {
      taskId,
      labels: observation.labels,
      counts: observation.counts,
    });
  }
  const screenResult = (body.results || []).find((item) => item.action === "screenshot.capture" && item.ok);
  if (screenResult) {
    const capture: ScreenCapture = {
      image: typeof screenResult.image === "string" ? screenResult.image : undefined,
      width: typeof screenResult.width === "number" ? screenResult.width : undefined,
      height: typeof screenResult.height === "number" ? screenResult.height : undefined,
      task_id: taskId,
      updated_at: now(),
      summary: String(screenResult.summary || "Desktop screenshot captured."),
    };
    await saveScreenCapture(ctx.env, capture);
    await addMemory(ctx.env, `Screen capture: ${capture.summary}`, "screen", {
      taskId,
      width: capture.width,
      height: capture.height,
    });
  }
  await recordEvent(ctx.env, verified ? "verification.passed" : "verification.failed", {
    ok: body.ok === true,
    verified,
    result_count: Array.isArray(body.results) ? body.results.length : 0,
    verification_method: typeof body.verification?.method === "string" ? body.verification.method : null,
  }, "edge", taskId);
  await sessionFetch(ctx.env, "/edge/tasks/complete", {
    method: "POST",
    body: JSON.stringify(body),
    headers: { "Content-Type": "application/json" },
  });
  return json({ ok: true, task_id: taskId, status: resultStatus });
}

async function edgeScreenLatest(ctx: RouteContext) {
  const capture = await getLastScreenCapture(ctx.env);
  return json({
    ok: Boolean(capture?.image),
    capture,
    message: capture?.image
      ? "Latest desktop screenshot is available."
      : "No desktop screenshot has been captured yet. Send “take screenshot” or tap refresh from Digital Twin.",
  });
}

async function edgeScreenCapture(ctx: RouteContext) {
  const body = await ctx.request.json().catch(() => ({})) as { session_id?: string };
  const conversationId = body.session_id || "default";
  const intent = classifyCommand("Take screenshot");
  const devicesResponse = await sessionFetch(ctx.env, "/edge/devices");
  const devices = devicesResponse ? await devicesResponse.json() as { online?: boolean } : { online: false };
  const blocked = !devices.online;
  const task = createTask(
    "Take screenshot",
    blocked ? "BLOCKED" : "EXECUTING",
    intent.required_capabilities,
    blocked ? "WINDOWS_EDGE_OFFLINE" : undefined,
  );
  await persistTask(ctx.env, task);
  if (blocked) {
    await recordEvent(ctx.env, "task.blocked", { reason: "WINDOWS_EDGE_OFFLINE", session_id: conversationId }, "cloud", task.id);
    return json({ ok: false, task_id: task.id, status: "BLOCKED", reason: task.reason }, { status: 409 });
  }
  await enqueueEdgeTask(ctx.env, task.id, "Take screenshot");
  await recordEvent(ctx.env, "edge.task.queued", { input: "Take screenshot", session_id: conversationId }, "cloud", task.id);
  return json({ ok: true, task_id: task.id, status: "EXECUTING", message: "Screenshot capture queued for Windows Edge." }, { status: 202 });
}

async function edgeOnline(env: Env): Promise<boolean> {
  const devicesResponse = await sessionFetch(env, "/edge/devices");
  if (!devicesResponse) return false;
  const devices = await devicesResponse.json().catch(() => ({})) as { online?: boolean; devices?: Array<Record<string, unknown>> };
  if (devices.online) return true;
  return Array.isArray(devices.devices) && devices.devices.some((device) => {
    const status = String(device.status || device.state || "").toLowerCase();
    return device.online === true || status.includes("online") || status.includes("ready");
  });
}

async function enqueueEdgeActions(
  env: Env,
  taskId: string,
  command: string,
  actions: Array<Record<string, unknown>>,
  requiredCapabilities: string[],
): Promise<Response | null> {
  return sessionFetch(env, "/edge/enqueue", {
    method: "POST",
    body: JSON.stringify({
      type: "edge.task",
      task_id: taskId,
      command,
      goal: command,
      desired_state: {},
      required_capabilities: requiredCapabilities,
      missing_capabilities: [],
      actions,
    }),
    headers: { "Content-Type": "application/json" },
  });
}

async function queueRemoteEdgeAction(
  ctx: RouteContext,
  command: string,
  requiredCapabilities: string[],
  actions: Array<Record<string, unknown>>,
  eventName: string,
) {
  const online = await edgeOnline(ctx.env);
  const task = createTask(
    command,
    online ? "EXECUTING" : "BLOCKED",
    requiredCapabilities,
    online ? undefined : "WINDOWS_EDGE_OFFLINE",
  );
  await persistTask(ctx.env, task);
  if (!online) {
    await recordEvent(ctx.env, "task.blocked", { reason: "WINDOWS_EDGE_OFFLINE", command }, "cloud", task.id);
    return json({ ok: false, task_id: task.id, status: "BLOCKED", reason: task.reason }, { status: 409 });
  }
  const enqueue = await enqueueEdgeActions(ctx.env, task.id, command, actions, requiredCapabilities);
  if (!enqueue?.ok) {
    const reason = enqueue?.status === 423 ? "EMERGENCY_STOP" : "EDGE_QUEUE_UNAVAILABLE";
    await updateTaskStatus(ctx.env, task.id, "BLOCKED", "failed", reason);
    await recordEvent(ctx.env, "task.blocked", { reason, command }, "cloud", task.id);
    return json({ ok: false, task_id: task.id, status: "BLOCKED", reason }, { status: enqueue?.status === 423 ? 423 : 503 });
  }
  await recordEvent(ctx.env, eventName, { command, actions }, "cloud", task.id);
  return json({
    ok: true,
    task_id: task.id,
    status: "EXECUTING",
    message: "Sent to your Windows connector.",
  }, { status: 202 });
}

async function edgeRemoteClick(ctx: RouteContext) {
  const body = await ctx.request.json().catch(() => ({})) as { x?: unknown; y?: unknown };
  const x = Math.max(0, Math.round(Number(body.x)));
  const y = Math.max(0, Math.round(Number(body.y)));
  if (!Number.isFinite(x) || !Number.isFinite(y)) {
    return json({ ok: false, error: "x and y screen coordinates are required" }, { status: 422 });
  }
  return queueRemoteEdgeAction(
    ctx,
    `Remote phone click at ${x}, ${y}`,
    ["WINDOWS_EDGE", "mouse.click"],
    [{ type: "mouse.click", x, y, verify: "pointer_action" }],
    "edge.remote.click.queued",
  );
}

async function edgeRemoteMove(ctx: RouteContext) {
  const body = await ctx.request.json().catch(() => ({})) as { x?: unknown; y?: unknown };
  const x = Math.max(0, Math.round(Number(body.x)));
  const y = Math.max(0, Math.round(Number(body.y)));
  if (!Number.isFinite(x) || !Number.isFinite(y)) {
    return json({ ok: false, error: "x and y screen coordinates are required" }, { status: 422 });
  }
  return queueRemoteEdgeAction(
    ctx,
    `Remote phone pointer move to ${x}, ${y}`,
    ["WINDOWS_EDGE", "mouse.move"],
    [{ type: "mouse.move", x, y, verify: "pointer_action" }],
    "edge.remote.move.queued",
  );
}

async function edgeRemoteType(ctx: RouteContext) {
  const body = await ctx.request.json().catch(() => ({})) as { text?: unknown };
  const text = String(body.text || "").trim();
  if (!text) return json({ ok: false, error: "text is required" }, { status: 422 });
  if (text.length > 5000) return json({ ok: false, error: "text is too long; keep it under 5000 characters" }, { status: 413 });
  return queueRemoteEdgeAction(
    ctx,
    "Remote phone keyboard input",
    ["WINDOWS_EDGE", "keyboard.type"],
    [{ type: "keyboard.type", text, verify: "clipboard_paste" }],
    "edge.remote.type.queued",
  );
}

async function resolveExecutionGoal(env: Env, sessionId: string, goalId?: string, newGoal = false): Promise<DurableGoal | Response> {
  const response = await sessionFetch(env, "/goals/resolve", { method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_id: sessionId, goal_id: goalId, new_goal: newGoal }) });
  if (!response) return json({ error: "Goal coordinator is unavailable" }, { status: 503 });
  if (!response.ok) return response;
  const body = await response.json() as { goal: DurableGoal };
  return body.goal;
}

async function goalRoute(ctx: RouteContext): Promise<Response> {
  const path = new URL(ctx.request.url).pathname.replace(/^\/api/, "");
  const response = await sessionFetch(ctx.env, path, { method: ctx.request.method });
  if (response?.ok && ctx.request.method === "POST") {
    await recordEvent(ctx.env, "goal.updated", { goal_id: ctx.params.id, operation: ctx.params.operation }, "frontend");
  }
  return response ?? json({ error: "Goal coordinator is unavailable" }, { status: 503 });
}

async function enqueueEdgeTask(env: Env, taskId: string, input: string, context: EdgeContext = {}, profile: UserProfile = {}, goalId?: string): Promise<EdgePlan> {
  const plan = compileOpenWorldPlan(input, context, profile, {
    textForWriting,
    appUrl: "https://aeris-cloud.aeris-cloud.workers.dev/dialog",
  });
  const enqueued = await sessionFetch(env, "/edge/enqueue", {
    method: "POST",
    body: JSON.stringify({
      type: "edge.task",
      task_id: taskId,
      goal_id: goalId,
      protocol_version: goalId ? 2 : 1,
      command: input,
      goal: plan.goal,
      desired_state: plan.desired_state,
      required_capabilities: plan.required_capabilities,
      missing_capabilities: plan.missing_capabilities,
      actions: plan.actions,
    }),
    headers: { "Content-Type": "application/json" },
  });
  if (!enqueued?.ok) {
    await updateTaskStatus(env, taskId, "BLOCKED", "failed", "EDGE_ENQUEUE_REJECTED");
    throw new Error("Edge rejected task enqueue; no action was dispatched");
  }
  return { actions: plan.actions, target: plan.target, usedContext: plan.usedContext };
}
function edgeQueuedAnswer(input: string, context: EdgeContext = {}, lastVision: VisionObservation | null = null) {
  const normalized = input.trim();
  const targetInfo = contextAwareEdgeTarget(normalized, context);
  const power = powerAction(normalized);
  if (power && !hasPowerConfirmation(normalized)) {
    return [
      `I understood that you want to ${power} the PC.`,
      "",
      "That can interrupt your work, so I won’t run it from a casual command.",
      `If you really want me to do it, send: “confirm ${power}”.`,
    ].join("\n");
  }
  if (power) {
    return [
      `Confirmed — I’ll ${power} the PC now.`,
      "",
      power === "sleep"
        ? "I’ll request normal sleep mode, not hibernate."
        : "I’ll send the Windows power command through the local connector.",
    ].join("\n");
  }
  if (/^(open|launch|start)\s*$/i.test(normalized)) {
    return [
      "I understood that you want me to open something, but you did not name the app or website.",
      "",
      "Try one of these:",
      "• “open Gmail”",
      "• “open Notepad”",
      "• “open Chrome and search Python tutorials”",
    ].join("\n");
  }
  if (/\b(end|kill|stop|terminate)\s+(all\s+)?(tasks?|apps?|applications?|programs?)\b/i.test(normalized)) {
    return [
      "I understood that you want to end all running user apps.",
      "",
      "I’ll avoid critical Windows processes and the AERIS connector itself, then close visible user applications safely. If an app refuses to close, I’ll report that instead of pretending it worked.",
    ].join("\n");
  }
  if (/\b(close|quit|exit)\s+(all\s+)?(apps?|applications?|programs?|windows?)\b/i.test(normalized)) {
    return [
      "I understood that you want to close your open app windows.",
      "",
      "I’ll send normal close requests first, so apps get a chance to save or ask you about unsaved work.",
    ].join("\n");
  }
  if (/\b(minimize|hide)\s+(all\s*)?$/i.test(normalized) || /\b(minimize|hide)\s+(all\s+)?(apps?|applications?|programs?|windows?)\b/i.test(normalized)) {
    return [
      "I understood that you want all windows minimized.",
      "",
      "I’ll use the Windows shell minimize-all action so your desktop is cleared without closing any apps.",
    ].join("\n");
  }
  if (isCameraAnswerQuestion(normalized)) {
    const previous = lastVision ? ` Last saved camera result: ${lastVision.summary}` : "";
    return [
      "I understood that you want me to look through the camera and answer from what I see.",
      "",
      `I’ll ask the local vision module for a fresh observation and summarize it in normal language.${previous}`,
    ].join("\n");
  }
  if (isScreenShareQuestion(normalized)) {
    return [
      "I understood that you want screen visibility/control from the browser.",
      "",
      "I’ll capture the current desktop screen through the Windows connector. Then you can open Digital Twin on mobile to view the latest screen and send control commands.",
    ].join("\n");
  }
  if (isVisionQuestion(normalized) || /\b(vision|camera|webcam|gesture|hand\s+control)\b/i.test(normalized)) {
    return [
      "I understood that you want live vision.",
      "",
      "I’ll open the camera overlay with your name label, object/face observation fallback, and hand-control mode when the local vision dependencies are available.",
    ].join("\n");
  }
  if (/\b(edit|trim|cut|export|convert|compress|caption|subtitle|improve|enhance|work\s+on|use|fix|debug|build|test)\b/i.test(normalized)
    && /\b(video|clip|movie|audio|song|voice|image|photo|picture|document|pdf|presentation|slides?|code|project|repo|file)\b/i.test(normalized)) {
    return [
      "I understood this as a real application task, not a single hardcoded command.",
      "",
      "I’ll resolve the needed capability, inspect installed apps that can handle it, choose the best available tool, and prepare the file/app workflow. If the right tool is not installed, I’ll propose trusted options and wait for your approval before installing anything.",
    ].join("\n");
  }
  if (targetInfo.usedContext && /\b(write|type)\b/i.test(normalized)) {
    return [
      `I understood this as a continuation of the previous task in ${targetInfo.target}.`,
      "",
      "I’ll focus that app and type the generated content there instead of treating your message as a new unrelated command.",
    ].join("\n");
  }
  if (/\bopen\s+google\s*$/i.test(normalized)) {
    return "I understood that you want Google opened. I’ll launch it in Chrome so you can search or continue from there.";
  }
  if (/\b(?:search|google)\b/i.test(normalized)) {
    const topic = requestedTopic(normalized.replace(/\b(open|google|chrome|edge|browser|search|for)\b/gi, " "));
    return [
      `I understood that you want a web search for ${topic}.`,
      "",
      "I’ll open the browser with a Google search for that topic, so you can review the results directly.",
    ].join("\n");
  }
  if (/\bnotepad\b/i.test(normalized) && /\b(write|type)\b/i.test(normalized)) {
    return [
      "I understood that you want Notepad opened and content written inside it.",
      "",
      "I’ll open or focus Notepad, click into the editor area, then paste the generated text. If Notepad is already open, I’ll continue in that window.",
    ].join("\n");
  }
  if (/\bminimize\s+all\s+windows?\b/i.test(normalized) || /\bminimize\s+all\s+window\b/i.test(normalized)) {
    return "I’ll minimize all windows.";
  }
  if (/\bmove\s+(?:my\s+)?(?:mouse|pointer|cursor)\b/i.test(normalized)) {
    return "I understood that you want mouse movement. I’ll move the pointer using the Windows connector; if you give coordinates or an app name, I can target it more precisely.";
  }
  if (/\b(maximize|minimize|restore|close|focus|click|move(?: my)? pointer)\b/i.test(normalized)) {
    const target = edgeTarget(normalized) || "the requested window";
    return `I understood this as window control for ${target}. I’ll focus the matching window first when possible, then perform the requested action.`;
  }
  if (/\bnotepad\b/i.test(normalized)) {
    return "I understood that you want Notepad opened. I’ll launch Notepad or focus the existing Notepad window if it is already running.";
  }
  return [
    "I understood this as a PC action.",
    "",
    "I’ll send it to the Windows connector and use the safest matching action I can infer. If the command is too vague, I’ll ask for the missing app, website, or target instead of guessing.",
  ].join("\n");
}

function edgeBlockedAnswer(input: string, reason?: string) {
  const normalized = input.trim();
  const suffix = [
    "",
    "I can’t run the PC action yet because the Windows Edge connector is offline.",
    "",
    "Start it with:",
    "cd C:\\Users\\gokul\\Downloads\\projects\\jarvis_v3_complete\\nexora_os",
    "powershell -ExecutionPolicy Bypass -File .\\scripts\\start-edge-agent.ps1",
    "",
    "After it shows the device as online, send the same command again and I’ll execute it.",
  ].join("\n");
  if (isCameraAnswerQuestion(normalized)) {
    return [
      "I understood that you want me to look through the camera and answer from what I see.",
      "That requires the local Windows connector because the camera is on your PC.",
      suffix,
    ].join("\n");
  }
  if (isScreenShareQuestion(normalized)) {
    return [
      "I understood that you want screen sharing or a screenshot for mobile viewing.",
      "That needs the local connector to capture your Windows screen safely.",
      suffix,
    ].join("\n");
  }
  if (isVisionQuestion(normalized) || /\b(vision|camera|webcam|gesture|hand\s+control)\b/i.test(normalized)) {
    return [
      "I understood that you want live vision with the camera, name box, and gesture/hand control.",
      "I can open that overlay once the connector is running on your PC.",
      suffix,
    ].join("\n");
  }
  if (/\b(minimize|hide)\s+(all\s*)?$/i.test(normalized) || /\b(minimize|hide)\s+(all\s+)?(apps?|applications?|programs?|windows?)\b/i.test(normalized)) {
    return [
      "I understood that you want all open windows minimized.",
      "The correct action is to use Windows’ minimize-all shell command, which clears the desktop without closing apps.",
      suffix,
    ].join("\n");
  }
  if (/\bmove\s+(?:my\s+)?(?:mouse|pointer|cursor)\b/i.test(normalized)) {
    return [
      "I understood that you want the mouse pointer moved.",
      "If you give coordinates or an app name, I can target the pointer more precisely once the connector is online.",
      suffix,
    ].join("\n");
  }
  if (/\bnotepad\b/i.test(normalized) && /\b(write|type)\b/i.test(normalized)) {
    return [
      "I understood that you want Notepad opened and text written inside it.",
      "When the connector is online, I’ll open or focus Notepad, click into the editor area, and paste the generated content.",
      suffix,
    ].join("\n");
  }
  if (/\b(?:search|google)\b/i.test(normalized)) {
    const topic = requestedTopic(normalized.replace(/\b(open|google|chrome|edge|browser|search|for)\b/gi, " "));
    return [
      `I understood that you want me to search the web for ${topic}.`,
      "When the connector is online, I’ll open the browser and load a Google search for that topic.",
      suffix,
    ].join("\n");
  }
  const latestFile = normalized.match(/\b(?:open|show|find)\s+(?:the\s+)?(?:newest|latest|recent)\s+([a-z0-9]+)\s*(?:file|document)?\b/i)?.[1];
  if (latestFile) {
    return [
      `I understood that you want me to find and open the newest .${latestFile.toLowerCase()} file.`,
      "This uses the open-world file primitive: I’ll search your Downloads by modified time, pick the newest matching file, and open it with the default Windows app.",
      suffix,
    ].join("\n");
  }
  const openTarget = normalized.match(/\b(?:open|launch|start)\s+([a-z0-9 ._-]+)/i)?.[1]
    ?.replace(/\s+(and|then)\s+.*$/i, "")
    .trim();
  if (openTarget) {
    return [
      `I understood that you want me to open ${openTarget}.`,
      "This now uses the open-world application primitive: I’ll ask Windows to launch or focus the matching app instead of needing a custom hard-coded function for that exact app.",
      suffix,
    ].join("\n");
  }
  if (/^(open|launch|start)\s*$/i.test(normalized)) {
    return [
      "I understood that you want me to open something, but the target is missing.",
      "Tell me the app, website, or file name — for example “open Paint”, “open Gmail”, or “open the newest PDF”.",
      suffix,
    ].join("\n");
  }
  if (/\b(click|focus|maximize|minimize|restore|close)\b/i.test(normalized)) {
    return [
      "I understood that you want Windows window control.",
      "I’ll identify the target window, focus it if needed, then apply the requested action.",
      suffix,
    ].join("\n");
  }
  return [
    "I understood this as a Windows PC action.",
    "I need the local connector online before I can safely touch apps, windows, mouse, keyboard, camera, or screen capture.",
    suffix,
  ].join("\n");
}

async function events(ctx: RouteContext) {
  if (!ctx.env.DB) return json({ events: [], reason: "D1 binding is not configured" });
  const rows = await ctx.env.DB.prepare("SELECT * FROM events ORDER BY created_at DESC LIMIT 80").all();
  return json({ events: rows.results ?? [] });
}

async function voiceTranscribe(ctx: RouteContext) {
  return json({
    status: "BROWSER_STT_RECOMMENDED",
    server_stt: groqProviderStatus(ctx.env).health === "READY" ? "READY_FOR_MULTIPART_EXTENSION" : "UNCONFIGURED",
    browser_stt: "AVAILABLE",
    reason: "The live web app uses browser SpeechRecognition for real-time STT. Server STT requires an audio upload route plus a configured provider secret.",
  });
}

async function voiceSpeak() {
  return json({
    status: "BROWSER_TTS_AVAILABLE",
    browser_tts: "AVAILABLE",
    server_tts: "UNCONFIGURED",
    reason: "The live web app uses browser SpeechSynthesis for spoken replies. No fake audio file is returned by the Worker.",
  });
}

async function memorySearch(ctx: RouteContext) {
  const body = await ctx.request.json().catch(() => ({})) as { query?: string; text?: string; limit?: number };
  const query = String(body.query ?? body.text ?? "").trim();
  const limit = Math.max(1, Math.min(50, Number(body.limit || 10)));
  const items = await searchMemories(ctx.env, query, limit);
  return json({ items, entries: items, query, count: items.length, status: ctx.env.DB ? "READY" : "UNCONFIGURED" });
}

async function mcpList(ctx: RouteContext) {
  const templates = mcpTemplates();
  if (!ctx.env.DB) return json({ connections: [], templates, status: "UNCONFIGURED", available_templates: templates.length });
  const rows = await ctx.env.DB.prepare("SELECT id, name, scope, status, metadata, updated_at FROM mcp_connections ORDER BY updated_at DESC LIMIT 500").all();
  return json({
    connections: rows.results ?? [],
    templates,
    status: "READY",
    available_templates: templates.length,
    connected_count: rows.results?.length ?? 0,
  });
}

async function mcpCreate(ctx: RouteContext) {
  const body = await ctx.request.json().catch(() => ({})) as { name?: string; template_id?: string; scope?: string; url?: string; command?: string; metadata?: Record<string, unknown> };
  const template = body.template_id ? mcpTemplates().find((item) => item.id === body.template_id) : undefined;
  const name = String(body.name || template?.name || "").trim();
  if (!name) return json({ error: "name is required" }, { status: 422 });
  const scope = body.scope || "user";
  const metadata = {
    template_id: template?.id,
    category: template?.category,
    auth: template?.auth,
    url: body.url,
    command: body.command,
    setup: template?.setup,
    description: template?.description,
    tools: template?.tools,
    ...(body.metadata ?? {}),
  };
  const status = body.url || body.command ? "REGISTERED" : "UNCONFIGURED";
  if (ctx.env.DB) {
    if (template?.id) {
      const existing = await ctx.env.DB.prepare(
        "SELECT id, name, scope, status, metadata, updated_at FROM mcp_connections WHERE json_extract(metadata, '$.template_id') = ?1 ORDER BY updated_at DESC LIMIT 1",
      ).bind(template.id).first<Record<string, unknown>>();
      if (existing) {
        const merged = { ...JSON.parse(String(existing.metadata || "{}")), ...metadata };
        await ctx.env.DB.prepare(
          "UPDATE mcp_connections SET name = ?1, scope = ?2, status = ?3, metadata = ?4, updated_at = ?5 WHERE id = ?6",
        ).bind(name, scope, status, JSON.stringify(merged), now(), String(existing.id)).run();
        await recordEvent(ctx.env, "mcp.registered_existing", { id: existing.id, name, metadata: merged }, "cloud", String(existing.id));
        return json({ id: existing.id, name, scope, status, metadata: merged, existing: true }, { status: 200 });
      }
    }
    const id = `mcp_${crypto.randomUUID()}`;
    await ctx.env.DB.prepare(
      `INSERT INTO mcp_connections (id, name, scope, status, metadata, updated_at)
       VALUES (?1, ?2, ?3, ?4, ?5, ?6)`,
    ).bind(id, name, scope, status, JSON.stringify(metadata), now()).run();
    await recordEvent(ctx.env, "mcp.registered", { id, name, metadata }, "cloud", id);
    return json({ id, name, scope, status, metadata, existing: false }, { status: 202 });
  }
  return json({ id: `mcp_preview_${crypto.randomUUID()}`, name, scope, status: "UNCONFIGURED", metadata, existing: false }, { status: 202 });
}

async function mcpConfigureAll(ctx: RouteContext) {
  const templates = mcpTemplates();
  if (!ctx.env.DB) {
    return json({
      status: "UNCONFIGURED",
      configured: 0,
      skipped: 0,
      total_templates: templates.length,
      reason: "D1 database binding is not configured.",
    }, { status: 503 });
  }

  const existingRows = await ctx.env.DB.prepare(
    "SELECT name, metadata FROM mcp_connections ORDER BY updated_at DESC LIMIT 500",
  ).all();
  const existingTemplateIds = new Set<string>();
  const existingNames = new Set<string>();
  for (const row of existingRows.results ?? []) {
    const name = String((row as Record<string, unknown>).name || "");
    if (name) existingNames.add(name.toLowerCase());
    const raw = String((row as Record<string, unknown>).metadata || "{}");
    try {
      const metadata = JSON.parse(raw) as Record<string, unknown>;
      if (metadata.template_id) existingTemplateIds.add(String(metadata.template_id));
    } catch {
      // Ignore malformed legacy metadata and use the name fallback.
    }
  }

  let configured = 0;
  let skipped = 0;
  const created: Array<{ id: string; name: string; status: string }> = [];
  const timestamp = now();
  for (const template of templates) {
    if (existingTemplateIds.has(template.id) || existingNames.has(template.name.toLowerCase())) {
      skipped += 1;
      continue;
    }
    const id = `mcp_${crypto.randomUUID()}`;
    const metadata = {
      template_id: template.id,
      category: template.category,
      auth: template.auth,
      tools: template.tools,
      setup: template.setup,
      description: template.description,
    };
    await ctx.env.DB.prepare(
      `INSERT INTO mcp_connections (id, name, scope, status, metadata, updated_at)
       VALUES (?1, ?2, ?3, ?4, ?5, ?6)`,
    ).bind(id, template.name, "user", "UNCONFIGURED", JSON.stringify(metadata), timestamp).run();
    configured += 1;
    created.push({ id, name: template.name, status: "UNCONFIGURED" });
  }
  await recordEvent(ctx.env, "mcp.bulk_configured", {
    configured,
    skipped,
    total_templates: templates.length,
  }, "cloud", `mcp_bulk_${crypto.randomUUID()}`);
  return json({
    status: "READY",
    configured,
    skipped,
    total_templates: templates.length,
    total_registered_after: (existingRows.results?.length ?? 0) + configured,
    created,
    truth: "All MCP templates are registered as UNCONFIGURED. Add OAuth/API credentials before live external account access.",
  }, { status: 202 });
}

async function mcpStatus(ctx: RouteContext) {
  const listed = await mcpList(ctx);
  const payload = await listed.clone().json() as { connections?: unknown[]; templates?: McpTemplate[]; status?: string };
  const runtimeAccounts = await mcpRuntimeAccountStatus(ctx.env);
  return json({
    status: payload.status ?? "READY",
    connected_servers: payload.connections?.length ?? 0,
    available_templates: payload.templates?.length ?? mcpTemplates().length,
    total_tools: (payload.templates ?? mcpTemplates()).reduce((sum, item) => sum + item.tools.length, 0),
    runtime_live_accounts: runtimeAccounts.filter((item) => item.runtime_status === "READY").length,
    runtime_accounts: runtimeAccounts,
    truth: "Templates are available immediately; OAuth/API-key connectors remain unconfigured until credentials are added.",
  });
}

function hasSecret(value: unknown) {
  return typeof value === "string" && value.trim().length > 0;
}

const GOOGLE_OAUTH_SCOPES = [
  "openid",
  "email",
  "profile",
  "https://www.googleapis.com/auth/gmail.readonly",
  "https://www.googleapis.com/auth/drive.metadata.readonly",
  "https://www.googleapis.com/auth/calendar.readonly",
  "https://www.googleapis.com/auth/contacts.readonly",
];

function googleOAuthTokenKey() {
  return "oauth:google:default";
}

async function hasStoredGoogleToken(env: Env) {
  if (!env.CACHE) return false;
  const raw = await env.CACHE.get(googleOAuthTokenKey());
  if (!raw) return false;
  try {
    const payload = JSON.parse(raw) as Record<string, unknown>;
    return hasSecret(payload.refresh_token) || hasSecret(payload.access_token);
  } catch {
    return false;
  }
}

async function mcpRuntimeAccountStatus(env: Env) {
  const googleOAuthReady = hasSecret(env.GOOGLE_CLIENT_ID) && hasSecret(env.GOOGLE_CLIENT_SECRET);
  const googleTokenReady = await hasStoredGoogleToken(env);
  return [
    {
      id: "google",
      name: "Google Account",
      services: ["Gmail", "Google Calendar", "Google Drive", "Google Contacts"],
      codex_connector_status: "CONNECTED_IN_CODEX_IF_AUTHORIZED",
      runtime_status: googleOAuthReady && (googleTokenReady ||
        hasSecret(env.GOOGLE_REFRESH_TOKEN) ||
        hasSecret(env.GMAIL_REFRESH_TOKEN) ||
        hasSecret(env.GOOGLE_DRIVE_REFRESH_TOKEN) ||
        hasSecret(env.GOOGLE_CALENDAR_REFRESH_TOKEN)
      ) ? "READY" : "NEEDS_WORKER_OAUTH",
      required_worker_secrets: ["GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REFRESH_TOKEN or per-service refresh tokens"],
      note: "Codex plugins can be connected in this chat, but the deployed AERIS Worker needs its own OAuth token bridge before it can call Google services from the web app.",
    },
    {
      id: "github",
      name: "GitHub",
      services: ["Repositories", "Issues", "Pull Requests", "Actions"],
      codex_connector_status: "CONNECTED_IN_CODEX_IF_AUTHORIZED",
      runtime_status: hasSecret(env.GITHUB_TOKEN) ? "READY" : "NEEDS_WORKER_TOKEN",
      required_worker_secrets: ["GITHUB_TOKEN"],
      note: "AERIS needs a fine-grained GitHub token or OAuth app secret stored as a Cloudflare secret to use GitHub directly.",
    },
  ];
}

function baseUrlFromRequest(request: Request) {
  const url = new URL(request.url);
  return `${url.protocol}//${url.host}`;
}

function googleMcpSetup(request: Request) {
  const baseUrl = baseUrlFromRequest(request);
  const redirectUri = `${baseUrl}/api/oauth/google/callback`;
  return {
    provider: "google",
    status: "SETUP_REQUIRED",
    redirect_uri: redirectUri,
    authorized_javascript_origin: baseUrl,
    worker_url: baseUrl,
    cloudflare_secrets: [
      "GOOGLE_CLIENT_ID",
      "GOOGLE_CLIENT_SECRET",
      "GOOGLE_REFRESH_TOKEN",
    ],
    optional_per_service_refresh_tokens: [
      "GMAIL_REFRESH_TOKEN",
      "GOOGLE_DRIVE_REFRESH_TOKEN",
      "GOOGLE_CALENDAR_REFRESH_TOKEN",
      "GOOGLE_CONTACTS_REFRESH_TOKEN",
    ],
    apis_to_enable: [
      "Gmail API",
      "Google Drive API",
      "Google Calendar API",
      "People API",
    ],
    recommended_testing_scopes: [
      "openid",
      "email",
      "profile",
      "https://www.googleapis.com/auth/gmail.readonly",
      "https://www.googleapis.com/auth/drive.metadata.readonly",
      "https://www.googleapis.com/auth/calendar.readonly",
      "https://www.googleapis.com/auth/contacts.readonly",
    ],
    note: "This endpoint gives the exact values to paste into Google Cloud Console. OAuth callback handling still needs user consent and token storage before Google tools become live.",
  };
}

async function mcpAccountStatus(ctx: RouteContext) {
  const accounts = await mcpRuntimeAccountStatus(ctx.env);
  return json({
    status: "READY",
    accounts,
    google_setup: googleMcpSetup(ctx.request),
    safe_setup: [
      "Do not paste OAuth secrets in chat.",
      "Use Cloudflare dashboard secrets or wrangler secret put for Worker runtime tokens.",
      "After secrets are added, AERIS can mark the matching account runtime as READY.",
    ],
  });
}

async function mcpGoogleSetup(ctx: RouteContext) {
  return json(googleMcpSetup(ctx.request));
}

async function googleOAuthStart(ctx: RouteContext) {
  if (!hasSecret(ctx.env.GOOGLE_CLIENT_ID) || !hasSecret(ctx.env.GOOGLE_CLIENT_SECRET)) {
    return html(
      "<h1>AERIS Google OAuth is not ready</h1><p>Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET with wrangler secret put first.</p>",
      { status: 503 },
    );
  }
  if (!ctx.env.CACHE) {
    return html("<h1>AERIS Google OAuth is not ready</h1><p>KV CACHE binding is required to store OAuth state and tokens.</p>", { status: 503 });
  }
  const setup = googleMcpSetup(ctx.request);
  const state = crypto.randomUUID();
  await ctx.env.CACHE.put(`oauth:google:state:${state}`, JSON.stringify({ created_at: now() }), { expirationTtl: 600 });
  const params = new URLSearchParams({
    client_id: String(ctx.env.GOOGLE_CLIENT_ID),
    redirect_uri: setup.redirect_uri,
    response_type: "code",
    scope: GOOGLE_OAUTH_SCOPES.join(" "),
    access_type: "offline",
    prompt: "consent",
    include_granted_scopes: "true",
    state,
  });
  return Response.redirect(`https://accounts.google.com/o/oauth2/v2/auth?${params.toString()}`, 302);
}

async function googleOAuthCallback(ctx: RouteContext) {
  const url = new URL(ctx.request.url);
  const code = url.searchParams.get("code");
  const state = url.searchParams.get("state");
  const error = url.searchParams.get("error");
  if (error) {
    return html(`<h1>Google authorization failed</h1><p>${error}</p>`, { status: 400 });
  }
  if (!code || !state) {
    return html("<h1>Google authorization failed</h1><p>Missing code or state.</p>", { status: 400 });
  }
  if (!ctx.env.CACHE) {
    return html("<h1>Google authorization failed</h1><p>KV CACHE binding is unavailable.</p>", { status: 503 });
  }
  const stateKey = `oauth:google:state:${state}`;
  const savedState = await ctx.env.CACHE.get(stateKey);
  if (!savedState) {
    return html("<h1>Google authorization failed</h1><p>OAuth state expired or did not match. Start again from /api/oauth/google/start.</p>", { status: 400 });
  }
  await ctx.env.CACHE.delete(stateKey);
  const setup = googleMcpSetup(ctx.request);
  const tokenResponse = await fetch("https://oauth2.googleapis.com/token", {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({
      code,
      client_id: String(ctx.env.GOOGLE_CLIENT_ID || ""),
      client_secret: String(ctx.env.GOOGLE_CLIENT_SECRET || ""),
      redirect_uri: setup.redirect_uri,
      grant_type: "authorization_code",
    }),
  });
  const tokenPayload = await tokenResponse.json().catch(() => ({})) as Record<string, unknown>;
  if (!tokenResponse.ok) {
    const errorDescription = String(tokenPayload.error_description || "");
    const invalidClientHint = tokenPayload.error === "invalid_client"
      ? `<p><strong>Most likely fix:</strong> your Cloudflare <code>GOOGLE_CLIENT_SECRET</code> does not match the OAuth Client Secret for this exact Google OAuth client. Copy the value from Google Console → APIs & Services → Credentials → your Web application OAuth client → <strong>Client secret</strong>, then run:</p>
        <pre>npx wrangler secret put GOOGLE_CLIENT_SECRET</pre>
        <p>If you accidentally pasted the Client ID into the secret, token exchange will fail exactly like this.</p>`
      : "";
    return html(
      `<main style="font-family:system-ui,Segoe UI,Arial,sans-serif;max-width:860px;margin:40px auto;padding:24px;line-height:1.55">
        <h1>Google connection could not finish</h1>
        <p>Google rejected the OAuth token exchange.</p>
        <pre style="white-space:pre-wrap;background:#111827;color:#e5e7eb;padding:16px;border-radius:12px">${JSON.stringify(tokenPayload, null, 2)}</pre>
        ${invalidClientHint}
        <h2>Required Google Console settings</h2>
        <ol>
          <li>Application type must be <strong>Web application</strong>.</li>
          <li>Authorized redirect URI must exactly be:<br><code>${setup.redirect_uri}</code></li>
          <li>Cloudflare secrets must be from the same OAuth client:
            <pre>npx wrangler secret put GOOGLE_CLIENT_ID
npx wrangler secret put GOOGLE_CLIENT_SECRET</pre>
          </li>
          <li>After updating the secret, open <code>/api/oauth/google/start</code> again.</li>
        </ol>
        ${errorDescription ? `<p><strong>Google detail:</strong> ${errorDescription}</p>` : ""}
      </main>`,
      { status: 400 },
    );
  }
  await ctx.env.CACHE.put(googleOAuthTokenKey(), JSON.stringify({
    ...tokenPayload,
    provider: "google",
    scopes: GOOGLE_OAUTH_SCOPES,
    updated_at: now(),
  }), { expirationTtl: 60 * 60 * 24 * 365 });
  return html(`
    <main style="font-family: system-ui, sans-serif; max-width: 720px; margin: 48px auto; line-height: 1.5;">
      <h1>Google MCP connected to AERIS</h1>
      <p>Google OAuth completed and the Worker token was saved in Cloudflare KV.</p>
      <p>Return to <a href="/mcp">AERIS MCP Servers</a> and click refresh. Google runtime should now show READY.</p>
      <p style="color:#666">If it still shows NEEDS_WORKER_OAUTH, Google did not return a refresh token. Start again from /api/oauth/google/start and keep prompt=consent.</p>
    </main>
  `);
}

async function mcpTools(ctx: RouteContext) {
  const templates = mcpTemplates();
  return json({
    tools: templates.flatMap((template) => template.tools.map((tool) => ({
      name: tool,
      description: `${template.name}: ${tool} template tool. Requires ${template.auth} setup before live execution.`,
      inputSchema: { type: "object", properties: { query: { type: "string" } } },
      _server: template.id,
      status: "TEMPLATE",
    }))),
    servers: templates,
    status: "TEMPLATE_CATALOG",
  });
}

async function automations(ctx: RouteContext) {
  if (!ctx.env.DB) return json({ automations: [], status: "UNCONFIGURED" });
  const rows = await ctx.env.DB.prepare(
    "SELECT id, name, status, definition, created_at, updated_at FROM workflows WHERE json_extract(definition, '$.kind') = 'automation' ORDER BY updated_at DESC LIMIT 50",
  ).all();
  return json({ automations: rows.results ?? [], status: "READY" });
}

async function createAutomation(ctx: RouteContext) {
  const body = await ctx.request.json().catch(() => ({})) as { name?: string; prompt?: string; schedule?: string };
  const name = String(body.name || body.prompt || "Untitled automation").trim();
  const id = `automation_${crypto.randomUUID()}`;
  const definition = { kind: "automation", prompt: body.prompt || name, schedule: body.schedule || "manual", requires_confirmation: true };
  if (ctx.env.DB) {
    await ctx.env.DB.prepare(
      `INSERT INTO workflows (id, name, status, definition, created_at, updated_at)
       VALUES (?1, ?2, ?3, ?4, ?5, ?6)`,
    ).bind(id, name, "CREATED", JSON.stringify(definition), now(), now()).run();
    await recordEvent(ctx.env, "automation.created", { id, name, definition }, "cloud", id);
  }
  return json({ id, name, status: "CREATED", definition }, { status: 202 });
}

async function skills(ctx: RouteContext) {
  if (!ctx.env.DB) return json({ skills: [], status: "UNCONFIGURED" });
  const rows = await ctx.env.DB.prepare("SELECT id, name, status, manifest, created_at FROM skills ORDER BY created_at DESC LIMIT 50").all();
  return json({
    skills: rows.results ?? [
      { id: "memory-learning", name: "Learning Memory", status: "AVAILABLE" },
      { id: "workflow-builder", name: "Workflow Builder", status: "AVAILABLE" },
      { id: "edge-control", name: "Windows Edge Control", status: "AVAILABLE" },
    ],
    status: "READY",
  });
}

const routes: Array<[string, RegExp, Handler]> = [
  ["GET", /^\/health$/, health],
  ["GET", /^\/api\/runtime\/identity$/, identity],
  ["GET", /^\/api\/runtime\/state$/, runtimeState],
  ["POST", /^\/api\/runtime\/command$/, runtimeCommand],
  ["GET", /^\/api\/brain\/status$/, brainStatus],
  ["GET", /^\/api\/brain\/events$/, brainEvents],
  ["GET", /^\/api\/neural\/status$/, neuralStatus],
  ["POST", /^\/api\/chat$/, chat],
  ["POST", /^\/api\/commands$/, commands],
  ["GET", /^\/api\/tasks$/, tasks],
  ["GET", /^\/api\/goals\/(?<id>[a-zA-Z0-9_-]{1,128})$/, goalRoute],
  ["POST", /^\/api\/goals\/(?<id>[a-zA-Z0-9_-]{1,128})\/(?<operation>pause|resume|cancel|complete)$/, goalRoute],
  ["GET", /^\/api\/tasks\/(?<id>[^/]+)$/, taskById],
  ["GET", /^\/api\/events$/, events],
  ["GET", /^\/api\/agents$/, agents],
  ["POST", /^\/api\/agents$/, () => json({ status: "NOT_CONFIGURED", message: "Cloud agent creation is not enabled." }, { status: 503 })],
  ["GET", /^\/api\/memory$/, memory],
  ["GET", /^\/api\/memory\/conversations$/, memoryConversations],
  ["GET", /^\/api\/workflows$/, workflows],
  ["POST", /^\/api\/workflows$/, createWorkflow],
  ["GET", /^\/api\/automations$/, automations],
  ["POST", /^\/api\/automations$/, createAutomation],
  ["GET", /^\/api\/knowledge$/, knowledge],
  ["POST", /^\/api\/learning\/internet$/, internetLearn],
  ["GET", /^\/api\/learning\/sessions$/, learningSessions],
  ["GET", /^\/api\/models$/, models],
  ["GET", /^\/api\/providers$/, providers],
  ["GET", /^\/api\/capabilities$/, capabilities],
  ["GET", /^\/api\/connectors$/, connectors],
  ["GET", /^\/api\/plugins$/, plugins],
  ["GET", /^\/api\/diagnostics$/, diagnostics],
  ["GET", /^\/api\/security\/emergency-status$/, emergencyStatus],
  ["POST", /^\/api\/security\/emergency-stop$/, emergencyStop],
  ["POST", /^\/api\/security\/emergency-stop\/clear$/, emergencyClear],
  ["POST", /^\/api\/voice\/transcribe$/, voiceTranscribe],
  ["POST", /^\/api\/voice\/speak$/, voiceSpeak],
  ["POST", /^\/api\/media\/generate$/, mediaGenerate],
  ["GET", /^\/api\/edge\/devices$/, edgeDevices],
  ["POST", /^\/api\/edge\/register$/, edgeRegister],
  ["GET", /^\/api\/edge\/tasks\/next$/, edgeNextTask],
  ["POST", /^\/api\/edge\/tasks\/result$/, edgeTaskResult],
  ["GET", /^\/api\/edge\/emergency-status$/, emergencyStatus],
  ["GET", /^\/api\/edge\/screen\/latest$/, edgeScreenLatest],
  ["POST", /^\/api\/edge\/screen\/capture$/, edgeScreenCapture],
  ["POST", /^\/api\/edge\/remote\/click$/, edgeRemoteClick],
  ["POST", /^\/api\/edge\/remote\/move$/, edgeRemoteMove],
  ["POST", /^\/api\/edge\/remote\/type$/, edgeRemoteType],
  ["POST", /^\/api\/memory\/search$/, memorySearch],
  ["GET", /^\/api\/mcp$/, mcpList],
  ["POST", /^\/api\/mcp$/, mcpCreate],
  ["POST", /^\/api\/mcp\/configure-all$/, mcpConfigureAll],
  ["GET", /^\/api\/mcp\/status$/, mcpStatus],
  ["GET", /^\/api\/mcp\/account-status$/, mcpAccountStatus],
  ["GET", /^\/api\/mcp\/google\/setup$/, mcpGoogleSetup],
  ["GET", /^\/api\/oauth\/google\/start$/, googleOAuthStart],
  ["GET", /^\/api\/oauth\/google\/callback$/, googleOAuthCallback],
  ["GET", /^\/api\/mcp\/tools$/, mcpTools],
  ["GET", /^\/api\/skills$/, skills],
];

export async function routeRequest(request: Request, env: Env): Promise<Response> {
  const url = new URL(request.url);
  const denied = await authorizeRequest(request, env);
  if (denied) return denied;
  if (request.method === "POST" && [
    "/api/chat", "/api/commands", "/api/runtime/command",
    "/api/edge/remote/click", "/api/edge/remote/move", "/api/edge/remote/type",
    "/api/edge/screen/capture",
  ].includes(url.pathname)) {
    const status = await sessionFetch(env, "/edge/emergency-status");
    if (!status?.ok) {
      return json({ ok: false, status: "BLOCKED", reason: "EMERGENCY_STATUS_UNAVAILABLE" }, { status: 503 });
    }
    const stop = await status.json().catch(() => null) as { active?: boolean } | null;
    if (!stop || typeof stop.active !== "boolean") {
      return json({ ok: false, status: "BLOCKED", reason: "EMERGENCY_STATUS_UNAVAILABLE" }, { status: 503 });
    }
    if (stop.active) {
      return json({ ok: false, status: "BLOCKED", reason: "EMERGENCY_STOP" }, { status: 423 });
    }
  }
  const requestId = crypto.randomUUID();
  for (const [method, pattern, handler] of routes) {
    const match = url.pathname.match(pattern);
    if (request.method === method && match) {
      return handler({ request, env, params: match.groups ?? {}, requestId });
    }
  }
  if (url.pathname === "/ws/session") {
    const stub = sessionStub(env);
    if (!stub) return json({ error: "AERIS_SESSION binding is not configured" }, { status: 503 });
    return stub.fetch("https://aeris.session/ws", request);
  }
  if (url.pathname === "/ws/runtime") {
    const stub = sessionStub(env);
    if (!stub) return json({ error: "AERIS_SESSION binding is not configured" }, { status: 503 });
    return stub.fetch("https://aeris.session/ws", request);
  }
  if (url.pathname === "/edge/ws") {
    const stub = sessionStub(env);
    if (!stub) return json({ error: "AERIS_SESSION binding is not configured" }, { status: 503 });
    return stub.fetch("https://aeris.session/ws", request);
  }
  if (env.ASSETS) return env.ASSETS.fetch(request);
  return json({ error: "not found" }, { status: 404 });
}
