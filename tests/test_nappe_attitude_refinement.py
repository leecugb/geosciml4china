"""Human-confirmed nappe + normal-attitude refinement contracts."""
from geosciml4china.calibrate.graphics import is_nappe_semantic
from geosciml4china.calibrate.gzeeb import verified_nappe_attitude_refinement
from geosciml4china.calibrate.relations import semantic_relation
from geosciml4china.convert.mapping import faulttype_by_semantics


def test_nappe_normal_refinement_requires_all_three_components():
    assert verified_nappe_attitude_refinement(
        "推覆体边界", "正断层产状点", human_verified=True) == "推覆体边界（正断层产状）"
    assert verified_nappe_attitude_refinement(
        "推覆体边界", "正断层产状点", human_verified=False) == ""
    assert verified_nappe_attitude_refinement(
        "推覆体边界", "逆断层产状点", human_verified=True) == ""
    assert verified_nappe_attitude_refinement(
        "断层泛称", "正断层产状点", human_verified=True) == ""


def test_nappe_refinement_keeps_base_gate_and_thrust_mapping():
    semantic = "推覆体边界（正断层产状）"
    assert is_nappe_semantic(semantic)
    assert not is_nappe_semantic("复合断层（逆-右行）")
    assert faulttype_by_semantics(semantic) == "thrust_fault"
    assert semantic_relation("推覆体边界", semantic, domain="fault") == "compatible_refinement"
    assert semantic_relation(semantic, "推覆体边界", domain="fault") == "compatible_refinement"
    # 未参数化的推覆×正仍是独立运动学张力，不被新细化规则吞掉。
    assert semantic_relation("推覆体边界", "正断层", domain="fault") == "distinct"
