"""scripts/check_submission_readiness.py: the checks that keep kitchen text and unsupported numbers out of judge copy."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load():
    spec = importlib.util.spec_from_file_location("crs", ROOT / "scripts" / "check_submission_readiness.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _tree(tmp_path, readme: str, evidence: str = "figure 17 here"):
    for name in ("LICENSE", "reproduce.sh"):
        (tmp_path / name).write_text("x")
    (tmp_path / "README.md").write_text(readme)
    (tmp_path / "evidence" / "gold").mkdir(parents=True)
    (tmp_path / "evidence" / "gold" / "labels.jsonl").write_text("{}")
    (tmp_path / "evidence" / "g2.json").write_text("{}")
    (tmp_path / "evidence" / "run-0.1.24.json").write_text(evidence)
    (tmp_path / "findings").mkdir()
    (tmp_path / "findings" / "building-blocks.jsonl").write_text("{}")


def _run(crs, tmp_path, capsys, *args):
    crs.ROOT = tmp_path
    rc = crs.main(["--phase", "p1c", *args])
    return rc, capsys.readouterr().out


def test_clean_readme_passes_and_video_is_pending(tmp_path, capsys):
    crs = _load()
    _tree(tmp_path, "17 claims were checked. See `evidence/g2.json`.\n")
    rc, out = _run(crs, tmp_path, capsys)
    assert rc == 0 and "PENDING  README.md: no demo video link" in out


def test_placeholders_kitchen_words_claim_ids_and_unknown_numbers_fail(tmp_path, capsys):
    crs = _load()
    _tree(
        tmp_path,
        "TODO write this.\nGate G2 failed in P1a.\nThe sessctl case is g44.\nWe checked 4321 claims.\n<!-- TBD g1 -->\n",
    )
    rc, out = _run(crs, tmp_path, capsys)
    assert rc == 1
    assert "placeholder: 'TODO'" in out
    assert "kitchen vocabulary: 'Gate G2'" in out and "phase id: 'P1a'" in out
    assert "bare claim id 'g44'" in out
    assert "number '4321'" in out
    assert "TBD" not in out and "g1'" not in out  # comments are draft notes


def test_missing_required_evidence_fails(tmp_path, capsys):
    crs = _load()
    _tree(tmp_path, "ok\n")
    (tmp_path / "evidence" / "g2.json").unlink()
    rc, out = _run(crs, tmp_path, capsys)
    assert rc == 1 and "missing required file: evidence/g2.json" in out


def test_kitchen_words_in_tracked_code_fail(tmp_path, capsys):
    import subprocess

    crs = _load()
    _tree(tmp_path, "ok\n")
    (tmp_path / "mod.py").write_text("# fixed in P1b (QA r2)\nx = 1\n")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "add", "-A"], check=True)
    rc, out = _run(crs, tmp_path, capsys)
    assert (
        rc == 1 and "mod.py:1: phase id in tracked text: 'P1b'" in out and "kitchen vocabulary in tracked text" in out
    )


def test_placeholders_inside_fences_and_wider_kitchen_words_fail(tmp_path, capsys):
    crs = _load()
    _tree(
        tmp_path,
        "```\ngit clone <THIS_REPO>\n```\nSee decision.md\nand the autopilot log.\nG2 passed. We found 4 new bugs.\n",
    )
    rc, out = _run(crs, tmp_path, capsys)
    assert rc == 1
    assert "placeholder: '<THIS_REPO>'" in out
    assert "kitchen vocabulary: 'decision.md'" in out and "kitchen vocabulary: 'autopilot'" in out
    assert "kitchen gate id: 'G2'" in out
    assert "number '4' next to a result word" in out
