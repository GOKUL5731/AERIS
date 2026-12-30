# AERIS · Desktop AI assistant

A Windows assistant with an event-driven Python runtime, local memory search, speech and vision modules, a browser interface and a cloud companion. The backend can run on loopback with a separate data directory for integration tests.

[Runtime](nexora_os/backend/core/runtime.py) · [Memory](nexora_os/backend/memory/engine.py) · [Acceptance suite](nexora_os/tests/test_legacy_contracts.py)

## Run locally

Use a Python 3.10 virtual environment on Windows and Node.js. The default suite leaves physical device checks disabled. The frontend builds from nexora_os/frontend.

```powershell
python -m pip install -r nexora_os/requirements.txt -r nexora_os/requirements-dev.txt
python nexora_os/scripts/setup-python-wasi.py
python -m pytest nexora_os/tests -q -rs
cd nexora_os/cloud
npm ci
npm run check
npm test
cd ../..
cd nexora_os/frontend
npm ci
npm run build
```

## Evaluation and limits

AERIS_TEST_HARDWARE=1 allows camera access, temporary desktop capture, speech output and control toggles. Only enable it on a device you control. Optional weights, personal state and generated media are excluded. Cloud resources require separate configuration.

The WASI setup script verifies the Python archive against a pinned SHA-256 digest. Set `AERIS_OFFICE_TEST=1` on Windows with desktop Word, PowerPoint and Excel installed to exercise PDF conversion. Live keyboard and pointer tests require a dedicated interactive session.

For interactive testing, close other applications and leave the keyboard and mouse idle while running `python nexora_os/scripts/check-live.py --mode interactive`. This launches temporary Windows fixtures. The optional `AERIS_TEST_NATIVE_DOCUMENT=1` check uses Excel and a local browser. Build the frontend first. Set `AERIS_DRAFT_TEST=1`, `AERIS_NATIVE_MODEL_TEST=1` and `AERIS_PORTAL_TEST=1` only with local model inference configured.

### Optional mobile companion

The [packaging script](nexora_os/cloud/companion/build.mjs) uses additional licensed assets. Before packaging, supply the following under `nexora_os/` and check the licenses for your intended use.

- `frontend/public/` needs `aeris-man.glb` and `aeris-mira.vrm`.
- `backend/vision/assets/` needs MediaPipe's `face_landmarker.task` and `gesture_recognizer.task`.
- `models/speech/indic-tamil/` needs the Indic Tiny TTS Tamil configuration and license files plus the text encoder, flow decoder and vocoder ONNX files under `onnx/`.

## Windows desktop app

The [Windows host](nexora_os/aeris_windows.py) serves the desktop dashboard. The launch scripts expect the virtual environment at `nexora_os/venv`. From the repository root in PowerShell, run the following commands on Windows with Python 3.10 and Node.js installed.

```powershell
py -3.10 -m venv nexora_os/venv
./nexora_os/venv/Scripts/python.exe -m pip install -r nexora_os/requirements.txt -r nexora_os/requirements-desktop.txt
npm --prefix nexora_os/frontend ci
npm --prefix nexora_os/frontend run build
./nexora_os/venv/Scripts/python.exe -E -s nexora_os/aeris_windows.py
```

See the [desktop notes](nexora_os/README.md) for alternate launch modes. Optional voice and vision models, licensed avatar files and local runtime executables must be supplied separately.

The [portfolio guide](portfolio-guide/README.md) includes the site integration source and example contact details. Supply your own media, resume, domain settings and Cloudflare resources before publishing. Keep owner keys and service credentials outside the repository.
