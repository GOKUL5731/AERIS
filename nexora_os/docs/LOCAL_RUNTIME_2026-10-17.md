# Local AERIS migration

AERIS runs at http://127.0.0.1:8000. Start it with the repository-root
`Launch Aeris.cmd dashboard`. Execution journals, memories, goals and desktop control stay on the
PC. Cloudflare credentials are not needed for this path.

The existing Ollama installation starts when needed; no models are downloaded.
Qwen3.5 4B passed text inference and six-digit image readback on this PC.
The runtime remains compatible with a separately configured loopback model server.

Groq was explicitly enabled by the owner for a Free-plan organization. Its key is
stored in Windows Credential Manager. `CONFIGURE_GROQ.bat` stores and verifies a
key privately. Only successful setup adds GROQ to `.g/runtime-settings.json`.
That file contains permissions and plan information, never the API key.
Groq handles ordinary chat; unavailable/quota-limited inference falls back to
permitted local routes. Screen uploads require separate app/provider approval.
Other remote providers remain disabled.

Verified during this migration:

- Local HTTP service and WebSocket connections.
- Live Groq inference with openai/gpt-oss-20b, plus a normal greeting through `/api/chat`.
- Local Qwen3.5 text inference and image readback through the provider adapter.
- Real screen capture, OCR, bounds and UI Automation observation.
- Calculator launch with foreground HWND readback.
- Notepad Add New Tab invocation with total UIA tab count increasing from 8 to 9.
- Calculator Seven click with an observed display transition from 0 to 7.

The Notepad workflow counts offscreen tabs as well as visible tabs. Failed or
uncertain earlier runs are retained for reconciliation and are not rewritten as
successful. These checks do not establish support for every application.

Cloud retirement: `aeris-cloud` in account
`a203e2da11445fcb2d0a2d88cfdc6000` was deleted after detaching its `aeris-jobs`
queue consumer. D1 was first exported to the ignored repository-root
`backups/aeris-cloud-20261017.sql` (2,525,580 bytes). Cloud storage retention is
recorded separately from removal of the public Worker deployment.
The orphan `aeris-task-workflow` and `aeris-jobs` queue were also deleted.
The D1 database and KV namespace are retained as archives, with no running AERIS Worker.
