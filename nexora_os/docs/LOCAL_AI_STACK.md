# AERIS hybrid AI stack

## Default models

| Function | Model | Local cost | Why |
| --- | --- | --- | --- |
| Chat, planning, tools, code, screen understanding, OCR | `qwen3.5:4b` | No API fee | Multimodal tool-capable model sized for this laptop's RTX 4050 4 GB and 16 GB RAM. |
| Memory and semantic retrieval | `qwen3-embedding:0.6b` | No API fee | Dedicated multilingual text/code embedding model with a small memory footprint. |
| Speech to text | Current Windows/Google SpeechRecognition adapter | No AERIS API key | Already integrated; Google recognition requires internet. A fully offline Whisper adapter is still optional. |
| Text to speech | Windows SAPI through `pyttsx3` | No API fee | Already integrated and runs on-device. |
| Screen control | AERIS Windows Edge, UI Automation, OCR | No API fee | Uses observed controls and screen frames; the language model plans but does not replace verification. |

Install and verify the required models:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup-local-models.ps1
```

## Optional external providers

These are fallbacks, not requirements for the local brain. Configure secrets outside source control.

| Provider | Environment variable | Use | Required from the user |
| --- | --- | --- | --- |
| Google Gemini | `GEMINI_API_KEY` | Optional cloud reasoning and vision | Create an API key and set it locally. |
| Groq | `GROQ_API_KEY` | Optional low-latency cloud inference/STT | Create an API key and set it locally. |
| Cloudflare Workers AI | `CLOUDFLARE_API_TOKEN`, account id/binding | Hosted inference, embeddings, image generation | Configure Workers AI and its spending limits. |
| OpenRouter | `OPENROUTER_API_KEY` | Optional rotating model fallback | Create an API key; free model availability is not guaranteed. |
| Hugging Face Inference Providers | `HUGGINGFACE_API_KEY` | Discover hosted text, vision, embedding, and image models | Create a Hugging Face token; included credits and provider availability can change. |
| Custom OpenAI-compatible API | `AERIS_CUSTOM_BASE_URL` plus the credential saved through Settings | Self-hosted vLLM, LocalAI, or another compatible cloud endpoint | Provide the endpoint URL, model name, and API key if the server requires one. |
| LiveKit | `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` | Realtime voice rooms | Create or provide a LiveKit project. |

Real image generation remains unavailable in zero-cost local mode until a compatible local image pipeline is installed or Workers AI is explicitly enabled. AERIS reports this as `MISSING` rather than returning a fabricated asset.

## Cloud model routing

The hosted Cloudflare Worker can use its `AI` binding without placing a provider token in source. The default open-model routes are:

| Role | Cloud model | Notes |
| --- | --- | --- |
| General reasoning and tools | `@cf/zai-org/glm-4.7-flash` | Fast multilingual reasoning and function calling. |
| Vision and difficult multimodal work | `@cf/qwen/qwen3.8-27b` | Vision, reasoning, function calling, and long context. |
| Memory embeddings | `@cf/qwen/qwen3-embedding-0.6b` | Hosted counterpart to the local memory model. |
| Image generation | `@cf/black-forest-labs/flux-1-schnell` | Used only when media generation is explicitly enabled. |
| Groq fallback | `openai/gpt-oss-20b` | Open-weight model; requires `GROQ_API_KEY` and is blocked when cost cannot be verified. |
| OpenRouter fallback | Dynamically discovered `:free` model | Requires `OPENROUTER_API_KEY`; availability and rate limits can change. |

The provider inventory endpoints discover current models at runtime after a credential is connected:

```text
GET  /api/providers
GET  /api/providers/{provider}/models?refresh=true
POST /api/providers/{provider}/connect
POST /api/providers/{provider}/refresh
DELETE /api/providers/{provider}
```

Cloud providers are fallback routes. `AERIS_ZERO_COST_ONLY=true` blocks models whose current cost cannot be verified. Cloudflare Workers AI has a daily free allocation, but usage above that allocation can be billable on a paid Workers account; configure account spending limits before enabling paid usage.
