# Aeris Live verification

This is the status of the Windows companion and paired mobile endpoint. The full roadmap remains in progress. The browser dashboard, the desktop window and the mobile page have different permissions.

| Roadmap acceptance area | Evidence and limits |
|---|---|
| Conversation | Local discovery and inference confirmed Qwen 3.5 4B and Qwen 2.5 1.5B and 0.5B. The 4B model passed 3/3 general, 1/3 coding and 3/3 quick prompts with thinking disabled. Model responses can be inaccurate. |
| Voice | Local Kokoro audio transcribed through Whisper and mapped to Calculator. Tamil ONNX voices produced separate Kai and Mira samples. Speech cleanup removes paths, markup and separators from narration. Real microphone input needs user testing. |
| Tamil and Tanglish | Tested contextual voice choices, Tamil speech playback and Whisper transcription of synthetic audio. The recognizer missed some English words embedded in Tamil. Code-switching, Tamil recognition and pronunciation remain variable. |
| Launch | Observed Calculator on this PC and Paint displaying the generated filename. Launching an app alone no longer counts as verified. |
| File | New text file and website tests check readback and prevent overwriting earlier projects. |
| Code | Executed a fixed Python marks calculator and verified a generated student records application across restarts. The records app uses trusted templates. Local model repair was exercised with a two-module billing example and two tests inside CPython WASI. Unsupported dependencies, skipped tests, and regressing repairs are checked in tests/test_project_tests.py. Full application debugging with external runtimes remains open. |
| Research | Retrieved three live English Wikipedia article summaries for SQLite, MySQL and PostgreSQL, generated a comparison and saved the report. Independent publishers and general web browsing remain open. |
| Screen | Current app identification and approved accessibility labels. The Paint tool measures the canvas through UI Automation. No general visual understanding of every app. |
| Camera | Local face landmarks and a 128-value session descriptor tested on an avatar. Recognized a sample thumbs-up. No physical webcam test or identity authentication. |
| Memory | SQLite recall tested after project creation and source review. Qwen3 Embedding ranked a note about a train departure first for a railway travel query. Project notes and source comparisons are isolated by folder. |
| Learning | Unreviewed sources stay outside notes. Approval flow tested with a simulated owner decision. |
| Delegation | Local report agents can combine notes, tasks, reminders, health, services, performance and windows. The application builder delegates six bounded roles. |
| Agent creation | Creating, testing, updating, rejecting a failed change and rolling back a report agent tested. |
| Workflow | Explicit chains support five steps. Failed window verification stops subsequent actions. New projects and painting run individually. |
| Automation | Desktop initiative tests cover reminders, backoff, idle behavior and pausing. Spreadsheet triggers, history and manual retries use temporary fixtures. Manual tasks take priority. |
| MCP | Invoked memory_status through a separate Python server using the MCP stdio protocol. |
| Plugin | Tested enabling, calling and disabling the bundled diagnostic tool in an isolated profile. No open plugin marketplace. |
| Character | The launch check waits for a rendered character in the embedded desktop. Tested the desktop renderer and movement. Repaired transparent frame trails. Full hand inverse kinematics and a lifelike voice remain open. |
| Security | Verified incorrect key, disconnected relay, blocked remote projects, blocked camera, approval denial and emergency stop. Cloudflare Access login remains unconfigured. |
| Improvement | Versioned report changes are tested before activation and support rollback. No autonomous rewriting of production code. |
| Recovery | Invalid drawings, interrupted pointer input, window focus failures and failed verification are reported. Recovery from arbitrary application failure remains open. |

## Additional live checks

The Windows shortcut was launched through pythonw without a console. The rendered companion appeared after fixing a Uvicorn logging failure. A separate test window was minimized, restored, maximized and closed with state checks. Wi-Fi and Bluetooth were read through WinRT. Radio changes and new pairing were not performed.

An MP4 built from two local illustrations and synthesized speech produced separate Florence frame descriptions, Whisper captions, a cinematic copy and an analysis report. A second test checked noncontiguous highlight cuts and subtitle alignment. No personal video was supplied. Download rules were exercised against an isolated test folder.

## Paint

“Draw a flower” saves a new color PNG in the Windows user's Pictures/Aeris folder and opens that document in Paint. “Draw a flower line by line” uses the actual Windows mouse. The test on this PC produced 43 strokes, with saved ink checked against expected points. Try a heart, star, circle, house or bouquet. For other subjects the local model can propose bounded geometric shapes. An image passing geometry checks may still look unlike the intended subject. The renderer uses [polar rose curves](https://mathworld.wolfram.com/RoseCurve.html) and a [parametric heart](https://mathworld.wolfram.com/HeartCurve.html).

Use English-language Paint, Brush or Pencil, a visible canvas and a contrasting foreground color. Keep the mouse still while drawing. Esc, pointer movement, loss of focus, a covered canvas or the emergency stop interrupts the operation. Windows may require you to focus Paint. Review partial work before repeating the command. No other application is a valid target. This tool is local only.

## Repeat the checks

From nexora_os run the following commands.

    venv\Scripts\python.exe scripts\check-live.py
    venv\Scripts\python.exe -m pip check
    venv\Scripts\python.exe cloud_smoke.py

Run npm run check and npm run build inside frontend. The live cloud check needs the provisioned host with no active pairing session. Unit tests isolate data paths and simulate owner approval. They do not control the mouse or open the microphone.

The check-live script runs agent, neural, workflow, desktop and workbench checks separately. The added workbench cases cover local-only routing, an isolated Downloads move and undo, project notes, source integrity, file exclusions, appending learning outcomes, multi-source report agents, table validation and triggered output. The workflow integration suite uses a temporary database.

From the repository root, run the following command in PowerShell after building the frontend. It starts a separate transparent test window, waits up to 40 seconds for the selected 3D model to draw, then checks standing, walking, sitting and returning to idle. The test checks that the opaque rendering surface stays outside the visible area and compares the displayed alpha channel and pose heights. For direct validation on Windows, use the live Sit, Walk and Stand controls and check for old silhouettes or a solid background. It disables background automation for that test instance.

    & ".\Launch Aeris.cmd" check

A passing test does not establish universal desktop control. Live verification used Aeris sample media, a separate project folder, dashboard-sized and narrow views and the selected desktop character. Real webcam recognition, physical microphone dictation, destructive operations, changing wireless state, a full production deployment and unattended cross-device administration are outside this check.

### Python verification

Run scripts/setup-python-wasi.py before the live checks to include execution tests. Confirm that test_python_sandbox has no skipped runtime checks. Try the Projects example and check its verification.json against cases.json. Try an independent prompt to count vowels ignoring case. Verify the result with fresh examples such as HELLO (2), rhythm (0) and an empty string (0). Rejected or failed attempts should create no solution folder. Never import generated code in the desktop process.

### Desktop control checks

On an interactive Windows desktop run **venv\Scripts\python.exe -m pytest tests/test_app_controls.py -q** from nexora_os. The integration case opens a temporary native test window, routes requests through the local assistant, substitutes the approval decision and restricts window enumeration to that fixture. It verifies native checkbox state independently and tests duplicate names, hidden controls, owner denial, idempotence and a button revealing a new control. The fixture closes after the test. The other tests check command parsing, Tanglish and rejection from a paired browser.

The Windows controls integration case also tests a two-state AI plan using a deterministic model response. It denies a plan, simulates a concurrent checkbox change during review, then verifies the approved changes and rechecks a repeated request. Separate cases reject malformed, duplicate, conflicting and unavailable model choices. To exercise a live local model, use a test app with a Preview checkbox and Overview and Details tabs. Ask to enable Preview and select Details, then reverse both changes in Tanglish. Compare both states in the application with the assistant's report.

### File management

Run tests/test_live_files.py on Windows. The test cases substitute file selections and approvals, use temporary folders and exercise the real filesystem and local request handler. They check a chain of moves and restorations, missing or changed data, destination conflicts, interruption, backup content, ZIP entry validation and the paired-browser boundary. For manual testing use a disposable local folder with sample text and images. Check that the native prompt shows the selected paths, cancellation leaves the file untouched and only a verified change gets a spoken success summary.


### Interrupted desktop controls

When Windows refuses focus before a named gesture or input changes during label recognition, Aeris can offer Continue for 45 seconds. Say “continue” or choose the first option. This consumes the request, checks the window, process start time and title, and locates the label again. The normal approval and verification rules still apply. Cancel leaves the app untouched. A sent click with an uncertain result is never replayed by this path.

A single navigation or selection shortcut can resume after initial focus denial. Inserted text, clipboard operations, shortcut chains and coordinate-based gestures do not enter this retry path.

Run the Windows integration checks on an idle desktop. They use real input in a disposable fixture window and simulate the owner approval response. The interactive setting permits the fixture to activate itself with a click on its own blank margin after checking for recent input. Keep other apps out of the way. Concurrent input can interrupt the tests.

```powershell
$env:AERIS_INTERACTIVE_FIXTURE = "1"
try {
    venv/Scripts/python.exe -m pytest tests/test_live_pointer.py -q
} finally {
    Remove-Item Env:AERIS_INTERACTIVE_FIXTURE
}
```

The resume case changes the input timestamp seen by the code during recognition. It checks that the fixture received zero clicks, then exactly one after a fresh lookup and approval. The keyboard case simulates a foreground refusal and verifies the selection before and after resuming in a real Windows Edit control.

### Repeat control steps in multiple apps

In Workflows, select New workflow and choose For each app under Run condition. Enter two to four app names separated by commas, then add the controls to use in each one. Review shows all the expanded steps before saving. To use the same syntax in local chat, try the following with apps that have these controls.

```text
Save routine shared layout: For each app Editor, Studio: check Preview then select tab Details
Run routine shared layout
```

The names in this example are illustrative. The apps must expose the requested controls. Each app is reviewed before changes. If multiple windows match, select the intended one. Later steps wait for verification. Cancel stops remaining work and leaves earlier verified changes in place. Loops use the existing maximum of twelve control steps across four apps. Interactive control loops are excluded from background schedules and paired-device execution.

Run scripts/check_workflow_ui.py against the built local dashboard for desktop and narrow screen review, save and edit checks. The native loop case in tests/test_setting_routines.py maps two app names to separate temporary Windows processes and substitutes approval decisions. It reads the actual checkbox and tab states independently in both processes. The loop cases in tests/test_app_continuation.py simulate multiple matching windows, continuation, cancellation and rejected remote requests.

### Resume the last project after restart

Say “Remember for this project: Fix the report then review formatting” and select a source folder. “Continue my previous project” or “Mira, last project continue pannu” reloads the most recent explicit checkpoint. “Resume my project” still prompts for a folder. The last-project shortcut follows saves, not reads. “Forget last project shortcut” removes the automatic link while keeping manually accessible notes.

The local comparison reports added, missing and modified source files, plus parsing problems in changed Python files up to 512,000 bytes. Inspect last project performs the broader static project inventory. These checks do not execute project code, resume programs or interpret saved notes as commands. New checkpoints protect notes, paths and source hash lists with Windows user encryption. Database identifiers, folder digests and timestamps are visible. Older records retain their original storage format. Project responses stay private and silent.

Run tests/test_recent_project.py and scripts/check_document_library.py --project on Windows. The UI check uses a temporary folder and replaces the native folder picker on first save. It starts a fresh local process for the Tanglish follow-up and checks file changes, syntax diagnostics, inspection, private history and unlinking.

### Test or repair a remembered project

After saving or resuming a checkpoint, use Run project tests or Test and repair a copy. Local commands include “Test my previous project”, “Run my last project and fix the bugs”, and “Last project test panni fix pannu”. The stored note is never interpreted as a command. The Windows approval describes the resolved folder, source change count and test package coverage. Replacing the folder or changing the reviewed sources during approval stops the run.

This uses the existing Python WASI and JS/TS QuickJS runners on copies of supported source files. Limits include 120 source files, 128 KiB each, 1 MiB total and 12 test packages. The runners do not invoke a repository's arbitrary install or build scripts. Repair may use local AI. Test reports, diffs and successful repairs are ordinary local files under Aeris Projects and can contain source details. The encrypted checkpoint receipt records the result, package layout and report digest. On resume the app checks the report, the tested source hashes and any repaired copy. A passing copy does not imply that the original passed.

Use scripts/check_document_library.py --project to exercise the desktop UI in two isolated processes. The initial folder picker and Windows consent are simulated for the fixture only. Tests execute in the real runner. The test introduces a missing colon, observes the resulting SyntaxError, requests repair in the UI and checks the original, repaired source, fresh test result and subsequent checkpoint.

### Review and restore a linked project repair

On the local dashboard, use Review last repair after repairing a copy or resuming the same unchanged project. The preview compares the verified source bytes with the tested copy and shows escaped lines. Apply last repair groups short diffs into Windows approval pages. Every page requires approval before the first write. Aeris checks target bytes before each replacement and compares the final supported source hashes and package layout to the tested copy. The same approval includes a fresh sandbox test run from the updated source files. The runner must discover and pass the same tests, including type checks for TypeScript. Aeris checks sources again after the run, records the result in the encrypted checkpoint receipt, and offers Undo last repair when resuming the matching updated project. A failed or incomplete rerun triggers rollback.

Undo last repair asks for approval and restores the original bytes only if the target still matches the applied version. Windows user encryption protects one undo point per project in the local database. A new approved apply replaces that point before the file write. Removing the recent project shortcut leaves the stored backup and notes in place. Supported non-test sources may span multiple packages. Each file diff must fit one approval page. Review oversized changes manually in the saved copy.

A batch replaces one file at a time. On a handled failure Aeris tries to reverse completed writes in reverse order, checks for intervening edits and reports any unresolved paths. If Windows exits mid-batch, issue Undo last repair after restarting. Aeris skips files already in their original state and refuses a restore when a target matches neither version.

The --project browser check exercises review after resume, apply and undo across two packages on a disposable fixture. It simulates approval and checks the on-disk bytes after each click.

### Speech recognition and command execution

The Windows listen route uses local multilingual Whisper for English, automatic language selection and Tanglish when the model is installed. Windows recognition remains available for English or automatic listening when Whisper is missing. Paired-device dictation uses its own PCM samples. A spoken review can display the local repair preview. Apply, undo and execution of project tests still require confirmation.

Run scripts/check_command_audio.py with the local speech models installed. The task check sends synthesized audio blocks through the Windows listen handler using a simulated input stream. It saves and retrieves a task using real turn handlers and checks a disposable SQLite database. The remaining checks compare recognized speech with planned actions without launching apps. The Tamil examples use a fixed synthesis seed and the paired-device PCM decoder. Other pronunciations and background noise can produce different results. Use --task to run just the task check.

After a frontend build, scripts/check_dashboard_voice.py loads the built assets in isolated Edge and supplies simulated transcripts and turn responses. scripts/check_mobile_voice.py exercises the companion with a fake audio device and simulated services. These browser checks cover Tamil wake boundaries, follow-ups and stopping. They do not establish microphone accuracy, real device pairing or cloud availability.

### Streaming desktop speech detection and hands-free limits

The Windows microphone path uses two 85 Hz high-pass stages followed by the Silero v6 ONNX model bundled with faster-whisper 1.2.1. Each recording has its own frame context and recurrent state. A rolling 960 ms buffer preserves the start of speech. A tentative onset can extend the standby deadline once. Confirmed speech gets about 12 seconds including an approximately 900 ms pause to finish. An interruption can run for about 8 seconds after onset and ends after about 384 ms of silence. Capture discards unfinished clips, overflows and disconnected requests. This does not identify the speaker.

Exercise tests/test_speech_gate.py and scripts/check_command_audio.py --task --noise for quiet and late synthetic speech, 50 Hz interference, pauses, and task recall. scripts/check_interrupt_audio.py now includes the streaming detector. scripts/check_mobile_voice.py checks quiet tones over hum and confirms a 12-second hands-free cutoff sends no transcription request. Mobile capture uses browser filtering and a volume threshold. Manual dictation still lets the user review the text. Real room noise, actual phones and microphone hardware require separate checks.

### Switching between speech and typing

Desktop standby owns the microphone independently of desktop commands. The message box and choice buttons stay available. Typing, picking a skill or opening the workflow editor suspends standby capture. Clearing the draft or closing the picker resumes listening if Talk is enabled. A busy microphone triggers a retry. The local listen endpoint requires the dashboard header. Manual dictation remains a separate foreground request.

Mobile hands-free listening yields to typing, stops the stream and discards any late transcription. An already uploaded clip cannot be recalled. Clearing the draft permits listening again. The companion keeps the one-use Windows Chrome profile reference in page memory and submits it only with the next PC turn. Numbered profile buttons and spoken choices use the same reference. A registered phone can launch supported apps, including a selected Chrome profile, without another Windows prompt. Temporary pairing still prompts for launches. A choice expires and cannot be reused.

Run scripts/check_dashboard_voice.py against the built desktop assets for microphone contention, stale transcription, skill search and typed submission. Run scripts/check_mobile_voice.py for spoken and tapped profile answers, draft preemption, resumption and recording cutoff. That script calls the registered-device turn handler with simulated profiles, approval, launch and transcripts. It exercises a phone-sized Edge window without starting Chrome or contacting a live Cloudflare deployment.

### Voice priority and registered devices

While Talk is playing, address Mira or Kai with a short question such as "Mira, what is a profile?" Supported question openings include what, when, why, where and how. The desktop reuses decoded audio with a short rewind after answering. Mobile voice calls use browser echo cancellation and a rolling microphone buffer to detect an interruption. A paired phone outside a call requires an assistant name during playback. The adjustable Voice volume setting affects Aeris playback only. The audio pipeline measures the decoded clip, adjusts gain and applies a compressor. Device output level and acoustic echo depend on the hardware.

Temporary pairings still prompt for PC actions. Stored registrations allow fixed application launches, including a Chrome profile selection, media controls, system health and creating notes, tasks and reminders. A mixed request requiring review keeps the confirmation. Privacy-sensitive reads, screen control and destructive or administrative operations retain their own controls.

### Document scanner

Use Scan in the desktop composer or Assistant > Scan & edit on mobile. Import a JPEG, PNG or WebP, use Camera then Capture page, or type. Rotate or remove pages before reading text. English and Tamil recognition assets load from the same host and run locally. OCR appends to existing text. Check its accuracy. Word and PowerPoint contain editable text, PDF contains rendered text, and Scan PDF preserves page photos. These are new exports. Existing Office or PDF files cannot yet be imported for layout-preserving edits. Limit of eight pages, 16 MB per image and 30,000 characters of text. Close discards the working copy.

The frontend production build and companion build package the scanner. Run scripts/check_scan_ui.py for local browser testing of both layouts with a synthetic camera and a generated English page, including the combined Tamil and English reader on mobile. It reads the exported Office XML, PDF page images and plain text. scripts/check_scan_windows.py verifies embedded Qt file saving with a substituted destination. No physical camera or external upload is needed.

### Editing local files

Use Open file inside Scan & edit for DOCX, PPTX, PDF or UTF-8 TXT up to 16 MB and 30,000 characters. PDF import supports eight pages. Read text adds OCR to existing text. PDF saves a new rendering of edited text, while Scan PDF renders the images, including rotations and page removals.

Word body and slide paragraphs appear one per line. Keep each paragraph on its own line and export in the source format to reuse the Office layout. Changing line count prompts before a fresh text-only export. Unedited parts including metadata, links and embedded files stay in the layout copy. Use trusted source documents. Check line wrapping and formatting in Office. Run scripts/check_scan_ui.py to test file imports, unchanged parts, failed imports and searchable PDF conversion.

### Windows voice latency and recovery

Run `venv/Scripts/python.exe scripts/optimize_voice.py` from nexora_os with onnx 1.17.0 available in the build environment. This is optional. It keeps the original Kokoro model, checks the source fingerprint and accumulator ranges, then compares four original and candidate waveforms. Only an exact match with a faster median is installed. The generated model stays under models/speech. Remove the optional kokoro-v1.0.cpu.onnx and restart to revert. An explicit ONNX_PROVIDER setting also selects the original provider path.

For local recognition, Windows uses an isolated Whisper process when the CUDA libraries supplied with PyTorch and at least 2200 MiB of free GPU memory are available. AERIS_ASR_DEVICE=cpu selects CPU before startup. The child accepts only local mono audio through a pipe, reuses the multilingual model, and exits after 90 seconds without work. Cold starts take longer than subsequent turns. Transcription falls back to CPU after errors or timeouts. Mobile PC routing shares this service. Cloud-only calls use the cloud provider.

Run scripts/check_command_audio.py --noise and scripts/check_interrupt_audio.py using the project interpreter. These feed synthetic audio and exercise English, Tamil, task follow-up, noise and stopping. Run scripts/check_reply_audio.py with the local host running to verify nonzero decoded audio, replay and mute. The tests do not verify acoustic echo, physical speakers or a particular person's pronunciation.

### See one Windows window on your phone

Open Devices > Screen > Request window on the paired phone. On the PC, right-click the Aeris notification-area icon and match the six digits beside Share a window to your phone. Choose a non-sensitive window, read the confirmation and bring the chosen window to the front. Only approve a code you requested yourself. Changes inside the same window, including typed text, can be visible to the recipient. Images pass through the Cloudflare relay. There is no remote pointer, keyboard or audio in this view.

The red Stop sharing button on Windows and Stop viewing on the phone end the share. Keep the phone page visible. Switching focus on Windows pauses capture. Minimizing, closing or renaming the window ends sharing on the next poll. Blank or protected surfaces may appear paused. This is a sequence of JPEG previews at roughly one per second. Approval expires after five minutes, unanswered requests after 90 seconds and inactive connections after 12 seconds. The local indicator must be refreshed by the Windows UI at least every two seconds. A stop cannot recall frames already sent.

Run tests/test_window_share.py, scripts/check_window_consent.py, scripts/check_window_share.py and the cloud report-relay test. The mobile integration test captures only a synthetic foreground fixture and uses an isolated browser. It requires an idle interactive Windows desktop. The consent test runs offscreen. For live acceptance verify that an unpaired request returns 401, then use a real paired phone and a non-sensitive test window to check focus changes, image clearing, stop and expiration.
