"""Declarative GRG constraint evaluation without geological product decisions."""
from __future__ import annotations

from typing import Any, Mapping

from .model import ConstraintResult, ExpressionMatch, Grammar


def _actual_value(desc: Mapping[str, Any], key: str) -> Any:
    """Expose derived values used by the legacy descriptor contract."""
    if key == "accompanying_dot_rails":
        return sum(1 for rail in desc.get("rails", [])
                   if rail.get("rhythm") == "dotted")
    if key == "lateral_features":
        return desc.get(key, [])
    return desc.get(key)


def constraint_match(desc: Mapping[str, Any], key: str, expected: Any) -> bool:
    actual = _actual_value(desc, key)
    if key == "tick_count_each":
        groups = desc.get("tick_groups", [])
        return bool(groups) and all(g["count"] == expected for g in groups)
    if key == "non_main_rail_rhythm":
        return any(rail.get("rhythm") == expected and not rail.get("is_main")
                   for rail in desc.get("rails", []))
    if key == "tick_side":
        return any(group.get("side") == expected
                   for group in desc.get("tick_groups", []))
    if key == "triangle_max_w":
        triangles = desc.get("triangles", [])
        return bool(triangles) and all(t["w"] <= expected for t in triangles)
    if key == "triangle_min_w":
        triangles = desc.get("triangles", [])
        return bool(triangles) and all(t["w"] >= expected for t in triangles)
    if key == "accompanying_dot_rails":
        return (actual == 0) if expected == 0 else (actual >= expected)
    if key == "lateral_features":
        above = [x for x in actual if x.get("side") == "above" and x.get("dir")]
        below = [x for x in actual if x.get("side") == "below" and x.get("dir")]
        return len(actual) == 2 and len(above) == 1 and len(below) == 1
    if key == "primitive_types":
        actual_types = set(desc.get("unified_types", []) or desc.get("primitive_types", []))
        expected_types = set(expected)
        return bool(actual_types & expected_types)
    if key == "arrangement":
        actual_arrangement = desc.get("arrangement", "unknown")
        if isinstance(expected, list):
            return actual_arrangement in expected
        return actual_arrangement == expected
    if key == "period_range_px":
        period = desc.get("dominant_period_px", 0.0)
        if isinstance(expected, list) and len(expected) == 2:
            low, high = expected
            return low <= period <= high
        return False
    if key == "motif_density_range":
        motifs = desc.get("n_motifs", 0)
        region = desc.get("region_size", [1, 1])
        density = motifs / max(1, region[0] * region[1])
        if isinstance(expected, list) and len(expected) == 2:
            low, high = expected
            return low <= density <= high
        return False
    if isinstance(expected, str) and expected.startswith(">="):
        try:
            return actual is not None and float(actual) >= float(expected[2:])
        except (TypeError, ValueError):
            return False
    if isinstance(expected, list):
        return actual in expected
    return actual == expected


def evaluate(grammar: Grammar, descriptor: Mapping[str, Any]) -> tuple[ExpressionMatch, ...]:
    """Return every match in declaration order, including ambiguous matches.

    This function never invokes legacy semantic rules and never marks an
    evidence gate as satisfied. It is deliberately not a product classifier.
    """
    if not isinstance(descriptor, Mapping):
        raise TypeError("GRG descriptor must be a mapping")
    matches = []
    for expression in grammar.expressions:
        results = tuple(
            ConstraintResult(
                key=key,
                expected=expected,
                actual=_actual_value(descriptor, key),
                passed=constraint_match(descriptor, key, expected),
            )
            for key, expected in expression.constraints.items()
        )
        if all(x.passed for x in results):
            matches.append(ExpressionMatch(
                expression_id=expression.expression_id,
                semantic=expression.semantic,
                tag=expression.tag,
                grammar_hash=grammar.sha256,
                native_refs=dict(expression.native_refs),
                ruling_ref=expression.ruling_ref,
                evidence_gate=expression.evidence_gate,
                constraint_results=results,
            ))
    return tuple(matches)
