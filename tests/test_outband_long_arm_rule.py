# -*- coding: utf-8 -*-
"""Adaptive long-arm a-b-a distance guards."""
from geosciml4china.calibrate.auxchain import (
    is_long_arm_ab_a_candidate,
    outband_long_arm_cap_m,
    resolve_long_arm_sides,
)


def test_long_arm_cap_is_bounded_and_adaptive():
    assert outband_long_arm_cap_m(0) == 8000.0
    assert outband_long_arm_cap_m(10000) == 8000.0
    assert outband_long_arm_cap_m(33496) == 16748.0
    assert outband_long_arm_cap_m(100000) == 20000.0
    assert outband_long_arm_cap_m(None) == 8000.0


def test_f018_style_long_arm_triplet_is_eligible():
    assert is_long_arm_ab_a_candidate(
        16644, [10792, 19296, 27497], [199, 199, 199], 33496)


def test_long_arm_rejects_single_a_b_outside_b_and_over_cap():
    assert not is_long_arm_ab_a_candidate(9000, [1, 2], [1, 1], 33496)
    assert not is_long_arm_ab_a_candidate(16644, [10792, 5000, 27497], [199, 199, 199], 33496)
    assert not is_long_arm_ab_a_candidate(17000, [10792, 19296, 27497], [199, 199, 199], 33496)


def test_b235_cross_segment_arms_are_within_cap_even_when_a_a_span_exceeds_20km():
    # a1-a236 full span is 23363m, but each a-b arm is below the 20000m cap.
    assert is_long_arm_ab_a_candidate(
        12210.411, [7601, 18291, 29362], [237, 236, 236], 51230)


def test_long_arm_allows_same_entity_cross_segment_when_geometry_valid():
    assert is_long_arm_ab_a_candidate(
        12210.411, [7601, 18291, 29362], [237, 236, 236], 51230)
    assert not is_long_arm_ab_a_candidate(8000, [10792, 19296, 27497], [199, 199, 199], 33496)
    assert not is_long_arm_ab_a_candidate(16644, [10792, 19296, 27497], [199, 199, 199], 0)


def test_b235_gap_fallback_preserves_the_valid_arm_and_uses_native_side_only_on_gap():
    pairs = [(1, -1, "同股锚定"),
             (None, None, "两段局部无连接（间距1439m>500m）")]
    assert resolve_long_arm_sides(pairs, [1, 1], -1) == ([1, 1], -1, True)


def test_gap_fallback_does_not_repair_an_unrelated_failed_arm():
    pairs = [(None, None, "同股锚定"),
             (None, None, "两段局部无连接（间距1439m>500m）")]
    assert resolve_long_arm_sides(pairs, [1, 1], -1) is None


def test_gap_fallback_rejects_conflicting_or_degenerate_side_evidence():
    for reason in ("两法冲突：虚拟seg=同侧 / b股=异侧", "虚拟 seg 腿退化（<1m）",
                   "跨实体组合（追索规则限同实体）"):
        pairs = [(None, None, reason),
                 (None, None, "两段局部无连接（间距1439m>500m）")]
        assert resolve_long_arm_sides(pairs, [1, 1], -1) is None


def test_long_arm_side_resolution_rejects_missing_native_and_inconsistent_b_sides():
    gap = (None, None, "两段局部无连接（间距1439m>500m）")
    assert resolve_long_arm_sides([(1, -1, "同股锚定"), gap], [1, ""], -1) is None
    assert resolve_long_arm_sides([(1, -1, "同股锚定"), (1, 1, "互验一致")],
                                  [1, 1], -1) is None


def test_long_arm_side_resolution_keeps_valid_pairs_without_fallback():
    assert resolve_long_arm_sides([(-1, 1, "同股锚定"), (-1, 1, "互验一致")],
                                  [-1, -1], 1) == ([-1, -1], 1, False)
