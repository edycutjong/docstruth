"""Command line entry point. Subcommands are added as each part of the pipeline lands."""

from __future__ import annotations

import argparse
import importlib.metadata

from . import OPENMINION_PIN, __version__


def _installed_openminion() -> str:
    try:
        return importlib.metadata.version("openminion")
    except importlib.metadata.PackageNotFoundError:
        return "not installed"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="docstruth", description=__doc__)
    parser.add_argument(
        "--version",
        action="version",
        version=f"docstruth {__version__} (openminion pin {OPENMINION_PIN}, installed {_installed_openminion()})",
    )
    parser.parse_args(argv)
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
