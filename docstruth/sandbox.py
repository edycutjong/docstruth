"""The sandbox every checker runs in.

A docstruth-managed venv with `openminion==<version under test>` and NO extras (`uv venv` + `uv pip install`), so a result such
as a companion CLI failing on a base install does not depend on the judge's environment. Each observation gets a fresh
temporary HOME, `--home-root` and `--data-root`; provider credentials are scrubbed from the environment; output is redacted
and truncated. A venv that cannot be built is reported as NOT_RUN · needs_network, never as a doc error.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from .schema import SandboxInfo, Step

CACHE = Path(os.environ.get("DOCSTRUTH_CACHE", Path.home() / ".cache" / "docstruth"))
EXCERPT = 2048
SECRET_RE = re.compile(
    r"(sk-[A-Za-z0-9_\-]{8,}|AIza[0-9A-Za-z_\-]{20,}|gsk_[A-Za-z0-9]{12,}|xai-[A-Za-z0-9]{12,}"
    r"|(?i:(?:api[_-]?key|token|secret|authorization)\s*[:=]\s*)[^\s'\"]{8,})"
)
KEEP_ENV = frozenset({"PATH", "LANG", "TMPDIR", "TZ", "USER", "LOGNAME", "SHELL", "SSL_CERT_FILE", "SSL_CERT_DIR"})
SCRUB_SUFFIXES = ("_API_KEY", "_KEY", "_TOKEN", "_SECRET", "_PASSWORD", "_CREDENTIALS")
# never inherited: they would point the sandbox at the caller's code, config or credentials
SCRUB_PREFIXES = ("OPENMINION", "PYTHON", "XDG_", "AWS_", "GOOGLE_", "AZURE_", "VIRTUAL_ENV", "CONDA", "UV_")


def clean_env(home: Path | None = None) -> dict[str, str]:
    """The environment of every sandbox process: no credentials, no PYTHONPATH/XDG/venv leakage, fixed help width."""
    # allowlist, not blocklist: a credential under an unforeseen name (DATABASE_URL, *_PAT, a proxy URL) never passes
    env = {k: v for k, v in os.environ.items() if k in KEEP_ENV or k.startswith("LC_")}
    env = {k: v for k, v in env.items() if not k.endswith(SCRUB_SUFFIXES) and not k.startswith(SCRUB_PREFIXES)}
    env.update(NO_COLOR="1", TERM="dumb", COLUMNS="80", PYTHONDONTWRITEBYTECODE="1", PYTHONNOUSERSITE="1")
    env.pop("LINES", None)
    if home is not None:
        env["HOME"] = str(home)
    return env


def dist_key(name: str) -> str:
    """PEP 503 normalized distribution name with '_' (also the usual top-level module name): 'Web3' -> 'web3'."""
    return re.sub(r"[-_.]+", "_", name).lower()


class SandboxUnavailable(RuntimeError):
    """The venv for the version under test could not be built (offline, PyPI down, no uv)."""


def redact(text: str) -> str:
    return SECRET_RE.sub("[REDACTED]", text or "")


def excerpt(text: str, limit: int = EXCERPT) -> str:
    text = redact(text)
    return text if len(text) <= limit else text[: limit - 15] + "\n…[truncated]"


@dataclass
class Run:
    step: Step
    stdout: str
    stderr: str
    timed_out: bool
    duration_ms: int


@dataclass
class Sandbox:
    version: str
    venv: Path
    python: str = ""
    extras: list[str] = field(default_factory=list)
    deps_digest: str = ""  # sha256 of the sorted name==version list of every distribution in the venv (first 12)
    constraints_applied: bool | None = None  # True: installed with the locked closure; False: fallback; None: no lock

    @property
    def bin(self) -> Path:
        return self.venv / "bin"

    def info(self) -> SandboxInfo:
        return SandboxInfo(
            openminion_version=self.version,
            python=self.python,
            extras_installed=self.extras,
            venv_path_hash=hashlib.sha256(str(self.venv).encode()).hexdigest()[:12],
            deps_digest=self.deps_digest,
            constraints_applied=self.constraints_applied,
        )

    def has_script(self, name: str) -> bool:
        return (self.bin / name).exists()

    def console_scripts(self) -> list[str]:
        """Console scripts the installed openminion distribution declares (entry_points.txt)."""
        code = (
            "import importlib.metadata as m, json;"
            "print(json.dumps(sorted(e.name for e in m.distribution('openminion').entry_points"
            " if e.group == 'console_scripts')))"
        )
        out = subprocess.run(
            [str(self.bin / "python"), "-I", "-c", code],
            capture_output=True,
            text=True,
            timeout=60,
            env=clean_env(),
            cwd=self.venv,
        )
        return json.loads(out.stdout or "[]")

    def extra_only(self) -> dict[str, list[str]]:
        """Distributions the installed openminion declares ONLY under extras (Requires-Dist with an `extra == ...`
        marker and no unconditional entry), normalized name -> sorted extras, read from its metadata in the venv.
        Cached: the venv does not change during a run."""
        if getattr(self, "_extra_only", None) is None:
            code = "import importlib.metadata as m, json;print(json.dumps(m.requires('openminion') or []))"
            out = subprocess.run(
                [str(self.bin / "python"), "-I", "-c", code],
                capture_output=True,
                text=True,
                timeout=60,
                env=clean_env(),
                cwd=self.venv,
            )
            base: set[str] = set()
            extra: dict[str, set[str]] = {}
            for req in json.loads(out.stdout or "[]"):
                name = dist_key(re.split(r"[\s<>=!~;\[(]", req.strip(), maxsplit=1)[0])
                m = re.search(r"""extra\s*==\s*["']([\w.-]+)["']""", req)
                if m:
                    extra.setdefault(name, set()).add(m.group(1))
                else:
                    base.add(name)
            self._extra_only = {n: sorted(x) for n, x in extra.items() if n not in base}
        return self._extra_only

    def home(self) -> HomeRoot:
        return HomeRoot(self)


class HomeRoot:
    """A fresh, throwaway HOME + OpenMinion home root + data root. One per observation."""

    def __init__(self, sb: Sandbox):
        self.sb = sb
        self.dir = Path(tempfile.mkdtemp(prefix="docstruth-home-"))
        self.home = self.dir / "home"
        self.root = self.dir / "omhome"
        self.data = self.dir / "omdata"
        for p in (self.home, self.root, self.data):
            p.mkdir()
        self.id = hashlib.sha256(str(self.dir).encode()).hexdigest()[:10]

    def __enter__(self) -> HomeRoot:
        return self

    def __exit__(self, *exc) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)

    def scrub(self, text: str) -> str:
        """Local paths out of anything that may reach a report: the venv, this temp dir, the user's home."""
        for real, label in ((self.sb.venv, "$VENV"), (self.dir, "$TMP"), (Path.home(), "~")):
            for form in sorted({str(real), str(Path(real).resolve())}, key=len, reverse=True):  # /private/var/... first
                text = text.replace(form, label)
        return text

    def env(self) -> dict[str, str]:
        env = clean_env(self.home)
        env["PATH"] = f"{self.sb.bin}{os.pathsep}{env.get('PATH', '')}"
        return env

    def om(self, *args: str, timeout: int = 120) -> Run:
        """`openminion --home-root H --data-root D --no-interactive --no-update-check <args>`."""
        argv = [
            str(self.sb.bin / "openminion"),
            "--home-root",
            str(self.root),
            "--data-root",
            str(self.data),
            "--no-interactive",
            "--no-update-check",
            *args,
        ]
        shown = ["openminion", "--home-root", "$H", "--data-root", "$D", "--no-interactive", "--no-update-check", *args]
        return self.exec(argv, shown=shown, timeout=timeout)

    def script(self, name: str, *args: str, timeout: int = 60) -> Run:
        return self.exec([str(self.sb.bin / name), *args], shown=[name, *args], timeout=timeout)

    def exec(self, argv: list[str], shown: list[str] | None = None, timeout: int = 120) -> Run:
        t0 = time.monotonic()
        try:
            p = subprocess.run(
                argv,
                capture_output=True,
                text=True,
                env=self.env(),
                cwd=self.home,
                timeout=timeout,
                stdin=subprocess.DEVNULL,  # a prompting CLI gets EOF instead of the caller's stdin
            )
            code, out, err, to = p.returncode, p.stdout, p.stderr, False
        except subprocess.TimeoutExpired as e:
            code, to = None, True
            out = e.stdout.decode() if isinstance(e.stdout, bytes) else (e.stdout or "")
            err = e.stderr.decode() if isinstance(e.stderr, bytes) else (e.stderr or "")
        except FileNotFoundError as e:
            code, out, err, to = 127, "", str(e), False
        ms = int((time.monotonic() - t0) * 1000)
        out, err = self.scrub(out), self.scrub(err)
        text = out if out.strip() else err
        step = Step(command=shown or argv, exit_code=code, stdout_excerpt=excerpt(text))
        return Run(step=step, stdout=out, stderr=err, timed_out=to, duration_ms=ms)


def constraints_for(version: str) -> Path | None:
    """The packaged dependency closure for `version` (exported from uv.lock), or None for a release with no lock."""
    p = Path(__file__).parent / "data" / f"sandbox-constraints-v{version}.txt"
    return p if p.exists() else None


def pin_violations(installed: dict[str, str], cons: Path) -> list[str]:
    """Installed distributions whose version differs from their pin in the constraints file (a pin whose package is
    not installed, e.g. behind a platform marker, is not a violation)."""
    bad = []
    for ln in cons.read_text().splitlines():
        req = ln.split("#", 1)[0].split(";", 1)[0].strip()
        if "==" not in req:
            continue
        name, want = (x.strip() for x in req.split("==", 1))
        got = installed.get(dist_key(name))
        if got is not None and got != want:
            bad.append(f"{dist_key(name)} {got} (pinned {want})")
    return bad


def build(version: str, python: str = "3.12", refresh: bool = False, _retried: bool = False) -> Sandbox:
    """Create (or reuse) the no-extras venv for `version` under the cache dir.

    For the pinned release the install is constrained to the closure in uv.lock (docstruth/data/), so a fresh clone and
    a warm cache test the same dependency versions. The marker records the constraints digest (a venv built from other
    constraints is rebuilt), and every reuse checks the installed versions against the pins: a drifted venv is rebuilt
    once. If the locked closure cannot be installed on this platform, the install is retried without it and the report
    says so (constraints_applied: false). Another release (`recheck --openminion 0.1.21`) resolves its dependencies at
    install time."""
    venv = CACHE / "sandbox" / f"openminion-{version}-py{python}"
    marker = venv / ".docstruth-ok"
    cons = constraints_for(version)
    stamp = f"{version} constraints:{hashlib.sha256(cons.read_bytes()).hexdigest()[:12] if cons else 'none'}\n"
    fallback = stamp.replace("constraints:", "constraints-not-installable:")
    if venv.exists() and (refresh or (marker.exists() and marker.read_text() not in (stamp, fallback))):
        shutil.rmtree(venv)
    if not marker.exists():
        uv = shutil.which("uv")
        if not uv:
            raise SandboxUnavailable("uv not found on PATH")
        venv.parent.mkdir(parents=True, exist_ok=True)
        install = [uv, "pip", "install", "--quiet", "--python", str(venv / "bin" / "python")]
        steps = [[uv, "venv", "--quiet", "--python", python, str(venv)], install + [f"openminion=={version}"]]
        if cons:
            steps[1] = install + ["-c", str(cons), f"openminion=={version}"]
        mark = stamp
        for k, cmd in enumerate(steps):
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
            if p.returncode != 0 and k == 1 and cons:  # the locked closure is not installable here: say so, go on
                why = excerpt(p.stderr or p.stdout, 200)
                print(
                    f"! the locked dependency closure could not be installed ({why}); installing openminion=={version}"
                )
                print("  with its dependencies resolved now (constraints_applied: false in the report)")
                p = subprocess.run(install + [f"openminion=={version}"], capture_output=True, text=True, timeout=900)
                mark = fallback
            if p.returncode != 0:
                shutil.rmtree(venv, ignore_errors=True)
                raise SandboxUnavailable(excerpt(p.stderr or p.stdout, 600))
        marker.write_text(mark)
    probe = (
        "import importlib.metadata as m, platform, json;"
        "print(json.dumps([platform.python_version(), m.version('openminion'),"
        " {x.metadata['Name']: x.version for x in m.distributions()}]))"
    )
    out = subprocess.run(
        [str(venv / "bin" / "python"), "-I", "-c", probe],
        capture_output=True,
        text=True,
        timeout=60,
        env=clean_env(),
        cwd=venv,
    ).stdout
    try:
        py, installed, dists = json.loads(out)
    except ValueError:
        py, installed, dists = "", "", {}
    if installed != version:  # the version in every report is the INSTALLED one, never just the requested one
        raise SandboxUnavailable(f"sandbox venv has openminion {installed or 'missing'}, not {version}; rebuild it")
    applied = None if cons is None else marker.read_text() == stamp
    if applied:
        bad = pin_violations({dist_key(n): v for n, v in dists.items()}, cons)  # type: ignore[arg-type]
        if bad and not _retried:  # the venv drifted after it was built (a later install into it): rebuild once
            shutil.rmtree(venv)
            return build(version, python, _retried=True)
        if bad:
            raise SandboxUnavailable(f"sandbox venv does not match the locked closure: {', '.join(bad[:3])}")
    listing = "\n".join(sorted(f"{n}=={v}".lower() for n, v in dists.items()))
    return Sandbox(
        version=version,
        venv=venv,
        python=py,
        extras=_extras(venv),
        deps_digest=hashlib.sha256(listing.encode()).hexdigest()[:12],
        constraints_applied=applied,
    )


def _extras(venv: Path) -> list[str]:
    """Extras whose marker packages are importable (expected: none). web3 marks [blockchain]."""
    probes = {"blockchain": "web3"}
    found = []
    for extra, mod in probes.items():
        code = f"import importlib.util,sys;sys.exit(0 if importlib.util.find_spec('{mod}') else 1)"
        if (
            subprocess.run(
                [str(venv / "bin" / "python"), "-I", "-c", code], env=clean_env(), timeout=60, cwd=venv
            ).returncode
            == 0
        ):
            found.append(extra)
    return found
