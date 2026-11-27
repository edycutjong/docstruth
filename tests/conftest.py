import pytest

from docstruth import OPENMINION_PIN, sandbox


@pytest.fixture(scope="session")
def sb():
    """The real no-extras sandbox venv of the pin (built once with uv; needs PyPI the first time)."""
    try:
        return sandbox.build(OPENMINION_PIN)
    except sandbox.SandboxUnavailable as e:  # pragma: no cover - offline machine
        pytest.skip(f"sandbox venv unavailable: {e}")
