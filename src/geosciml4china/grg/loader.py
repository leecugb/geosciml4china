"""Versioned GRG JSON loading with fail-closed schema validation."""
from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path

from ..data import data_path
from .model import Grammar, GrammarValidationError


DEFAULT_GRAMMAR_RELPATH = "geospatial_expressions.json"


def load_grammar(path: str | Path | None = None) -> Grammar:
    grammar_path = Path(path) if path is not None else data_path(DEFAULT_GRAMMAR_RELPATH)
    if not grammar_path.is_file():
        raise FileNotFoundError(f"GRG grammar not found: {grammar_path}")
    try:
        payload = json.loads(grammar_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise GrammarValidationError(
            f"Cannot read GRG grammar {grammar_path}: {exc}") from exc
    return Grammar.from_mapping(payload, source=str(grammar_path))


@lru_cache(maxsize=1)
def get_default_grammar() -> Grammar:
    return load_grammar()
