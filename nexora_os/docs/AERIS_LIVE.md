# Aeris Live

Open **Aeris** from Start, the Windows Desktop, or **Aeris.exe** in the project folder. Keep the executable beside nexora_os. It uses the installed Python environment, local models and compiled web assets. Close the Qt window to keep the app in the notification area. Click the icon to restore it or right-click for pairing, cloud, startup and quit controls. Start with Windows is optional and starts in the tray. Rebuild the launcher with scripts/build-windows.ps1.

Aeris runs the dashboard on loopback port 8000 or reuses this project's existing dashboard. Quit both and reopen Aeris to pick up updated Python code in that case. Independently launched dashboards and 3D companions stay open after exiting the tray app.

For the standalone floating avatar open **Launch Aeris.cmd** in the project folder. For the browser dashboard run & ".\Launch Aeris.cmd" dashboard from PowerShell and choose **Aeris Live** under Workspace or open http://127.0.0.1:8000/presence. Restart the existing launcher first if it was already running.

Live uses installed Ollama models on this PC with a second local model as fallback. No paid AI API key is required. The existing dashboard can load web fonts. The web search skill sends your approved query to DuckDuckGo. Other dashboard pages have separate provider and permission settings.

See [the verification matrix](LIVE_ACCEPTANCE.md) for tested capabilities, known limits and Paint controls. For the paired mobile page see [Cloudflare pairing](cloud-usage-guide.md).

## Desktop and voice

Open Launch Aeris.cmd panel for a resizable, always-on-top desktop window independent of Chrome. Minimize it with the title bar. Closing it ends its local service. Ollama needs to be running for chat and plan drafts. The existing dashboard needs a launcher restart to load backend updates.

Select **Kai** or **Mira** above the avatar to switch both appearance and voice. The desktop saves the selection in ~/.aeris-avatar and browsers keep their own preferences. The character uses automatic motion. Use the panel button to hide chat. The voice menu adjusts pace and voice blend. Auto uses words and punctuation to choose delivery. Mouth movement follows audio energy.

The installed neural model and voice bank are local files in nexora_os/models/speech. For another installation, use requirements-desktop.txt and the [Kokoro ONNX model files](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0), kokoro-v1.0.int8.onnx and voices-v1.0.bin. These large files are excluded from Git. For optional exact-phrase recordings you own or have permission to use, put a WAV and a phrases.json file in models/speech/recordings/man or models/speech/recordings/woman under nexora_os. An example mapping is {"Hello!":"hello.wav"}. Matching is case-sensitive per spoken chunk. Remote requests always use synthesis.

## Auto mode

Auto starts enabled in the Windows companion. Open Launch Aeris.cmd to see movement. The companion chooses short walks near a screen edge, sits, rests and stops moving automatically when you hover. Manual pose changes or dragging override its automatic movement for 90 seconds. The conversation panel keeps its layout and can still speak check-ins.

Every few seconds while visible, Auto checks the foreground program category, Windows idle duration, full-screen status, battery, open task count and due reminder IDs. It uses local rules, with no screenshots or keystroke logging. No task or reminder text is read aloud automatically. It gives an initial check-in, announces new due reminders, warns when an unplugged battery reaches 15% or less, and suggests a break after 25 minutes of active work in recognized work apps. It defers check-ins during conversation, inactivity and recognized meetings or full-screen applications. Detection is approximate.

Use Auto in the top toolbar to pause or resume. The preference persists in ~/.aeris-auto. In Talk mode you can also say “pause auto” or “resume auto”. Auto does not start camera or microphone capture, send messages, open programs, change files, or move other windows. Direct requests and their approval rules continue to work while Auto is paused.

## Floating desktop companion

Open **Launch Aeris.cmd** for the transparent companion or choose **Float** in the desktop window. Click the name to switch between Kai and the original white-shirt Mira. Use the speech bubble to return to the panel and the microphone for conversation. Drag the body or the move handle to reposition Aeris. The top controls appear on hover.

- **Walk**, **Sit** and **Stand** change the pose. While walking, Aeris turns around at the sides of the current monitor. Say “Walk around”, “Sit down”, “Stand up” or “Open chat” in Talk mode. Walking continues until you stop it, drag the character or return to the panel.
- **Current app** identifies the foreground application, or the first eligible app behind Aeris when Aeris has focus. This check reads the program name on demand. It does not use screenshots.
- Say “Minimize window”, “Maximize window”, “Snap window left”, “Snap window right” or “Restore window”. These local actions skip additional approval. Restore prioritizes the last window Aeris minimized. Some apps restrict window management.
- “Summarize this window” asks before reading visible Windows accessibility labels from one app. The local model receives the labels as untrusted text. This feature skips password fields, does not take screenshots and cannot read every app or canvas. The summary can be incomplete. It never executes instructions found in app content.

Desktop motion and window actions belong to the native Windows launchers. The browser dashboard and paired devices cannot move host windows with these commands.

## Camera and conversation

Both controls start off. **Camera** requests webcam access and shows a preview. Four times a second at most, a small grayscale frame goes to the local loopback service. YuNet locates the largest face and the avatar follows its position. No identity or emotion detection is performed. Frames are not stored or sent to the language model. After a stable detection the assistant can greet you once and offer a briefing. Turn off the camera with Stop camera. Hiding the page ends capture.

**Talk** starts local Windows speech recognition in turns. The assistant asks a question, waits for your answer and pauses recognition while speaking. Say “stop listening” or click End talk. Two silent attempts pause conversation. Background speech may trigger simple commands. Use the separate microphone button for one-shot dictation with transcript review.

When Aeris offers help, answer yes or no or choose a button. Direct local requests for allowed app launches, media controls, a briefing, read-only PC and firewall status, adding notes, tasks and reminders, or listing and searching those items run without an extra approval dialog. A list containing a more sensitive step still requires Windows approval for the list. File actions, web searches, text insertion, completing items and remote actions require approval. Camera and microphone controls are unavailable to paired browsers.

## Studio

Select Studio from the skills menu in the host window. Send commands individually and confirm the exact operation in Windows.

- “Open file” opens a file picker for supported documents and media.
- “Type in Notepad: Meeting notes” gives you four seconds after Yes to focus a Notepad document. Put the caret where text belongs and leave no text selected. Direct insertion uses a standard Windows edit control. Other apps and incompatible Notepad versions may decline insertion.
- “Trim video from 5 seconds for 15 seconds muted” opens a video picker and exports a new MP4 beside the original. Omit muted to keep audio. The maximum clip duration is 600 seconds.

## Avatar credits

The male Ready Player Me QuickStart preview comes from [RPM Unity SDK Core](https://github.com/readyplayerme/rpm-unity-sdk-core/tree/main/Samples~/QuickStart/PreviewAvatar). See ReadyPlayerMe-LICENSE.md. Mira uses the original [pixiv VRM sample](https://github.com/pixiv/three-vrm/blob/dev/packages/three-vrm/examples/models/VRM1_Constraint_Twist_Sample.vrm), © 2022 pixiv Inc., subject to the embedded VRM 1.0 license. The local face detector is [YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet), see YuNet-LICENSE.txt.

## Try it

- Ask “Help me plan a weekend project” and follow up with “Make it fit into two hours.” The last ten conversational messages travel with each turn. The model can make mistakes.
- Select **Dictate locally**, speak once, review the transcript and press **Send**. Windows needs a microphone and an installed speech recognition language. Spoken replies use local English and Tamil neural models. Dictation only runs on the host.
- Use **Attach text** to ask about a text, Markdown, JSON or CSV file up to 6,000 characters. Attachments are sent to the host for that turn. Commands are disabled for that turn.
- Type “I want a text editor and calculator open” and choose **Draft plan**. Edit the suggested command, then send. A draft alone has no effect. If the model misses your intent, select an example from the skills menu.
- Send “Add task prepare slides then remind me in 20 minutes to review slides”. These two simple local steps run immediately. Up to five supported steps can be combined. Earlier actions can remain in effect if a later step fails.
- Use “Daily briefing”, “List tasks”, “Complete task 1”, “List reminders” or “Dismiss reminder 2”. Reminders appear on the local Live page during polling, normally every 15 seconds. Keep it open. Overdue items return when you reopen it.
- Try “Remember the workshop is on Thursday”, then “Search notes for workshop”. Stored notes are retrieved explicitly. Clearing the session clears chat and the pairing key from this page. It leaves notes, tasks and reminders in nexora_os/databases/aeris_live.db, a local unencrypted SQLite database. Avoid storing secrets.

## Capability map

| Assistant function | Available here | Boundary |
| --- | --- | --- |
| Conversation and analysis | Voice, follow-ups, document questions, brainstorming and plan drafts | Small local model, no guarantee of factual accuracy |
| Embodied interface | Two animated 3D people, gaze, blinking, listening posture, speaking gestures | Visual representation only |
| Personal organization | Tasks, reminders, notes and briefings | No automatic cloud calendar sync |
| Monitoring | CPU, RAM, free disk, battery if available, firewall profiles | Read-only snapshots |
| Desktop | Calculator, Paint, Notepad, Task Manager, File Explorer, volume and media keys | Windows receives the request. App launch does not verify window focus |
| Research | Search the web or locate filenames in the top level of Desktop, Documents and Downloads | Search opens a browser. No automatic extraction |
| Other devices | Private browser chat, request PC actions, share replies when supported | No remote OS installation, device takeover or automatic discovery |
| Perception and workflows | Existing Vision, Applications and Workflows pages remain separate | Live does not continuously watch the screen, microphone or webcam |
| Communications and physical systems | Draft messages and discuss designs | Sending, home appliances, robotics and wearables need specific integrations. No medical monitoring or autonomous physical control |

The comparison uses broad examples from [Sideshow's overview of the suit assistants](https://www.sideshow.com/blog/iron-man-suit-ai-mcu). Fictional abilities are outside the scope of a general-purpose PC.

## Private companion

1. Start Aeris on the host. In a second terminal run the following from the project root.

       .\nexora_os\venv\Scripts\python.exe .\nexora_os\companion_bridge.py

2. For a same-PC check open http://127.0.0.1:8765 and enter the temporary key printed in that terminal.
3. On a trusted second device with existing authorized SSH access to this PC, forward only the companion port. Replace USER and HOST with your own account and private host address.

       ssh -N -L 127.0.0.1:8765:127.0.0.1:8765 USER@HOST

4. Open http://127.0.0.1:8765 on that device and enter the key. A mobile SSH app with local forwarding can use the same mapping. If no private tunnel is configured, the bridge remains local.
5. The key is shared by holders for one hour. Keep it private. Anyone with the key and access to this port can chat and request actions. The PC owner must approve each action list before results return to the requester. Decline unexpected prompts. Press Ctrl+C in the bridge terminal to stop access.

The bridge does not expose the host microphone, dashboard or general automation API. Do not forward port 8000 or 11434. No public listener, SSH service, router change or firewall exception is installed. The Security page's emergency stop blocks new Live turns and is checked before each action. It cannot undo completed work. Approval outcomes are logged under nexora_os/data/security_audit.jsonl.


## Automatic behavior and controls

Auto is enabled by default in the native companion. It uses idle time, foreground application category, battery level and local task and reminder counts to choose short prompts or move the avatar. The app can rest or take a short walk. Say "pause auto" or use Auto to pause it. It does not grant itself permissions. Talk and Camera require opting in.

Use Style for English, Tanglish or Auto and professional or friendly responses. The tone follows language cues and work topics. There is no inference of a person's inner emotional state. Say "Mira, calculator open pannunga" or "G, Chrome open pannu". English dictation uses Windows. Auto and Tanglish can use local [faster-whisper-small](https://huggingface.co/Systran/faster-whisper-small) files in models/speech/whisper-small. Use config.json, tokenizer.json, vocabulary.txt and model.bin. Auto falls back to Windows if the model is absent. Tanglish dictation uses Whisper in Tamil mode. It can mishear English words and names.

Camera uses the local [MediaPipe face model](https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task), [gesture model](https://storage.googleapis.com/mediapipe-models/gesture_recognizer/gesture_recognizer/float16/1/gesture_recognizer.task) and [OpenCV SFace](https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface). Select Match my face this session while facing the camera alone. This is approximate similarity only. Closing the camera clears the temporary profile. Hold one gesture steady with one face visible. Victory walks, a fist sits, thumbs-up stands and an open palm quiets speech. Gesture movement is available while floating.

## Examples

- Draw a flower line by line. Use Esc or move the mouse to stop drawing. This command controls the pointer in a fresh Paint document. For a color image without pointer control use Draw a flower.
- Create a website for Robotics. The static starter is tested on a temporary localhost server.
- Create a Python marks calculator. Aeris runs a known program and checks its output.
- Show my projects. Successful projects are recorded in local notes.
- **Compare SQLite, MySQL and PostgreSQL** retrieves up to three English Wikipedia article summaries and saves a local comparison with links. Generated comparisons require fact checking. **Show research history** lists references.
- Research robotics. Review the cited result and use the displayed Learn command to save it.
- Create agent Morning for tasks and reminders. Run agent Morning. Update agent Morning for tasks and health. Rollback agent Morning.
- Install diagnostics plugin. Run diagnostics plugin. Remove diagnostics plugin. This controls the bundled MCP memory tool.

Desktop dependencies are listed in requirements-desktop.txt. The native app uses a per-session request header. Its temporary localhost URL is private to the embedded web view.


## Video

Use the paperclip to select a local MP4 and send an instruction, or select Video from the skills list. The file picker can read directly from disk. Attachments up to 1 GiB stream to temporary storage on the host only. Choose a video between one second and one hour, up to 4K. Local speech and vision require requirements-vision.txt, requirements-desktop.txt, the local Whisper files and the cached Florence model. The tool reports when either model is unavailable.

- Analyze my video writes a JSON report with sampled content and transcript.
- Edit my video with cinematic effects adjusts color and fades, levels the audio and exports a separate MP4. Recognized speech also produces an SRT subtitle track unless you specify no captions.
- Create a 30 second highlight reel about a particular subject ranks scenes using the topic, speech, audio, motion and contrast. The duration is a target. Cuts may split a spoken sentence.
- Other options include natural, vibrant, monochrome, full length and without audio.

The analysis uses two frame samples per second, with semantic descriptions for up to 16 samples. Model descriptions and transcripts can be wrong. Exports are decoded and checked for expected duration and audio. The source stays untouched. Attachments save to Videos/Aeris under the user profile. The picker saves beside the original.

## Windows apps and wireless devices

Use List installed apps, Find app Paint, List running apps, Switch to Chrome, Minimize Notepad, Restore Notepad and Close Notepad. Windows can block focus or leave a save prompt open. Aeris stops when it cannot verify a change. Opening an unfamiliar installed app requires an exact match and confirmation.

Check Wi-Fi and Bluetooth status reads radio power states. List paired Bluetooth devices reads names on the host. Turn Wi-Fi off and Turn Bluetooth on need approval and Windows device permission. They can disconnect a keyboard, mouse or network. Use Open Wi-Fi settings or Open Bluetooth settings for credentials and pairing. Paired devices do not automatically authorize remote control.

## Reusable routines and triggers

Try “When I say work mode, open Notepad then list tasks then remind me in 25 minutes to take a break”. Review the definition once. Say “Run routine work mode” or “Work mode” to replay it. List routines shows stored instructions. Remove routine work mode deletes that definition after confirmation. Actions are validated again at run time.

The Windows tray app and 3D companion check approved rules while Auto is enabled. Either can run on its own. Closing the main window leaves the tray running. Rules persist locally across restarts. Existing Downloads entries form the initial baseline.

Right-click the tray icon for **Automation history** or **Pause background automations**. The pause setting applies to both workers. Scheduled reminders are independent and show a Windows alert without the reminder text. Open Aeris to see or dismiss them. The emergency stop blocks new automation work and alerts.

Only one worker can claim a run at a time. After an unexpected exit, check the Reports folder before retrying interrupted work. Disabling a rule cancels unfinished entries and retains the run history.

- Monitor my Downloads folder sends a local notification for each new completed file.
- Summarize new PDF downloads saves key excerpts with page references from at most 12 sampled pages and 6,000 characters. Scans, encrypted PDFs and files over 30 MiB are unsupported.
- Generate a weekly system report records current measurements once per calendar week. Reports are saved under Aeris Projects/Reports.
- List automations shows current rules. Stop PDF automation, Stop downloads monitor and Stop weekly report disable individual rules.

## Workbench and projects

Choose **Workbench** in the skills menu, or use the same phrases with Mira or Kai. File tools use a Windows picker. Approval for a screen reading covers one capture of the primary display. Treat transcriptions, estimated captions and OCR as suggestions. Automated speech is suppressed for these private results.

- **Why is my laptop slow?** Samples resources for about a second and lists the largest process groups. Also try **List Windows services** and **Check whether my backend is running**. The latter checks Aeris Live, the local dashboard on port 8000 and Ollama on port 11434.
- **Analyze this Excel file and create a report** reads CSV, TSV, JSON records or the first sheet of XLSX using cached values. Use unique headings and up to 10,000 data rows and 64 columns. It saves a new local HTML report with missing data, duplicates, ranges, means, medians and possible outliers. **Compare two documents** works with TXT, Markdown and DOCX.
- **Explain this research paper** extracts page-referenced excerpts from a text PDF. **Transcribe this recording** samples up to 30 minutes. **Read the text in this image** runs local captioning and OCR. Reports are saved in Aeris Projects/Reports.
- **Preview Downloads organization** lists up to ten eligible files. **Organize my Downloads folder** shows the exact moves for approval. **Undo Downloads organization** restores unchanged files from the last batch where their original paths are free. The tool skips hidden and recently modified files, unsupported types, links and collisions.
- **Inspect my project** lists recognized manifests and Python import and parsing issues. **Back up my project files** saves a local ZIP and checks each archived file against its hash. This source-only archive excludes dependencies, hidden files, databases and media. It is unencrypted and code may contain private details.
- **Remember for this project: finish the settings page** saves a local note and source file hashes for the selected folder. **Resume my project** compares the folder to its last checkpoint. It shows changes and notes without modifying code.
- **Build a complete website for a ceramics studio** uses a local model to write copy for a single-page responsive site. Review the result before publishing. **Build a student management system** and **Create a book tracker with author, genre, shelf** generate standalone local apps using trusted templates. Open Start.cmd inside the generated directory. The app stores records locally in unencrypted SQLite. It is intended for a single local user. Run verify.py to check the application using temporary data.

## Workflows and learning

Under **Routines**, select **Build workflow** to order up to five supported actions. Select **Review in chat**, then send to save. Run by name. **Create agent Engineer for performance and services and windows** combines read-only tools. Use **List agents** to inspect the saved versions.

**Analyze new spreadsheets** and **Generate a daily performance report** opt into ongoing local rules while Auto runs. Daily jobs use the first eligible check of each day. Existing downloads become a baseline. **Show automation history** lists recent results. **Retry failed automations** queues failed or interrupted events for active rules. The original file must still be available for file triggers. **Stop tables automation** and **Stop daily report** disable their respective rules.

**Find related notes about travel** ranks the latest 64 notes with the local embedding model. It falls back to exact matches when unavailable. **Benchmark my available models** uses three fixed questions each for general responses, coding and quick commands. **Show model benchmarks** displays the results. **Apply model recommendations** requires approval and only uses models passing every check for that role. **Rollback model selection** restores the previous selection.

**Enable action learning** opts into recording supported local tool categories and observed outcomes. The desktop recorder excludes command text and file contents. **Disable action learning** stops new records. **Show learning status** reports progress. **Train local candidates** requires approval and at least 100 verified examples across 20 distinct goals. These models remain advisory. They cannot activate themselves or change permissions.

**Circuit lab** runs small educational state-vector simulations locally. Try **Simulate a Bell pair** or **Simulate circuit H0 CX01 Z1**. Gates H, X, Z and CX support up to three qubits and sixteen operations. This optional simulator is independent of the chat model.

## Speaking and listening

Choose Style → Tanglish and Auto expression, or say “Speak Thanglish”. Mira and Kai each have a Tamil and English voice. For example, say “Vanakkam”, “Naan romba tired”, or “Enakku nalaiku exam, onnum padikala”. A short answer to the exam question continues the previous topic. Speech can use a shorter version of technical output. Code, paths, slashes and separators remain visible. Replay uses the sentence plan. Stop interrupts playback. A manually selected expression overrides the automatic delivery.

English uses Kokoro. The Tamil adapter uses [Indic Tiny TTS Tamil by Sulabh Katiyar](https://huggingface.co/sulabhkatiyar/indic-tiny-tts-tamil), including the supplied transliteration lexicon and unmodified ONNX model files, under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Aeris adds spoken Tamil mappings, pronunciation fallback, context-driven tone selection, pauses, gain and pitch shaping. Run venv\Scripts\python.exe scripts\setup-tamil-voice.py inside nexora_os to restore the Tamil model files from the pinned revision. The model and license live in models/speech/indic-tamil. No user audio is needed to synthesize these samples.

[Listen to Mira greeting you](voice-samples/Mira-welcome.wav) · [Mira responding to good news](voice-samples/Mira-happy.wav) · [Kai offering support](voice-samples/Kai-calm.wav)

### Generate and test a Python function

Choose Projects or type **Write a Python function to sum even numbers in a list | tests: [[[1,2,4],6],[[],0],[[-2,3],-2]]**. Approve the local project once. Each JSON pair contains a single argument and its expected result. Without tests Aeris asks the local model for examples before generating code. Those examples can be wrong. Use your own for important requirements.

Aeris tries up to three implementations of solve(value). It checks each example in a fresh CPython WebAssembly guest, with read-only Python libraries, no desktop folders or inherited environment, and limits on instructions, memory, output and time. The host compares the returned JSON against the examples. Only a passing attempt gets a new folder under Aeris Projects with solution.py, cases.json, verification.json and README.txt. Passing examples do not establish general correctness or safety outside the guest. Inspect the code before reuse.

For a fresh installation, install requirements-desktop.txt in the desktop environment and run **venv\Scripts\python.exe scripts\setup-python-wasi.py** from nexora_os. The setup checks the pinned archive digest before installing [CPython for WASI](https://github.com/brettcannon/cpython-wasi-build/releases/tag/v3.15.3) and its license. Generation uses local Ollama.

### Test and repair an existing Python function

Choose **Debug my Python function** and select a folder containing UTF-8 files named solution.py and cases.json. Supply one pure solve(value) function up to 4,000 characters and one to eight input and expected-output pairs. For example, a function that squares its argument can use [[3,9],[0,0],[-4,16]].

Aeris checks the original first. If every example passes, it leaves the project alone. When it finds a failure it can propose up to three repairs, tested against those same examples. Review the separate output folder under Aeris Projects. The changes.diff file includes lines from your original code, and verification.json includes test values. Keep the folder private. No repair is applied to the original automatically.

### Run tests across Python files

Choose **Test my Python project** for a report or **Debug my Python project** to attempt a local repair. Pick a project folder after approving the request. **Open VS Code and fix my Python repository** also opens the first repaired module when a copy passes.

Aeris looks for tests.py, test_*.py and *_test.py. It supports synchronous unittest.TestCase methods and standalone test_ functions without arguments. The guest can import from the project root, src and tests. Third-party packages, pytest fixtures, external services and non-Python assets are unavailable. Choose a small self-contained project with 1 to 100 tests and up to 120 UTF-8 Python files. The limits are 128 KiB per file and 1 MiB overall. Hidden files, build folders, virtual environments and sensitive filenames are excluded. Check the file list and discovered test names in verification.json to see the exact scope of a run.

The project and tests run on a temporary read-only copy inside CPython WebAssembly. The local repair model sees a function reached by a failed test, a test excerpt when available and the failure message. It has up to three attempts. Aeris rejects signature changes and keeps an attempt only if it increases the passing test set without losing existing passes. A skip, missing test, incomplete run or remaining failure prevents publishing the repair. Collection and import errors can prevent even the initial run.

A successful repair creates a Python source copy under **Aeris Projects**, alongside changes.diff and verification.json. Review the changes before applying them. The original files stay untouched. Test results apply only to the discovered cases. The report can include private filenames, exception messages and hashes. Keep it local.

### Build locally and open an editor

- **Open VS Code and create a Python program that calculates student marks** runs the local calculator checks and opens marks.py.
- **Open Antigravity and build a student management system** creates and tests a local records app and opens app.py.
- **Open VS Code and debug my Python function** opens the separate copy if a repair passes.

These local commands use the selected editor profile. They do not submit a chat prompt. Aeris checks the editor executable and looks for a new window whose title contains the generated project and file names. Customized title bars can prevent verification. If the app is missing or verification fails, the local build remains available at the reported path. To request an editor agent explicitly, use **Ask VS Code to build a portfolio** and review the handoff before sending it.

### Operate visible controls inside a Windows app

Start with **List controls in Notepad** or **Notepad la controls kaatu**. Aeris shows the enabled controls Windows exposes, excluding password fields and the contents of document editors. Labels may contain personal details such as filenames. The result stays in the local conversation and is silent. You need one visible matching window. Use the exact label shown in the list.

- **Check Preview in Editor** sets a checkbox and checks the result. Repeating the command leaves the checkbox checked.
- **Uncheck Preview in Editor** clears it. **Editor la Preview check pannunga** is a Tanglish example.
- **Select tab Home in Word** asks Windows to select an accessible tab.
- **Expand View in Explorer** and **Collapse View in Explorer** require an accessible expandable control.
- **Click Apply preview in Editor and verify Done appears** requires a newly visible enabled control called Done. A plain click without an expected result is reported as unverified.

These examples depend on the controls and language of the open app. An app can expose only part of its interface. Results are limited to 100 enabled labels. The helper checks the named process and window and uses Windows UI Automation without sending global shortcuts. A direct local request such as **Open Calculator and list controls** can list labels without an approval dialog. Control changes require local review. Paired browsers cannot use these workflows.

### Working across apps

- **Open Calculator and list controls then open Paint and list controls** shows the available controls separately. Use up to four app instructions and twelve steps. If a check fails, Aeris stops. Earlier changes remain in place.
- **Use Paint to select option Brushes** requests a choice and checks the selected state. Exact labels depend on the current app version and language.
- **Copy field Project name from Editor to field Title in Studio** is a template. Replace the app and field names with the ones shown on your PC. Review the source and the exact text before copying. This supports short single-line text. It leaves the clipboard and existing destination text alone. The destination app may sync its data.

### Checking a window visually

Try **Open Paint and verify Brushes is visible**. Keep the window in front, fully on screen and uncovered. Windows text recognition checks the window locally. When the app returns a blank image, Aeris can read its visible content area. The worker keeps images in memory and discards them on exit.

For **Use Editor to click Show Results and verify Results Ready appears**, replace both phrases with exact labels. If Windows exposes no matching button, Aeris asks separately before using the window image. Only approve when you know what the text refers to. An exact text match alone cannot establish what a button does. Aeris checks for one stable match before sending a click and looks for newly displayed text afterward. If the result is unverified, check the app before retrying. Icon-only controls, moving content, text recognition errors and apps that ignore targeted mouse messages can prevent verification.

### Ask for several settings in one open app

Try **In Editor, enable preview and select the Details tab** with the real application name and visible options. A Tanglish example is **Editor la Preview on pannunga and Details tab select pannunga**. A comma is optional for common spoken English instructions.

Aeris asks to read the visible settings for one local app. It gives the local model up to 30 uniquely named checkboxes, tabs and expandable tree items. The model can propose up to five target states. Review the proposed changes together before approving. The model can misunderstand a request or omit a step. Buttons, arbitrary keystrokes and typed text are outside this planner.

Aeris checks the window identity, control identities and original states again before making changes. It verifies each operation, then reads the states together. A changed or hidden control can stop the sequence. Earlier changes may remain. Results show the verified plan on screen and speak a short count without private labels. Paired browsers cannot run this workflow.

### Selected files

In **Aeris Live → Files**, choose an operation and select the local source in the Windows dialog. For a copy, move or ZIP extraction, the next dialog selects a destination folder. Review the paths on the PC before approving. These actions are unavailable to paired browsers. The response displays paths locally, with short spoken success messages that omit filenames.

- **Copy this file** checks the copied bytes with SHA-256. **Move this file** and **Rename this file to Project notes** keep the file extension and use same-drive moves. Existing destinations are never overwritten.
- **Move file to trash** or **Delete this file** moves one selected file into **Aeris Trash** under your home directory. Files there remain on disk until you restore or manually remove them. This is separate from the Windows Recycle Bin.
- **Undo last file move** restores the newest outstanding move, rename or trash operation if the destination is free and the moved file still matches. File history stores the paths, file identity and content digest in the local SQLite database. Copies, text edits and ZIP extraction are outside that undo history.
- **Read this file** displays up to 4,000 characters of a UTF-8 TXT, MD or LOG file up to 2 MiB. **Append to file: Review the first draft** keeps a backup beside the source and verifies the new content. The backup has the same privacy requirements as the original.
- **Extract this ZIP** creates a new subfolder after checking names, types and sizes. The limit is 1,000 entries and 512 MiB each for the ZIP and total expanded contents. Supported document, data and media files are verified individually. Encrypted archives, links, executable entries and ambiguous paths are rejected. No files are launched. This check does not certify that a document is safe to open.
- Tanglish examples include **file copy pannunga**, **zip extract pannu** and **file move undo pannu**.


### Dashboard controls

Home opens directly into the local assistant with the Ember theme. The menu at the top left opens Mission Control, diagnostics, agents and the complete tool list. The orb rotates and responds to typing in the command field, pointer movement and horizontal dragging. Use the pause button to stop rotation. The orb reacts to speech playback and request progress. Its animation is illustrative. It does not activate the microphone. The Appearance button in the top bar offers Ember, Arc blue, Ocean and Daylight, compact spacing and reduced motion. Dashboard preferences are stored in the current browser. Windows reduced-motion settings also stop the orb.

Press **Ctrl + /** to find a page. Press **Ctrl + K** on Home to focus the request box. Home and Aeris Live use the same local tools. Try **Plan my day**, **Review my computer**, **Open Notepad and Calculator** or **Show my tasks and reminders**. The first two actions read the current state without changing tasks, deleting files or terminating programs. Open **Aeris Live** for the 3D companion and camera controls. The command box on Mission Control and other diagnostic pages opens Chat. Use the search icon next to the skill category to find an action. Choosing one fills the composer for review. Settings saves browser preferences for the companion, language and style. Floating desktop mode has its own settings.


## Personal memory on Windows

Try “Remember that I prefer jasmine tea”, “Show my memories”, “Search memories for tea”, “Using my preferences, suggest a drink” and “Forget memory #1”. Entries are encrypted using Windows DPAPI for the current Windows account, including their local embedding when available. Personal responses are silent and excluded from chat history sent with later turns. Use Clear conversation to remove visible replies. Ordinary notes and project records remain separate. Keep passwords and credentials in a password manager.

## Coordinate local report agents

Try **Check my tasks, reminders and PC health** or **Give me a morning briefing** in the Windows dashboard. For explicit selection of sources, try **Use my agents to check tasks, reminders, notes and performance**. The seven supported sources are tasks, reminders, notes, health, performance, services and windows. Mixed requests with app actions use the normal action planner.

Aeris chooses the smallest team that covers the requested sources available from your latest saved report agents. It limits each worker to the requested subset. Uncovered topics use temporary specialists. For example, **Create agent Planner for tasks and reminders** makes Planner available to the next briefing. An agent that checks multiple topics can fall back to separate checks if a source fails. The read-only workers run sequentially. Verification compares the report to the data the tools returned.

**Retry failed checks** requests only the sources missing from the latest report. **Agent history** or **Show agent history** lists the last ten team runs, including the time, agent labels, checked sources and outcomes. The local history retains up to 100 runs without copying the report text. Recorded checks do not grant any remote permissions.

## Edit a verified website on Windows

Build a local page with **Build a website for a pottery studio** or restore its preview with **Show my last website**. From the newest preview use **Edit headline** or **Change theme**, complete the message, and send it. Examples include "Change the headline to Made in Chennai", "Make it dark", and "Change the FAQ answer to We open on Saturday mornings". Theme choices are dark, light, ocean and ember.

Aeris edits its own verified static templates. The full page supports the headline, intro, button text, about text, FAQ question and FAQ answer. The starter supports the headline, about text and theme. After switching topics, name the page explicitly, for example "Change my last website headline to Weekend workshops".

Each successful edit saves a separate local project with browser evidence at phone and desktop widths. Use **Undo website edit** or say "Undo last website edit" to restore the prior verified preview. Earlier files stay on disk. A changed or moved file must be reviewed separately. Nothing is published.

The isolated dashboard check is run from nexora_os with `venv/Scripts/python.exe scripts/check_site_turn.py`. It needs a working local model and a supported browser.

## Add fields to an existing records app

On Windows, try **Add phone and address fields to my last app** or **Add a price column to my book tracker**. A named request selects the most recently verified app of that type. Check that edits have been saved in the original before requesting the copy.

Aeris asks before copying the unencrypted local records. It builds and tests a new app in a separate folder, then copies a snapshot of the saved records. Existing IDs, values, statuses, revision counters and the ID sequence are preserved. New fields start blank. Apps support up to eight fields in total and the status selector is separate.

Say **Open my last app** to use the new copy. Existing browser windows continue to use the original app. Later changes in either database stay in that copy. Keep both folders private. If the source files have changed, records fail validation or extra database columns are detected, Aeris stops the copy.

The isolated regression tests are in tests/test_records_revision.py. They run the Windows records server and check editing and persistence at phone width with disposable data.
