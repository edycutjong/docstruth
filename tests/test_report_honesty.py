"""Report fields must not claim more than ran: pending audits, harness failures, allow-list keys, baseline order."""

from docstruth import pipeline, recheck, verdict
from docstruth.checkers.cli_accepts import _IMPORT, _USAGE
from docstruth.schema import Claim, Observation, Verdict


def _v(audit=None, claim_id=None, quote="x"):
    c = Claim(doc="docs/x.md", line=3, quote=quote)
    return Verdict(claim=c, proposer="model", claim_id=claim_id, verdict="INVALID", reason="mismatch_reproduced",
                   reason_text="", audit=audit)  # fmt: skip


def test_a_pending_audit_is_not_an_audit():
    """Every judge-time INVALID carries audit='pending'; invalid_confirmed stays null until an audit sets a result."""
    base = recheck.Report.model_validate_json(recheck.baseline_path().read_text())
    r = base.model_copy(update={"verdicts": [_v("pending")]})
    assert pipeline.summarize(r)["invalid_confirmed"] is None
    r = base.model_copy(update={"verdicts": [_v("pending"), _v("confirmed")]})
    assert pipeline.summarize(r)["invalid_confirmed"] == 1


def test_a_harness_failure_is_not_reported_as_flaky(tmp_path):
    o = Observation(status="blocked", blocked_reason="harness", steps=[], observed=None, expected="x", duration_ms=0,
                    sandbox_id="s", decline_text="unparseable --json output")  # fmt: skip
    assert verdict._blocked(o)[0] == "harness_error"

    # a roundtrip whose config export fails is a harness failure too: read as an empty config, a failed export after the
    # import would show every key "changed" (merge -> false INVALID, force -> false VALID) and a failed default export
    # would show the canary "excluded" (false VALID)
    from pathlib import Path

    import yaml

    from docstruth.checkers import REGISTRY
    from docstruth.sandbox import HomeRoot, Run, Sandbox
    from docstruth.schema import Step

    class FakeCli(HomeRoot):  # init/import/export over an in-memory config; exports named in `fail` exit 1, no file
        fail: tuple[str, ...] = ()
        empty: tuple[str, ...] = ()

        def om(self, *args, timeout=120):
            cfg = getattr(self, "cfg", {"runtime": {"tool_selection": {"max_tools_per_turn": 6,
                                                                        "tool_prompt_token_budget": 2200}}})  # fmt: skip
            code = 0
            if args[:2] == ("config", "export"):
                out = Path(args[args.index("--out") + 1])
                if out.name in self.fail:
                    code = 1
                elif out.name in self.empty:
                    out.write_text("")  # exit 0, empty file
                else:
                    out.write_text(yaml.safe_dump(cfg))
            elif args[:2] == ("config", "import"):
                new = yaml.safe_load(Path(args[-1]).read_text())
                cfg = new if "--force" in args else _merged(cfg, new)
            self.cfg = cfg
            return Run(Step(command=["openminion", *args], exit_code=code), "", "", False, 0)

    def _merged(a, b):
        return {k: _merged(a.get(k, {}), v) if isinstance(v, dict) else v for k, v in {**a, **b}.items()}

    rt = REGISTRY["roundtrip"]
    for behaviour, fail in (("merge_preserves_unrelated", "after.yaml"), ("force_replaces", "after.yaml"),
                            ("credentials_excluded", "plain.yaml"), ("merge_preserves_unrelated", "before.yaml")):  # fmt: skip
        sb = Sandbox(version="0.1.24", venv=tmp_path)
        FakeCli.fail = (fail,)
        sb.home = lambda sb=sb: FakeCli(sb)  # type: ignore[method-assign]
        o = rt.observe(sb, rt.Args(behaviour=behaviour))
        assert (o.status, o.blocked_reason, o.observed) == ("blocked", "harness", None), (behaviour, fail, o.observed)
        assert verdict._blocked(o)[0] == "harness_error"
    FakeCli.fail, FakeCli.empty = (), ("after.yaml",)  # an empty export with exit 0 is a harness failure too
    o = rt.observe(sb, rt.Args(behaviour="merge_preserves_unrelated"))
    assert (o.status, o.blocked_reason, o.observed) == ("blocked", "harness", None)
    FakeCli.empty = ()
    assert rt.observe(sb, rt.Args(behaviour="merge_preserves_unrelated")).observed == "preserved"  # the fake is sound


def test_an_empty_allow_line_never_matches_every_model_claim():
    v = _v(claim_id=None, quote="`sessctl` exits 1")
    assert not recheck.allowed(v, ["``", "**", ""])
    assert recheck.allowed(v, ["docs/x.md:3"])


def test_baseline_pick_is_numeric():
    assert recheck.baseline_path().name == "baseline-v0.1.24.json"


def test_only_usage_and_import_errors_can_be_errata():
    named = [
        m.group(1) for m in _USAGE.finditer("openminion: error: argument cmd: invalid choice: 'init' (choose from")
    ]
    assert named == ["init"]
    assert not list(_USAGE.finditer("Error: OPENAI_API_KEY is not set\nusage: sessctl [-h]"))  # no subject: not usage
    assert _IMPORT.search("Traceback (most recent call last):\nModuleNotFoundError: No module named 'web3'")
    assert not _IMPORT.search("WARNING optional plugin skipped (ImportError: x)\nfatal: lock held")
    assert not _IMPORT.search("PermissionError: [Errno 13] Permission denied: '/var/run/x.sock'")

    # an import error is an erratum only for a module openminion declares under an extra only (web3: blockchain);
    # a missing base dependency or an undeclared module is the environment: NOT_RUN · harness_error, never INVALID
    from pathlib import Path

    from docstruth.checkers import REGISTRY
    from docstruth.sandbox import HomeRoot, Run, Sandbox
    from docstruth.schema import Step

    class Sb(Sandbox):
        missing = "web3"

        def has_script(self, name):
            return True

        def console_scripts(self):
            return ["sessctl"]

        def extra_only(self):
            return {"web3": ["blockchain"], "pywinrm": ["remote-winrm"]}

        def home(self):
            sb = self

            class H(HomeRoot):
                def script(self, name, *args, timeout=60):
                    err = f"Traceback (most recent call last):\nModuleNotFoundError: No module named '{sb.missing}'"
                    return Run(Step(command=[name, *args], exit_code=1), "", err, False, 0)

            return H(self)

    ca = REGISTRY["cli_accepts"]
    sb = Sb(version="0.1.24", venv=Path("."))
    assert ca.observe(sb, ca.Args(command="sessctl")).observed == "exit 1: ModuleNotFoundError: No module named 'web3'"
    sb.missing = "winrm"  # an extra-only distribution whose import name differs (pywinrm -> winrm) is still found
    assert ca.observe(sb, ca.Args(command="sessctl")).observed == "exit 1: ModuleNotFoundError: No module named 'winrm'"
    for base_or_unknown in ("yaml", "no_such_module.sub"):
        sb.missing = base_or_unknown
        o = ca.observe(sb, ca.Args(command="sessctl"))
        assert (o.status, o.blocked_reason, o.observed) == ("blocked", "harness", None), base_or_unknown


def test_list_wording_the_checker_cannot_split_declines():
    from docstruth.checkers.provider_field import Args, ProviderField

    c = ProviderField()
    assert c.matches("list:gpt-4o,gpt-4o-mini,o1", "gpt-4o, gpt-4o-mini, or o1")
    assert c.matches("list:gpt-4o,gpt-4o-mini", "gpt-4o / gpt-4o-mini")
    assert c.matches("list:openai/gpt-4o,x", "openai/gpt-4o")  # an unspaced '/' is part of an OpenRouter id
    a = Args(provider_id="openai", field="recommended_models", expected="gpt-4o or the newest model")
    assert "not a plain list" in (c.mispaired({"recommended_models": ["gpt-4o"]}, a) or "")


def test_a_failing_help_is_a_surface_erratum_never_read_exit(tmp_path):
    from docstruth import errata
    from docstruth.schema import Step

    c = Claim(doc="docs/x.md", line=3, quote="`openminion graph view`", checker="cli_accepts",
              args={"command": "openminion graph view"})  # fmt: skip
    step = Step(command=["openminion", "graph", "view", "--help"], exit_code=2, stdout_excerpt="invalid choice: 'view'")
    o = Observation(status="ran", steps=[step], observed="exit 2", expected="exit 0", duration_ms=0, sandbox_id="s")
    v = Verdict(claim=c, proposer="model", verdict="INVALID", reason="mismatch_reproduced", reason_text="",
                observations=[o, o])  # fmt: skip
    e = errata.build(v, 1, tmp_path, "0.1.24", "v0.1.24")
    assert e.kind == "surface" and e.for_read is None and e.code_fix_path is None
