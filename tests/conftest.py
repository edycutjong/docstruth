import pytest

from docstruth import OPENMINION_PIN, sandbox


@pytest.fixture(scope="session")
def sb():
    """The real no-extras sandbox venv of the pin (built once with uv; needs PyPI the first time)."""
    try:
        return sandbox.build(OPENMINION_PIN)
    except sandbox.SandboxUnavailable as e:  # pragma: no cover - offline machine
        pytest.skip(f"OFFLINE SKIP (real-CLI tests not run): sandbox venv unavailable: {e}")
