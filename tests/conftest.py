import os
from typing import NoReturn

import pytest

from docstruth import OPENMINION_PIN, sandbox


@pytest.fixture(scope="session")
def sb():
    """The real no-extras sandbox venv of the pin (built once with uv; needs PyPI the first time)."""
    try:
        return sandbox.build(OPENMINION_PIN)
    except sandbox.SandboxUnavailable as e:  # pragma: no cover - offline machine
        offline_skip(f"sandbox venv unavailable: {e}")
        raise  # not reached: offline_skip always raises (skip or fail)


def offline_skip(why: str) -> NoReturn:
    """Skip a real-CLI test on an offline machine; in CI (DS_REQUIRE_SANDBOX=1) fail instead, so a PyPI or GitHub outage
    can never turn the checker tests into a green run that tested nothing."""
    if os.environ.get("DS_REQUIRE_SANDBOX") == "1":
        pytest.fail(f"real-CLI test could not run in CI: {why}")
    pytest.skip(f"OFFLINE SKIP (real-CLI tests not run): {why}")
