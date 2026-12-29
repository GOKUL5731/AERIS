# AERIS Cognitive OS

The active UI runs on this PC. Use `Launch Aeris.cmd dashboard` from the repository root; it starts `backend.server:app` on `127.0.0.1:8000` and serves the active `frontend/src/App.tsx` application. Use Launch Aeris.cmd cloud for the paired Cloudflare companion.

For the paired mobile companion see [Cloudflare pairing](docs/cloud-usage-guide.md).

The current launcher uses existing installations only. It does not install Python
or Node packages or download models. It starts an existing Ollama installation
when its local port is free; set `AERIS_START_OLLAMA=false` to disable this.
Local mode does not
require Cloudflare credentials. See [multi-provider recovery](docs/MULTI_PROVIDER_RECOVERY.md)
for the implemented goal protocol, validation evidence, and remaining release gates.

Local UI: `http://127.0.0.1:8000`. `Launch Aeris.cmd dashboard` starts in local-only mode: remote
providers and the Cloudflare connector are disabled by default; providers explicitly
enabled through verified local setup are permitted. Local desktop
execution remains available. Read-only setup diagnostics:
`venv\Scripts\python.exe scripts\aeris-doctor.py` from this directory.

The doctor also checks the running backend's `/api/runtime/version` contract.
`SOURCE_CHANGED` means Python execution source differs from its import-time
snapshot: stop the backend through its owning launcher and start it again before
acceptance testing. `VERSION_UNVERIFIED` can mean an older backend or a different
service occupies the port. No process is killed automatically. A matching source
snapshot is not evidence of successful inference, authentication, or app control.
The local launcher waits for a verified version response from the backend before
opening the browser. On Windows the server may run in a child process, so the
readiness check validates the version response and process ancestry rather than
assuming the launcher PID is the server PID. Startup failure or timeout does not open the UI;
shutdown cleanup is limited to the child process that launcher created.
`Launch Aeris.cmd dashboard` invokes the existing project virtual-environment Python directly.

This is the consolidated NEXORA platform. The official Command Center UI is the only frontend, and all backend modules live under `nexora_os/backend`.

## Structure

```text
nexora_os/
├── frontend/
├── backend/
│   ├── core/
│   ├── agents/
│   ├── workflows/
│   ├── memory/
│   ├── voice/
│   ├── vision/
│   ├── automation/
│   ├── ai_lab/
│   ├── api/
│   └── monitoring/
├── plugins/
├── models/
├── databases/
├── logs/
├── tests/
└── docs/
```

## Run

Double-click the Aeris desktop shortcut or Launch Aeris.cmd for the floating companion. For other modes run the same launcher with one argument from PowerShell.

    & ".\Launch Aeris.cmd" panel
    & ".\Launch Aeris.cmd" dashboard
    & ".\Launch Aeris.cmd" cloud
    & ".\Launch Aeris.cmd" check

The cloud mode starts an outbound one-hour pairing session. The check mode verifies the installation. For desktop startup errors see %LOCALAPPDATA%\Aeris\desktop.log.

See [Aeris Live](docs/AERIS_LIVE.md) for setup and supported commands.

## Development

```powershell
cd nexora_os\frontend
npm install
npm run build
```

The API exposes live data over REST and `/ws/events`; the React UI consumes that backend directly. Generated agents are validated, written to the AI Lab sandbox, and registered, but generated code is never executed directly.
