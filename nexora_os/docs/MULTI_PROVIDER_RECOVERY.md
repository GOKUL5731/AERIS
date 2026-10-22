# Multi-provider recovery: implementation status

## Implemented and tested

- LOCAL_COMPATIBLE adapter for an existing loopback OpenAI-compatible server.
  Model listing is DISCOVERED; READY requires an actual text inference probe.
  It does not install, launch, or download a model. Ollama is optional.
- Explicit zero-cost enforcement, local-only privacy routing, capability filtering,
  tool-only responses, structured-output requests, and a 60-second failure breaker.
- Provider redirects and non-JSON responses fail closed. Unknown cloud cost remains blocked.
- Hugging Face catalog discovery is CATALOG_ONLY and CREDITS_REQUIRED, not free inference.
- SQLite execution-event replay, with proof metadata but no input text or screen pixels.
  GET /api/brain/events?source=edge&after=0&limit=80 on the local runtime.
- Failed actions excluded from imitation targets; pre-action feature allowlists;
  goal-disjoint temporal holdout; no training-set evaluation fallback.
- Promotion blocked until independent controller and safety evaluation exists.
  Unknown safety metrics are null, not a fabricated zero.
- Durable cloud goals and local SQLite goal sessions, follow-up goal IDs,
  pause/resume/cancel, verified completion gates, and old-connector protocol gating.
- Local chat GUI operations use the Edge journaled executor. Goal window bindings
  include process ID and creation time so reused window handles are rejected.
- Fresh capture IDs before every action; redacted completion batches synchronize
  Edge proof metadata into cloud event history idempotently.
- Brain zoom, keyboard module selection, evidence inspection, idle expiry, 2D
  fallback, and WebGL context-loss handling. Cloud events arrive in completion
  batches; the local journal is available while execution is in progress.
- A model-grounding fallback can select observed UIA controls for unfamiliar
  commands. It requires an existing configured provider. Cloud screen-context
  routing requires both an application and provider approval; coordinates and
  executable code are never accepted from model proposals.
- Local origins and hosts are restricted. Unrelated websites cannot send control
  requests to the loopback API. Startup no longer installs packages or starts
  Ollama implicitly; AERIS_START_OLLAMA=true is an explicit opt-in.

## Existing-runtime configuration

Set AERIS_LOCAL_BASE_URL to the existing server's HTTP loopback endpoint, for
example http://127.0.0.1:8080/v1. Optional AERIS_LOCAL_MODEL selects a discovered
model. The default provider order is LOCAL_COMPATIBLE,OPENROUTER,GROQ,CUSTOM.
AERIS_CLOUD_PROVIDER_ORDER overrides that order. These names configure the local
Python provider manager, not Cloudflare Worker model bindings.

The local adapter currently verifies text inference only. Vision, tool calling,
and structured output remain unavailable for this adapter until capability probes
are implemented. Unsupported requests fail rather than silently dropping content.
Keep AERIS_ZERO_COST_ONLY=true and AERIS_ALLOW_PAID_USAGE=false.

Run `venv/Scripts/python.exe scripts/aeris-doctor.py` from nexora_os to list
missing components and configuration names without printing secrets. Add
`--cloud https://aeris-cloud.aeris-cloud.workers.dev` to check the authenticated
Edge safety endpoint. No installation or inference occurs during the doctor.

## Verification on 2026-10-15

- Full Python suite: 206 passing tests; 33 focused credential/routing/control checks
  pass after the final transport changes.
- Worker routing, Access, goal lifecycle, protocol compatibility, and emergency
  tests pass. Isolated workerd/SQLite smoke validates concurrent goal resolution,
  pause/resume, duplicate suppression, and verified completion.
- Frontend typecheck/build pass. Browser fixtures pass at 1440, 390, and 320px,
  with nonblank canvas pixels, zoom changes, evidence selection, 2D fallback,
  reduced-motion mode, and goal controls. Images are under docs/artifacts.
- Real local API: Notepad opened, a fresh document received the exact acceptance
  text, the prior tab was preserved, and a later resize follow-up used the same
  goal after server restart. Actual UIA/Win32 postconditions were recorded.
- Exact typing follow-up uses focus + append rather than relaunching the app.
  Independent window inspection can be stale when the owner changes foreground
  state; do not treat those snapshots as current proof.
- These are a partial release candidate's checks, not all-application acceptance.

## Release gates still open

- No installed non-Ollama inference runtime was found in PATH or the project venv.
  Owner requested existing installations only; no installation or download performed.
- Live non-Ollama model inference, complete model-driven multi-step screen planning,
  browser DOM integration, persistent approval management, and neural method-ranker
  promotion evaluation remain open. Local resume currently resumes goal acceptance;
  automatic replay of a paused local multi-action request is not completed.
- No claims of general application acceptance, trained reinforcement learning, or
  production rollout follow from the unit tests. The HTTP model fixture is not live AI.
- The cloud goal/event source changes have not been deployed. No D1 migration or
  production data write was performed. Run the remaining Chrome profile, Canva,
  coding-agent, Office/PDF/file, and system-control acceptance suite before rollout.
