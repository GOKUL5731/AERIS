# AERIS Cognitive OS

The active UI runs on this PC. Use `AERIS.bat` from the repository root; it starts `backend.server:app` on `127.0.0.1:8000` and serves the active `frontend/src/App.tsx` application. The previous `aeris-cloud` Worker has been retired. `NEXORA_ONE_CLICK.cmd` and `backend/api/app.py` are legacy native-app paths on port 7474.

For the optional remote deployment and connector credentials, see [aeris-security-rollout.md](docs/aeris-security-rollout.md).

The current launcher uses existing installations only. It does not install Python
or Node packages or download models. It starts an existing Ollama installation
when its local port is free; set `AERIS_START_OLLAMA=false` to disable this.
Local mode does not
require Cloudflare credentials. See [multi-provider recovery](docs/MULTI_PROVIDER_RECOVERY.md)
for the implemented goal protocol, validation evidence, and remaining release gates.

Local UI: `http://127.0.0.1:8000`. `AERIS.bat` starts in local-only mode: remote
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
`AERIS.bat` invokes the existing project virtual-environment Python directly.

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

Double-click from Windows Explorer to run as a Windows desktop application:

```text
NEXORA_ONE_CLICK.cmd
```

That launcher starts Ollama when available, detects the local Ollama model, prepares frontend/backend dependencies, starts the backend locally, and opens NEXORA in a native desktop window. It does not open an external browser. If Ollama has no local model, it offers to download `llama3.2:1b`.

To build a packaged Windows app folder, run:

```text
BUILD_WINDOWS_EXE.cmd
```

Manual run:

```powershell
cd C:\Users\gokul\Downloads\nexora_v3_complete
python -m nexora_os.backend.api.app --serve-ui --port 7474
```

Open `http://127.0.0.1:7474`.

## Development

```powershell
cd nexora_os\frontend
npm install
npm run build
```

The API exposes live data over REST and `/ws/events`; the React UI consumes that backend directly. Generated agents are validated, written to the AI Lab sandbox, and registered, but generated code is never executed directly.
