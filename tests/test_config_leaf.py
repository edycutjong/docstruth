from docstruth.checkers.config_default import leaf_paths


def test_leaf_paths_find_every_key_sharing_a_last_component():
    cfg = {"runtime": {"a": {"timeout": 1}, "b": {"timeout": 2, "n": [1]}}, "x": None}
    paths = leaf_paths(cfg)
    assert sorted(p for p in paths if p.endswith(".timeout")) == ["runtime.a.timeout", "runtime.b.timeout"]
    assert "runtime.b.n" in paths and "x" in paths
