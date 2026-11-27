# OpenMinion SDK calls, each run on the built-in echo provider (no model)

openminion **0.1.24** (PyPI, no extras), Python 3.13 (project env) and 3.12 (scratch env), macOS arm64, 2026-11-27.

These are the SDK calls the extraction experiment (`scripts/g2_arms.py`), the live path (`docstruth/extract.py`: 68
recorded `Agent.run` calls in `evidence/v0.1.24-live/report.json`) and the probe exercise. Two sources:

1. **No key needed:** `uv run python scripts/sdk_probe.py` runs every call against OpenMinion's built-in `echo` provider in
   a throwaway home. Output committed as `evidence/sdk-probe-0.1.24.json`; the CI workflow runs the whole suite, including tests/test_sdk_probe.py, on every push, but no CI job has started yet: the GitHub account's billing blocked the runners, so every run so far ended with 0 steps executed; locally
   `tests/test_sdk_probe.py` asserts the same properties. `echo` replies with the message it was sent, so these runs prove the SDK plumbing, not model quality.
2. **Real providers:** day 1 in `evidence/g2.json` (free tiers) produced no validated output and exercised the error
   paths only (`ProviderError`, `TurnTimeoutError`, `AgentOutputValidationError`). Day 2 (`evidence/g2/day2/*.json`) and
   the live run (`evidence/v0.1.24-live/`) produced validated ClaimLists on OpenRouter `particle-ai/particle-1:free`.

## Calls and what came back (echo provider, `evidence/sdk-probe-0.1.24.json`)

| SDK call | How it was exercised | Result on 0.1.24 |
|---|---|---|
| `Agent(tools=[]).run(msg)` | plain turn | `AgentRunResult` with `text`, `output`, `run_id`, `session_id`, `stats` = `{input_tokens, output_tokens, cache_read_tokens, llm_calls, tool_calls, tool_errors, duration_ms}`; `llm_calls: 4` for a 25-character message |
| `Agent(output_type=Answer)` | message is the JSON `{"ok": true, "value": 42}` | `output == Answer(ok=True, value=42)`; `text` is `openminion: {"ok": true, "value": 42}` |
| `AgentOutputValidationError` | `output_type=Answer`, reply `this reply is not json` | raised; `raw_text == "openminion: this reply is not json"`, `validation_error` set |
| `TurnTimeoutError` | `run(..., timeout_seconds=0.001)` | raised: `Turn execution timed out after 0.00 seconds.` |
| `ProviderError` | `custom-openai-compatible` provider pointed at `http://127.0.0.1:9/v1` | raised, `code == "PROVIDER_ERROR"`, message names `[Errno 61] Connection refused` (errno is OS-specific; only macOS measured) |
| `subagent(parent, tools=[@tool], output_type=..., timeout_seconds=30)` | child of a parent `Agent`, one read-only `@tool` (`list_checkers`) | child returns `Answer(ok=True, value=7)`; request payload carries `allowed_tools: ["list_checkers"]` and `timeout_seconds: 30` |
| `forced_tools` on the child | `subagent()` has no `forced_tools` parameter, so it is set as an attribute on the returned `Agent` | payload carries `forced_tools: ["list_checkers"]`; on `echo` the tool ran 0 times with or without it (echo never calls tools), so this run says nothing about whether a real model is forced to call the tool |
| `brain.auto_fact_extraction` | `llm_calls` per message length, default config vs `enabled: false` imported with `openminion config import` | default: 7 chars → 3 calls, 8 chars → 4, `"   abcdefg   "` → 3; with `enabled: false`: 3 calls for every message |

## Notes the probe surfaced

- **The console label is in the SDK's return values.** On the default console channel `result.text`, and `result.output`
  when there is no `output_type`, start with `openminion: `. This is OpenMinion issue #567 (open). A single JSON object
  still validates, because `_coerce_output` falls back to the first balanced object.
- **A bare turn on `echo` is 3 LLM calls; automatic fact extraction adds a 4th.** This matches `docs/turn-budgets.md` §"Automatic
  fact extraction" at v0.1.24 (default `enabled: true`, `min_user_message_chars: 8` after trimming), measured with
  `stats.llm_calls`. Setting `brain.auto_fact_extraction.enabled: false` is the documented way to save that call.
- **`forced_tools` reaches the request payload**, on echo and on a real provider: the `fanout_forced` arm
  (`evidence/g2/day2/fanout_forced.json`, OpenRouter `particle-ai/particle-1:free`) carried `forced_tools` in 4 of 4
  sections. Whether the model is actually forced to call the tool is not measured: no tool-call count was stored, and
  section 4 hit the request cap.
