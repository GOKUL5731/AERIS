# AERIS Brain Fix Steps

Source reference: `C:\Users\gokul\Downloads\# FORMMATE AI.txt`.

The attached file describes a persistent AERIS operating intelligence. These are the practical implementation steps extracted from it, separated from the document's aspirational wording.

## Step 1 - Real Observe, Act, Verify, Learn

- Capture current screen state before and after each Windows Edge task.
- Run Tesseract OCR on a fresh, bounded window frame and preserve absolute text bounds for grounded actions.
- Fuse OCR evidence with UI Automation controls instead of treating a screenshot hash as screen understanding.
- Read current cursor position after mouse moves and clicks.
- Refuse blind clicks when no visible target can be identified.
- Write every task outcome into local experience memory.
- Show an `A` marker below the mouse cursor while AERIS is controlling the pointer.

Status: implemented in `edge_agent.py`, `screen_perception.py`, and `cursor_marker.py`.

## Step 2 - Visual UI Control Instead Of Center Clicks

- Route generic click/select/choose commands to `visual.autonomous`.
- Inspect visible UI controls through UI Automation.
- Enumerate top-level windows and activate the exact observed native handle when several instances of an app exist.
- Click the best observed matching control only when the target is visible.
- Keep the Chrome profile picker as a specialized visual action.

Status: implemented in `open_world_planner.ts` and `edge_agent.py`.

## Step 3 - Durable Experience And Method Learning

- Store command, actions, before/after observation, verification, and reward.
- Reward successful verified changes.
- Penalize failed or unchanged outcomes.
- Track UI action methods by target, successes, failures, and elapsed time.
- Prefer the method with the strongest verified history on the next similar action.
- Sanitize typed text, credentials, screenshots, and image payloads from durable learning records.

Status: implemented in `edge_runtime.py`; this is verified statistical method learning, not a trained neural policy.

## Step 4 - Cloud Registration And Capability Routing

- Register the Windows connector with `screen.observe`, `visual.autonomous`, `cursor.marker`, and `experience.learn`.
- Keep command acceptance separate from verified task success.
- Report offline connector state as blocked instead of fake complete.

Status: implemented; deployment version is recorded by the deployment command and verified with `/health` plus cloud-to-Edge tasks.

## Step 5 - Restart Safety And Resource Ownership

- Serialize physical desktop input with an OS-owned lease.
- Hold a process-lifetime singleton lease so duplicate cloud pollers cannot race for the same task.
- Checkpoint every action before execution and save verified results afterward.
- Reuse completed results when Cloudflare redelivers the same task.
- Refuse to replay an interrupted action whose real-world effect is uncertain.
- Retry unsent actions only with a different method; never repeat input after an uncertain effect.
- Persist unsent cloud results in an outbox and deliver them after reconnect.

Status: implemented in `edge_runtime.py` and integrated into `edge_agent.py`.

## Step 6 - Hard Windows Acceptance

- Open a dedicated temporary Notepad document.
- Write `AERIS LIVE TEST` and verify exact UIA readback.
- Resolve `make it bigger` to that same document and verify the maximized state.
- Move the physical pointer to File, click, and verify the menu expanded.
- Run the same continuity path through the deployed Cloudflare command endpoint.

Status: local Windows sequence LIVE_TESTED. Cloud continuation is re-run after each routing deployment.

## Step 7 - Screen Grounding And DPI Acceptance

- Observe the active window through fresh OCR plus UI Automation.
- Resolve Chrome's profile picker by the exact `Open Gokul profile` bounds.
- Send mouse input from the DPI-aware Edge process, not a differently scaled PowerShell process.
- Verify the cursor reaches the requested physical coordinate and the picker disappears.
- Run both semantic observation and profile selection through the deployed Cloudflare API.

Status: LIVE_TESTED. Production tasks `task_a38b5ae8-1816-4d56-95bc-fa735ad282ea` and `task_fbf0eafa-636d-4eab-8ac2-fdb99bd6850a` completed `SUCCESS`; Worker version `078e40f7-3ee1-4e57-b5c7-b03073819b72` is deployed.

## Step 8 - Remaining Architecture Phases

- Persist long-running goal graphs beyond one Windows action sequence.
- Add Playwright browser contexts and locks separate from physical desktop input.
- Promote repeated verified trajectories into reviewable procedural skills.
- Add a sandbox dataset and candidate ActionRanker evaluation before any neural model is activated.
- Add Linux, Android, and multi-node scheduling only when those Edge runtimes can be live-tested.

Status: PARTIAL / NOT_IMPLEMENTED by component. These are not claimed as complete.
