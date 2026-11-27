"""Implemented checker families. `list_checkers` (the @tool) exposes exactly these names."""

from __future__ import annotations

from pydantic import BaseModel

from .base import Checker
from .cli_accepts import CliAccepts
from .config_default import ConfigDefault
from .provider_field import ProviderField
from .roundtrip import Roundtrip

REGISTRY: dict[str, Checker] = {c.name: c for c in (ProviderField(), ConfigDefault(), Roundtrip(), CliAccepts())}


def grounded_values(checker: Checker, args: BaseModel, quote: str) -> list[tuple[str, str]]:
    """(arg name, value) pairs that must be substrings of the normalized quote. An omitted optional arg (None) is skipped;
    an EMPTY value is kept, so it fails grounding: '' would otherwise compare as 'unset' with nothing in the doc behind it."""
    return [(n, v) for n, v in checker.ground(args, quote) if v is not None]  # type: ignore[attr-defined]


def signature(name: str) -> dict:
    """Arg schema of one checker with each arg's grounding tag (for the checker_signature @tool)."""
    c = REGISTRY[name]
    schema = c.Args.model_json_schema()
    return {
        "checker": name,
        "observes": c.observes,
        "args": {
            k: {"type": v.get("type", "string"), "ground": v.get("ground"), "description": v.get("description", "")}
            for k, v in schema.get("properties", {}).items()
        },
        "required": schema.get("required", []),
    }


__all__ = ["REGISTRY", "Checker", "grounded_values", "signature"]
