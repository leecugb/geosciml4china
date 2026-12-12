"""Strict boundary/fault overlap geometry tests."""
from shapely.geometry import LineString
from shapely.ops import unary_union

from geosciml4china.calibrate.fault_overlap import (
    CANDIDATE_BUFFER_M,
    TIGHT_BUFFER_M,
    assess_fault_overlap,
)


def assess(boundary, faults):
    union = unary_union(faults) if faults else None
    return assess_fault_overlap(
        boundary, union,
        union.buffer(CANDIDATE_BUFFER_M) if union is not None else None,
        union.buffer(TIGHT_BUFFER_M) if union is not None else None,
    )


def test_exact_shared_subline_does_not_require_equal_feature_lengths():
    evidence = assess(
        LineString([(0, 0), (5, 0)]), [LineString([(0, 0), (10, 0)])])
    assert evidence.status == "exact_shared"
    assert evidence.confirmed
    assert evidence.exact_shared_length_m == 5
    assert evidence.exact_coverage == 1


def test_wide_buffer_alone_is_proximity_not_fault_contact():
    evidence = assess(
        LineString([(0, 50), (5, 50)]), [LineString([(0, 0), (10, 0)])])
    assert evidence.candidate_coverage == 1
    assert evidence.status == "proximity_only"
    assert not evidence.confirmed


def test_tight_full_path_match_can_confirm_digitising_roundoff():
    evidence = assess(
        LineString([(0, 0.5), (5, 0.5)]), [LineString([(0, 0), (10, 0)])])
    assert evidence.status == "tight_coincident"
    assert evidence.confirmed
    assert evidence.max_distance_m == 0.5


def test_crossing_and_endpoint_proximity_do_not_confirm_overlap():
    crossing = assess(
        LineString([(0, -5), (0, 5)]), [LineString([(-10, 0), (10, 0)])])
    endpoint = assess(
        LineString([(0, 1), (0, 30)]), [LineString([(0, 0), (10, 0)])])
    assert crossing.status == "proximity_only"
    assert endpoint.status == "proximity_only"
    assert not crossing.confirmed and not endpoint.confirmed


def test_short_outlier_outside_two_metres_blocks_tight_confirmation():
    boundary = LineString([
        (0, 0.5), (44, 0.5), (44.25, 3.5), (44.75, 3.5), (45, 0.5), (100, 0.5),
    ])
    evidence = assess(boundary, [LineString([(0, 0), (100, 0)])])
    assert evidence.tight_coverage >= 0.9
    assert evidence.outside_max_tolerance_length_m > 0
    assert evidence.status == "proximity_only"
    assert not evidence.confirmed


def test_no_fault_or_invalid_boundary_is_an_explicit_non_result():
    assert assess(LineString([(0, 0), (1, 0)]), []).status == "unavailable"
    union = unary_union([LineString([(0, 0), (1, 0)])])
    invalid = assess_fault_overlap(
        LineString([]), union, union.buffer(100), union.buffer(1))
    assert invalid.status == "invalid_boundary"
