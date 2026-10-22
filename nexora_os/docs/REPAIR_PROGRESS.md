# AERIS repair audit

## Runtime map

- Active frontend: frontend/src/main.tsx → src/App.tsx → src/pages; API client: src/lib/api.ts.
- Legacy frontend: src/app and src/api/client.ts. Full TypeScript checking includes this older tree and reports unresolved dependencies and contract mismatches.
- Cloud: cloud/src/api/router.ts, Worker AI binding, D1 conversation storage, Edge task queue.
- Local backend: backend/api/app.py and backend/core/runtime.py.
- Windows execution: edge_agent.py.

## Repairs made

- Broken optional YOLO/TorchVision import no longer crashes backend startup; the diagnostic error remains available.
- Active dashboard reads the actual agents response field and counts online agents.
- API errors include HTTP status and structured server error details.
- Conversation session IDs are URL encoded.
- Empty chat replies no longer claim action completion.
- Cloud model requests include up to 12 recent conversation turns, bounded by content length.
- Event bus supports bounded asynchronous delivery, overflow accounting, cancellation and restart.
- Prior repairs: persisted workflow graph execution/traces, dependency validation, Edge fail-fast execution, question/control routing.

## Evidence

- Test collection: 99 tests collected, zero collection errors after the optional vision import fix (previously eight collection errors).
- Broad run before event-bus repair: 69 passed, eight failed; stopped at configured failure limit.
- Event-bus recovery and workflow persistence/truthfulness: eight passed after repair.
- Cloud TypeScript check passed after conversation-history change.
- Frontend production build passed after dashboard/API fixes.

## Outstanding checks and defects

- Re-run the full suite after all repairs; collection is not execution proof.
- Desktop connector real-process verification test failed.
- Legacy frontend API contract tests and full TypeScript validation still fail.
- Complete core API smoke tests and investigate failures.
- Optional object detector dependency remains incompatible; isolation restores backend startup, not object detection.
- Cloud edits require deployment and live acceptance. No deployment in this audit.
- Voice, camera, remote desktop and account-backed MCP operations need individual live acceptance checks.
