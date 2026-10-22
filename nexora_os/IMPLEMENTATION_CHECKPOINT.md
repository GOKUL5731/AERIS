# AERIS / G implementation checkpoint

Updated: 2026-09-22

## Current verified slice

- Added local hardware discovery endpoint and client method.
- Replaced simple name-only model routing with a role-based local-first model router.
- Added model roles: FAST, MAIN, CODING, VISION, EMBEDDING, VERIFIER.
- Excluded non-READY/corrupt Ollama models from routing.
- Added benchmark recording and API runner.
- Added model-specific Ollama generation/chat support.
- Added computer action contracts with expected state, observed state, confidence, and permission level.
- Added procedural-memory storage after verified computer-use sequences.
- Added honest application capability graph with PARTIAL/UNAVAILABLE support states.
- Expanded ApplicationAdapter interface to the master prompt shape without pretending unsupported actions work.

## Live local inspection

- CPU: 12 logical cores, 8 physical cores.
- RAM: 16.76 GB total, about 1.82 GB available during inspection.
- GPU: NVIDIA GeForce RTX 4050 Laptop GPU, 6141 MB total VRAM, about 3738 MB free during inspection.
- Recommended policy: PREFER_LOCAL, GPU not considered usable for heavier residency at current free VRAM.
- Ollama server: ONLINE.
- Ollama registry: DEGRADED because some installed model manifests have missing blobs.
- READY models observed:
  - deepseek-coder:latest
  - llama3.1:8b
  - llama3.2:1b
  - llava:latest
  - nomic-embed-text:latest
  - qwen2.5-coder:1.5b-base
- CORRUPT models observed:
  - gemma3:4b
  - llama3.2:latest
  - llama3:latest
  - mistral:latest
  - phi:latest
- Initial role assignments:
  - FAST: qwen2.5-coder:1.5b-base
  - MAIN: qwen2.5-coder:1.5b-base
  - CODING: deepseek-coder:latest
  - VISION: llava:latest
  - EMBEDDING: nomic-embed-text:latest
  - VERIFIER: qwen2.5-coder:1.5b-base
- FAST benchmark was slow and weak exact-instruction following, so benchmark pass threshold was tightened.

## Verification commands run

```powershell
python -m py_compile nexora_os\backend\brain\model_router.py nexora_os\backend\brain\model_benchmark.py nexora_os\backend\core\hardware.py nexora_os\backend\core\ollama_provider.py nexora_os\backend\core\llm.py nexora_os\backend\computer\agent.py nexora_os\backend\computer\decision.py nexora_os\backend\computer\app_capabilities.py nexora_os\backend\api\app.py nexora_os\backend\core\runtime.py
python -m pytest nexora_os\tests\test_model_router.py nexora_os\tests\test_computer_use_agent.py -q
node node_modules/vite/bin/vite.js build
```

Result:

- Focused Python tests: 6 passed.
- Frontend production build: passed.

## Next recommended work

1. Build real browser DOM adapter for Chrome/Edge instead of keyboard-only browser control.
2. Add Notepad and Calculator live acceptance scripts with real app observation.
3. Add form-filling test page and verify fill-without-submit behavior.
4. Add VS Code adapter for opening workspace and reading test output through supported APIs.
5. Add model benchmark persistence across runtime restarts.
6. Add UI panels for model roles, benchmarks, and application capability graph.
7. Repair or re-pull corrupt Ollama models only after user confirmation because downloads may be large.
