# AERIS visual and control training data

This folder contains manifests, not copied private screenshots. AERIS stores only
redacted observation metadata, reference hashes, plans, and verification evidence.

## Dataset roles

- `ScreenSpot`: measure text/icon control grounding across Windows, macOS, web,
  Android, and iOS. It is evaluation-only in AERIS.
- `ScreenSpot-v2`: a harder grounding evaluation. It is evaluation-only in AERIS.
- `Mind2Web`: candidate data for browser planning and DOM actions. It does not
  establish Windows desktop control.
- `GUI Odyssey`: candidate mobile cross-application trajectories. It must not be
  presented as a desktop dataset.
- `OSWorld`: controlled desktop task evaluation. It is evaluation-only in AERIS.

Before adding a public dataset, review its current license, terms, and any gated
access requirement. Public benchmarks are never mixed with owner-approved examples.

## Training gate

The action-method ranker accepts only real, verified AERIS episodes. Promotion needs
at least 100 verified examples across 20 independent goals, a temporal goal-separated
holdout, a demonstrated improvement over baseline, and a separate safety evaluation.

Visual fine-tuning is not started until at least 500 owner-approved examples have
independent verification and a quality score of 0.8 or higher. AERIS can still use
its existing pretrained local vision model for image interpretation before that.
