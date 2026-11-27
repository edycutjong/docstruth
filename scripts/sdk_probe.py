"""Exercise every OpenMinion SDK call docstruth uses, with no model key, on OpenMinion's built-in `echo` provider.

Creates a throwaway OpenMinion home (`config init --provider echo`), runs each probe in a fresh child process with
`OPENMINION_HOME` / `OPENMINION_DATA_ROOT` pointing at it, and prints one JSON document. Nothing touches your real
OpenMinion home. `echo` replies with the message it was sent, so the probes are deterministic.

Usage:  python scripts/sdk_probe.py [--out evidence/sdk-probe-<version>.json]
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PROBES = {
    # Agent.run with and without output_type; the reply text and stats as the SDK returns them.
    "agent_run": r"""
from pydantic import BaseModel
from openminion import Agent
class Answer(BaseModel):
    ok: bool
    value: int
with Agent(tools=[]) as a:
    r = a.run('{"ok": true, "value": 42}')
    plain = {"text": r.text, "output": r.output, "stats": r.stats, "has_run_id": bool(r.run_id),
             "has_session_id": bool(r.session_id)}
with Agent(output_type=Answer, tools=[]) as a:
    r = a.run('{"ok": true, "value": 42}')
    typed = {"output": r.output.model_dump(), "text": r.text}
OUT = {"plain": plain, "typed": typed}
""",
    # AgentOutputValidationError, forced by a reply that is not JSON.
    "validation_error": r"""
from pydantic import BaseModel
from openminion import Agent, AgentOutputValidationError
class Answer(BaseModel):
    ok: bool
try:
    with Agent(output_type=Answer, tools=[]) as a:
        a.run("this reply is not json")
    OUT = {"raised": None}
except AgentOutputValidationError as e:
    OUT = {"raised": type(e).__name__, "raw_text": e.raw_text, "has_validation_error": e.validation_error is not None}
""",
    # TurnTimeoutError, forced by a 1 ms turn budget.
    "turn_timeout": r"""
from openminion import Agent, TurnTimeoutError
try:
    with Agent(tools=[]) as a:
        a.run("a message long enough", timeout_seconds=0.001)
    OUT = {"raised": None}
except TurnTimeoutError as e:
    OUT = {"raised": type(e).__name__, "message": str(e)}
""",
    # ProviderError, forced by a provider that cannot be reached (the custom endpoint points at a closed local port).
    "provider_error": r"""
from openminion import Agent, ProviderError
try:
    with Agent(tools=[], model="probe-model") as a:
        a.run("a message long enough", timeout_seconds=60)
    OUT = {"raised": None}
except ProviderError as e:
    OUT = {"raised": type(e).__name__, "code": getattr(e, "code", None), "message": str(e)[:300]}
""",
    # subagent() with output_type + a read-only @tool + timeout_seconds; forced_tools set as an attribute on the child.
    "subagent_tool_forced": r"""
import json
from pydantic import BaseModel
from openminion import Agent, subagent, tool
class Answer(BaseModel):
    ok: bool
    value: int
CALLS = []
@tool
def list_checkers() -> str:
    "List the deterministic checker families (read-only)."
    CALLS.append(1)
    return json.dumps(["config_default", "cli_accepts"])
OUT = {}
with Agent(name="parent", tools=[]) as parent:
    for variant in ("without_forced_tools", "with_forced_tools"):
        child = subagent(parent, name="child-" + variant, tools=[list_checkers], output_type=Answer, timeout_seconds=30)
        if variant == "with_forced_tools":
            child.forced_tools = ["list_checkers"]
        payload = child._build_payload("x")
        n0 = len(CALLS)
        r = child.run('{"ok": true, "value": 7}')
        OUT[variant] = {"output": r.output.model_dump(), "stats": r.stats,
                        "payload_allowed_tools": payload.get("allowed_tools"),
                        "payload_forced_tools": payload.get("forced_tools"),
                        "payload_timeout_seconds": payload.get("timeout_seconds"),
                        "tool_function_invocations": len(CALLS) - n0}
""",
    # brain.auto_fact_extraction: LLM calls per turn by message length, with the documented defaults.
    "turn_calls_default": r"""
from openminion import Agent
OUT = {}
for msg in ["abcdefg", "abcdefgh", "   abcdefg   ", "Say hello to the team please"]:
    with Agent(tools=[]) as a:
        OUT[msg] = a.run(msg).stats.get("llm_calls")
""",
}

AFE_OFF = "brain:\n  auto_fact_extraction:\n    enabled: false\n"


def _openminion_bin() -> str:
    exe = shutil.which("openminion", path=str(Path(sys.executable).parent)) or shutil.which("openminion")
    if not exe:
        raise SystemExit("openminion CLI not found next to this Python; run inside the project env (uv run ...)")
    return exe


def _om(home: Path, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    cmd = [
        _openminion_bin(),
        "--home-root",
        str(home),
        "--data-root",
        str(home / "data"),
        "--no-interactive",
        "--no-update-check",
        *args,
    ]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=120, env={**os.environ, **(env or {})})


def _probe(name: str, code: str, home: Path, extra_env: dict | None = None) -> dict:
    env = {**os.environ, "OPENMINION_HOME": str(home), "OPENMINION_DATA_ROOT": str(home / "data"), **(extra_env or {})}
    wrapper = code + "\nimport json as _j\nprint('@@OUT@@' + _j.dumps(OUT, default=str))\n"
    p = subprocess.run([sys.executable, "-I", "-c", wrapper], capture_output=True, text=True, env=env, timeout=300)
    for line in p.stdout.splitlines():
        if line.startswith("@@OUT@@"):
            return json.loads(line[len("@@OUT@@") :])
    return {"probe_failed": True, "exit": p.returncode, "stderr_tail": p.stderr[-600:]}


def run() -> dict:
    with tempfile.TemporaryDirectory(prefix="docstruth-sdk-") as tmp:
        echo = Path(tmp) / "echo"
        init = _om(echo, "config", "init", "--provider", "echo")
        if init.returncode != 0:
            raise SystemExit(f"config init failed: {init.stderr[-400:]}")
        results = {name: _probe(name, code, echo) for name, code in PROBES.items() if name != "provider_error"}

        afe_off = Path(tmp) / "echo-afe-off"
        _om(afe_off, "config", "init", "--provider", "echo")
        yaml = Path(tmp) / "afe-off.yaml"
        yaml.write_text(AFE_OFF)
        imp = _om(afe_off, "config", "import", str(yaml))
        results["turn_calls_afe_off"] = {
            "config_import_exit": imp.returncode,
            "calls": _probe("turn_calls_afe_off", PROBES["turn_calls_default"], afe_off),
        }

        # ProviderError: an OpenAI-compatible provider pointed at a closed local port (no network, no key needed).
        bad = Path(tmp) / "unreachable"
        fake_key = {"OPENAI_COMPATIBLE_API_KEY": "not-a-real-key"}
        _om(
            bad,
            "setup",
            "--provider",
            "custom-openai-compatible",
            "--model",
            "probe-model",
            "--base-url",
            "http://127.0.0.1:9/v1",
            "--no-chat",
            env=fake_key,
        )
        results["provider_error"] = _probe("provider_error", PROBES["provider_error"], bad, fake_key)
    return {
        "openminion": importlib.metadata.version("openminion"),
        "python": sys.version.split()[0],
        "provider": "echo (built in; replies with the message it was sent)",
        "probes": results,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    doc = json.dumps(run(), indent=1, default=str)
    if a.out:
        a.out.write_text(doc + "\n")
    print(doc)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
