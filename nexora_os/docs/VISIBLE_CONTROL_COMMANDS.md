# Visible control commands

Restart the Windows Edge connector after this update (version 0.3.1-visible-controls).
Requires the existing `uiautomation` Python dependency and an unlocked interactive Windows session.

Commands routed through AERIS chat:

- `inspect controls in Canva`
- `fill "Font size" with "42" in Canva`
- `click "Create a design" in Canva and expect "Custom size"`

Names must match the actual accessible UI. The examples illustrate syntax, not guaranteed Canva labels. Use a unique window title if several Canva tabs/windows exist. Subsequent quoted fill/click commands may omit `in Canva` to use conversation context.

Inspection uses the live Windows accessibility tree, not screenshots or guessed coordinates. Password controls are excluded. Fill actions verify by value read-back. Click actions require a newly visible named postcondition. Ambiguous controls, missing controls, and truncated scans fail without blind clicks. Canvas-rendered artwork without accessible controls needs a separate visual-grounding adapter; these commands do not implement that adapter.

Validation: mocked UIA tests cover fill read-back, duplicate controls, password exclusion, required postconditions, newly visible controls, node budgets and recursion bounds. They do not establish live Canva operation. Live acceptance requires the user's design/brief and signed-in Canva window.

No external account selection, Bluetooth pairing, or agent prompt submission is automatically performed by this change.
