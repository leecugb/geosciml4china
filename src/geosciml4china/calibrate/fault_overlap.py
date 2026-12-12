"""Strict, evidence-bearing line overlap assessment for boundary/fault pairs.

A wide buffer is a candidate generator only.  Automatic fault-contact routing
requires an exact shared subline or a conservatively tight, full-path match.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

import numpy as np

CANDIDATE_BUFFER_M = 100.0
CANDIDATE_MIN_COVERAGE = 0.9
EXACT_MIN_COVERAGE = 0.9
TIGHT_BUFFER_M = 1.0
TIGHT_MIN_COVERAGE = 0.9
MAX_DISTANCE_M = 2.0


@dataclass(frozen=True)
class FaultOverlapEvidence:
    status: str
    boundary_length_m: float = 0.0
    candidate_coverage: float | None = None
    exact_shared_length_m: float = 0.0
    exact_coverage: float = 0.0
    tight_coverage: float = 0.0
    max_distance_m: float | None = None
    matched_fault_refs: tuple[str, ...] = ()
    outside_max_tolerance_length_m: float | None = None

    @property
    def confirmed(self) -> bool:
        return self.status in ("exact_shared", "tight_coincident")

    def with_matches(self, refs) -> "FaultOverlapEvidence":
        return FaultOverlapEvidence(
            self.status, self.boundary_length_m, self.candidate_coverage,
            self.exact_shared_length_m, self.exact_coverage,
            self.tight_coverage, self.max_distance_m, tuple(refs),
            self.outside_max_tolerance_length_m)

    def columns(self) -> dict[str, Any]:
        return {
            "fault_overlap_status": self.status,
            "fault_boundary_length_m": self.boundary_length_m,
            "fault_candidate_coverage": self.candidate_coverage,
            "fault_exact_shared_length_m": self.exact_shared_length_m,
            "fault_exact_coverage": self.exact_coverage,
            "fault_tight_coverage": self.tight_coverage,
            "fault_max_distance_m": self.max_distance_m,
            "fault_outside_2m_length_m": self.outside_max_tolerance_length_m,
            "fault_matched_refs": "|".join(self.matched_fault_refs),
        }


def _directed_max_distance(boundary: Any, fault_union: Any) -> float:
    """Sampled boundary->fault maximum distance; full fault length is irrelevant."""
    length = boundary.length
    count = max(21, min(501, int(length / 5.0) + 1))
    return max(fault_union.distance(boundary.interpolate(v))
               for v in np.linspace(0.0, length, count))


def assess_fault_overlap(
    boundary_m: Any,
    fault_union_m: Any,
    fault_candidate_buffer: Any,
    fault_tight_buffer: Any,
    fault_max_buffer: Any = None,
) -> FaultOverlapEvidence:
    """Assess one metric-scaled boundary against the measured-fault union.

    ``exact_shared`` and ``tight_coincident`` are the only auto-confirming
    states.  ``proximity_only`` means the wide candidate buffer fired but no
    strict shared-path evidence supports fault-contact classification.
    """
    if fault_union_m is None or fault_candidate_buffer is None:
        return FaultOverlapEvidence("unavailable")
    if boundary_m is None or boundary_m.is_empty:
        return FaultOverlapEvidence("invalid_boundary")
    length = float(boundary_m.length)
    if not math.isfinite(length) or length <= 1e-9:
        return FaultOverlapEvidence("invalid_boundary")

    candidate = boundary_m.intersection(fault_candidate_buffer).length / length
    if candidate < CANDIDATE_MIN_COVERAGE:
        return FaultOverlapEvidence(
            "below_candidate_threshold", length, candidate_coverage=candidate)

    exact_length = float(boundary_m.intersection(fault_union_m).length)
    exact_coverage = exact_length / length
    if exact_coverage >= EXACT_MIN_COVERAGE:
        return FaultOverlapEvidence(
            "exact_shared", length, candidate, exact_length, exact_coverage,
            1.0, 0.0)

    tight = (boundary_m.intersection(fault_tight_buffer).length / length
             if fault_tight_buffer is not None else 0.0)
    outside = None
    max_distance = None
    if tight >= TIGHT_MIN_COVERAGE:
        if fault_max_buffer is None:
            fault_max_buffer = fault_union_m.buffer(MAX_DISTANCE_M)
        # Continuous geometry gate: no measurable subline may fall outside the
        # 2 m envelope.  Sampled distance is diagnostic only, not the decision.
        outside = float(boundary_m.difference(fault_max_buffer).length)
        max_distance = _directed_max_distance(boundary_m, fault_union_m)
    if tight >= TIGHT_MIN_COVERAGE and outside <= 1e-9:
        return FaultOverlapEvidence(
            "tight_coincident", length, candidate, exact_length,
            exact_coverage, tight, max_distance, (), outside)
    return FaultOverlapEvidence(
        "proximity_only", length, candidate, exact_length, exact_coverage,
        tight, max_distance, (), outside)


def fault_overlap_columns_confirmed(row) -> bool:
    """Revalidate persisted CSV evidence; candidate proximity never qualifies."""
    status = str(row.get("fault_overlap_status") or "").strip()
    try:
        length = float(row.get("fault_boundary_length_m") or 0.0)
    except (TypeError, ValueError):
        return False
    if not math.isfinite(length) or length <= 0.0:
        return False
    try:
        if status == "exact_shared":
            return (float(row.get("fault_exact_shared_length_m") or 0.0) > 0.0
                    and float(row.get("fault_exact_coverage") or 0.0)
                    >= EXACT_MIN_COVERAGE)
        if status == "tight_coincident":
            outside = float(row.get("fault_outside_2m_length_m"))
            return (float(row.get("fault_tight_coverage") or 0.0)
                    >= TIGHT_MIN_COVERAGE and math.isfinite(outside)
                    and outside <= 1e-9)
    except (TypeError, ValueError):
        return False
    return False


def fault_overlap_evidence_refs(row) -> tuple[str, ...]:
    """Preserve the actual spatial ruling and matched native fault references."""
    if not fault_overlap_columns_confirmed(row):
        return ()
    status = str(row.get("fault_overlap_status") or "").strip()
    refs = [f"fault_overlap:{status}"]
    for ref in str(row.get("fault_matched_refs") or "").split("|"):
        ref = ref.strip()
        if ref:
            refs.append(ref if ref.startswith("FBA003:") else f"FBA003:{ref}")
    return tuple(refs)


__all__ = [
    "CANDIDATE_BUFFER_M", "CANDIDATE_MIN_COVERAGE", "EXACT_MIN_COVERAGE",
    "TIGHT_BUFFER_M", "TIGHT_MIN_COVERAGE", "MAX_DISTANCE_M",
    "FaultOverlapEvidence", "assess_fault_overlap",
    "fault_overlap_columns_confirmed", "fault_overlap_evidence_refs",
]
