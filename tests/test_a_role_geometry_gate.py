"""Geometric eligibility for a-role ambiguity, before size comparison."""
from geosciml4china.calibrate.auxchain import a_role_competition_allowed


def test_triangle_and_other_explicit_non_a_glyphs_cannot_compete():
    assert not a_role_competition_allowed("closed_marker")  # 168 triangle
    assert not a_role_competition_allowed("strike_dip")
    assert not a_role_competition_allowed("hook_component")
    assert not a_role_competition_allowed("single_stroke")


def test_true_double_tick_or_unknown_geometry_retains_conservative_ambiguity():
    assert a_role_competition_allowed("double_tick")
    assert a_role_competition_allowed("")
    assert a_role_competition_allowed("decode_failed")
    assert a_role_competition_allowed("complex")  # 175仍待视觉裁定，不武断放行
