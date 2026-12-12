"""Pure gate and scoring tests for the ductile t fingerprint."""
from __future__ import annotations

from geosciml4china.calibrate.tfp import group_reasons, pair_reasons, pair_score


def group(**changes):
    value = {
        "member_CHFCAC": ["000010", "000011", "000012"],
        "linetypes": [1, 1, 1], "point_counts": [2, 2, 2],
        "lengths_m": [241.391, 239.846, 181.347], "length_ratio": 1.3311,
        "parallel_diff_deg": 0.0, "max_pair_line_distance_m": 198.677,
        "host_distance_max_m": 125.0, "host_distance_min_m": 75.0,
        "host_distance_median_m": 90.0,
        "host_angles_deg": [41.062, 41.060, 41.060],
        "host_angle_median_deg": 41.062, "host_angle_spread_deg": 0.002,
        "host_fault_ids": ["F057"], "host_seg_indices": [64],
    }
    value.update(changes)
    return value


def test_group_gates_accept_registered_shape_not_hard_45_degree_window():
    assert group_reasons(group()) == []
    assert group_reasons(group(host_angle_median_deg=29.623,
                               host_angles_deg=[29.623] * 3,
                               host_angle_spread_deg=0.0)) == []


def test_group_gates_preserve_all_rejection_reasons():
    reasons = group_reasons(group(
        linetypes=[12, 12, 12], point_counts=[2, 3, 2],
        lengths_m=[700, 2400, 900], length_ratio=3.4,
        parallel_diff_deg=17.4, max_pair_line_distance_m=785.0,
        host_distance_max_m=170.0, host_angle_median_deg=5.0,
        host_angle_spread_deg=20.0, host_fault_ids=["F1", "F2"]))
    for expected in ("native_linetype", "point_count", "member_length",
                     "length_ratio", "parallel_diff", "pair_line_distance",
                     "host_distance", "host_angle_median", "host_angle_spread",
                     "host_not_unique"):
        assert expected in reasons


def test_pair_gates_and_coherence_score():
    other = group(member_CHFCAC=["000013", "000014", "000015"],
                  lengths_m=[240.850, 181.942, 242.318], length_ratio=1.3318,
                  host_angle_median_deg=29.623,
                  host_angles_deg=[29.623] * 3, host_angle_spread_deg=0.0)
    assert pair_reasons(group(), other) == []
    assert pair_score(group(), other)[0] < 1.0
    overlap = group(member_CHFCAC=["000010", "000011", "000013"])
    assert "member_overlap" in pair_reasons(group(), overlap)
    assert "host_mismatch" in pair_reasons(group(), group(host_fault_ids=["F001"]))
    assert "group_host_angle_diff" in pair_reasons(
        group(), group(host_angle_median_deg=60.0))
