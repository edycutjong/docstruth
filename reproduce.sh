#!/usr/bin/env bash
# Recreate every published number from a clean clone.
#
#   ./reproduce.sh            live run on the two canonical sections if a model key is set, then the model-free replay + recheck,
#                             then the PLANTED check (planted value errors in a throwaway doc copy; never counted as findings)
#   ./reproduce.sh --replay   skip the live run (labelled proposer=file path only)
#   ./reproduce.sh --full     live run on all 3 docs (needs more than one free-quota day; NOT the judge path)
#
# Provider and model come from evidence/g2.json (the extraction experiment's chosen provider). Its key is read from the environment
# (OPENROUTER_API_KEY for openrouter, GEMINI_API_KEY for gemini); the key is never printed or written. If evidence/g2.json is missing,
# GEMINI_API_KEY is tried first, then OPENROUTER_API_KEY. Groq is never auto-selected (its 8,000 tokens/minute is below one turn).
#   key present  -> live run first (at most 12 LLM calls, checked between sections: a turn already started finishes)
#   no key       -> loud banner, then the labelled proposer=file path through the real checkers; exit 0
#   low yield    -> a live run that reads < 50% of its sections, or hits a 429, prints a banner and continues with the replay
# Two greens are reported separately: live-green (>= 1 model-proposed claim reached a VALID or INVALID checker verdict) and
# harness-green (replay + recheck completed and >= 1 replayed claim reached a checker verdict, so an offline sandbox where
# every claim is NOT_RUN is not green). Neither means the run found an INVALID.
# Counts move by a few claims between model runs (a live free model is not bit-for-bit reproducible); the replay and recheck are exact.
set -uo pipefail
cd "$(dirname "$0")" || exit 2

MODE=live
case "${1:-}" in
  --replay) MODE=replay ;;
  --full) MODE=full ;;
  "") ;;
  *) echo "usage: ./reproduce.sh [--replay|--full]" >&2; exit 2 ;;
esac

OUT=out/reproduce
rm -rf "$OUT"; mkdir -p "$OUT"
T0=$(date +%s)
command -v uv >/dev/null || { echo "reproduce: uv is required (https://docs.astral.sh/uv/)" >&2; exit 2; }
uv sync --frozen --quiet || { echo "reproduce: uv sync failed" >&2; exit 2; }
DS="uv run --frozen --quiet docstruth"
OM_VERSION=$(uv run --frozen --quiet python -I -c "import importlib.metadata as m; print(m.version('openminion'))")
echo "docstruth reproduce · openminion ${OM_VERSION} · mode ${MODE}"

# provider and model: evidence/g2.json, else the fallback key order
PROVIDER=""; MODEL=""; KEYVAR=""
if [ -f evidence/g2.json ]; then
  read -r PROVIDER MODEL < <(python3 -I -c "import json; g=json.load(open('evidence/g2.json')); print(g['provider_id'], g['model_id'])")
else
  if [ -n "${GEMINI_API_KEY:-}" ]; then PROVIDER=gemini; MODEL=gemini-4-hydrogen
  elif [ -n "${OPENROUTER_API_KEY:-}" ]; then PROVIDER=openrouter; MODEL="particle-ai/particle-1:free"; fi
fi
case "$PROVIDER" in
  openrouter) KEYVAR=OPENROUTER_API_KEY ;;
  gemini) KEYVAR=GEMINI_API_KEY ;;
  groq) echo "reproduce: groq is never auto-selected (8,000 TPM < one turn)" >&2; PROVIDER=""; MODEL="" ;;
esac

LIVE=none      # none | ran
LIVE_NOTE=""
if [ "$MODE" != replay ] && [ -n "$PROVIDER" ] && [ -n "${!KEYVAR:-}" ]; then
  if [ "$MODE" = full ]; then
    SECTIONS_ARGS=(); MAXCALLS=(); echo "--full: all 3 docs, no call cap (more than one quota day on a free tier; not the judge path)"
  else
    python3 -I - "$OUT/sections.json" <<'PY'
import json, sys
g = json.load(open("evidence/g2.json"))
json.dump([s for s in g["sections"] if s["id"] in (1, 2)], open(sys.argv[1], "w"), indent=1)
PY
    SECTIONS_ARGS=(--sections "$OUT/sections.json"); MAXCALLS=(--max-calls 12)
    echo "live run: ${PROVIDER}:${MODEL} · canonical sections 1 and 2 · --max-calls 12 (checked between sections; a started turn finishes)"
  fi
  L0=$(date +%s)
  $DS run --model "${PROVIDER}:${MODEL}" ${SECTIONS_ARGS[@]+"${SECTIONS_ARGS[@]}"} ${MAXCALLS[@]+"${MAXCALLS[@]}"} --out "$OUT/live" 2>&1 | tee "$OUT/live.log"
  LIVE_RC=${PIPESTATUS[0]}
  LIVE_S=$(( $(date +%s) - L0 ))
  LIVE=ran
  if [ "$LIVE_RC" -ne 0 ] || [ ! -f "$OUT/live/summary.json" ]; then
    LIVE=failed
    LIVE_NOTE="the live run did not complete (exit ${LIVE_RC})"
    echo "================================================================"
    echo " LIVE RUN FAILED (exit ${LIVE_RC}): the agent produced no result (bad key, model removed, or a setup error: see above)."
    echo " The replay below is NOT a model result."
    echo "================================================================"
  fi
else
  if [ "$MODE" = replay ]; then
    echo "REPLAY ONLY: --replay was given; the agent did not run."
  else
    echo "================================================================"
    echo " NO MODEL KEY — the agent did not run"
    echo " Needed: ${KEYVAR:-OPENROUTER_API_KEY or GEMINI_API_KEY} in the environment (a free key takes about 2 minutes:"
    echo " openrouter.ai/keys, a ':free' model id, or aistudio.google.com/apikey)."
    echo " Continuing with the labelled proposer=file path: committed, AI-assisted-labelled claims through the real guard + checkers."
    echo "================================================================"
  fi
fi

# yield check on the live run
if [ "$LIVE" = ran ] && [ -f "$OUT/live/summary.json" ]; then
  YIELD_BAD=$(python3 -I -c "
import json
s = json.load(open('$OUT/live/summary.json'))
ok, tot = s.get('sections_ok') or 0, s.get('sections_total') or 0
log = open('$OUT/live.log').read() if __import__('os').path.exists('$OUT/live.log') else ''
bad = (tot == 0) or (ok * 2 < tot) or ('quota (429)' in log)
print('1' if bad else '0')")
  if [ "$YIELD_BAD" = 1 ]; then
    LIVE=degraded
    FIRST_ERR=$(python3 -I -c "
import json
import os
r = json.load(open('$OUT/live/report.json')) if os.path.exists('$OUT/live/report.json') else {}
f = (r.get('section_failures') or [{}])[0]
print((f.get('error_type') or '') + ': ' + (f.get('detail') or '')[:160] if f else '')")
    echo "================================================================"
    echo " LOW LIVE YIELD (< 50% of sections read, or a 429): see sections_ok/sections_total above."
    [ -n "${FIRST_ERR:-}" ] && echo " First section error: ${FIRST_ERR}"
    echo " Continuing with the labelled proposer=file replay; its numbers are NOT model results."
    echo "================================================================"
  fi
fi

# model-free replay of the committed AI-assisted-labelled claims (proposer=file)
R0=$(date +%s)
$DS run --claims evidence/gold/claims-file-v0.1.24.jsonl --out "$OUT/replay" 2>&1 | tee "$OUT/replay.log"
REPLAY_RC=${PIPESTATUS[0]}
REPLAY_S=$(( $(date +%s) - R0 ))

# recheck of the packaged baseline: no model, no key
K0=$(date +%s)
$DS recheck --out "$OUT/recheck" 2>&1 | tee "$OUT/recheck.log"
RECHECK_RC=${PIPESTATUS[0]}
RECHECK_S=$(( $(date +%s) - K0 ))

# PLANTED check (key-free, no model): value errors are planted in a throwaway copy of two docs (scripts/make_tripwire.py);
# the checkers must flag every planted one and none of the untouched controls. These are NOT findings and never join
# the totals above; they show what the checkers can see.
PLANT0=$(date +%s)
rm -rf "$OUT/planted"
python3 -I scripts/make_tripwire.py "$OUT/planted" --tag "v$OM_VERSION" > "$OUT/planted.log" 2>&1 \
  && $DS run --claims "$OUT/planted/claims.jsonl" --docs "$OUT/planted/repo" --docs-ref "v$OM_VERSION" --no-census \
       --out "$OUT/planted/out" >> "$OUT/planted.log" 2>&1
PLANTED_RC=$?
PLANTED_S=$(( $(date +%s) - PLANT0 ))

TOTAL_S=$(( $(date +%s) - T0 ))
python3 -I - "$OUT" "$LIVE" "${LIVE_S:-0}" "$REPLAY_S" "$RECHECK_S" "$TOTAL_S" "$REPLAY_RC" "$RECHECK_RC" "$OM_VERSION" "$PROVIDER" "$MODEL" "$MODE" "$LIVE_NOTE" "$PLANTED_RC" "$PLANTED_S" <<'PY'
import json, os, sys
out, live, live_s, replay_s, recheck_s, total_s, replay_rc, recheck_rc, om, prov, model, mode, note, planted_rc, planted_s = sys.argv[1:16]
def load(p):
    return json.load(open(p)) if os.path.exists(p) else None
lv, rp = load(f"{out}/live/summary.json"), load(f"{out}/replay/summary.json")
exp, prep = load(f"{out}/planted/expected.json"), load(f"{out}/planted/out/report.json")
planted = None
if planted_rc == "0" and exp and prep:
    got = {v["claim_id"]: v["verdict"] for v in prep["verdicts"]}
    want = {k for k, v in exp.items() if v == "INVALID"}
    planted = {
        "label": "PLANTED value errors in a throwaway doc copy; NOT findings",
        "planted": len(want),
        "flagged_invalid": sum(got.get(k) == "INVALID" for k in want),
        "controls": len(exp) - len(want),
        "false_invalid_on_controls": sum(got.get(k) == "INVALID" for k in exp if k not in want),
        "verdicts_as_expected": sum(got.get(k) == v for k, v in exp.items()),
        "seconds": int(planted_s),
    }
res = {
    "openminion_version": om,
    "script_mode": mode,
    "live_run": live,
    "provider": prov or None,
    "model": model or None,
    "live_note": note or None,
    "wall_clock_s": {"total": int(total_s), "live": int(live_s) if live in ("ran", "degraded", "failed") else None, "replay": int(replay_s), "recheck": int(recheck_s)},
    "sections_ok_of_total": f"{lv['sections_ok']} of {lv['sections_total']}" if lv else None,
    "live_claims_proposer_model": lv["claims_proposer_model"] if lv else None,
    "live_valid": lv["valid"] if lv else None,
    "live_invalid_reported_model": lv["invalid_reported_model"] if lv else None,
    # a green needs a checker verdict, not just a claim: an offline sandbox makes every claim NOT_RUN and must not be green
    "live_green": bool(lv and live == "ran" and lv["valid"] + lv["invalid_reported_model"] >= 1),
    # ... and only on the premise every finding rests on: a no-extras sandbox of the version under test
    "harness_green": bool(rp) and replay_rc == "0" and recheck_rc == "0" and rp["valid"] + rp["invalid_reported_file"] >= 1
                     and rp["sandbox"]["extras_installed"] == [] and rp["sandbox"]["openminion_version"] == om,
    "replay_claims": rp["claims"] if rp else None,
    "replay_claims_per_min": round(rp["claims"] / (int(replay_s) / 60), 1) if rp and int(replay_s) else None,
    "replay_valid": rp["valid"] if rp else None,
    "replay_invalid_reported_file": rp["invalid_reported_file"] if rp else None,
    "replay_refused_k": rp["refused_k"] if rp else None,
    "replay_not_claims": rp["not_claims"] if rp else None,
    "replay_guard_refused": rp["guard_rejections_file"] if rp else None,
    "replay_refused_k_by_reason": rp["refused_k_by_reason"] if rp else None,
    "replay_census": f"docs name {rp['census_named']} companion CLIs; {rp['census_start']} start on a base install" if rp else None,
    "planted_check": planted,
    "planted_green": bool(planted and planted["planted"] >= 1 and planted["verdicts_as_expected"] == len(exp)),
}
json.dump(res, open(f"{out}/reproduce-summary.json", "w"), indent=1, sort_keys=True)
print("\n== reproduce summary (out/reproduce/reproduce-summary.json) ==")
print(f"openminion {om} · live run: {live}" + (f" ({prov}:{model}, sections ok {res['sections_ok_of_total']}, model claims {res['live_claims_proposer_model']})" if lv else ""))
print(f"live-green: {res['live_green']} · harness-green (replay + recheck only, not a model result): {res['harness_green']}")
if live in ("degraded", "failed"):
    print(f"LIVE RUN {live.upper()}: the agent did not give a usable result; the replay numbers above are NOT model results")
if res["harness_green"] is False:
    print("harness FAILED: the replay or the recheck exited non-zero (see out/reproduce/*.log)")
if rp:
    print(f"replay (proposer=file, NOT model results): {rp['claims']} claims · {rp['valid']} VALID · {rp['invalid_reported_file']} INVALID from the claims file · K {rp['refused_k']} {rp['refused_k_by_reason']} · not claims {rp['not_claims']} · guard-refused {rp['guard_rejections_file']} · {res['replay_census']}")
if planted:
    print(f"PLANTED (not findings): {planted['planted']} planted value errors · {planted['flagged_invalid']} flagged INVALID · {planted['false_invalid_on_controls']} false INVALID on {planted['controls']} untouched controls · {planted['verdicts_as_expected']} of {len(exp)} verdicts as expected")
if not res["planted_green"]:
    print("PLANTED CHECK FAILED: see out/reproduce/planted.log")
print(f"wall clock: total {total_s} s · replay {replay_s} s ({res['replay_claims_per_min']} claims/min) · recheck {recheck_s} s · planted {planted_s} s")
sys.exit(0 if res["planted_green"] else 3)
PY
PLANTED_OK=$?
# exit 0 when the harness ran (a missing key is not a failure); non-zero when the replay or the recheck itself failed
if [ "$REPLAY_RC" -ne 0 ] || [ "$RECHECK_RC" -ne 0 ] || [ "$PLANTED_OK" -ne 0 ]; then exit 1; fi
exit 0
