"""L1c certainty transitions and b-out long-arm second-pass guards."""
from __future__ import annotations

import math

from shapely.geometry import LineString, MultiLineString

from geosciml4china.calibrate.entities import (
    certainty_transition_evidence, line_style_compatible)
from geosciml4china.calibrate.auxchain import second_pass_long_arm_verdict


def row(**changes):
    base = {
        "GZEAB": "F19", "linetype": 1, "aux_linetype": 0, "aux_flag": 0,
        "GZECD": "360", "GZECE": 70.0, "GZELD": "109", "GZEEE": "101",
        "GZAG": "101", "GZEEC": "106", "GZEKG": "133000",
        "KCDDEF": 39.9875, "width": 0.3, "color": 6,
    }
    base.update(changes)
    return base


def test_l1c_accepts_only_same_named_continuous_solid_dashed_endpoint():
    a = LineString([(0, 0), (1, 0)])
    b = LineString([(2, 0), (1, 0)])
    evidence = certainty_transition_evidence(
        row(GZECE="70.0"), row(linetype=2, GZECE=70), a, b, 100000, 100000)
    assert evidence is not None
    assert evidence["endpoint_a"] == evidence["endpoint_b"] == 1
    assert evidence["endpoint_distance_m"] == evidence["tangent_diff_deg"] == 0
    # The ordinary line-style gate remains unchanged.
    assert not line_style_compatible(row(), row(linetype=2))


def test_l1c_rejects_name_attribute_aux_gap_bend_and_multipart():
    a = LineString([(0, 0), (1, 0)])
    b = LineString([(2, 0), (1, 0)])
    assert certainty_transition_evidence(row(), row(linetype=2, GZEAB="other"),
                                         a, b, 100000, 100000) is None
    assert certainty_transition_evidence(row(), row(linetype=2, GZECE=60),
                                         a, b, 100000, 100000) is None
    assert certainty_transition_evidence(row(), row(linetype=2, aux_linetype=1),
                                         a, b, 100000, 100000) is None
    assert certainty_transition_evidence(row(linetype=2), row(linetype=2),
                                         a, b, 100000, 100000) is None
    gap = LineString([(2.00002, 0), (1.00002, 0)])
    assert certainty_transition_evidence(row(), row(linetype=2),
                                         a, gap, 100000, 100000) is None
    bent = LineString([(2, 1), (1, 0)])
    assert certainty_transition_evidence(row(), row(linetype=2),
                                         a, bent, 100000, 100000) is None
    multi = MultiLineString([[(2, 0), (1.5, 0)], [(1.5, 0), (1, 0)]])
    assert certainty_transition_evidence(row(), row(linetype=2),
                                         a, multi, 100000, 100000) is None


def test_l1c_rejects_duplicate_or_otherwise_ambiguous_endpoint_matches():
    a = LineString([(0, 0), (1, 0)])
    duplicate_reversed = LineString([(0, 0), (1, 0)])
    assert certainty_transition_evidence(row(), row(linetype=2),
                                         a, duplicate_reversed, 100000, 100000) is None


def long_arm(**changes):
    values = dict(
        a_sides=[-1, -1], b_side=1,
        member_arcs=[1000.0, 5000.0, 10000.0],
        sheet_arms=[4500.0, 5500.0], fault_length_m=46000.0,
        a_direction_measures=[85.0, 86.0], b_direction_measure=3.0)
    values.update(changes)
    return second_pass_long_arm_verdict(**values)


def test_b_out_long_arm_accepts_same_side_centered_strong_pair():
    assert long_arm() == "逆断层产状点"
    assert long_arm(a_sides=[1, 1], b_side=1) == "正断层产状点"


def test_b_out_long_arm_rejects_side_center_geometry_cap_and_direction_failures():
    assert long_arm(a_sides=[-1, 1]) == ""
    assert long_arm(member_arcs=[1000.0, 11000.0, 10000.0]) == ""
    assert long_arm(sheet_arms=[199.9, 5500.0]) == ""
    assert long_arm(sheet_arms=[4500.0, 20000.1]) == ""
    assert long_arm(member_arcs=[0.0, 10000.0, 31000.0],
                    sheet_arms=[4500.0, 5500.0]) == ""
    assert long_arm(fault_length_m=10000.0,
                    member_arcs=[1000.0, 5000.0, 14000.0]) == ""  # 9000m arc > 8000m cap
    assert long_arm(sheet_arms=[3000.0, 3500.0],
                    member_arcs=[1000.0, 4000.0, 8000.0]) == ""
    assert long_arm(a_direction_measures=[69.9, 86.0]) == ""
    assert long_arm(b_direction_measure=45.1) == ""
    assert long_arm(a_direction_measures=[math.nan, 86.0]) == ""
