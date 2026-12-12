"""Double-tick/fault high-angle relation tests."""
from geosciml4china.calibrate.auxchain import (
    direction_member_violation,
    direction_status_from_candidates,
    directional_chain_metric,
    ensure_association_schema,
    lower_band_completion_ok,
    promote_lower_band_structural_member,
    tick_angle_status,
    unoriented_angle_diff,
)
import pytest


def test_unoriented_tick_fault_angle_uses_zero_to_ninety_degrees():
    assert unoriented_angle_diff(0, 90) == 90
    assert unoriented_angle_diff(0, 0) == 0
    assert unoriented_angle_diff(179, 1) == 2
    assert unoriented_angle_diff(350, 10) == 20
    assert unoriented_angle_diff(69.3, 159.3) == pytest.approx(90)


def test_tick_angle_status_separates_review_from_parallel_conflict():
    assert tick_angle_status(90) == "perpendicular"
    assert tick_angle_status(85) == "perpendicular"
    assert tick_angle_status(70) == "high_angle"
    assert tick_angle_status(69.27) == "high_angle_review"
    assert tick_angle_status(44.9) == "near_parallel_conflict"
    assert tick_angle_status(None) == "not_evaluated"


def test_directional_chain_metrics_support_arrow_and_tick_independently():
    from shapely.geometry import LineString, Point
    chain = LineString([(0, 0), (100, 0)])
    point = Point(10, 10)
    arrow_ok, arrow_strong = directional_chain_metric(1894, 0, point, chain)
    arrow_bad, arrow_bad_strong = directional_chain_metric(1894, 180, point, chain)
    assert arrow_ok == pytest.approx(0) and arrow_strong
    assert arrow_bad == pytest.approx(180) and not arrow_bad_strong

    tick_ok, tick_strong = directional_chain_metric(1281, 0, point, chain)
    tick_bad, tick_bad_strong = directional_chain_metric(1281, 60, point, chain)
    assert tick_ok == pytest.approx(90) and tick_strong
    assert tick_bad == pytest.approx(30) and not tick_bad_strong


def test_direction_support_and_final_combination_guard():
    assert direction_status_from_candidates(2, ["F1"], "F1") == "unique_support"
    assert direction_status_from_candidates(2, ["F1"], "F2") == "unique_elsewhere_review"
    assert direction_status_from_candidates(2, ["F1", "F2"], "F1") == "ambiguous"
    assert direction_status_from_candidates(1, [], "F1") == "unsupported"
    assert direction_status_from_candidates(0, [], "F1") == "not_evaluated"
    assert direction_member_violation(1894, 91)
    assert direction_member_violation(1281, 44)
    assert not direction_member_violation(1894, 45)
    assert not direction_member_violation(1281, 45)
    assert not direction_member_violation(1281, None)


def test_lower_band_completion_requires_unique_structural_evidence():
    valid = dict(existing_side=1, candidate_side=1,
                 existing_arc=2671.0, candidate_arc=3549.0, b_arc=3194.0,
                 distance_m=50.3, lower_bound_m=68.0,
                 tick_fault_angle_deg=80.01)
    assert lower_band_completion_ok(**valid)
    assert not lower_band_completion_ok(**(valid | {"candidate_side": -1}))
    assert not lower_band_completion_ok(**(valid | {"candidate_arc": 2600.0}))
    assert not lower_band_completion_ok(**(valid | {"tick_fault_angle_deg": 69.9}))
    assert not lower_band_completion_ok(**(valid | {"distance_m": 68.0}))
    assert not lower_band_completion_ok(**(valid | {"distance_m": 200.0}))
    assert not lower_band_completion_ok(**(valid | {"candidate_side": None}))
    assert not lower_band_completion_ok(**(valid | {"tick_fault_angle_deg": None}))


def test_structural_completion_updates_final_attribution_without_rewriting_measurement():
    import pandas as pd
    assoc = pd.DataFrame([{
        "aux_idx": 1798, "dist_m": 50.3, "n_chains_band": 0,
        "dist_band_ok": "out", "method": "chain_nearest",
        "reattrib_basis": "", "direction_n": 0, "direction_fids": "",
        "direction_metrics": "", "direction_status": "not_evaluated",
    }])
    promote_lower_band_structural_member(assoc, 1798, "F096", 80.01)
    row = assoc.iloc[0]
    assert row.dist_m == 50.3 and row.n_chains_band == 0
    assert row.pre_structural_dist_band == "out"
    assert row.dist_band_ok == "structural_override"
    assert row.method == "structural_completion"
    assert row.direction_n == 1 and row.direction_fids == "F096"
    assert row.direction_metrics == "F096:80.010"
    assert row.direction_status == "unique_support"


def test_association_schema_survives_zero_conditional_reattribution_writes():
    import pandas as pd
    assoc = pd.DataFrame([{"aux_idx": 1, "fault_id": "F1"}])
    returned = ensure_association_schema(assoc)
    assert returned is assoc
    assert assoc["reattrib_basis"].tolist() == [""]
    assoc["reattrib_basis"] = "existing"
    ensure_association_schema(assoc)
    assert assoc["reattrib_basis"].tolist() == ["existing"]
