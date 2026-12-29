# Aeris phase 1 baseline

Measured on 20 December 2026. This is a development baseline for the Windows app and mobile companion. The roadmap's end-to-end release checks remain open.

## Measurements

The running Windows host matched the imported source at sample time. Twelve local diagnostics requests had a 6.38 ms median and a 110.57 ms 95th percentile. Host CPU averaged 6.15% of logical capacity and peak working set was 346.4 MiB. These numbers exclude separate model services and renderers. Model downloads and other desktop activity were underway. Repeat on an idle PC before using these values as performance targets.

The GPU was an NVIDIA GeForce RTX 4050 Laptop GPU with 6,141 MiB total. One sample showed 163 MiB available across the whole system. The Digital Twin view now reports the actual GPU and time of the last reading. A failed measurement is shown as unavailable. No CUDA support or model fit is inferred from detection alone.

## Checks and coverage

| Check | Observed result | Limit |
| --- | --- | --- |
| Background suite | Agents 60, neural learning and models 21, workflows 33, desktop and media 196, visual controls 2, workbench 25. All 337 passed. The workflow integration suite passed 6 of 6. | Baseline before final model changes. Does not include the separate foreground tests. |
| Recovery and learning | 109 passed across runtime revision, hardware, edge execution, durable goals, event recovery, execution records and training tests. | Isolated data and simulated execution. |
| Windows text fields | Native keyboard test passed, including a real text insertion, selection, navigation and password-field protection. | The fixture intercepts clipboard messages to protect the user's data. |
| Cloud | Type checking passed. 10 routing cases, 13 continuity checks, 11 visible-control cases, 5 acceptance routing cases and 13 Node tests passed. | Test doubles cover the cloud model calls. No physical iPhone or messaging account was used. |
| Dashboard | 25 pages at 1440 px and 390 px each. 393 activations, 94 other reachable controls, 883 shared controls and 64 disabled states. The Tools link timed out on a page reset and passed a separate navigation check. | API writes, external navigation, camera, microphone and clipboard writes were deliberately blocked in this sweep. A reachable control alone does not prove task completion. |
| Focused UI | Voice wake and stop, mobile voice, profile selection, routines, both conditional branches and the GPU display passed targeted checks. | Browser tests used synthetic audio and disposable task data. |
| Model changes | 28 tests passed across routing, local models, runtime, GPU reporting, presence and frontend contracts. | Counts overlap earlier groups. |

The full foreground group was deferred when the desktop was in use. Repeat it only in an idle session. These checks do not certify unattended messaging, incoming calls, cloud delivery, real microphone quality, performance at 60 FPS or every disabled UI state.

## Repeat on this PC

Run from the nexora_os folder with the app running and the project virtual environment active.

- Use `python scripts/check-live.py --mode background` for isolated backend checks and `python scripts/check-live.py --mode interactive` for temporary Windows controls on an idle desktop.
- Use `python scripts/audit_ui.py --full` then `python scripts/measure_baseline.py --audit` for the control inventory. Detailed audit data stays in the local temporary Aeris-QA folder.
- Use `python scripts/measure_baseline.py` for a fresh host measurement. The script rejects a stale running revision.
- Use `python scripts/compare_local_models.py` to evaluate local weights on public prompts. Add `--save` to publish the scorecard without applying a model selection. Model responses and personal chat history are excluded from the persisted scores.
- Use `python scripts/check_local_model_ui.py --model granite4:micro` to verify the selected model through the running dashboard. The test sends a simple arithmetic question and checks the model name, answer and layout at both widths.


## Local model comparison

Installed IBM Granite 4 Micro locally in Ollama. The downloaded model identifier begins with 89962fcc7523. The running dashboard selected it explicitly at widths of 1440 and 390 pixels and received the correct arithmetic answer. Saying “Ask Granite” routes a message to that installed model only. Naming a model bypasses action dispatch and the result stays conversational.

| Local model | Reasoning | Code | Quick replies | Median warm reasoning time |
| --- | --- | --- | --- | --- |
| Qwen 3.5 4B | 9/9 | 4/7 | 6/8 | 305 ms |
| Granite 4 Micro | 8/9 | 6/7 | 6/8 | 214 ms |
| Qwen 2.5 1.5B | 6/9 | 3/7 | 8/8 | 220 ms |
| Qwen 2.5 0.5B | 2/9 | 3/7 | 5/8 | 162 ms |

These are fixed, short, structured prompts. The speed excludes loading. The scores measure answer accuracy on these questions only. Granite missed the Tanglish instruction to prepare a report without sending it. Qwen 3.5 remains the first chat model and Granite is its local backup. The live application reported both routes and returned a response to an explicit Granite request. No model gained new permissions.

## Phase 2 progress

Cloud list changes can carry a request ID. A simulated lost reply, phone reload and retry kept one ID. A new deliberate request after a successful response used a new ID. The storage test also rejected changed content under an old ID and checked that a completed task title did not remain in the receipt. The paired Worker was published as version 15796595-8ae8-45d5-a5bf-3c303978557c. Type checking and 20 cloud tests passed. A local Cloudflare runtime exercised a disconnect and a new socket, then used the real Windows journal and file writer twice in a disposable folder. Only one file existed. Three Windows file tests also passed independently.

On 20 December 2026 a temporary browser registration exercised the deployed service while the Windows connector was disconnected. Duplicate requests produced one list item. Mistral answered a numeric and a sentence prompt. Generated English speech decoded to PCM and transcribed back to the original sentence. A queued text report appeared on the actual Windows Desktop after reconnect. Its bytes matched, the receipt said saved and a repeat did not change the modification time. The test removed its sample and registration. The old test cookie returned 401. The original registration set was unchanged.

This test used an HTTP client and synthetic speech. The separate phone-width browser tests used simulated service responses. Physical iPhone operation, recovery across applications, a real power cycle and live secondary-model failover remain unverified.

## Windows automatic movie reactions

The tray app watches for foreground native players. It recognizes a video filename in a supported player or a VLC video output surface. After three changes in the sampled picture, the selected seated companion appears briefly. A still frame can trigger speech if the home page can play voice and the chat is idle. This is a stillness heuristic, not an audio or pause detector. Ask “What just happened?” in the normal conversation. “Stop watching” suppresses this window and movie during the running session. Uncheck **Join movies automatically** in the tray for a persistent opt-out. Pausing background automations also disables this feature.

The in-process Qt reader binds to a unique player window. It checks focus, process creation time and a title digest before sampling. It passes a cropped frame to local Qwen 3.5 and holds up to three observations in memory. Movie audio is off by default. A scene description cannot dispatch a desktop action. Switching windows stops sampling. Existing observations may be used briefly for chat. This version does not follow streaming browser tabs or protected playback.

A synthetic VLC clip was correctly described as a yellow square against blue. A separate live foreground run recognized VLC without a filename extension, received four usable samples, joined after three changes and displayed a caption without taking focus. Both character canvases rendered at 104 by 172 pixels through the installed local server. The browser voice check uses a muted, isolated Edge session and real local speech. One pending response was aborted before playback. A 3.71 second speech buffer started, then stopped on a simulated resume event. A separate Qt frame test exercised the cancellation signal. A hidden Windows WebEngine page originally suspended playback. The installed host now allows automatic voice for its loopback origin. A muted hidden Qt test observed the running audio context and a successful stop with no user interaction. Listening to the complete pipeline over a real playing movie remains unverified.

A separate local Windows OCR process reads short centred text near the bottom of the player. Without a recognised audio transcript, asking what someone just said returns the most recent readable subtitle within 30 seconds and labels it as text from the screen. Detection can miss quick lines or mistake a sign for dialogue. Up to three lines are held in memory. A synthetic subtitle image produced the expected text. No microphone, soundtrack or browser capture is needed. A still picture may be a quiet shot. While speaking, Aeris checks for motion about four times per second and cancels a comment if playback visibly resumes, the player loses focus or the feature is disabled.

### Listening to a movie

Say **Listen to this movie** after Aeris has joined. Return to the player if the dashboard is in front. A small audio indicator appears on the player. **What did she just say?** uses local Whisper on up to 12 seconds of recent player sound, then falls back to subtitles. **Read the subtitles** skips audio. **What just happened?** can use both the frame and dialogue. Speech recognition can mishear music or overlapping voices. No soundtrack plays through the microphone. Movie audio can include other sounds produced by the same player process and its child processes.

Switching apps pauses collection. **Stop movie audio**, the tray stop action, a change of movie identity or **Stop watching** clears the audio buffer. Spoken replies and transcripts shown in chat can remain in the conversation. Automatic visual reactions keep working when movie audio is off. The audio reader never falls back to recording all system sound.

The Windows build script includes the player helper. To build it separately use `scripts/build-movie-audio.ps1` from PowerShell with Visual Studio C++ Build Tools and the Windows SDK installed. The helper uses [Windows process loopback](https://learn.microsoft.com/en-us/samples/microsoft/windows-classic-samples/applicationloopbackaudio-sample/) on supported Windows builds. Its self-test starts a silent stream in its own process and verifies at least 4,000 quiet samples. It rejects invalid targets. The recognizer separately passed a generated dialogue clip through the same buffer and local speech engine. A live VLC session was detected after restart with audio off. The test did not sample the user's soundtrack. A full dialogue exchange with a live player remains to be tested.

## Chrome workflow continuation

Multi-app workflows can now stop at an explicit Open Chrome step, ask for the profile, bind the next action to the newly verified window and continue without replaying prior steps. The selection is checked against a fresh snapshot. A disposable Windows Chrome launch accepted Profile 8 and rejected Default for the same window. Workflow tests used simulated application controls. A full run against personal profiles was not performed.

Two separate interactive mouse fixture cases failed during testing. The success case reported an interrupted gesture and the unchanged case counted two clicks instead of one. The mouse controller now cancels on intervening input during recognition and batches a click's press and release. An incomplete press can only trigger release, never another press. Both original tests subsequently passed in isolated test windows with the interactive fixture enabled and an idle desktop. Each measured exactly one click. The original cause was not established. Simulated partial delivery tests also passed.

## Regression run after subtitle isolation

The initial combined run failed while initializing Tamil voice after in-process Windows OCR. A fresh process now receives only the grayscale subtitle strip through a pipe. A new background run of `scripts/check-live.py --mode background` passed 60 agent, 23 model, 33 workflow, 223 desktop/media, 2 visual and 30 workbench tests, plus all six workflow integrations. The two mouse cases above ran separately. The remaining 24 interactive cases were not rerun during playback. Local speech returned different nonzero 24 kHz Tamil waveforms for Kai and Mira. Repeat the browser and background host checks with `scripts/check_movie_voice.py` and `scripts/check_hidden_movie_voice.py` while the app is running. Both mute their own test surfaces.

## Website requests in the Windows conversation

Ask **Build a website** and answer with a short subject, or say **Create a website for my ceramics studio**. The local draft uses HTML and CSS and needs no external packages. No site is published. Each build goes in a new folder under Aeris Projects. The three-minute clarification is single use. Say **Cancel** to discard it. A separate starter website command is available if local models are unavailable.

The model supplies structured text. Aeris checks required fields, lengths and printable content before accepting a model response. An invalid result falls through to the next local candidate. The renderer escapes the copy. Aeris reads back the local HTTP response, tests phone and desktop layouts, follows navigation links and toggles the FAQ. Only verified bytes appear in a script-disabled preview. **Show my last website** checks the stored digest before reopening the page. Changes invalidate that shortcut. This does not verify factual marketing claims, create a backend or publish anything.

The browser check in `scripts/check_site_turn.py` uses a temporary project and notebook, the built dashboard, the local model service and Edge. It exercised the two-turn build, layout switch, FAQ, About link, closing and reopening the preview, project lookup, reload and edit rejection at 1366 and 390 pixels. Tests in `tests/test_live_projects.py` also covered malformed primary output with a simulated backup, unavailable models, cancellation, remote rejection and token expiry. The running Windows host passed the question, cancellation and replay checks.

## Local movie companionship and generated records apps

When automatic joining is enabled, sustained motion in a recognized foreground player brings the selected seated character into view. The reaction disappears after 9.5 seconds. The character remains, follows the player window, hides on focus loss and leaves on stop or stale capture. Say **Stop watching** to dismiss the guest for that player session. Browser streaming pages are outside this detector. Audio capture still requires separate permission.

The focused suite passed 43 tests across movie companion, sound, application builder and live projects. The Qt offscreen test uses simulated player geometry and a placeholder avatar. Separate Edge checks rendered both actual seated characters at 124 by 172 pixels. Muted browser and hidden Qt checks verified voice start and cancellation. These checks did not use a personal movie.

Generated directory apps run browser checks during the build in addition to their standalone API checks. A disposable database holds the test records across two local server lifetimes. Verification covers a desktop edit at 1366 pixels, mobile readback at 390 pixels, duplicate handling, search, filters, JSON download and both deletion choices. A deliberately overflowing layout failed the build and left no published project. Open Start.cmd in the verified project to use the app.

## Open and manage a verified app from the Windows conversation

Say **Build and open a book tracker** or **Build and open a student management system**. Approve the build on Windows. Aeris creates a new project and runs the API and browser checks. A plain **Build a book tracker** leaves it closed. **Open my last app** uses the most recently built project. **Reopen my book tracker** uses the newest verified book project. **Stop my book tracker** stops its managed local server. **Stop my last app** stops the most recently opened managed server. Browser tabs remain open. The app data is local, unencrypted SQLite in the project folder. Standalone Start.cmd servers are independent.

Aeris keeps the hashes from each new build separately in its local notebook. The launcher verifies the files, uses an in-memory copy of the checked assets and the built-in records service, and waits for a per-launch acknowledgement from the visible records view. Changed projects and old builds without receipts do not qualify. A default-browser handoff can time out if a profile chooser stays open. Emergency stop shuts down managed servers. These actions are Windows-local.

The conversation integration test uses an isolated notebook and Edge in place of the Windows browser dispatcher. It verifies creation, display, restart, persisted data, shutdown, emergency stop, timeout, changed files and remote rejection. The broader routing run passed 55 tests. The follow-up build, handoff and speech suite passed eight tests, with overlap. The running host returned the expected missing-project response for a unique test name.

## Repair a Python project across modules

On Windows, say **Debug this Python application** or **Run my project and fix the errors**. The latter discovers Python and JS/TS test packages automatically. Review the local action and choose the project folder. Aeris tests Python source in a read-only WASI environment. It supports small UTF-8 source trees with standalone synchronous test functions or unittest tests. Third-party packages, external services and running the application GUI are outside this runner.

The isolated Python runner includes a limited pytest adapter. Standalone synchronous tests can use `@pytest.mark.parametrize` with lists, tuples or ranges, including stacked decorators, and `with pytest.raises(ExceptionType, match=...)`. Each parameter combination counts separately toward the 100-test limit. Fixtures, custom marks, plugins, nonempty conftest.py, async tests and full pytest discovery are outside this adapter. The runner rejects unsupported setup hooks in test modules. For full framework coverage use the project's normal test environment.

If importing the tests fails with a missing colon in a production header, Aeris can repair up to four such headers when the local parser independently confirms the diagnostic. Test files are excluded. For behavioral failures, Aeris uses the local coding model. An edit that fixes no tests can be paired with one other function in the same failing call chain. Only improvements that preserve passing tests and test discovery can advance. Five model attempts are available. A successful changed tree must pass again from the staged files before publication.

The separate python-review folder contains the Python source copy, changes.diff and verification.json. The original is unchanged. The report records syntax corrections before discovery, the first runnable baseline, model attempts, paired edits and saved-copy results. The chat summarizes changed functions. Inspect changes before adopting them.

Run scripts/check_project_repair.py with the installed local model service and WASI runtime. The check substitutes a temporary folder and approval for the native prompts. The real conversation handler corrected a missing colon and two computational errors in two modules, preserved the original sources and tests, passed all three project tests twice and passed 12 additional combinations outside the model input.

Run `scripts/check_project_repair.py --parametrize` to exercise a five-case repair through the local coding model. Run `scripts/check_document_library.py --project` to exercise the dashboard across a restart, including repair preview, application, testing and undo. Both checks use temporary projects and simulate native approval.

### Python verification performance

During one repair or build, Aeris starts a verifier subprocess on the first Python check and reuses its compiled CPython WebAssembly module for subsequent attempts and saved-copy verification. Each invocation gets a fresh WASI store, memory, fuel allowance and read-only file mappings. Nested package checks reuse the worker within that task. Cancellation, timeout and task exit close the worker. No compiled module is saved to disk.

Run `scripts/benchmark_python_repair.py` from the Aeris environment to compare three pairs of runs on a temporary billing project. Each run corrects a syntax error, records a failing baseline, tests a deterministic replacement and checks the staged files again. The timing excludes the model and desktop UI. Run `tests/test_python_sandbox.py` with pytest to check isolation across projects and cleanup after interruption.

## JavaScript and TypeScript project debugging

Say **Test my JavaScript project** or **Debug my TypeScript application** in the Windows conversation. Approve and select a small source folder. The runner takes a snapshot of .js, .ts, .cjs and .mjs files, up to 120 files, 128 KiB each and 1 MiB total. Restore the pinned dependencies with `npm ci --ignore-scripts --prefix backend/ide/js_runtime` from nexora_os if moving to another installation with Node.

Node runs the trusted compiler and QuickJS wrapper. The selected modules execute in QuickJS WebAssembly with a time and memory limit. No project package scripts or third-party modules run on the host. The TypeScript check uses strict ES2020 settings and standard libraries for production modules, independent of project tsconfig. It does not replicate a framework build.

The test adapter recognizes .test and .spec files and __tests__ folders. It supports local imports, synchronous test/it/describe, selected node:assert/strict comparisons, and basic expect comparisons. It does not run the full Jest or Vitest packages. Tests using fixtures, timers, native Node APIs, browser APIs or async calls need a different runner. A test without a supported assertion fails. The model can replace a traced function body. A change needs improved outcomes and matching test discovery. Aeris rechecks the staged copy without tracing before publishing source, changes.diff and verification.json. Review the changes before using them.

A combined run of test_js_project, test_project_tests and test_live_projects passed 55 tests. scripts/check_js_repair.py exercised the Windows conversation with an isolated notebook, simulated picker and approval, and the real installed coding model. Each of two saved project copies passed three original checks and 16 additional inputs. The original projects and tests remained unchanged.

## Testing a repository without naming a language

Say **Inspect my project** for a static overview. Aeris lists common Python imports, recognized dependency names from package.json, requirements.txt and pyproject.toml, and test file counts by package. This does not check installed versions or install dependencies.

Say **Test my project** or **Run my project and fix the errors**. After local approval and folder selection, Aeris groups Python files by their nearest pyproject.toml or requirements.txt and JS/TS files by package.json. It uses the selected folder when no marker exists. The isolated runners cover up to 12 packages within the existing source snapshot limits. They run supported tests independently. They do not launch application servers, execute package scripts or exercise network connections between packages.

For mixed repositories a failure in one package blocks publication of the entire repaired source tree. A successful repair includes the source snapshot, an inert .aeris-packages.json index to preserve package boundaries, changes.diff and verification.json. Original manifests, third-party packages, assets and unrelated files are excluded. Select the saved source directory to retest. Packages with no discovered tests are listed separately. The checks cover discovered tests only.

The local model check in scripts/check_mixed_project.py used a temporary repository with simulated approval and folder selection. Both the Python backend and TypeScript frontend needed edits. Four tests passed and the saved copy passed again. Rediscovery of that copy succeeded with 16 further input checks. A separate failure test verified that a broken web suite blocked publication of a repaired backend. A combined run passed 94 tests. The follow-up project and workbench run passed 31 tests including dependency reporting, with overlapping coverage.

## Background report recovery

Daily and weekly reports, PDF summaries and spreadsheet reports now stage the output and persist its expected filename, byte count and SHA-256 digest before publishing it. After losing a worker, the next Windows monitor poll checks completed or staged bytes before resuming. It does not regenerate a report with a receipt, replace changed files or mark a missing output as successful. A process exit before a receipt commits can leave a temporary file and requires an explicit retry. Older interrupted events without receipts continue to require a manual check. Notifications are separate from report delivery and are not guaranteed after a crash.

While Auto is enabled, file access errors and document reader timeouts receive up to three retries after 15, 60 and 300 seconds at the next eligible poll. Structural errors such as an unreadable PDF need attention. Say **Why did my weekly report fail?**, **Show spreadsheet report history** or **Retry failed PDF summaries**. A scoped retry queues failed and interrupted events for that active rule only. **Retry failed automations** still covers all active rules. The public device history shows only rule, timestamp and status.

The 47-test run covered live_watch, live_workbench, workflow_persistence and workflow_truthfulness. Two disposable Python workers exited abruptly on either side of report publication. The next worker recovered one matching report without calling the analysis function again. Tests also covered a changed report, a changed input file, transient locks, cancellation and isolated retries. The reloaded Windows host recognized the weekly failure question.

## Delayed Windows control results

A local control worker signals when it has validated the target and is about to send an action with a verifiable outcome. If its normal verification fails or the worker times out after that signal, Aeris launches a fresh read-only check against the same process, window, creation time and title. It checks a unique named result, requested control state or exact field value. For an approved visual click it checks the expected text in the foreground window. No second click, toggle or field entry is sent by the check.

If still uncertain, the Windows conversation offers **Check again** or **Cancel** for two minutes. Each choice is single-use. Rechecking does not extend the original deadline. The remainder of a workflow is reviewed separately after the result is verified. A changed window, expiry or cancellation stops progress. Eligible checkpoints can now survive an Aeris restart as described below. Buttons without an expected result and failures before the worker signal do not qualify.

The focused background run passed 79 tests with 21 interactive cases excluded. Two targeted native UI Automation cases were run separately using a transparent, non-activating test window, simulated approval and window selection. The fixture counted one button action while withholding its result. After the result was revealed, the single-command case verified it following a shortened timeout. The chained case advanced to the next checkbox. Visual recovery was covered by simulated worker responses only.

## Resume a paused Windows task after restarting Aeris

Say **Resume my last desktop task** or select **Resume paused desktop task** on the Windows dashboard. Aeris restores a pending check, window choice or control choice and waits for your answer. **Cancel my last desktop task** discards the latest recoverable choice. The dashboard can interrupt a spoken prompt when you select an option. Each choice is single use. Restarting, asking again or refreshing the page does not extend the original two-minute window.

Windows DPAPI protects eligible desktop choices for the signed-in user. The local status poll exposes a pending flag only. Resumption checks the original window handle, process identity and creation time, window title, Windows boot time, expiry and emergency-stop generation. A changed window, unreadable receipt or emergency stop prevents continuation. Chrome profile selections, field entry and operations outside the reviewed routine grammar remain memory-only. Saved questions and eligible in-progress control operations can be recovered. A closed target cannot be reattached.

A focused run passed 50 tests with six interactive cases excluded. A separate native restart test held one transparent Windows fixture open across two Python host processes, with approval and target selection simulated. One verified UIA action was sent to the button, the second process restored the question and verified the delayed result, then completed the checkbox. The built dashboard passed the isolated Edge reload, resume and cancellation test in scripts/check_recovery_ui.py with a simulated pending window.

## Recover a control operation before a prompt appears

For eligible local control steps, the isolated Windows worker commits a protected checkpoint after validating the target and before issuing input. Each eligible dispatch replaces the earlier position for this request. A normal return clears the in-progress record. A follow-up question replaces it with a one-time choice. No typed fields, screenshots, Chrome profile selections or unchecked clicks are recorded in these checkpoints.

After an abrupt exit, use **Continue my paused workflow** or **Resume my last desktop task** within two minutes. Aeris revalidates the original window and presents **Check again** or **Cancel**. A checkpoint records a possible action, not proof that it happened. Only a successful read-only check allows the remaining steps to continue. A failed check never resends that action. Existing review prompts still apply to later actions.

The native Windows test used an isolated transparent window and two host processes. The first selected a radio option and invoked a button. The test forced the process to exit before the button result appeared, changed the earlier radio state and revealed the expected result. The replacement host recovered step two, verified the result, preserved the changed radio state and checked the remaining box. The button count stayed at one. A separate case verified normal restart after a prompt. Approval and target selection were simulated. The broader run passed 106 tests with 23 interactive cases excluded. This does not cover arbitrary inputs, a Windows reboot, a relaunched target application or a crash before the first eligible dispatch.

## Interrupting spoken replies on Windows

While Talk is enabled and the local dashboard or desktop companion is visible, say **Mira, stop talking** or **Kai, pause** to interrupt a reply. Say **Mira, stop listening** to end Talk. Follow-up listening continues for 30 seconds after a speech interruption. The local interruption endpoint returns only a stop action or an empty result. It does not forward recordings or words to a planner. The dashboard now accepts G, Gee, ஜி and Tamil spellings of the assistant names. For example, **ஜி, குரோம் ஓபன் பண்ணு** maps to an Open Chrome request.

Run `venv/Scripts/python.exe scripts/check_interrupt_audio.py` for synthetic English audio and `venv/Scripts/python.exe scripts/check_interrupt_ui.py` for an isolated muted Edge session. The latter supplies synthetic input and intercepts desktop commands. The local model in models/speech/whisper-tiny is optional. To install from the project directory run `venv/Scripts/python.exe -c "from faster_whisper.utils import download_model; download_model('tiny', output_dir='models/speech/whisper-tiny')"`. The larger whisper-small model handles explicit Tanglish and rechecks ambiguous English tense.

Testing covered generated speech, simulated Tamil transcripts, cancellation and listening resumption. Capture uses the default input with no acoustic echo cancellation. Real movie audio, speaker feedback, accents and background noise can affect results. This listener does not run while the window is hidden, on the paired cloud client or with Talk off.

## Reviewing local model selection

Open /improvement or ask “Review model selection”. The page compares the active routing and latest eligible local benchmark by conversation, short requests and coding. “Benchmark my models” uses a fixed set of public tasks, with a warm-up before the timed prompts. Results must cover the current suite, pass every case for the role, and match the installed model digest. A model that fails the checks can still appear as the default when there is no eligible override. The comparison does not measure every conversational skill.

Windows presents the proposed model changes before activation. A changed inventory, benchmark or active profile invalidates pending approval. The profile is a local routing configuration. The process does not edit production code or retrain weights.

For a newly approved profile, three consecutive failed primary requests for the same measured role and model restore the previous selection. The first successful call resets the streak. Manual model tests, fallback attempts and completions from superseded profiles cannot trigger a rollback. Rerun the benchmark before applying a profile that rolled back automatically. A failure here means the local service did not return a usable response. Semantic correctness of live answers is not measured. The review also flags repeated failures and median successful request times above five seconds with at least five samples. Timings can include cold starts. Only model identifiers, roles, timing, counters and profile changes are stored by this monitor.

Run `venv/Scripts/python.exe scripts/check_routing_review.py` for a fresh benchmark using the installed local models and a temporary routing database. The isolated trial injects three network errors for the primary model and verifies fallback using an actual local backup. `scripts/check_routing_ui.py` tests comparison, application and rollback against disposable scores and simulated Windows approval at 1366 and 390 pixels. The companion script `tests/test_routing_review.py` checks mismatched weights, stale completions, approval races and restoration of a previous profile.

## Scheduled routines on Windows

In Workflows, select a saved routine, choose a trigger and select Set schedule. Windows shows the exact command for approval. A saved schedule runs in the background while the tray or desktop companion is running with Auto enabled. Only system health, daily briefing, tasks, notes and reminder steps are supported for unattended runs. Both conditional branches are validated before scheduling. Interactive routines still run manually.

- “Every weekday at 9 am, run my morning check routine” uses local time. Daily and individual weekdays are also available. If Aeris misses the scheduled time, it catches up later that day. Earlier calendar days are skipped.
- “At startup, run my morning check routine” runs after the next detected Windows boot when Aeris starts.
- “When I open VLC, run my morning check routine” detects a transition from no matching process to at least one matching process. Available apps are VLC, VS Code, Chrome, Edge, Paint and Notepad. A second window in a running app does not trigger a run. Short-lived processes may be missed between checks.
- “List schedules”, “Show history for routine morning check”, “Retry scheduled routine morning check” and “Unschedule routine morning check” manage the schedule. Each routine has one trigger. Changing the schedule clears its history. Editing or deleting the routine cancels its schedule and clears run history. The latest five reports are kept in the local SQLite database and can include notebook text. Notifications contain no task or note text.

A database transaction covers both notebook edits and the run record. The tray and companion can claim the same occurrence only once. A failed run rolls back and retries after 30 seconds, up to three attempts. Pausing or using emergency stop interrupts the transaction without counting a failure.

The isolated worker tests in `tests/test_routine_schedule.py` cover concurrent claims, calendar and simulated process/boot events, owner denial, interrupted runs, retries, forced process termination before and after commit, and Downloads monitoring during a scheduler fault. `scripts/check_workflow_ui.py` exercises the built page at 1440 and 390 pixels with temporary data, approval fixtures and a simulated clock.

## MCP servers and plugins on Windows

Open /mcp for controls, or /plugins for the inventory and procedure skills. “Show MCP tools” lists both bundled servers, including disabled tools. “Run diagnostics plugin” reads RAM. Individual commands include “Run diagnostics tool cpu_status”, “Disable diagnostics tool disk_status” and “Set diagnostics timeout 30”. The old RAM-only marker keeps its original grant. New installs list the package permissions for owner approval.

The optional GitHub plugin supports “Run GitHub tool repository_info fastapi/fastapi” and “Run GitHub tool find_repositories FastAPI”. It uses the unauthenticated public GitHub API. It cannot access private repositories, clone code or make changes. The outbound query requires approval. The Windows owner must also approve installation, new grants, configuration changes, updates and removal.

Both servers use separate Python processes and stdio. The manager checks bundled file digests and the advertised tool and input schema before dispatch. The last probe time and result are available on the MCP page. The timeout choices are 10, 20, 30 and 60 seconds. Updating rechecks the version included in the current build. Removing a plugin clears local grants and configuration. No arbitrary executable or remote account configuration is accepted. Process separation is not an OS sandbox.

Run `venv/Scripts/python.exe scripts/check_plugin_ui.py` for a disposable browser test with simulated owner approval, live stdio processes and one public GitHub request. Run `tests/test_mcp_manager.py` through pytest for additional checks including denial, legacy migration, a modified server, interrupted requests and tool disabling.

## Watching a Codex build

Say or type “Watch Codex build Aeris and report”. The Automation menu has the same request. The live feed updates while that reply is open. The Windows tray and floating companion share the watch. Ask “Aeris build status” to reopen it. “Stop watching Codex” disables observation and clears its local activity log.

With Auto on, the observer checks the project for builds every 1.5 seconds and checks file metadata and the backend version every eight seconds. It recognizes Codex descendants running npm UI builds and type checks, Python tests, scripts/check_*.py checks and PyInstaller in this project. It retains a Windows process handle to check the exit code. A missing handle is reported as unknown. File changes are reported by area and may have come from another editor. The observer stores file names, sizes, times and the latest 50 events locally. It doesn't read Codex conversations or save process command lines.

Pausing background automations or emergency stop suspends checks. Short processes can be missed. A passing step establishes only that step's exit status. No running command does not imply the whole project is complete.

Run `venv/Scripts/python.exe scripts/check_codex_watch.py` under Codex to exercise failure, recovery, UI type check, build and stop. Run `venv/Scripts/python.exe scripts/check_document_library.py --watch` for the Edge check including a type check after closing chat, reopening after a process restart and using the stop button.

## Research and citations

Use “Search GitHub for FastAPI”, “Find papers on robotics”, “Research robotics” or “Compare sources” followed by two public HTTPS links separated by “and”. The PC approval identifies the outbound search. Results include numbered sources and coverage gaps. Abstract search uses OpenAlex and Crossref when available. A local draft must reference at least two valid source numbers. Exact wording overlaps are flagged separately. Citation checks do not prove factual accuracy or editorial independence.

Use “Show research history” to reopen a report. The save button copies just the retrieved excerpts and source URLs into the encrypted Windows library. Search history, including public queries and reports, remains in the separate local research database. Deleting a library copy leaves that history intact. Run `venv/Scripts/python.exe scripts/check_document_library.py --research` to test public repository search, restart, history and library import with a temporary database and an approval fixture for the sample search.

## Document library on Windows

Open Document library in Skills, or type directly in the chat. Type “Learn this document” to pick a PDF, TXT, Markdown, CSV, JSON, SRT or VTT file. You can also attach a short text and type “Learn this document as Visitor guide”. Files are saved as searchable text snapshots. Changes to the original need a new import.

“Learn FastAPI” and “Learn Python” fetch introductory pages from the official documentation. “Learn from https://example.org/guide as Guide” accepts a public HTTPS text page without a query string. The reader prioritizes article text, stores up to 8,000 characters from one page and records the final URL and content hash. It does not crawl linked pages.

- “Show my library” lists numbered documents. “Show document #1” shows the source and documents sharing at least two extracted terms.
- “Search my library for opening hours” returns matching passages. “Ask my library when does the observatory open?” asks a local model and includes the retrieved passages for checking. Search still works by keyword without an embedding model.
- “Forget document #1” deletes the indexed copy and leaves the original file alone.

Typed local requests change the library. Library answers are silent by default and excluded from subsequent chat history. Storage uses Windows account protection. The library accepts up to 250 documents or 64 MB of encrypted records, whichever comes first. File imports are limited to 8 MB, 120,000 characters, 260 passages and 120 PDF pages. Image-only PDFs need text recognition first. Structure checks and encrypted read-back verify ingestion. They cannot establish that a source is truthful or that a model interpreted it correctly.

Run `venv/Scripts/python.exe scripts/check_document_library.py` with Edge, Ollama, qwen3-embedding:0.6b and a local chat model installed. This uses temporary storage and two isolated app processes. The Windows browser check covered import, restart, retrieval, citations, privacy and removal. A separate live test saved ten passages from the FastAPI first-steps page and answered how to instantiate the app. The full source and test library stayed outside the personal library.

## Quick chat from the 3D character

Click Mira or Kai once on the floating desktop or while watching a movie. Type below the character and press Enter or the arrow to send. Escape closes the box. Dragging the desktop character moves it. The separate conversation button still opens the full panel.

The movie box returns focus to the same player after sending or dismissing. It hides on an app switch and clears its session when the movie changes. Replies appear beside the character for 16 seconds, limited to 480 characters. Automatic comments wait during typing. Movie sound remains opt-in.

Run `venv/Scripts/python.exe scripts/check_quick_chat.py` to check the floating interface with muted Edge and the Qt overlay with a synthetic player and subtitle. For a native keyboard test, use `aeris_desktop.py --check-quick-chat` with `QT_QPA_PLATFORM=offscreen` and `QTWEBENGINE_CHROMIUM_FLAGS=--mute-audio --use-angle=swiftshader --disable-gpu-compositing`.

## Watching a movie with the Windows companion

Windows Media Player (the Microsoft.ZuneMusic package) can display a title without a filename. Aeris now checks its package identity and reads the matching Windows media session in a separate process. It rejects music, unnamed media, stopped or ambiguous sessions and conflicting media types. The worker sends only a playback flag and a title digest to the app. A video must be in front, visibly moving and playing before the guest joins. A paused video can retain a guest who already joined. A still shot reported as playing does not count as a pause for spoken comments. The tray control for automatic joining still applies. Ordinary browser tabs remain excluded.

While watching together you can say “Did you catch that?”, “That was so intense!”, “Indha scene semma!” or “இப்போ என்ன ஆச்சு?”. For automatic reactions, Aeris can use recent visible subtitles from the last twelve seconds as context. It retries on a later scene if local interpretation is temporarily unavailable. Movie sound capture remains separate and requires a request.

The muted clip in `scripts/check_movie_session.py` uses a Python Windows MediaPlayer instance with a test session ID. It checks Windows play, pause, resume, title change and close through the same isolated worker protocol. This test does not drive the packaged Media Player window. The 74 focused tests include simulated foreground switching, subtitle expiry, no joining paused clips, guest motion, speech and worker isolation. A direct local Qwen vision run recognized a generated yellow circle on blue in English and Tanglish.

## Choosing a window in natural conversation

Try **Switch to Chrome then maximize it**. The Windows dashboard resolves all targets in a sequence of named window actions before sending any input. If several windows match, answer with a number, an ordinal such as **the second one**, a unique exact title or a numbered button. Each choice expires after two minutes and is consumed once. The window selection is kept in memory for this request. Changing the title, process or window invalidates the selection. A close request asks for approval with concrete window titles before any steps run.

The test in `scripts/check_named_windows_ui.py` runs the built dashboard in muted Edge. Discovery is restricted to two temporary Windows windows. Selecting B minimized B, cancelling left both states unchanged and a later **minimize Python then close it** request closed B only with a fixture-specific simulated approval. The focused regression run passed 211 tests. It excluded 23 other interactive tests. This check does not verify driving arbitrary third-party applications or mixed file and window workflows.

## Window follow-ups across messages

A verified named window operation or an unambiguous supported launch can establish a two-minute reference for the next turn in the same local dashboard. Example messages are **Minimize Chrome**, **the second one**, **now restore it** and **ippo adha maximize pannu**. The reference is a random single-use identifier. The server rechecks the process, creation time, handle and title before dispatch. A successful follow-up can issue a new reference. A different ordinary chat request drops the earlier reference. Clearing the dashboard discards the client reference. Close still requires owner review. No window reference is persisted across restarts or returned to remote devices.

The muted dashboard test used two disposable native windows. The selected window stayed targeted for a separate close request even after discovery was restricted to the other window. Approval was simulated for that fixture only. The Chrome profile and Notepad launch tests supplied synthetic launch handles. The latest focused run passed 226 tests with 23 interactive cases excluded. The speech interruption browser check passed with simulated input.

## Using controls across messages

After selecting a local window, try **Show me its controls**, **select the second tab**, or **fill Project name with North Star.X**. The last visible control list can be referenced by position within a control type. Aeris resolves the position to a label, then Windows checks for a unique matching enabled control. Duplicate labels and ambiguous target windows require clarification. The local list is silent and is removed from the dashboard on the next completed turn. A follow-up such as **click Apply preview and verify Done appears** can use the earlier target. State changes still pass through the existing review and verification steps. A button request without a stated expected result can remain unverified.

Two temporary transparent applications exercised native UI Automation. Tests included duplicate labels, choosing the second window, filling a mixed-case field, selecting the second tab and checking for the expected result after one click. Review was simulated only for fixture windows. The muted Edge run in `scripts/check_named_windows_ui.py` also verified a checkbox change directly via Windows and checked that the control list disappeared. The focused regression suite passed 236 tests, with 23 interactive cases excluded from that run.

The subsequent interactive run exercised 30 tests with native fixture windows. Initially 23 passed. Four pointer cases detected other input, two visual cases lacked foreground focus and one expected a more explicit verification failure message. The changed-window reply now states that the result was not verified and the action was not repeated. All seven affected tests passed in a targeted idle rerun, including hover, clarification, natural click, drag, a successful visual click, duplicate labels and an unchanged expected state. The input and focus safeguards remain enabled.

## Natural setting changes in a selected window

For a visible application with Windows accessibility settings, try **In Editor, make the preview visible and choose the bigger size**. Pick the correct window if prompted. Follow up with **Preview off pannu, Details tab ku po**. The planner can use readable checkbox, radio option, tab and tree states. An ambiguous **turn it on** requests a setting choice when there are up to ten eligible checkboxes. The setting and runtime identifier are rechecked at dispatch. The dashboard retains the verified window reference for the next turn.

Before execution the planner checks that supported clauses and proposed actions match in number, that named controls agree, and that explicit on/off directions are consistent. Owner review is still required. These checks do not guarantee that every paraphrase will be interpreted correctly. For a busy or unavailable model, exact named settings can use the deterministic fallback.

The regression run with AERIS_NATIVE_MODEL_TEST=1 passed 246 checks, with 23 interactive tests excluded. Two transparent Windows test windows exercised a live local model. English and Tanglish requests changed the second window and left the first unchanged. A request including an unavailable toolbar left the prior state unchanged. Additional tests covered stale choices and a simulated planner outage. Only the disposable window's approval prompts were simulated.

## Remembering verified settings

After a successful local settings request, use **Save as routine** or say **Save that as layout demo**. Review the displayed steps, then use **Run routine layout demo**. The saved command contains the app name, control labels and requested states. It leaves out the window handle, account, runtime identifiers and form data. Desktop routines require an explicit run request. A successful change alone does not save a routine.

Aeris reopens or resolves the application and asks which matching window to use if needed. It checks all saved settings for unique visible labels and matching control types before applying changes. Replay requires no planner inference. If exactly one label has disappeared, Aeris can offer similar controls of the same type. The replacement is rechecked, then reviewed before use. A successful correction offers a new draft without modifying the saved original. If a control changes during execution, earlier changes can remain. Aeris verifies the final set together before reporting success.

An isolated Windows run with AERIS_NATIVE_MODEL_TEST=1 exercised 261 regression tests, with 23 interactive cases excluded. The dashboard check in scripts/check_named_windows_ui.py used muted Edge, a transparent native test window and simulated approvals. It planned two settings with the local model, saved via the dashboard, reloaded, cleared the fixture states and replayed with model calls disabled. Windows reported both states set. Further tests covered an independent process reading the saved routine, a missing target before dispatch, cancellation, a stale replacement and keeping the original routine unchanged.

## Shared 3D companion rig

Kai and Mira use separate instances of the same VRM. The original model remains unchanged. Kai has shorter hair, adjusted facial proportions and a wider frame. Both wear longer shorts. The desktop companion follows the local pointer when camera gaze is unavailable. Try "wave", "nod", "point left", "point right", "celebrate", "run", "stop running", "make yourself bigger", "smaller" or "normal size".

Local companion turns request a temporary activity identifier. The stage endpoint returns only a phase during the request. The server clears the entry when the turn ends. A verified success can trigger a gesture. The animation does not grant permissions or prove that a task finished.

Run scripts/check_avatar_ui.py for a muted Edge check with temporary preferences, a simulated learning response and silent audio. It checks both models, gestures, pose events, task reactions and the resize and run commands sent to the desktop queue. Native motion and compact input checks use aeris_desktop.py --check-motion and --check-quick-chat. Render captures are in docs/artifacts/companion.

### Original desktop characters and live activity

The active desktop renderer uses the original long-haired Mira from art/characters/source.vrm and the Ready Player Me Kai from frontend/public/aeris-man.glb. Both use their own facial controls and skeletons. Run scripts/check_avatar_ui.py --samples to capture both portraits. The offscreen Windows motion checks recorded zero stale pixels for both originals when standing, walking, sitting and returning to stand.

The home orb now follows the current local request while it is active. The status text identifies the stage and uses Verified for a checked result. scripts/check_document_library.py exercises the real encrypted library in a temporary directory. The test observed the companion success state after import, a verified home orb for a new snapshot, no new verification on duplicate import, and an answer citing the source after process restart. The home check served the built dashboard against an isolated desktop API.

### Choosing a Chrome profile

When Chrome has multiple profiles, ask to open Chrome and pick a number or name in the floating chat. A numbered question is valid once for two minutes. A changed profile list prompts a fresh choice. Local history stores the directory identifier of the last verified profile. Say “Open Chrome last profile” to reuse it or “Forget Chrome profile” to clear it. Remote requests use numbers and still require local approval.

Run scripts/check_avatar_ui.py --profiles for a compact desktop chat check using a temporary preference database, synthetic profiles and a simulated successful launch. It changes the order before the first click and verifies that only a second selection can launch. It does not operate a real Chrome session.

### Checking a local backend

Ask “Is my backend running?” on the Windows dashboard. Aeris checks the configured loopback HTTP monitors immediately, even if scheduled checks are paused. With none configured, it asks for a port. Reply with `3000` for the default `/health` route or give a specific endpoint such as `localhost:3000/ready`. Use “Check Aeris backend” for Aeris and Ollama.

“Check again” repeats the explicit target or checks the current monitor list. The local follow-up reference expires after five minutes. Use the wake name for voice follow-ups. One-off checks leave monitor schedules, failure counts and alert history alone. Checks report the response of the health route only. They cannot establish that other features or remote deployments work.

Run `scripts/check_document_library.py --service` against the built dashboard for a temporary loopback outage and recovery test in Edge.

### Reviewing a local document

Ask “Extract deadlines and action items from my Meeting text file.” If several files match, choose one by number. Follow up with “List decisions and costs from this document” or choose **Review key details** after a named document summary to include risks and results as well.

With the source still selected, try “What decisions were made?”, “And costs and risks?” or “Evlo selavu?” For longer reviews, say or select **Show more matches** to see the next six excerpts from each topic that still has matches. Aeris checks the source again before each batch. The main summary gives distinct sentence patterns priority over numbered variations of the same sentence.

Each requested check runs locally, one at a time, on text extracted from PDF, DOCX, PPTX, TXT, Markdown, SRT or VTT files. A verified check means the returned passage numbers match the wording rules and the file still matches its original digest. The rules can miss indirect wording or include a negated statement. Check the quoted lines, pages, slides or paragraphs before acting. Each topic displays up to six excerpts. A failed check is marked unavailable.

Run `scripts/check_document_library.py --named` with the built dashboard to exercise selection, review, paging and follow-up in Edge using temporary documents and a simulated file opener. The `--source-audio` check feeds synthetic English speech through local recognition and verifies the requested passage produces WAV audio. It does not test a physical microphone or speaker.
