from pathlib import Path

from docstruth import extract
from docstruth.docs import Section
from docstruth.schema import Claim, SectionFailure


def _ex(monkeypatch, rate_wait):
    ex = extract.Extractor(extract.Live("echo", "echo", Path(".")), Path("."), "v0", rate_wait=rate_wait)
    monkeypatch.setattr(extract, "read_doc", lambda *a: ["x"] * 20)
    monkeypatch.setattr(extract.time, "sleep", lambda s: None)
    calls = {"n": 0}

    def fake_section(sec, lines, agent=None, depth=0):
        calls["n"] += 1
        if calls["n"] == 1:  # first attempt: a per-minute 429
            ex.stop_reason = "quota (429)"
            ex.failures.append(
                SectionFailure(
                    doc=sec.doc,
                    section=f"{sec.doc}:{sec.start}-{sec.end}",
                    error_type="ProviderError",
                    attempts=1,
                    repro="",
                    detail="429",
                )
            )
            return [], {"salvaged": False, "error_type": "ProviderError"}
        return [Claim(doc=sec.doc, line=2, quote="x")], {"salvaged": False, "error_type": None}

    monkeypatch.setattr(ex, "section", fake_section)
    return ex, calls


def test_rate_limit_wait_retries_the_section_and_drops_its_failure_row(monkeypatch):
    ex, calls = _ex(monkeypatch, rate_wait=1)
    claims, results, _ = ex.run([Section("docs/a.md", 1, 10, "# a"), Section("docs/a.md", 11, 20, "## b")])
    assert calls["n"] == 3 and len(claims) == 2 and ex.failures == [] and ex.stop_reason is None


def test_without_wait_the_first_429_stops_the_run(monkeypatch):
    ex, calls = _ex(monkeypatch, rate_wait=0)
    claims, results, _ = ex.run([Section("docs/a.md", 1, 10, "# a"), Section("docs/a.md", 11, 20, "## b")])
    assert calls["n"] == 1 and results[1].not_reached and len(ex.failures) == 1
