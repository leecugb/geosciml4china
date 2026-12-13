"""Pure GRG ranking arithmetic, kept separate from hard candidate constraints."""
from __future__ import annotations

from typing import Any, Mapping


def semantic_adjustment(query: Mapping[str, Any], candidate: Mapping[str, Any]) -> float:
    adjustment = 0.0
    query_sense = query.get("strike_slip_sense", "")
    candidate_sense = candidate.get("strike_slip_sense", "")
    if query_sense and candidate_sense:
        adjustment = -2.0 if query_sense == candidate_sense else 18.0
    query_relation = query.get("arrow_tick_relation")
    candidate_relation = candidate.get("arrow_tick_relation")
    relations = ("same_side", "opposite_side")
    if (query_relation in relations and candidate_relation in relations
            and query_relation != candidate_relation):
        adjustment += 12.0
    return adjustment


def composite_score(
    registration: float,
    structural: float,
    query: Mapping[str, Any],
    candidate: Mapping[str, Any],
) -> float:
    """Reproduce matcher v11 ranking without calling it a hard semantic gate."""
    return (float(registration) + 0.06 * float(structural)
            + semantic_adjustment(query, candidate))
