# AERIS · Desktop AI assistant

A Windows assistant with an event-driven Python runtime, local memory search, speech and vision modules, a browser interface and a cloud companion. The backend can run on loopback with a separate data directory for integration tests.

[Runtime](nexora_os/backend/core/runtime.py) · [Memory](nexora_os/backend/memory/engine.py) · [Acceptance suite](nexora_os/tests/test_legacy_contracts.py)

## Run locally

Use a Python 3.10 virtual environment on Windows and Node.js. The default suite leaves physical device checks disabled. The frontend builds from nexora_os/frontend.

```powershell
python -m pip install -r nexora_os/requirements.txt -r nexora_os/requirements-dev.txt
python -m pytest nexora_os/tests -q -rs
cd nexora_os/frontend
npm ci
npm run build
```

## Evaluation and limits

AERIS_TEST_HARDWARE=1 allows camera access, temporary desktop capture, speech output and control toggles. Only enable it on a device you control. Optional weights, personal state and generated media are excluded. Cloud resources require separate configuration.
