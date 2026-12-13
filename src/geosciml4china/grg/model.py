"""Typed GRG models with canonical grammar identity and candidate provenance."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
import hashlib
import json
from typing import Any, Mapping
from urllib.parse import quote


GRAMMAR_SCHEMA = "geosciml4china/geospatial-expression-grammar/v1"
EVIDENCE_SCHEMA = "geosciml4china/grg-evidence/v1"


class GrammarValidationError(ValueError):
    """The serialized grammar cannot be interpreted without guessing."""


def canonical_json(value: Any) -> str:
    """Canonical JSON used for grammar identity and evidence envelopes."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"))


def canonical_sha256(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Expression:
    expression_id: str
    semantic: str
    pattern: str
    constraints: Mapping[str, Any]
    ruling_ref: str = ""
    evidence_gate: str = ""
    tag: str = ""
    native_refs: Mapping[str, str] = field(default_factory=dict)

    @staticmethod
    def from_mapping(value: Mapping[str, Any]) -> "Expression":
        expression_id = str(value.get("id") or "").strip()
        semantic = str(value.get("semantic") or "").strip()
        constraints = value.get("constraints")
        if not expression_id:
            raise GrammarValidationError("GRG expression id is required")
        if not semantic:
            raise GrammarValidationError(f"GRG semantic missing for {expression_id}")
        if not isinstance(constraints, Mapping):
            raise GrammarValidationError(
                f"GRG constraints must be an object for {expression_id}")
        if not constraints:
            raise GrammarValidationError(
                f"GRG constraints must not be empty for {expression_id}")
        native_refs = {
            str(key): str(item)
            for key, item in value.items()
            if key.startswith("native_") and key.endswith("_ref") and item
        }
        return Expression(
            expression_id=expression_id,
            semantic=semantic,
            pattern=str(value.get("pattern") or ""),
            constraints=deepcopy(dict(constraints)),
            ruling_ref=str(value.get("ruling_ref") or ""),
            evidence_gate=str(value.get("evidence_gate") or ""),
            tag=str(value.get("tag") or semantic),
            native_refs=native_refs,
        )


@dataclass(frozen=True)
class ConstraintResult:
    key: str
    expected: Any
    actual: Any
    passed: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "expected": self.expected,
            "actual": self.actual,
            "matched": self.passed,
        }


@dataclass(frozen=True)
class ExpressionMatch:
    expression_id: str
    semantic: str
    tag: str
    grammar_hash: str
    native_refs: Mapping[str, str]
    ruling_ref: str
    evidence_gate: str
    constraint_results: tuple[ConstraintResult, ...]
    status: str = "candidate"
    evidence_gate_status: str = "not_evaluated"

    @property
    def native_ref(self) -> str:
        """Compatibility view; the mapping retains every native reference."""
        return next(iter(self.native_refs.values()), "")

    @property
    def evidence_ref(self) -> str:
        return (f"grg://sha256/{self.grammar_hash}/expressions/"
                f"{quote(self.expression_id, safe='._-')}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "expression_id": self.expression_id,
            "semantic": self.semantic,
            "tag": self.tag,
            "grammar_hash": self.grammar_hash,
            "native_refs": dict(self.native_refs),
            "native_ref": self.native_ref,
            "ruling_ref": self.ruling_ref,
            "evidence_gate": self.evidence_gate,
            "evidence_gate_status": self.evidence_gate_status,
            "status": self.status,
            "evidence_ref": self.evidence_ref,
            "constraints": [x.to_dict() for x in self.constraint_results],
        }


@dataclass(frozen=True)
class Grammar:
    expressions: tuple[Expression, ...]
    payload: Mapping[str, Any]
    sha256: str
    source: str = ""

    @staticmethod
    def from_mapping(value: Mapping[str, Any], *, source: str = "") -> "Grammar":
        if not isinstance(value, Mapping):
            raise GrammarValidationError("GRG grammar root must be an object")
        if str(value.get("schema") or "") != GRAMMAR_SCHEMA:
            raise GrammarValidationError(
                f"Unsupported GRG schema: {value.get('schema')!r}")
        raw_expressions = value.get("expressions")
        if not isinstance(raw_expressions, list):
            raise GrammarValidationError("GRG expressions must be an array")
        if not all(isinstance(item, Mapping) for item in raw_expressions):
            raise GrammarValidationError("Every GRG expression must be an object")
        expressions = tuple(Expression.from_mapping(x) for x in raw_expressions)
        ids = [x.expression_id for x in expressions]
        if len(ids) != len(set(ids)):
            raise GrammarValidationError("Duplicate GRG expression id")
        payload = deepcopy(dict(value))
        return Grammar(
            expressions=expressions,
            payload=payload,
            sha256=canonical_sha256(payload),
            source=source,
        )

    def __len__(self) -> int:
        return len(self.expressions)

    def evaluate(self, descriptor: Mapping[str, Any]) -> tuple[ExpressionMatch, ...]:
        from .evaluator import evaluate
        return evaluate(self, descriptor)
