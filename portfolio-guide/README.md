# Aeris portfolio guides

The two sites use separate layouts. The public pages have no desktop controls. Keep visitor counts isolated from the paired host.

## Current releases

* AWS uses index.html, try-v1/guided-work.js, narration-v3 and aeris-counts.js. Other S3 assets remain in place. The prior entry page is source-s3.html. This is a partial snapshot. Never sync this folder to the bucket.
* Firebase Hosting uses firebase/public with its own main.js, aeris-guide.js, narration-v3 and aeris-counts.js. The prior release is 84ac63acc70be164. Inspect the current release with inspect.cjs before updating.
* Compare the latest public sources with these snapshots before rebuilding. A separate deployment from Portfolio-Studio could replace these changes.
* Run build_tours.py with Python to regenerate both guides and the Cloudflare public facts from catalog.py, original snapshots and the two tour scripts. For narration changes, render_voice.py uses the Aeris Python environment and the local neural voice. The static audio paths must match the hosted folders. Increment the narration path when replacing a cached clip.
* Run test_tours.py --audio against staged pages with Chrome and the Aeris Python environment. The staging fallback uses the sibling Portfolio-Studio directory for S3 assets. Run test_tours.py --live to check both releases. Test requests to the counter are intercepted. Sound is muted while media playback is tested.
* Only page loads at the top of the portfolio begin the tour automatically. Direct section links and restored scroll positions keep the visitor's chosen location.

Run `test_followups.py` before publishing and `test_followups.py --live` afterwards. These checks submit visitor questions in Chrome at two widths, using each site's visible cards to check ordering, results and case studies. External calls are blocked. Edit `project-navigation.js` for shared question handling and rebuild with `build_tours.py`.

Run `test_tours.py --journey` for the full accelerated audio check. Add `--live` after release. It checks the caption and playback position across pause or minimize, every recording's completion and the final controls.

## Measurements

Run `python -B test_build.py` after regenerating. It checks two isolated builds against each other and the current output files. The public guide takes the biography from `public-profile.txt` and the project descriptions from the card catalog. Never use generated Worker facts as input for the next build.

The AERIS card reports 213 passing pytest cases on the local Windows checkout on 2026-12-30. Run pytest from nexora_os with the repository and nexora_os on PYTHONPATH. The five suites are test_guided_input, test_input_safety, test_calculator_action, test_named_windows and test_visible_controls. These include mock input. They do not establish the reliability of all desktop tasks.

The recorded data is in the sibling projects directory under .checks/real. Consult Portfolio-Benchmark-Report.md for sampling, datasets and limitations. Relevant files are squad-ranks.json, meeting-ranks.json, life-scores.json, forecast.json, storage.json and repair-scores.json. FormMate and BioKey use prior controlled results described in evidence.json and GITHUB-PORTFOLIO.md. No new performance figures were assigned to the four older Firebase projects without comparable tests.
