# Aeris verification notes

See the [dashboard inventory](AERIS_UI_AUDIT.md) for the 25 views, source controls and 32 requested subsystems.

| Check | Result | Verification boundary |
|---|---|---|
| Dashboard | 387 activations, 92 additional hit tests, 883 repeated navigation controls, 64 disabled controls, one timeout | The visible Tools link passed a separate retest from Dialog. Controls that require a different state remain unverified. |
| Orb and brain | The local tools request moved the orb from idle through thinking, memory, planning, action and verification, back to idle. Zoom and Feedback selection responded. | The 2,880 nodes represent activity visually. |
| Chrome | The live dashboard found three profiles. A separate Chrome launch with a temporary data directory selected the second test profile and stored the directory. | The user's existing Chrome sessions stayed separate. Window detection alone does not authenticate an account. |
| Pointer | A temporary Windows window received a click, right-click, double-click, 30 drag movements and a scroll. The focus guard stopped gestures when the window was behind another app. | Other applications may reject input. A sent gesture does not prove that the task finished. |
| Voice | Simulated desktop and phone sessions handled a wake phrase, a numbered follow-up and a voice stop. | Real microphones, iPhone permissions, recognition quality and locked-screen operation were not tested. |
| Backend | 311 selected tests and 6 workflow integration checks passed. After adding mouse follow-ups, 44 focused tests passed. | The test sets overlap. |
| Training | Two candidate models were trained from 15 eligible examples. The action model scored 25% against a 50% baseline. The outcome predictor tied its 100% baseline. | Only four held-out examples and no failure samples were available. Neither model was promoted. |

## Running checks

Run \`venv/Scripts/python.exe scripts/check-live.py --mode background\` to exclude interactive Windows fixtures. Run \`venv/Scripts/python.exe scripts/check-live.py --mode interactive\` separately on an idle Windows desktop. These fixtures open windows and may move the pointer. The default runs both sets. If Windows withholds foreground access the interactive checks fail before sending a gesture.

## Multi-step Windows requests

Try “Use Editor to check Preview then use Studio to check Preview then use Editor to uncheck Preview”, replacing the example app and control names with visible ones. For a button, specify what should appear, as in “Use Editor to click Apply then verify Done is visible then check Preview”.

When several visible windows match, choose a number or say “second one”. When a control is missing, Aeris can suggest similar labels before any click is sent. After a choice it checks the process, window title and available controls again and requests approval for changes. An unverified click stops the sequence. Saying “cancel” leaves earlier changes in place.

The Windows dashboard holds pending steps in memory for up to two minutes per question. Each choice token works once. Emergency stop clears pending choices. Restarting Aeris loses the pending sequence. The current limits are four app instructions, six actions per instruction and twelve actions across apps. Paired browsers cannot resume a Windows approval.

## Workflow library

Open **Workflows** in the Windows dashboard. Use **New workflow** to enter a supported command sequence or start with the morning check. Add, move or remove steps, then choose **Review steps**. Aeris parses the commands and shows the actions and expected results without executing them. Windows asks for approval to save.

Choose **Run condition** to set two paths. For example, save “If there are open tasks then List tasks otherwise List reminders”. The editor checks both paths before saving. Each explicit run checks the current state once and runs one path under its usual permissions. Other checks cover due reminders, battery power and less than 10 GB free on the Windows home drive. Missing battery status stops the run. These checks do not schedule automatic background runs.

Saved routines use the same local database as chat. Select one to run, edit, duplicate or remove it. Editing preserves the name and checks that the original sequence has not changed. Duplicating gives the copy its own name. The output area shows the result and offers choices if Windows needs clarification. Unavailable routines cannot run. Separately registered workflow definitions appear as read-only entries.

The editor supports up to five command rows and 850 characters. Windows application chains can include several verified control operations per row. This editor does not schedule recurring triggers or execute arbitrary free-form instructions.

Run `scripts/check_workflow_ui.py` against the built local dashboard to exercise the page with temporary routine and task databases. This test simulates Windows approval and checks the same actions at desktop and narrow widths.

## Remember a verified workflow

After an eligible sequence finishes in the Windows dashboard, select **Save as routine**, enter a name and review the steps. You can also type or say “Save that as preview mode” immediately after the result. Windows asks before saving the sequence locally.

- Say “Run routine preview mode” to repeat it. Aeris checks the current controls again, requests approval for changes and asks which window to use if several match.
- Say “List routines” to inspect saved commands or “Remove routine preview mode” to delete one.
- Saved workflows keep app names, selected control labels and expected results. A corrected label replaces the original spelling. They never reuse an old window handle, process ID, coordinate, or approval.
- The save option excludes filled fields, text transfers, sensitive labels, raw mouse positions, unverified clicks and plans over 850 characters. Review labels for private information before saving. The name must start with a letter and contain 2–40 English letters, digits, spaces or hyphens.
- The option applies to supported Windows control sequences. Saving a routine does not train a model or grant remote access.

The Windows integration test in \`tests/test_app_continuation.py\` uses three temporary windows and an isolated database. It checks the actual checkbox states, reloads the saved command in another process, chooses a different window during replay and removes the test routine. \`scripts/check_routine_ui.py\` checks the built interface at two widths with simulated responses so it does not change personal routines.

## Windows commands

- Say “Open Chrome” and answer “second” or “open 2 profile”. Use “Open Chrome last profile” to reuse the remembered choice or “Forget Chrome profile” to clear it.
- A profile answer can also be “second one”, “rendu”, or “இரண்டு”. “Chrome open pannunga” starts the selection dialogue.
- If an exact button label is missing, Aeris may offer up to three similar visible labels. Tap a numbered option or say “first”, “second”, or “third”. The original window and requested verification stay attached. The selected action still goes through Windows approval and a fresh lookup. Cancel dismisses the choice.
- Say “Click on Brushes” to have Aeris ask for the target app. Answer with the app name or say “cancel”.
- When a named hover, named mouse click or scroll targets a closed app, Aeris can open Paint, Calculator, Notepad, File Explorer, Edge or Chrome. If Chrome needs a profile, Aeris asks and retains the gesture for two minutes. A changed list cancels the action. Minimized windows can be restored for named actions. Coordinates require an already visible window.
- Say “Right click Downloads in File Explorer” or “Double click Documents in File Explorer”. For a drag, use two distinct, visible text labels in one window, for example “Drag Draft onto Ready in Planner and verify Moved appears”. Substitute the actual app and labels. Aeris checks both endpoints twice in the same pair of window captures and samples the path before pressing the mouse. A similar label can be offered for correction. Choosing a correction causes a fresh check. A missing, duplicated or covered target stops the drag.
- The optional “and verify … appears” checks for newly visible text in the same window. Menus or dialogs in a separate window may remain unverified. Check the screen before repeating a gesture. Windows still asks before sending these clicks or drags.
- Say “Move mouse to 120, 120 in Paint” or “Scroll down in Chrome”. If several windows match, choose a number within two minutes. Say “open the second window”, “rendu” or a unique exact window title. An unrecognized answer keeps the choices available if the windows are unchanged. Moving, hovering and scrolling do not ask for click approval.
- Use “Mouse click Brushes in Paint” for a uniquely named accessible control. For positions, use “Double click 200, 180 in Paint” or “Drag from 120, 150 to 240, 240 in Paint”. Coordinates start at the upper left of the app's client area.
- To move over a control without clicking, say “Hover over Brushes in Paint”. For a checked action, use “Mouse click [label] in [app] and verify [new text] appears”. The text must appear within that same app window. A separate popup or another window may be invisible to this check.
- If Windows exposes no matching control, Aeris can read the local window image to find one exact label. It stops on ambiguous labels or a changed target. “Click [label] in [app]” without an expected result reports the click as unverified. It does not automatically retry a click.
- With action learning enabled, a successful verified mouse click records a generic outcome and verification method. The learning record excludes the label, expected text, window title, and screenshot.
- Press Escape during a drag to interrupt it. Clicks and drags require a local confirmation. Pointer control is limited to the Windows dashboard.
- Enable Talk once locally or Hands-free in the paired phone settings. Say “Aeris” before a command after a pause. Say “stop listening” to disable it. Phone speech clips travel through Cloudflare to the paired PC for transcription before the wake phrase is checked.

