# -*- coding: utf-8 -*-
"""Guards for augmenting an existing strong in-band a-b into a-b-a."""
from geosciml4china.calibrate.auxchain import (
    inband_ab_augmentation_verdict,
    lower_band_extended_augmentation_verdict,
    weak_long_arm_augmentation_verdict,
)


def test_f049_a240_can_augment_a241_b243():
    # CHFCAC 000241 + 000244 + 000242; both arms are below 8000 m.
    assert inband_ab_augmentation_verdict(
        -1, -1, 1, 14295, 5228, 11523, 2814.418, 6772.807) == "逆断层产状点"


def test_inband_augmentation_requires_same_a_side_and_b_strictly_between():
    assert not inband_ab_augmentation_verdict(
        -1, 1, 1, 14295, 5228, 11523, 2814.418, 6772.807)
    assert not inband_ab_augmentation_verdict(
        -1, -1, 1, 14295, 5228, 15000, 2814.418, 6772.807)
    assert not inband_ab_augmentation_verdict(
        -1, -1, 1, 14295, 5228, 5228, 2814.418, 6772.807)


def test_inband_augmentation_checks_each_arm_not_full_a_a_span():
    # The a-a span may exceed 8000 m while both a-b arms remain legal.
    assert inband_ab_augmentation_verdict(
        -1, -1, 1, 14295, 5228, 11523, 2814.418, 6772.807)
    assert not inband_ab_augmentation_verdict(
        -1, -1, 1, 14295, 5228, 11523, 2814.418, 8000.001)


def test_inband_augmentation_fails_closed_on_invalid_numbers_and_sides():
    assert not inband_ab_augmentation_verdict(
        None, -1, 1, 14295, 5228, 11523, 2814.418, 6772.807)
    assert not inband_ab_augmentation_verdict(
        -1, -1, 1, 14295, 5228, 11523, 0, 6772.807)
    assert inband_ab_augmentation_verdict(
        1, 1, 1, 14295, 5228, 11523, 2814.418, 6772.807) == "正断层产状点"


def lower_extended_case(**changes):
    values = dict(
        existing_a_side=1, candidate_a_side=1, b_side=-1,
        existing_a_arc=67989, candidate_a_arc=57037, b_arc=62847,
        existing_arm_m=5166.483, candidate_arm_m=5796.412,
        existing_arc_arm_m=5142, candidate_arc_arm_m=5810,
        distance_m=48.5, lower_bound_m=63.36, tick_fault_angle_deg=81.454,
    )
    values.update(changes)
    return values


def test_a257_lower_band_extended_augmentation_is_legal():
    assert lower_band_extended_augmentation_verdict(
        **lower_extended_case()) == "逆断层产状点"


def test_lower_extended_augmentation_preserves_lower_band_and_direction_guards():
    assert not lower_band_extended_augmentation_verdict(
        **lower_extended_case(distance_m=63.36))
    assert not lower_band_extended_augmentation_verdict(
        **lower_extended_case(tick_fault_angle_deg=69.9))
    assert not lower_band_extended_augmentation_verdict(
        **lower_extended_case(candidate_a_side=-1))


def test_lower_extended_augmentation_checks_metric_arc_and_minimum_arms():
    assert not lower_band_extended_augmentation_verdict(
        **lower_extended_case(candidate_arc_arm_m=8000.01))
    assert not lower_band_extended_augmentation_verdict(
        **lower_extended_case(candidate_arm_m=8000.01))
    assert not lower_band_extended_augmentation_verdict(
        **lower_extended_case(candidate_arm_m=199.9))


def test_lower_extended_augmentation_requires_b_between_and_finite_evidence():
    assert not lower_band_extended_augmentation_verdict(
        **lower_extended_case(b_arc=70000))
    assert not lower_band_extended_augmentation_verdict(
        **lower_extended_case(distance_m=float("nan")))


def weak_long_case(**changes):
    values = dict(
        existing_a_side=-1, candidate_a_side=-1, b_side=1,
        existing_a_arc=36332, candidate_a_arc=20227, b_arc=28751,
        existing_arm_m=7575.220, candidate_arm_m=8400.073,
        existing_arc_arm_m=7581, candidate_arc_arm_m=8524,
        fault_length_m=55400, candidate_tick_angle_deg=82.712,
    )
    values.update(changes)
    return values


def test_a272_unique_weak_long_arm_augmentation_is_legal():
    assert weak_long_arm_augmentation_verdict(**weak_long_case()) == "逆断层产状点"


def test_weak_long_arm_requires_short_existing_arm_and_adaptive_candidate_cap():
    assert not weak_long_arm_augmentation_verdict(**weak_long_case(candidate_arm_m=8000))
    assert not weak_long_arm_augmentation_verdict(**weak_long_case(existing_arm_m=8000.01))
    assert not weak_long_arm_augmentation_verdict(**weak_long_case(candidate_arm_m=20000.01))
    assert not weak_long_arm_augmentation_verdict(**weak_long_case(candidate_arc_arm_m=20001))


def test_weak_long_arm_preserves_side_arc_and_high_angle_guards():
    assert not weak_long_arm_augmentation_verdict(**weak_long_case(candidate_a_side=1))
    assert not weak_long_arm_augmentation_verdict(**weak_long_case(b_arc=40000))
    assert not weak_long_arm_augmentation_verdict(**weak_long_case(candidate_tick_angle_deg=69.9))


def test_weak_long_arm_rejects_degenerate_or_nonfinite_evidence():
    assert not weak_long_arm_augmentation_verdict(**weak_long_case(candidate_arm_m=199.9))
    assert not weak_long_arm_augmentation_verdict(
        **weak_long_case(candidate_tick_angle_deg=float("nan")))


def test_a95_in_band_long_arm_vacancy_has_same_legal_geometry():
    # Band membership is intentionally not an argument: in-band isolation is
    # eligible too, while the existing out member keeps the result weak.
    assert weak_long_arm_augmentation_verdict(
        existing_a_side=-1, candidate_a_side=-1, b_side=1,
        existing_a_arc=5322, candidate_a_arc=19064, b_arc=10529,
        existing_arm_m=5279.760, candidate_arm_m=8501.623,
        existing_arc_arm_m=5207, candidate_arc_arm_m=8535,
        fault_length_m=29500, candidate_tick_angle_deg=88.729) == "逆断层产状点"
