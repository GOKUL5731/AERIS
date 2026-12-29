# Aeris live desktop control

The design follows the observable interaction described in [Meet Skydive](https://openai.com/index/meet-skydive/). Aeris uses local Windows accessibility readings and task-specific visual checks. Its voice path currently transcribes utterances. Continuous desktop video and direct audio-token inference remain outside this implementation.

## What happens during a turn

1. The local dashboard sends a new activity ID with a typed or spoken turn. The ID connects progress and cancellation to that turn.
2. The router resolves the request, previous references and any outstanding choice. A newly specified destination takes precedence over an offered field. The guided input path separates quoted data from instructions and rejects ambiguous multi-action values.
3. Only one task can hold desktop control. The app checks permissions and window identity, then waits for a unique control with a stable accessibility ID and bounds. A labeled field may appear late. If a matched target disappears, duplicates appear or the user takes over, the action stops.
4. The guide can mark a field or button. Before a click, Aeris checks position, visibility, window, control and recent input. It queries the live Windows control tree after moving the pointer, before typing and during final readback. The original control must still be the only match. Before typing, it checks that the field is empty and focused. It reads the resulting value twice. A failed check never justifies repeating a click or retyping.
5. The dashboard polls the active turn for progress. Activity responses contain generic operation labels and counts, without field values or window titles. The dashboard's Stop task button requests a stop for the matching local activity. The Windows host also checks for two Escape presses within 650 ms during a local desktop turn.
6. Cancellation takes effect at a checkpoint. It cannot retract dispatched input, undo changes, or forcibly dismiss a native approval dialog. A stopped workflow reports the last verified count. Confirm the result before retrying.

## Browser forms

After highlighting a field, you can say “Actually, highlight the District box instead”, followed by “Click it” and “Type Fushimi there”. Each verified highlight or focus gives the next turn a single-use reference valid for 90 seconds. Corrections use the original Windows window or the same browser form. A newly named field must be located again.

When a named field is selected and the value is unclear, such as “type my name”, Aeris can ask once for the exact text. Type a quoted reply like `"A. Chen"` or say “Aeris, the value is A. Chen”. Say “Aeris, cancel” to abandon the request. The question replaces the previous reference without extending the original deadline. It preserves the original target checks and approval step. Background speech without a wake word cannot supply a clarification value.

The embedded browser checks the page, node, form owner, destination and control attributes again after review. A matching caption alone cannot authorize a changed field or button. During registration, Aeris checks for duplicate labels and rechecks earlier answers after each input and change event. If a page resets an answer or changes the target, review any partial entries before retrying. These checks cannot undo work already processed by the site.

You can give the answer while the question is still playing. Only a wake-addressed value or cancellation can complete that pending field question during playback. The server checks the question before capturing and after decoding. Spoken, unquoted values drop a final period after a word or number. Quote the value or type it if that punctuation matters.

## Stopping by voice

With hands-free listening enabled on the local dashboard, say “Aeris, stop” or “Mira, cancel this task” during a desktop action. “Kai, stop listening” ends talk and leaves the task running. Other speech during this check is discarded. The server checks the active task before capture and after decoding, including whether another task has reused its ID.

Voice cancellation depends on microphone availability, local recognition and the dashboard observing the active task. Short actions can finish before recognition. Use **Stop task** or double Escape if the microphone is busy.

## Checks

Run from the project folder containing the Windows launcher, using the project Python environment. The tests need the repository root and this folder on the Python import path.

- `python -m pytest tests/test_live_control.py tests/test_guided_input.py tests/test_launcher_readiness.py` checks ownership, stopping, moving fields, target invalidation and startup behavior.
- `python -m scripts.check_recent_requests` uses a compiled dashboard, synthetic input and temporary files. It exercises progress, cancellation and chooser dismissal through the local router.
- `python scripts/check_dashboard_voice.py` uses recorded test responses and synthetic audio. It does not measure headset performance.
- `python scripts/check_field_audio.py` passes quiet, synthetic English audio through the short speech gate and local CPU recognition model. No microphone or desktop actions are involved.
- `python scripts/check_control_identity.py` runs the shipped browser script in headless Edge against local forms that change during review and entry.
- `python -m scripts.check_result_browser` exercises the dashboard and local router with an offline Qt browser. `python -m scripts.check_registration_ui` checks registration review with a simulated browser service.
- `python -m scripts.check_chrome_picker --isolated` opens temporary Chrome windows and checks the selected profile. It can briefly change focus.
- `python -m pytest tests/test_paint_input.py tests/test_reported_desktop.py -k paint` uses simulated Windows controls and an in-memory canvas. It checks mouse packets, interrupted drags, palette delays, changed drawings and shape placement. It cannot establish which accessibility element a particular Paint version returns under the pointer.

For unsaved Paint layouts, Aeris checks that the window is new and the drawing area is blank. It waits for the selected pencil and color, verifies the previous outlines again, then checks the canvas under each pointer destination before and after moving. A matching window handle alone is insufficient. If readback fails, Aeris stops without replaying uncertain strokes. Partial work stays open and unsaved.

For a future speed comparison, measure the same tasks on the same computer. Record time to first observed action, time to verified completion, missed requests, unnecessary follow-ups, wrong-target attempts and actions dispatched after interruption. Report failures separately from successful timing samples.
