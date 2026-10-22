# AERIS Cloud Usage Guide

Live temporary deployment:

https://aeris-cloud.sprout-capricorn-3da.workers.dev

## Current Status

- Cloud Worker: live
- Static frontend: live
- D1 database: live, migrations applied
- Durable Object WebSocket: live
- Queue and Workflow bindings: deployed
- Event persistence: live
- Groq: unconfigured
- Windows Edge: offline
- Cloudflare Access: not configured

This is a temporary Wrangler preview deployment. Claim it before the preview account expires:

https://dash.cloudflare.com/claim-preview?claimToken=3ze2YOFszWWxWzgt8rQ6BRQRcAYSs6ya4N9U7sVcF5Q

## How To Use The UI

1. Open https://aeris-cloud.sprout-capricorn-3da.workers.dev/dialog
2. Wait for the top status pill to show connected.
3. Type a message like `hi` and press Send.
4. For cloud-safe prompts such as `What is Python?`, AERIS records the command and returns an accepted cloud acknowledgement.
5. For PC commands such as `Open Notepad`, AERIS returns `BLOCKED` with `WINDOWS_EDGE_OFFLINE` until a Windows Edge agent is connected.

## Useful Live Endpoints

- Health: https://aeris-cloud.sprout-capricorn-3da.workers.dev/health
- Runtime identity: https://aeris-cloud.sprout-capricorn-3da.workers.dev/api/runtime/identity
- Events: https://aeris-cloud.sprout-capricorn-3da.workers.dev/api/events
- Diagnostics: https://aeris-cloud.sprout-capricorn-3da.workers.dev/api/diagnostics
- Agents: https://aeris-cloud.sprout-capricorn-3da.workers.dev/api/agents

## What Works Now

- Cloud frontend loads from Cloudflare.
- `/api/chat` accepts UI messages.
- `/api/commands` records routed commands.
- `/api/events` shows persisted command events.
- `/ws/runtime` connects the top-bar status.
- Edge-only actions are blocked truthfully instead of pretending success.

## What Needs Your Account Or Secrets

To make this a permanent production deployment, log in to Cloudflare locally:

```powershell
cd C:\Users\gokul\Downloads\projects\jarvis_v3_complete\nexora_os\cloud
npx wrangler login
```

Then deploy to your real account:

```powershell
npm run check
npx wrangler deploy
npx wrangler d1 migrations apply aeris-prod --remote
```

To enable Groq responses, configure the Worker secret:

```powershell
npx wrangler secret put GROQ_API_KEY
```

To enable real PC control, the Windows Edge service still needs a signed device connection to `/api/edge/register` and `/edge/ws`. Until that is connected, PC commands will stay blocked with `WINDOWS_EDGE_OFFLINE`.
