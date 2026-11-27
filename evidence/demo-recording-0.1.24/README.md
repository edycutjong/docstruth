# Demo-video recording run (openminion 0.1.24, 2026-11-27)

The terminal scenes in the demo video are these three asciinema recordings, rendered frame by frame; nothing was retyped.
The video fast-forwards and holds parts of these recordings; each change of speed is labelled on screen. Play one with `asciinema play evidence/demo-recording-0.1.24/live.cast`.

| File | Length | Command | Result |
|---|---|---|---|
| `replay.cast` | real run 95 s | `./reproduce.sh --replay` (no key, no model) | 69 claims · 16 VALID · 1 INVALID from the claims file · 45 refused (`no_checker`); recheck: no verdict changed; planted 3 of 3 flagged, 0 false INVALID on 3 controls |
| `live.cast` + `summary.json`, `report.json`, `report.html` | real run 2 min 16 s | `uv run docstruth run --model openrouter:particle-ai/particle-1:free --sections <canonical sections 1 and 2> --max-calls 12` | sections 1/2 (section 2 ended in `AgentOutputValidationError`) · 4 model-proposed claims · 4 VALID · 0 INVALID · 12 model calls |
| `sessctl.cast` | 8 s | `sessctl --help` in the no-extras sandbox venv, two fresh home roots | exit 1 both times: `ModuleNotFoundError: No module named 'web3'` |

A live free model is not bit-for-bit reproducible: this live run read the same section as the run in `evidence/reproduce-0.1.24/`
(1 of 2) and proposed 4 claims there, where that run proposed 5 (4 VALID). Both are kept.
