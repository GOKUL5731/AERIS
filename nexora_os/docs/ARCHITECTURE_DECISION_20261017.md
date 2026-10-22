# AERIS Architecture Decision

Date: 2026-10-17
Input: `Yes. If I were starting AERIS from 2.txt` (owner-supplied proposal).
Status: architecture selected; implementation and live acceptance remain partial.

## Decision

Use a local-first modular monolith, with replaceable capability workers. Retain
Python/FastAPI, SQLite/WAL journals, React/Three.js, Windows Edge and authenticated
Cloudflare coordination. The local executor owns desktop execution truth; cloud
delivery is not proof of execution. Models propose; permission and verification
boundaries decide what may run and what actually succeeded.

The proposal is a from-zero design, not a migration requirement. A C#/.NET/WinUI
rewrite would duplicate existing execution and UI infrastructure without solving
the current missing inference, verification and production-authentication gates.
Do not add NATS, gRPC, Godot or another agent framework until measured multi-node
requirements justify them. Retain the existing transactional journal/outbox.

## Boundaries

| Owner | Responsibility | Existing implementation |
| --- | --- | --- |
| Goal manager | Durable objective, follow-ups, waits, cancellation | backend/brain/goal_manager.py |
| Desktop agent | Observe, choose typed action, verify, bounded recovery | backend/computer/agent.py |
| Windows Edge | UIA, fresh focus checks, input lease, visible marker | edge_agent.py, visible_controls.py |
| Journal | Execution records, evidence references, reconnect outbox | edge_runtime.py |
| Application profiles | Binary-scoped structural observations, not certified skills | backend/computer/application_profiles.py |
| Model adapters | Capability probes, privacy, permitted free-only inference | existing provider manager |
| Cloud | Owner/device authentication, presence, queued coordination | cloud/ |
| UI | Inspect real state and events, never infer completed work | frontend/ |

MCP is a transport, not a safety ranking. Select API, document, CLI, DOM, UIA,
shortcut or visual methods by permission, target freshness and verifiability.
Browser contexts remain isolated; they do not inherit personal login credentials.
Physical input remains serialized even when independent research can run concurrently.

## Implemented Recovery Slice

Capability failures before any journaled action can persist a WAITING goal with
the exact pending follow-up. A checked retry retains goal/session identity and
replans that instruction. It cannot hide other failures or replay an uncertain
side effect. Pause/resume cannot bypass this check; emergency stop blocks retry.
Chat `retry`, `continue`, `try again` and `resume` now use the same checked path
for the current session's waiting goal. Answer-only mode never dispatches it.
No automatic installation or capability readiness is implied.

Verification: nine focused capability-wait tests passed; full Python suite passed
435 tests with 26 skipped and five existing deprecation warnings (62.21 seconds).
These are local source/contract tests, not desktop acceptance or deployment proof.

## Remaining Release Gates

1. Load current source through the owner-controlled launcher; verify runtime revision.
2. Health-test a permitted existing non-Ollama endpoint with real inference.
3. Complete typed multi-step planning and durable checkpoint recovery across
   application workflows, with fresh observation after restart.
4. Integrate resource-aware independent research/build scheduling; do not replace
   the desktop lease with a global busy flag or uncontrolled concurrency.
5. Exercise unfamiliar installed applications and independent artifact readback.
   Require three consecutive trials and zero false-success reports per workflow.
6. Keep outcome-trained ranking shadow-only until the established 100-episode,
   20-goal temporal evaluation, safety and rollback gates pass.
7. Resolve authenticated production Edge rejection before activating cloud changes.
8. Add media, CAD, voice and additional device workers only after their dependencies,
   permission contracts and output verification exist. No new installs are authorized.

These gates are pending work, not implemented capabilities. The proposed large
model/media stack is optional, not a requirement on the 6 GB VRAM laptop.
Fara is an evaluation candidate, not evidence of universal desktop control.

## Source Checks

- Playwright isolated contexts: https://playwright.dev/docs/browser-contexts
- Fara implementation and limitations: https://github.com/microsoft/fara
- JetStream persistence (future scaling option): https://docs.nats.io/concepts/jetstream

The architecture does not depend on the proposal's changing pricing, prerelease
Windows features or unbenchmarked model recommendations being correct.
