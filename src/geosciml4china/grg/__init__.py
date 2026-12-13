"""Geospatial Regex Grammar candidate engine.

The package evaluates declarative descriptor constraints and returns candidate
semantics with grammar-level provenance. It does not create geological products,
interpret evidence gates as satisfied, or invoke the legacy semantic fallback.
"""
from .evaluator import constraint_match, evaluate
from .loader import get_default_grammar, load_grammar
from .model import (
    EVIDENCE_SCHEMA,
    GRAMMAR_SCHEMA,
    ConstraintResult,
    Expression,
    ExpressionMatch,
    Grammar,
    GrammarValidationError,
    canonical_json,
    canonical_sha256,
)
from .ranking import composite_score, semantic_adjustment

__all__ = [
    "EVIDENCE_SCHEMA",
    "GRAMMAR_SCHEMA",
    "ConstraintResult",
    "Expression",
    "ExpressionMatch",
    "Grammar",
    "GrammarValidationError",
    "canonical_json",
    "canonical_sha256",
    "composite_score",
    "constraint_match",
    "evaluate",
    "get_default_grammar",
    "load_grammar",
    "semantic_adjustment",
]
