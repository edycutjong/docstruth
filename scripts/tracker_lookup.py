"""Look up each INVALID (and any extra term) on the OpenMinion issue tracker and record the query and the date.

    python scripts/tracker_lookup.py evidence/v0.1.24 [--term TERM ...] [--known g44=#123 ...] [--apply]

For every INVALID verdict in <run_dir>/report.json the search token is the claim's subject (the command for `cli_accepts`, the config
key, the provider id, the round-trip behaviour); `--term` adds free-text searches (for example a finding's error string). Output:
<run_dir>/tracker.json (earlier queries are kept; a repeated query is replaced) with {repo, date, searches: [{query, hits: [{number, title, state, url}]}]}. A search with no hits is recorded as
"no matching issue found (query, date)"; the tool never writes "absent from the tracker" without the query. A keyword hit is NOT a
duplicate: `--apply` sets `tracker_checked` and `known_issue` only for the claim ids named by `--known ID=#N` (read the hit first), then
`invalid_new` / `invalid_known` in summary.json follow. Needs `gh` (authenticated); read-only, files nothing.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

REPO = "OpenMinion/openminion"


def token_for(v: dict) -> str | None:
    c = v["claim"]
    a = c.get("args") or {}
    for k in ("command", "key", "provider_id", "behaviour"):
        if a.get(k):
            return str(a[k]).split()[0].split(":")[0]
    return None


def search(query: str) -> list[dict]:
    p = subprocess.run(
        ["gh", "search", "issues", "--repo", REPO, query, "--limit", "20", "--json", "number,title,state,url"],
        capture_output=True,
        text=True,
    )
    if p.returncode != 0:
        raise SystemExit(f"tracker_lookup: gh search failed for {query!r}: {(p.stderr or p.stdout).strip()[:300]}")
    return json.loads(p.stdout or "[]")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run_dir")
    ap.add_argument("--term", action="append", default=[], help="extra free-text query (repeatable)")
    ap.add_argument(
        "--known",
        action="append",
        default=[],
        help="CLAIM_ID=#N: INVALID already filed upstream (after reading the hit)",
    )
    ap.add_argument(
        "--apply", action="store_true", help="write tracker_checked / known_issue / invalid_new / invalid_known"
    )
    a = ap.parse_args(argv)
    d = Path(a.run_dir)
    rep = json.loads((d / "report.json").read_text())
    today = dt.date.today().isoformat()
    queries: list[tuple[str, str | None]] = []
    for v in rep["verdicts"]:
        if v["verdict"] == "INVALID":
            t = token_for(v)
            if t and all(t != q for q, _ in queries):
                queries.append((t, v["claim_id"]))
    queries += [(t, None) for t in a.term]
    searches = []
    for q, cid in queries:
        hits = search(q)
        s = {"query": q, "claim_id": cid, "date": today, "hits": hits}
        s["note"] = (
            f"{len(hits)} keyword hit(s); read each before treating one as a duplicate"
            if hits
            else f"no matching issue found (query {q!r}, {REPO}, {today})"
        )
        searches.append(s)
        print(f"{q!r}: {s['note']}")
    prev = json.loads((d / "tracker.json").read_text()) if (d / "tracker.json").exists() else {}
    ran = {x["query"] for x in searches}
    searches = [
        x for x in prev.get("searches", []) if x["query"] not in ran
    ] + searches  # earlier queries stay on record
    out = {
        "repo": REPO,
        "date": today,
        "openminion_version": rep["openminion_version"],
        "searches": searches,
        "known": sorted(set(prev.get("known", [])) | set(a.known)),
    }
    (d / "tracker.json").write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    print(f"wrote {d / 'tracker.json'}")
    if a.apply:
        known = dict(k.split("=", 1) for k in a.known)
        for v in rep["verdicts"]:
            if v["claim_id"] in known:
                v["known_issue"] = known[v["claim_id"]]
        rep["tracker_checked"] = True
        (d / "report.json").write_text(json.dumps(rep, indent=1, sort_keys=True) + "\n")
        sp = d / "summary.json"
        s = json.loads(sp.read_text())
        inv = [v for v in rep["verdicts"] if v["verdict"] == "INVALID"]
        s["invalid_known"] = sum(v.get("known_issue") is not None for v in inv)
        s["invalid_new"] = len(inv) - s["invalid_known"]
        sp.write_text(json.dumps(s, indent=1, sort_keys=True) + "\n")
        print(f"applied: invalid_new {s['invalid_new']} · invalid_known {s['invalid_known']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
