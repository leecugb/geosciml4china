"""Cross-era juxtaposed and composite native age-code regression tests."""
import pytest

from geosciml4china import temporal
from geosciml4china.calibrate.gzbd import (
    _significant_age_gap_units,
    _strict_age_gap_value,
)


def unit(code, *, name="", layer="沉积"):
    return {"code": code, "name": name, "layer": layer}


@pytest.mark.parametrize("code,span,ranks", [
    ("P3T1g", (703.0, 801.0), (703.0, 801.0)),
    ("E3N1t", (1103.0, 1201.0), (1103.0, 1201.0)),
    ("P3qwt+T1jc+P3T1g", (703.0, 801.0), (703.0, 801.0, 703.0, 801.0)),
    ("T2-3k+T3h", (802.0, 803.0), (802.5, 803.0)),
    ("E1tz+E2b", (1101.0, 1102.0), (1101.0, 1102.0)),
    ("P3-T1g", (703.0, 801.0), (703.0, 801.0)),
    ("Pt1K", (101.0, 101.0), (101.0,)),
    ("C1-2a1", (601.0, 602.0), (601.5,)),
    ("Qp3X", (1330.0, 1330.0), (1330.0,)),
    ("→(Qp↑3→-Qh)↑eol+pl", (1330.0, 1340.0), (1330.0, 1340.0)),
])
def test_cross_era_span_and_complete_rank_coverage(code, span, ranks):
    assert temporal.age_span_from_code(code) == span
    assert temporal.unit_age_ranks(code) == ranks


def test_unknown_composite_member_fails_closed_instead_of_being_dropped():
    assert temporal.age_span_from_code("P3T1g+T1jc+X2") is None
    assert temporal.unit_age_ranks("P3T1g+T1jc+X2") == ()
    assert temporal.age_span_from_code("") is None
    assert temporal.unit_age_ranks("") == ()


def test_q_lambda_p1_keeps_role_aware_terminal_resolution():
    intrusive = unit("QλP1", name="二叠纪潜流纹岩", layer="侵入")
    resolved = temporal.resolve_unit_age(intrusive)
    assert resolved.full_code_span == (1300.0, 1340.0)
    assert resolved.span == (701.0, 701.0)
    assert resolved.selected_code == "P1"
    assert temporal.unit_age_ranks_of(intrusive) == (701.0,)


def test_name_only_age_resolution_supplies_single_rank():
    assert temporal.unit_age_ranks_of(unit("", name="白垩系地层")) == (1000.0,)
    conflict = unit("QλP1", name="", layer="侵入")
    assert temporal.unit_age_ranks_of(conflict) == ()


def test_p3_t1_to_e3_n1_has_real_cross_era_gap_302():
    left = [unit("P3T1g")]
    right = [unit("E3N1t")]
    assert temporal.strict_younger_side(left, right) == "right"
    assert _strict_age_gap_value(left, right) == 302.0
    assert _significant_age_gap_units(left, right) is True


@pytest.mark.parametrize("left_code,right_code,young_side", [
    ("P3T1g", "T2-3k", "right"),
    ("P3qwt+T1jc+P3T1g", "T2-3k+T3h", "right"),
    ("E3N1t", "N2p", "right"),
    ("N2p", "E3N1t", "left"),
])
def test_contiguous_cross_era_unit_pairs_do_not_create_false_gap(
        left_code, right_code, young_side):
    left = [unit(left_code)]
    right = [unit(right_code)]
    assert temporal.strict_younger_side(left, right) == young_side
    assert _strict_age_gap_value(left, right) == 1.0
    assert _significant_age_gap_units(left, right) is False


def test_e1_e2_to_n2_keeps_missing_stage_support_with_correct_gap_100():
    left = [unit("E1tz+E2b")]
    right = [unit("N2p")]
    assert _strict_age_gap_value(left, right) == 100.0
    assert _significant_age_gap_units(left, right) is True


def test_era_band_and_simple_large_gap_rules_are_preserved():
    permian = [unit("P3dh")]
    jurassic = [unit("J1bs")]
    assert _strict_age_gap_value(permian, jurassic) == 198.0
    assert _significant_age_gap_units(permian, jurassic) is True
    neogene = [unit("N2p")]
    carboniferous = [unit("C2q")]
    assert _strict_age_gap_value(neogene, carboniferous) == 600.0
    assert _significant_age_gap_units(neogene, carboniferous) is True


def test_parent_child_overlap_remains_directionless_and_not_significant():
    parent = [unit("C")]
    child = [unit("C2")]
    assert _strict_age_gap_value(parent, child) is None
    assert _significant_age_gap_units(parent, child) is False


def test_cross_era_ablation_restores_frozen_prefix_only_baseline(monkeypatch):
    monkeypatch.setenv("G4C_ABLATE", "cross_era")
    left = [unit("P3T1g")]
    right = [unit("T2-3k")]
    assert temporal.age_span_from_code("P3T1g") == (703.0, 703.0)
    assert _strict_age_gap_value(left, right) == 99.0
    assert _significant_age_gap_units(left, right) is True
    monkeypatch.setenv("G4C_ABLATE", "name,aux")
    assert temporal.age_span_from_code("P3T1g") == (703.0, 801.0)
    assert _significant_age_gap_units(left, right) is False
