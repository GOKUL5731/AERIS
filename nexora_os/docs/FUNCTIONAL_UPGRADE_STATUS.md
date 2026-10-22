# Functional upgrade status - 2026-10-15

Overall release: PARTIAL. This is an incremental upgrade, not completion of the
entire general-purpose assistant plan. No package or model was installed.

## Implemented in this increment

- The existing local computer executor now checkpoints its selected action
  sequence in SQLite before dispatch. Each verified action advances a cursor;
  step limits, pauses, and interruptions retain the remaining sequence.
- Goal details expose checkpoint and resource metadata without action text.
  Dialog displays pending runs and a Continue from checkpoint icon for PAUSED
  runs. First resume the goal, then explicitly continue its checkpoint.
- POST /api/goals/{goal_id}/runs/{run_id}/resume observes the current desktop
  through the existing agent before executing only remaining actions. It refuses
  uncertain, closed, wrong-goal, or non-paused runs and respects emergency stop.
- A resumed run updates its original task identity. Goal completion also requires
  every persisted execution plan to have verified completion.
- Resource acquisition is transactional and all-or-nothing. The local computer
  path reserves desktop:input; the ledger supports additional file, worktree,
  HTTP, or GPU resource names, but those other executors are not yet integrated.
- A run interrupted inside an action or failing verification is UNCERTAIN and
  cannot be replayed automatically. Leases do not expire into unsafe concurrent
  control. Crash-time reconciliation is still an explicit open workflow.
- Checkpoint events are persisted in the same transaction as cursor changes and
  broadcast through the existing local event bus/WebSocket with stable event IDs.
  GET /api/goals/{goal_id}/events?after=0&limit=100 returns versioned cursor replay.
  Cloud synchronization/acknowledgement of this new outbox is not implemented.
- Existing databases receive a SQLite backup before first ledger schema creation
  when the new migration guard is present. Existing working data is not deleted.
  Action payloads stay in the local journal; metadata replay excludes their text.
- scripts/configure-provider.py prompts for a hidden key and stores it in Windows
  Credential Manager. It makes a free-only probe with a non-sensitive test prompt;
  READY requires the exact expected response, not merely a stored credential.
  Vision and structured actions remain unverified by this text-only probe.
- Launch, focus, typing, and generic connector verification now reject missing
  postconditions and truthy non-Boolean proof fields. An ok flag alone does not
  advance the durable cursor.

## Verified in this increment

- 225 collected Python tests passed. Five legacy constructor-based integration
  classes are not collected by pytest; their acceptance scenarios are not
  included in that count. Deprecation and collection warnings remain.
- Provider-setup checks include refusal to treat a cost block or incorrect probe
  response as readiness; verifier regressions cover missing/malformed proof.
- Worker typecheck passed, plus 10 routing, 13 continuity, 11 visible-control,
  5 acceptance-routing cases and 10 Node tests. These are automated checks, not
  live Windows application acceptance.
- Frontend typecheck and production build passed. The existing large-bundle
  warning remains.
- Browser fixture checks passed at 1440, 390, and 320 px: nonblank brain canvas,
  zoom, evidence selection, overflow, reduced-motion configuration, 2D fallback,
  goal controls, and checkpoint continuation. Fixtures do not prove real actions.
- Live local UI checks without API fixtures passed at 1440 and 320 px. The
  restarted local API returned goal details and schema-version-1 event replay.
- Authenticated production emergency-status returned valid JSON. Unauthenticated
  brain/status, memory, and edge/emergency-status returned HTTP 302 to Access.
  This is not an exhaustive security audit or a production deployment.

Reproduce from the repository root:

```powershell
.\nexora_os\venv\Scripts\python.exe -m pytest nexora_os/tests -q
node nexora_os/scripts/verify-brain-ui.cjs
node nexora_os/scripts/verify-brain-ui.cjs --live
```

The browser script defaults to the development UI on port 5175. The local API and
built UI use port 8000. AERIS_UI_URL can select an explicitly allowed origin.

## Owner provider setup

Run from the repository root in your own terminal, not in chat:

```powershell
.\nexora_os\venv\Scripts\python.exe nexora_os/scripts/configure-provider.py openrouter
```

Enter the API key at the hidden prompt. The script stores the credential and
tests only a discoverable zero-cost model; quota exhaustion does not trigger a
paid retry. Use `openrouter --check-only` to test an already stored key. `groq`
is also supported, but stays blocked when free account/model eligibility cannot
be verified from the adapter's discovery information. This deliberately does not
turn an owner's account-tier assumption into a paid-capable route.

## Release gates still open

- No configured non-Ollama local inference endpoint or alternate cloud credential
  was found by the doctor. Real non-Ollama inference and vision benchmarking
  require owner configuration; do not mistake the HTTP model fixture for AI.
- Full model-driven planning, browser DOM integration, approval persistence,
  crash reconciliation, and scheduling non-desktop executors remain unfinished.
- Memory provenance/correction/export unification, outcome-ranker evaluation and
  promotion, all-page acceptance, optional voice/media/CAD, and device nodes
  remain separate work. Do not claim neural training or universal app support.
- Three consecutive live trials across the named application matrix have not
  been performed in this increment. No personal desktop input was dispatched by
  the new tests; pause/resume execution was exercised with a controlled agent.
- New cloud deployment, D1 backup/migration, cloud outbox sync, and production
  end-to-end acceptance were not performed.

## Continuation - 2026-10-16

The full assistant objective remains active and PARTIAL. The following are real
incremental capabilities, not a replacement definition of the finished system.

### Browser workspace

- /apps now opens a functional local browser workspace instead of only an empty
  registry. Registry access is retained in its own tab.
- A goal and an explicitly approved exact origin create an isolated Chrome
  session. Existing Node/Playwright installations are reused; the current PC
  uses Codex's bundled Playwright. This is not a portable packaged dependency
  and other machines must report UNCONFIGURED if it is absent.
- Sessions use fresh nonpersistent contexts, not the owner's Chrome profile.
  DOM observation returns visible fields with capture IDs. Draft fill requires
  a fresh ID and verifies the exact DOM value after input.
- Password, verification/OTP, payment, and other recognized sensitive fields
  are blocked and rechecked immediately before input. Detached controls fail.
- This release is ISOLATED_DRAFT, not a general browser-action engine. It has no
  submit/click/install/evaluate tool. Ordinary requests are paused after explicit
  navigation; non-GET/HEAD requests, WebSockets, service workers, popups, and
  downloads are blocked/cancelled. This is not an OS-level malware sandbox.
- Sessions can be inspected or closed after leaving the page. Startup reserves
  slots without holding the registry lock during browser I/O. Pending startup
  is cancelled on shutdown. Timeouts never replay the action; cleanup targets
  only the managed worker's descendant process tree.
- Each queued action rechecks goal/emergency status after taking its session
  lock. Emergency stop closes managed sessions. Status polling runs off-loop.

Contracts added: POST /api/goals (objective/session_id/purpose), GET
/api/browser/status, POST /api/browser/sessions (goal_id/url/origins/approved),
POST /api/browser/sessions/{id}/actions (observe/navigate/fill), and DELETE
/api/browser/sessions/{id}. These are local APIs; cloud delivery is not deployed.

### Memory, history, and reasoning

- Memory tabs now filter on the actual memory_type column before limiting rows.
  Read failures return HTTP 503 rather than a successful-looking empty list.
  Mobile tabs, Unix-second timestamps, structured metadata, and error states
  are repaired.
- Local execution and browser results store redacted outcome records with stable
  evidence references, deduplication, and provenance. They exclude typed draft
  content and pixels. Confidence describes the evidence record, not a learned
  success probability. Records remain independently_audited=false and
  training_eligible=false; neural promotion is not enabled.
- purpose=evaluation goals keep acceptance scenarios out of production outcome
  memory. The test runner sends this explicit purpose; backend responses and
  browser actions remain real. Goal completion still requires verified tasks.
- /api/chat stores its user/assistant turns in the session journal. Conversation
  retrieval now supplies the required session ID and uses deterministic row-ID
  tie-breakers when Windows timestamps are equal.
- Dialog restores persisted history. The global command bar hands off once to
  Dialog's session instead of dispatching in a separate global session and
  hiding the result. Refresh/back does not resend its navigation payload.
- Reasoning adapters receive bounded, redacted session history. The canned
  Python-program fallback is removed; no eligible model produces an explicit
  unavailable-model response instead of fabricated inference.
- Full provider-key regex matches are removed rather than retaining the key
  before a REDACTED suffix. Known credential labels are also redacted.
- The functional brain merges local runtime and Edge events using real IDs and
  timestamps. Browser perception/action/verification and memory events carry
  only allowlisted metadata; input text and screenshots are excluded.
- Model readiness is no longer hardcoded true in the runtime snapshot. It
  reflects recent successful text inference, expires after five minutes, and is
  cleared by blocked inference. This is not a vision or tool-calling probe.

### Additional repairs and evidence

- HTML navigation now loads the React shell on legacy JSON route names such as
  /memory and /agents. JSON clients retain those endpoints. Host/origin gates
  are retained outside the HTML routing shortcut.
- The terminal connector no longer interpolates echo text into a shell. Version
  checks use fixed argument arrays with shell=False. This is not general-purpose
  arbitrary terminal execution.
- Built local UI no longer labels itself Cloud Online based solely on build
  mode. Inert header/command-bar buttons now navigate, and the mobile send button
  fits its container.
- The final full collected Python suite passed 256 tests (10 warnings) on
  2026-10-16, including memory/reasoning/success-message regressions. Five legacy
  constructor-based integration classes are still outside pytest collection.
- Real UI -> API -> Chrome draft readback passed three consecutive viewport runs
  at 1440/390/320 after the launch-lock repair. GET and POST autosave attempts
  were blocked and evaluation goals were excluded from learning. The earlier
  combined stress run failed; it is not counted as acceptance.
- Fixture UI checks passed for memory tabs/timestamps/metadata/error handling and
  command single-dispatch/history restoration. API fixtures do not prove model
  inference or physical desktop control. Screenshots are in docs/artifacts.
- Final sequential 3D checks passed at 1440/390/320 with nonblank canvas pixels,
  zoom, evidence selection, actual context-loss recovery, and no overflow. The
  initial no-WebGL 2D fallback and goal controls passed too. Canvas rendering is
  demand-driven rather than continuously rendering while idle.

Current next gates: configure and verify real
non-Ollama inference; add bounded model-driven planning and approved browser
actions; complete durable browser resume/approval workflows, memory correction
and export, broad Windows acceptance, independent learning evaluation, and the
staged authenticated cloud rollout. No new models or packages were installed.

Final local refresh: frontend typecheck and production build passed. Memory UI
fixtures passed at 1440 and 320 pixels, including long evidence identifiers.
The restarted local runtime reports reasoning UNVERIFIED/ready=false until a real
inference succeeds. The read-only OpenRouter credential probe still returned
UNCONFIGURED. No cloud deployment or model inference is claimed by these checks.

### Owner memory controls (2026-10-16 continuation)

- Added local PATCH /api/memory/entries/{id}, DELETE /api/memory/entries/{id},
  and GET /api/memory/export. Scope is global cognitive memory, not conversation
  history or other session stores. Export includes source metadata and correction
  history and uses no-store headers.
- Corrections are transactional, require the expected previous content, preserve
  provenance, and exclude corrected claims from training eligibility. Execution
  outcome records cannot be rewritten. Deletion also removes correction history.
- Existing databases receive a SQLite backup before the additive correction table
  is introduced. UI controls are local-only; cloud controls were not enabled.
- Ten focused memory tests passed, including restart persistence, stale-edit
  rejection, evidence immutability, export, deletion, and session isolation.
  Frontend typecheck and build passed. This is not a rerun of the full suite.
- The environment rejected restarting the existing backend. New routes are source
  and TestClient verified, not verified in the currently running backend process.
- Desktop (1440px) and mobile (320px) fixture UI checks passed correction/save,
  confirmed deletion, error handling, metadata rendering, and overflow checks.
  These fixtures do not establish live persistence through the running backend.

### Local reasoning recall (2026-10-16 continuation)

- Added bounded parameterized lexical retrieval of semantic, procedural, project,
  and preference memories. Recall respects session scope plus shared global
  memory, returns source/ID references, and reads current corrected content.
  Deletion removes future recall; correction history is not used as current data.
- Local reasoning receives at most five 1000-character memory excerpts, redacted
  and marked as untrusted reference data, never permissions. Cloud fallback does
  not receive those excerpts. This is lexical recall, not embedding retrieval or
  model training, and does not yet influence the desktop planner.
- Twenty focused memory/reasoning tests passed, including restart recall,
  correction/deletion, isolation, redaction and private-memory cloud exclusion.
  Model calls in these tests are controlled adapters, not live inference.
- The running backend has not been restarted since these source changes. No
  production deployment or live-model acceptance is claimed.

### Uncertain-input recovery repair (2026-10-16 continuation)

- Desktop typing now aggregates input evidence across all returned action records.
  A missing receipt or an exception after dispatch begins remains input_sent=null,
  not a false assertion that no input occurred.
- Typing and visual-action recovery require the exact boolean input_sent=false
  before retrying. Missing, true, numeric, or string values cannot authorize a
  repeat. This prevents duplicate typing after failed readback or lost receipts.
- Thirty-four focused computer-agent, desktop sensory/motor, and truthful-control
  tests passed. Includes explicit no-input focus recovery and uncertain receipt
  regressions using controlled connectors; no physical desktop action was used.
  Running-process reload and broad live application acceptance remain unverified.

### Content generation versus literal typing (2026-10-16 continuation)

- Removed the desktop intent interpreter's canned topic paragraph. Content
  requests now require actual successful model generation; absent output produces
  MODEL_REQUIRED before launching, focusing, or typing. A blocked plan cannot
  yield an executable sequence. Previously checkpointed actions remain subject
  to the existing resume and uncertainty gates.
- Explicit quoted text beginning with 'about' is treated as literal input, not a
  request for generated content. Deterministic literal text is not paraphrased
  by model intent output. Generation requires the strict boolean success flag.
- Thirty-one focused computer-agent, durable-goal and truthful-control tests
  passed. Includes no-model/no-side-effect topic requests and offline quoted
  literal typing through controlled connectors. No live model inference or
  running-backend reload is claimed.

### Provider-backed desktop draft content (2026-10-16 continuation)

- Desktop execution now accepts an asynchronous content generator. If the legacy
  local model cannot produce requested topic text, the server uses the existing
  provider manager with free_only=true and redacted request text. No screenshot,
  private memory excerpt, or tool permissions are added to this request.
- Generated text is only a draft input to the existing executor. Success still
  requires application content readback. Empty output or provider exceptions
  retain MODEL_REQUIRED without launch/type actions. Protected plans do not use
  this fallback before approval. Resumed checkpoints do not regenerate content.
- Synchronous initial intent planning runs off the async server event loop.
  Forty-three focused agent, reasoning, durable-goal and truthful-control tests
  passed. Provider and desktop test doubles establish integration behavior, not
  live non-Ollama inference or physical application acceptance. Existing runtime
  reload and owner credential configuration remain external verification gates.

### Procedure candidate evidence hygiene (2026-10-16 continuation)

- The legacy computer-agent procedure recorder now requires strict verified
  overall and per-action evidence. Recovery-planning markers do not count as
  executed actions. Raw goal text, typed content, parameters, window state and
  full verification payloads are not copied into these method records.
- Candidate names derive from allowlisted action/connector/method metadata,
  carry zero initial confidence, and are tagged observed_candidate/shadow_only.
  Records explicitly remain unaudited and ineligible for training. This change
  does not retroactively scrub existing records or enable model promotion.
- Twenty-six focused agent tests passed. The first full collected run found
  three old routing fixtures relying on the removed canned generation fallback;
  those fixtures now supply an explicit controlled generator. No-model execution
  remains blocked and is covered separately. The final full collected Python
  suite passed 277 tests with 10 warnings in 65.06 seconds. Five legacy
  constructor-based test classes remain uncollected; this is not broad live
  application or production acceptance.

### Explicit legacy acceptance collection (2026-10-16 continuation)

- All 36 scenarios in the five constructor-based legacy runners now appear in
  pytest through test_legacy_contracts.py. Ten allowlisted noninteractive checks
  run with temporary directories and strict assertions on their boolean results.
- Twenty-six hardware, audio, capture, application, external-backend, or
  machine-dependent benchmark checks are explicit skips with reasons. They are
  not counted as passes, and pytest never invokes those side effects implicitly.
- Corrected the legacy language check to use VoiceEngine.language and its actual
  en/ta/ta-en contract. Initialization and health checks only establish their
  contracts, not end-to-end audio/perception capability.
- Focused collection: 10 passed, 26 skipped. The original manual runners remain
  available; broad live acceptance remains a release gate. The final full Python
  run passed 287 tests, explicitly skipped 26 scenarios, and emitted five
  deprecation warnings in 61.66 seconds. No collection warnings remain.

### Bound visual activation (2026-10-16 continuation)

- Visual UIA activation now receives the observed native window handle, process
  ID and control rectangle from the Edge perception step, rather than resolving
  the action solely by application title and control name.
- The control is re-resolved after scanning. Foreground focus, process identity
  and observed bounds are checked again at the input boundary. Changed targets
  fail before dispatch; successful activation still requires a semantic outcome.
- Added controlled regressions for changed process, moved controls, focus loss
  during inspection and stable-target postcondition verification. These checks
  do not prove process-lifetime protection against PID reuse, all DPI layouts,
  OCR-coordinate freshness, or broad live application acceptance.
- Focused visible-control, Edge regression/runtime and screen-planner run:
  48 passed. No runtime reload, cloud deployment or physical input was performed.

### OCR pre-dispatch grounding (2026-10-16 continuation)

- click_mouse now verifies pointer arrival before sending a click, not afterward.
  Optional target validation runs before dispatch and pointer arrival is checked
  again after that validation. Failures explicitly report input_sent=false.
- OCR-targeted visual actions use this guard to verify foreground HWND, PID,
  process start time and window geometry, recapture/OCR the target, require the
  same text and bounds, and recheck window identity. A failed click propagates
  input uncertainty instead of assuming the action never happened.
- Thirty-four focused Edge regression/runtime and perception tests passed,
  including stale-window and moved-text rejection and no-click-on-missed-pointer
  checks. Tests use controlled observations; live Windows acceptance and runtime
  reload remain outstanding. This is not a guarantee against all UI race windows.

### Non-Ollama desktop intent adapter (2026-10-16 continuation)

- Unknown desktop requests can now use the existing free-only provider manager
  for a typed intent proposal. Only redacted user request text is sent; no screen
  pixels, window/control contents or private memory are included.
- The adapter validates application-name syntax, blocks shell/script-host targets,
  requires finite numeric confidence and recognized action types, and retains
  the executor's protected-action gate. Focus-only proposals cannot add launch
  or URL actions. Resume does not regenerate a plan through this fallback.
- Supported proposal vocabulary remains launch, focus, literal typing and
  launch-plus-typing. This extends model interchangeability, not arbitrary
  application task planning or universal automation. General chat routing still
  needs a separate desktop request decision; this adapter runs inside desktop
  execution, not all ordinary conversational replies.
- Fifty-four focused agent/reasoning/goal/control tests passed with controlled
  model adapters. Owner credential configuration, live provider inference,
  running-process reload and physical application acceptance remain unverified.

### Current local runtime acceptance (2026-10-16 continuation)

- Authoritative check found no listener on port 8000. Started the existing
  Python/FastAPI runtime from current source without terminating any process.
  Browser status, brain status and memory export returned HTTP 200; export
  version/scope were valid. Only entry counts, not stored content, were printed.
- Real UI -> API -> isolated installed Chrome acceptance passed at 1440/390/320:
  draft fill, exact readback, independent DOM title, protected fields, no overflow,
  verified goal task, and exclusion of evaluation data from learning. GET/POST
  autosave attempts remained blocked. No API response fixtures were used.
- Live-backend Brain view checks passed at 1440 and 320 without API fixtures.
  An initial attempt failed because the verifier defaulted to obsolete port 5175;
  rerunning against 8000 passed and the default is now corrected.
- These results supersede earlier running-backend reload gaps for the loaded
  source, not cloud deployment or physical desktop acceptance. OpenRouter's
  read-only probe still reports UNCONFIGURED, and brain reasoning correctly
  reports UNVERIFIED/ready=false. No live model inference is claimed.

### Explicit chat execution modes (2026-10-16 continuation)

- ChatRequest accepts auto (compatible default), answer, and desktop. Answer
  bypasses desktop routing even when action words occur. Desktop explicitly routes
  unfamiliar requests through the durable goal executor and its existing gates.
  Unknown mode values are rejected. This does not approve protected actions.
- Local Dialog has accessible segmented icon controls. They appear only after
  /api/chat/capabilities advertises all modes, preventing an older backend from
  silently ignoring answer mode. Cloud UI retains auto until its contract exists.
- Fixed Send's accessible name and a mobile toolbar overlap caused by icon-font
  fallback text. Microphone/speaker/send now use fixed-size Lucide controls.
- Sixteen focused conversation/goal/control tests passed; frontend typecheck and
  build passed. Fixture UI checks passed at 1440/320 for mode payloads, older-server
  hiding, single dispatch, history, goal continuity and control nonoverlap. Initial
  verifier runs failed on accessible naming and overlap; those failures were fixed
  and rerun, not counted as passing evidence.
- The running backend predates this mode-contract change. Capability gating keeps
  the selector hidden there until its next controlled reload. No live model or
  physical desktop operation was performed for these checks.

### Local sourced learning workflow (2026-10-16 continuation)

- Implemented missing /api/learning/internet and /api/learning/sessions contracts.
  Public HTTPS retrieval pins the connection to an explicitly validated global
  address while retaining hostname TLS validation; redirects are revalidated.
  Credentials, custom ports, private/reserved addresses, non-text media,
  compressed bodies and responses over 256 KiB are rejected. Scripts/styles are
  excluded from extracted text. No browser scripts or fetched instructions run.
- Source excerpts are stored atomically in semantic memory with URL, fetch time,
  content hash, representation and unaudited/nontraining markers. Identical source
  versions deduplicate; persisted recall works after reopen. Knowledge listing
  includes these source records. Corrections/deletion use existing memory controls.
- Topic-only requests attempt a Wikipedia title lookup, not a search engine or
  guaranteed topic resolution. Ambiguous/missing pages require an explicit URL.
  This workflow stores up to 8000 characters of source text, not an independently
  checked summary, acquired skill or trained neural weights.
- UI now distinguishes stored entries/source records and source excerpts, links
  to sources, refreshes counts after storage and avoids icon-font layout shifts.
- Twenty-one focused learning/memory/cognitive tests passed; frontend check/build
  passed; fixture UI dispatch/source-link/nonoverflow checks passed at 1440/320.
  A real read-only fetch of the official Python tutorial succeeded (5491 excerpt
  characters). No test content was inserted into production memory.
- The running backend predates the new learning endpoints. Reload and real
  UI-to-persistent-store acceptance remain outstanding, as do source fact checking,
  search-provider integration, cloud parity and general agent autonomy.

### Process-owned restart recovery (2026-10-16 continuation)

- Execution resources now record the owning PID and process start time. Another
  process cannot acquire, checkpoint, finish or suspend an owned run. The additive
  owner table is preceded by a SQLite backup for existing journals.
- Startup reconciles owners proven dead: no-input-boundary runs become PAUSED;
  in-flight or previously uncertain runs remain UNCERTAIN. Resources are released
  without replaying actions. Live owners and inaccessible/unknown process state
  are left untouched. Associated tasks become interrupted/uncertain, not success.
- Legacy runs without owner records are not automatically reclaimed; ownership
  cannot be inferred safely. This is local process recovery, not distributed
  cross-machine fencing or automatic reconciliation of uncertain side effects.
- Thirty-one focused ledger/goal/control tests passed, including two real child
  process exits against temporary SQLite journals, no action replay, PID/start
  ownership checks and protection of live/unobservable owners. No desktop action
  was dispatched. The running backend still needs to load the new startup hook.

### Isolated draft artifact export (2026-10-16 continuation)

- Added an explicit export action for one selected nonprotected draft field.
  It requires the current observation and exact live DOM readback matching the
  expected draft. Changed content and protected fields return no artifact.
- Export returns a bounded JSON artifact with origin and draft value plus SHA-256.
  The frontend verifies the checksum before downloading aeris-draft.json. Browser
  action responses use no-store, and event metadata excludes artifact contents.
- The local export control appears only when browser status advertises support.
  Export does not send/submit to the website, save server-side artifact contents,
  or constitute Canva/design export or arbitrary application file export.
- Ten browser tests passed, including actual installed Chrome -> DOM -> API export,
  JSON/hash readback, changed-draft rejection and protected-field rejection.
  Frontend typecheck/build passed; fixture UI download/readback and checksum-failure
  checks passed at 1440/320. A full live-UI-to-new-backend export acceptance still
  requires the running backend to load the new action contract.

### Late input authorization (2026-10-16 continuation)

- Added a shared local input-stop check. Missing state retains local-only startup;
  active, malformed, incorrectly typed or unreadable existing stop state blocks
  input. The check runs immediately before pointer movement/click dispatch and
  UIA activation, fill and append writes.
- Edge task scope carries cloud authorization to those late boundaries. A paused
  goal, active stop, malformed response or failed authenticated preflight prevents
  input even after earlier planning/inspection. Context resets between tasks.
- Fifty-seven focused input safety/UIA/Edge tests passed using controlled native
  boundaries. This covers these pointer/UIA paths, not every application launch,
  COM operation, shortcut or arbitrary third-party tool. Each remaining dispatch
  path still needs audit; no universal immediate-stop guarantee is claimed.
- New source needs a controlled runtime reload. No physical input or live cloud
  control was performed. Full Python regression: 332 passed, 26 explicitly skipped,
  five deprecation warnings in 60.23 seconds. This does not replace the skipped
  hardware/live-application acceptance or configured-model inference gates.

### Launch and shortcut dispatch audit (2026-10-16 continuation)

- Added late authorization at native focus/activation, individual window-state
  updates, application and browser launch, shutdown-process dispatch and new-editor
  shortcut boundaries. Remaining bulk/COM and third-party paths still need audit.
- Generic SendKeys now requires a named target and verified focus, checks stop
  authorization before dispatch, and reports UNVERIFIED afterward. Sending a
  shortcut is not evidence of its intended application effect. Removed the blind
  pre-send delay. This is not focus-race-free in-process keyboard delivery.
- Spotify pause/resume no longer sends a blind toggle; it reports an unconfigured
  playback-state adapter. Search/open does not establish playback. Removed the
  ungrounded Enter/Space autoplay sequence and false playback-success flags.
- Forty-seven focused input-safety and Edge tests passed. Includes no-launch after
  late stop, no-shortcut after focus failure/stop, no success from shortcut dispatch,
  and no blind media toggle. No real system power, media or shortcut action was
  performed; runtime reload and application acceptance remain outstanding.

### Optional local adapter parity (2026-10-16 continuation)

- Replaced the shared provider manager's advertised-but-unroutable LOCAL_OLLAMA
  placeholder with an adapter over the existing runtime. This never starts a
  service, installs a runtime or downloads weights. Local-compatible remains first
  in the default route order, with permitted cloud providers still available.
- Private screen-control text may now select either local-compatible or optional
  Ollama inference; cloud exposure still requires the existing app/provider
  approvals. The adapter refuses nonloopback endpoints and unprobed multimodal,
  tool, schema or nontext requests. Health requires exact AERIS_OK inference,
  rather than assuming installed model names establish readiness.
- Twenty-five focused adapter, screen planner and multi-provider tests passed
  using controlled inference. A read-only real optional-service probe returned
  UNAVAILABLE/inference_verified=false. No model was started or installed, and
  no live model-driven control is claimed. Backend reload remains outstanding.

### Opt-in image grounding transport (2026-10-16 continuation)

- Added AERIS_SCREEN_VISION=true as an explicit optional image-input path for the
  control proposal adapter. Default remains control text only. Existing app and
  provider approvals are required for cloud screen exposure, and image requests
  explicitly carry the approved cloud-vision providers to the shared router.
- Frames are masked black except for bounded observed noneditable control regions,
  filtered for protected/sensitive labels and recognizable credentials, then
  downscaled in memory. Oversized regions are omitted. This is conservative
  heuristic minimization, not guaranteed PII removal or a general DLP boundary.
  Source images are not written into inference history or artifact files.
- The model must still select an observed control ID; it cannot invent coordinates.
  OCR candidates can participate and retain their OCR source rather than being
  mislabeled UIA. OCR clicks still require the existing freshness checks and remain
  unverified without a semantic postcondition.
- Thirty-five focused screen-planner/perception/Edge tests passed (controlled
  images/model responses), including local-only default routing and approved
  cloud-image scope. No real vision model has consumed an actual screenshot;
  local adapters without proven vision support continue to reject image requests.
  This option is not enabled and is not claimed as working visual comprehension.

### Basic image capability gate (2026-10-16 continuation)

- Before an approved image request reaches an adapter, the shared router requires
  exact readback of a random six-digit generated image. Probe text does not
  contain the answer, and the image contains no private screen data. Free-only,
  provider privacy and cloud-image approval gates apply before even this probe.
- Failed probes do not receive the private image and do not disable healthy text
  routing. Passing receipts expire after five minutes; failed receipts back off
  for one minute. Adapter/config changes, disconnect and explicit refresh
  invalidate applicable receipts. A changed response model cannot reuse proof.
- Status explicitly says basic image readback, with general_grounding_verified
  false. This probe does not establish spatial reasoning, safe application control,
  OCR accuracy on arbitrary screens, or general vision competence.
- Grounding reuses a bounded manager cache so receipts can survive successive
  targeting calls. Images/challenge answers are not stored in receipts.
- Twenty-eight focused capability/privacy/routing/screen tests passed using
  controlled adapters and generated images. No real provider completed this probe;
  screenshots remain opt-in and live vision acceptance remains an external gate.

### Live Cross-Application Acceptance - 2026-10-16

- Through the running local chat API, AERIS opened Notepad, entered the literal
  `AERIS LOCAL READBACK 20261016`, and maximized it on the follow-up
  `make it bigger`. Independent native-window screenshots confirmed the text
  and maximized state. This is one trial, not general application acceptance.
- A separate evaluation goal asked AERIS to open Calculator. Independent native
  observation confirmed its visible window and initial display of zero.
- `calculate 7 plus 5 in calculator` did not execute: the display remained zero.
  The running backend returned a generic processed response, not calculation
  evidence. Calculator calculation acceptance FAILED; launch alone passed.
- Source now routes named application calculate/draw/edit/resize/export requests
  into desktop execution and replaces an empty generic processed response with
  UNVERIFIED. Ten conversation/routing tests passed. These source changes are
  not loaded in the existing server process and have not passed live calculation
  acceptance. No universal application support or model inference is claimed.

### Execution Context and False-Completion Hardening - 2026-10-16

- Observation history and model interpretation now use point-in-time world
  snapshots without task evidence. Previously task plans embedded session
  observations that embedded earlier plans, causing recursive history growth.
  An 18-goal regression checks bounded serialization and evidence-free snapshots.
- Switching durable goal IDs resets transient desktop session history while
  restoring the selected goal's persisted application target. Same-goal turns
  keep continuity; a regression verifies separate goals cannot inherit the
  preceding goal's observation list and completed-step context.
- Removed conversion of design/work instructions into fabricated literal text.
  Calculate/design/draw/edit/export/create/work requests without a supported
  independently verified workflow return WORKFLOW_REQUIRED before dispatch.
  Opening a workspace and typing a paraphrase no longer proves those workflows.
  Explicit literal typing still works, including text containing operation words.
- Full Python suite after these changes: 361 passed, 26 skipped, five existing
  deprecation warnings. Controlled tests are not Windows acceptance. The running
  server has not loaded this source; Calculator calculation, production rollout,
  model-driven general planning and broad application acceptance remain open.

### Generic Value-Transition Verification - 2026-10-16

- UIA activation now accepts an exact expected value on a uniquely named,
  currently observed result control. An unchanged/already-satisfied result,
  missing Value pattern, invalid contract or ambiguous target blocks before input.
  The executor rechecks the result immediately before dispatch and reads it back
  after activation. A mismatch after input remains unverified and must not retry
  blindly. This complements existing new-control/menu/toggle/selection checks.
- Screen-model proposals reference a result control ID from the current UIA
  observation, not an invented result-control name. OCR-only result controls,
  protected controls and mixed postconditions are rejected. Edge forwards the
  accepted value contract to the same executor; safety preflight remains intact.
- Full Python suite: 370 passed, 26 skipped, five existing deprecation warnings.
  These are controlled integration/unit tests, not live Calculator acceptance.
  ValuePattern support is required; name-only display changes are not covered.
  Running backend restart, live model proposal and application trials are pending.

### Name-Only Result Labels - 2026-10-16

- Added exact label transitions keyed by a unique AutomationId in the observed
  target window. This supports name-only result labels without pretending they
  provide ValuePattern. Identity and pre-existing result checks run before input;
  disappearing or ambiguous labels after dispatch remain uncertain failures.
- Accessibility snapshots now include AutomationId. Model proposals reference
  observed control IDs; the validator resolves a unique UIA result identity and
  rejects mixed postconditions, OCR-only identities and invented result controls.
- Full Python suite: 377 passed, 26 skipped, five existing deprecation warnings.
  No live Calculator calculation or model-driven control acceptance is claimed.
- Fresh read-only setup doctor found stored Edge credential names present (not
  a live authentication test), no Groq/OpenRouter/Gemini/Hugging Face credentials
  in its credential store, and no configured local-compatible endpoint in its
  environment. Existing-installations-only and free-only settings remain intact.

### Runtime Source Freshness - 2026-10-16

- Added a read-only `/api/runtime/version` contract comparing Python execution
  source fingerprints against an import-time snapshot. It reports SOURCE_CHANGED,
  MATCHES_IMPORT_SNAPSHOT or UNAVAILABLE, with no action/inference-health claim.
  Source fingerprints exclude memory databases and environment credential files.
- The setup doctor and occupied-port launcher probe this loopback-only endpoint.
  Probes use bounded JSON, one-second timeouts, disabled redirects and no proxy;
  login HTML, malformed contracts and older/missing routes are not a valid version.
  They never terminate or replace an existing process automatically.
- Live doctor: port 8000 returned HTTP 404 for the version endpoint and was
  reported VERSION_UNVERIFIED. This does not identify which checkout is running
  and is not proof that any pending source fix has loaded.
- Full Python suite: 391 passed, 26 skipped, five existing deprecation warnings.
  The running backend was not restarted; live post-restart acceptance remains open.

### Owned Backend Startup - 2026-10-16

- Replaced the launcher's unconditional three-second browser delay with bounded
  readiness checks. The version response must match its live child PID and the
  import source snapshot. Wrong-service, missing version, child-exit and timeout
  states cannot trigger browser opening. Readiness means backend startup only,
  not successful model inference or application execution.
- Launcher cleanup waits for its own Popen child and reaps it on startup failure
  or shutdown; unrelated existing processes are not terminated. The batch entry
  uses the existing venv interpreter directly and preserves launcher exit status.
- Full Python suite: 402 passed, 26 skipped, five existing deprecation warnings
  in 95.28 seconds. Launch lifecycle tests use controlled children, not an actual
  replacement of the current server. Runtime restart and app acceptance remain
  pending; no installations or provider account changes were performed.

### Outcome Specification and Cloud Candidate - 2026-10-17

Read the owner-supplied `PROJECT GOAL - BUILD AERIS` document (the source filename
uses a Unicode dash). It specifies outcome-driven capability discovery, persistent
execution, multi-device/resource scheduling and independent final verification.
It does not authorize bypassing security, installing dependencies without approval,
or replacing output verification with an animated brain or completed API dispatch.

| Document Acceptance | Current Evidence / Remaining Gate |
| --- | --- |
| Notepad contextual sequence | One observed open/type/maximize sequence; exact requested wording, File-menu operation and repeated trials remain unverified. |
| Concurrent research and tests | Resource/journal foundations exist; the combined natural-language scenario has no live acceptance evidence. |
| Goal-directed video edit | No verified video-edit workflow, renderer acceptance or approved missing-tool installation. |
| Previously unknown application | UIA/OCR inspection, semantic postconditions and structural profiles exist in source; live recovery and improved second-run acceptance remain missing. |
| Small robot project artifacts | No end-to-end requirements/CAD/electronics/software artifact acceptance. |
| Autonomous defect repair | Diagnostics and isolated execution foundations are not an accepted repair/merge/restart/resume workflow. |

Cloud release preparation:
- Worker typecheck, routing/continuity/security tests and deploy dry run passed.
  Frontend typecheck/build passed; build retains its existing large-bundle warning.
- Remote D1 reported no pending migrations. A private predeploy export exists at
  `C:\Users\gokul\.aeris\backups\aeris-prod-predeploy-20261016-221651.sql`
  (2,473,529 bytes, SHA256
  `5EEBAABC36CC0A0A870995A547198FE8F7B93F4B6AD448AF1E12B0A496CBF9AE`).
- Unauthenticated probes of health, brain, Edge emergency/devices/screen and
  WebSocket paths redirected to the configured Cloudflare Access hostname.
  Authenticated emergency-status verification did not pass. A credentialed Python
  probe received Cloudflare 1010 (browser-signature block), not an application
  success response. No User-Agent substitution or security bypass was attempted.
- Uploaded inactive Worker/assets candidate
  `681564cf-eefe-4f10-b322-0d43dc4764f9`, tag `recovery-20261017`, preserving existing
  variables/secrets. Deployment listing still shows production at 100 percent on
  `ca9ddbe1-f067-4709-9841-4c68a098b6c9`. Upload is not production activation.
- Activation is held pending permitted authenticated Edge connectivity and
  staging/live acceptance. Owner review of the Cloudflare blocking configuration
  is required; Access/device authentication must remain enabled.

Connector hardening now classifies permanent HTTP/security rejection separately
from retryable server/rate-limit errors, suppresses raw error bodies and stops
registration/polling on permanent rejection. The first focused run exposed a
separate registration retry loop and was stopped; after fixing it, 47 focused
auth/input/execution tests passed. Full Python suite after the connector changes:
405 passed, 26 skipped, five existing deprecation warnings in 73.42 seconds.
No Windows acceptance, authenticated production smoke test or production
activation is claimed from these results.

### Structural Application Profiles and Unified Desktop Entry - 2026-10-17

- Added persistent local application profiles from complete UIA observations.
  Process plus executable metadata fingerprint identifies the application across
  document-title changes. Changed binaries separate method history. Shared Windows
  host processes are not profiled without a separate observed application identity.
  A subsequent conservative package resolver supports uniquely observed packaged
  child processes; other shared-host identities remain unavailable.
- Profiles retain role counts and selector fingerprints, not document/window
  titles, typed values, screenshot pixels or executable paths. Verified shortcuts,
  version and capabilities remain empty/unverified rather than inferred.
  This is not cryptographic executable provenance or model training.
- Visual execution reuses the existing journal's pointer/invoke statistics under
  stable application/control keys when a profile is available. A controlled test
  verifies pointer failure before input, successful invoke, then invoke-first on
  another document. This proves the integration path, not live unknown-app mastery.
  Profile failure remains explicitly UNAVAILABLE and does not bypass input safety.
- `/api/applications/profiles` exposes local observed metadata with no-store
  responses; an empty read does not create or invent profiles. It is not yet wired
  into the cloud Applications UI.
- The compatibility `/computer/run` route now resolves a durable goal and uses
  the same execution lock, checkpointing and stop checks as chat. A raw `confirmed`
  boolean is not forwarded as permission. Observe/plan operations share the desktop
  state lock so they cannot mutate the world model during another desktop run.
- Method success counts no longer promote entries to VALIDATED. They remain
  EXPERIMENTAL, unaudited and training-ineligible until evaluation gates exist.
- Full Python run before the final shared-host guard: 414 passed, 26 skipped.
  After the guard, 25 focused profile/journal/server tests passed. Final full suite:
  415 passed, 26 skipped, five existing deprecation warnings in 57.17 seconds.
  No live app trial or production activation occurred.

### Architecture and Capability Continuation - 2026-10-17

- OCR fallback now supports an explicit `expect_visible` result with independent
  UIA readback. A complete baseline must show the expected control absent, and
  that absence is checked again at the physical-input guard. After input, exactly
  one expected control must appear in a complete inspection of the same HWND,
  PID and process lifetime. Screen hash/change score is not completion evidence.
  Without a semantic result OCR input remains unverified; uncertain input is not
  automatically repeated. Focused screen/Edge tests: 43 passed, including eight
  new positive/negative cases. This is controlled evidence, not a live GUI trial.
- Full Python regression after OCR verification integration: 450 passed,
  26 skipped, five existing deprecation warnings in 58.57 seconds. The change is
  local connector source; it does not update an already running Edge process.

- Owner subsequently approved staging credentials on the recovery candidate and
  rolling it out after checks. Exactly EDGE_DEVICE_ID, EDGE_ACCESS_CLIENT_ID and
  EDGE_DEVICE_TOKEN were sent from the local vault/configuration through stdin;
  the Access service-token secret and policies were unchanged. An output-decoding
  failure occurred after staging; version listing confirmed success, so the write
  was not repeated. Staged version: 431d9c3c-c9fe-40e9-8e7b-50671168c792.
- Candidate tested at 0% normal traffic with a documented version override:
  authenticated emergency-status JSON passed, active=false; unauthenticated
  requests returned 302, wrong device ID/token returned 403, and a service token
  could not read owner memory (403). The initial override before adding the
  candidate to the deployment correctly did not select the candidate.
- Production now serves 100% version 431d9c3c-c9fe-40e9-8e7b-50671168c792,
  confirmed by Wrangler deployment status. A production doctor check without an
  override reports authenticated_json_verified=true and emergency_stop=false.
  This proves the authentication blocker is repaired, not desktop-task completion.
  No task was claimed or input dispatched. The connector must be restarted by its
  owner; local FastAPI still reports VERSION_UNAVAILABLE.
- Worker typecheck and all routing/security/durable tests passed. Python suite:
  442 passed, 26 skipped, five existing warnings in 56.81 seconds. Access redirects
  now halt registration without following credentials or entering a retry loop.

- Live device-auth diagnosis: authenticated safety GET reaches the Worker but
  returns its exact device-authorization rejection (403, WORKER_DEVICE). Local
  credentials are present. Diagnostics now classify known response strings and
  validated Cloudflare request IDs without echoing raw response bodies.
- Owner authorized synchronization of three device settings. Production remains
  100% ca9ddbe1-f067-4709-9841-4c68a098b6c9. No credential update was applied:
  secret staging targets the newer inactive recovery candidate, active-version
  cloning could not preserve assets, and Cloudflare rejects deleting the latest
  inactive version (10339). Failed management requests did not activate a version.
  A broader candidate verification/rollout decision has been requested explicitly.
  The unsuccessful one-off management helper was removed; no secrets were saved.

- Application substitution audit: failed launch no longer automatically opens a
  different application/interface and labels it recovered. The failed result
  retains a named alternative and `application_substitution_requires_choice`;
  the chat reply exposes that choice without claiming execution. Ordinary
  same-application name repair remains available. Computer-agent tests: 44 passed,
  including missing Cursor with no VS Code dispatch. These are controlled tests.
- Full regression: 439 passed, 26 skipped, five existing warnings in 67.74 seconds.
  The final alternative-name message also passed the 44 focused tests. Local
  runtime version probes remained unreachable; no live execution claim is made.

- Executor recovery audit: generic replanning no longer substitutes a prerequisite
  launch/focus for a failed step. A generic replacement must preserve action,
  target/payload parameters and expected result; blocked/protected replans do not
  enter this fallback. Existing bounded focus-before-type recovery remains.
- Literal typing payloads no longer trigger screen, visual, URL or window-state
  candidates merely because their text contains command words. Tests include
  `design and calculate` and `click maximize choose account canva screen`.
- Focused computer-agent suite: 43 passed. Controlled connector tests prove
  regression behavior, not successful live unfamiliar-application execution.
- Full regression after recovery changes: 438 passed, 26 skipped, five existing
  warnings in 61.04 seconds. A bounded local runtime version request on port 8000
  failed to connect; no process was restarted or replaced for live acceptance.

- Follow-up UI integration: goal detail now exposes backend completion eligibility;
  the completion control no longer rejects safely superseded pre-action gaps.
  Waiting reasons and a local-runtime checked retry control are visible in Dialog.
  Chat sending is blocked while a goal operation is pending. Cloud compatibility
  retains the previous conservative completion check when eligibility is absent.
- Rechecked Python suite: 435 passed, 26 skipped, five existing warnings in
  61.84 seconds. Frontend typecheck passed. Rendered desktop/mobile acceptance
  and loading the source into the running service remain unverified.

- Selected a local-first Python modular runtime, retaining SQLite journals,
  React/Three.js and authenticated Cloudflare coordination. See
  ARCHITECTURE_DECISION_20261017.md for boundaries and remaining release gates.
- Pre-action capability gaps now persist the exact pending instruction and a
  WAITING goal. Checked API/chat retry retains goal identity and cannot supersede
  journaled input, hide another failure, bypass emergency stop or imply completion.
- Conversational retry is restricted to the current session's waiting goal.
  Answer-only mode never dispatches it; mismatched explicit goal IDs are rejected.
- Full Python suite: 435 passed, 26 skipped, five existing deprecation warnings
  in 62.21 seconds. No live runtime restart or production activation performed.

### Read-Only Hosted Package Identity - 2026-10-17

- Added Windows GetApplicationUserModelId/GetPackageFullName queries with
  PROCESS_QUERY_LIMITED_INFORMATION only, bounded buffers and closed handles.
  No elevation, installation, process launch or desktop input is performed.
- Complete UIA observations carry process IDs. For a shared host, at most 16
  distinct observed child PIDs may be resolved, and all must agree on one package
  and application identity. Partial scans, unavailable identities and multiple
  packages remain unprofiled. Package upgrades separate stored method history.
- Only identity fingerprints enter persistent profiles. Raw package strings stay
  transient. This is discovery metadata, not executable provenance or permission.
- Read-only live check found ApplicationFrameHost without a package identity and
  correctly returned unavailable; no application was opened. Positive packaged-app
  resolution and its profile integration are currently controlled-test evidence,
  not a live Calculator or unfamiliar-app workflow acceptance.
- Full Python suite: 426 passed, 26 skipped, five existing deprecation warnings
  in 57.36 seconds. No runtime restart or production activation was performed.
- API references: https://learn.microsoft.com/en-us/windows/win32/api/appmodel/nf-appmodel-getapplicationusermodelid
  and https://learn.microsoft.com/en-us/windows/win32/api/appmodel/nf-appmodel-getpackagefullname.

### Live Cloud-to-Edge Acceptance and Overlay Fix - 2026-10-17

- Read-only inspection of the Edge journal confirmed verified application
  launches for Calculator (`task_747f50fc-2ec5-4371-8d73-81eaf80042c6`) and
  Notepad (`task_73c8f1ac-0fee-4b4c-8f17-63b6b8b76ec8`). These are window
  launch postconditions only; arithmetic, typing and unfamiliar-application
  completion were not proven by these records.
- Two subsequent calculator follow-ups were not dispatched: the planner
  returned `NEEDS_CLARIFICATION` for `add in calculator` and `in calculator
  add 67 +5`. The logs therefore show no mouse or keyboard action for those
  requests. This is a planning/intent gap, not evidence that a physical input
  was attempted and failed.
- The before/after observations frequently reported `AERIS Cursor Indicator`
  as the foreground window. The marker was being started before foreground
  capture, which could make the executor bind to its own overlay. Observation
  now records the foreground application before starting/updating the marker;
  the marker is also disabled, shown without activation, and positioned with
  `SWP_NOACTIVATE`.
- Focused Edge regression tests after this change: 40 passed. The running
  connector must be restarted by the owner before this source fix is loaded;
  no restart was performed during this inspection.
- The on-disk `data/edge_runtime/edge-agent.log` is stale (last modified
  2026-10-14) and contains only prior network timeout warnings; it is not
  evidence of the current connector state. The SQLite journal has no newer
  mouse action after the calculator clarification failures. No active
  `edge_agent.py` process was found during the read-only check, so a live
  cursor-movement acceptance run remains pending a connector start.
- The connector self-test passes in the selected virtual environment: Chrome
  and Edge executable discovery succeeds, the cursor marker starts, and an
  unsupported dry-run action fails safely without crashing. The self-test is
  intentionally not a live desktop-action acceptance and its replayed task
  does not prove mouse movement.
