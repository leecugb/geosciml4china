# -*- coding: utf-8 -*-
"""Single-solid-line side-unit contact rules, including intrusive-age constraints."""
from geosciml4china.calibrate.gzbd import solid_side_contact_rule


def u(layer, q=False, code=""):
    return {"layer": layer, "quaternary": q, "code": code, "name": code}


def test_quaternary_side_wins_over_magmatic_side():
    assert solid_side_contact_rule([u("沉积", True)], [u("侵入")]) == \
        ("第四系界线", "第四系侧")
    assert solid_side_contact_rule([u("火山")], [u("变质", True)])[0] == "第四系界线"


def test_magmatic_younger_than_strata_supports_intrusive_contact():
    assert solid_side_contact_rule([u("侵入", code="γK1")], [u("沉积", code="C1x")]) == \
        ("侵入接触", "岩浆岩晚于被侵入地层（1001>601）")
    assert solid_side_contact_rule([u("火山", code="γK1")], [u("变质", code="C1x")])[0] == \
        "侵入接触"
    assert solid_side_contact_rule([u("侵入", code="γK1")], [u("火山", code="γK1")])[0] == \
        "侵入接触"
    assert solid_side_contact_rule([u("沉积")], [u("变质")]) == \
        ("整合接触", "两侧均为地层")


def test_younger_strata_over_older_intrusion_is_angular_unconformity():
    assert solid_side_contact_rule([u("侵入", code="γC1")], [u("沉积", code="N1d")]) == \
        ("角度不整合", "晚期地层覆盖早期侵入岩（1201>601）")


def test_coarse_parent_age_cannot_create_cover_or_intrusion_relation():
    from geosciml4china.calibrate.gzbd import (
        _strict_younger_side, magmatic_stratigraphic_age_relation)

    granite = u("侵入", code="γC")
    granite["name"] = "石炭纪花岗岩"
    late_strata = u("沉积", code="C2qj2")
    late_strata["name"] = "祁家沟组第二段"
    semantic, why = solid_side_contact_rule([granite], [late_strata])
    assert semantic == ""
    assert "区间重叠或包含" in why
    assert solid_side_contact_rule([late_strata], [granite])[0] == ""
    assert _strict_younger_side([granite], [late_strata]) == ""
    assert magmatic_stratigraphic_age_relation([granite], [late_strata])[0] == ""


def test_cross_era_average_cannot_outrank_contained_strata():
    from geosciml4china.calibrate.gzbd import magmatic_stratigraphic_age_relation

    relation, why = magmatic_stratigraphic_age_relation(
        [u("侵入", code="γC-P")], [u("沉积", code="C2l")])
    assert relation == ""
    assert "区间重叠或包含" in why


def test_disjoint_or_same_precision_age_intervals_remain_comparable():
    assert solid_side_contact_rule(
        [u("侵入", code="γC")], [u("沉积", code="P1s")])[0] == "角度不整合"
    assert solid_side_contact_rule(
        [u("侵入", code="γC2")], [u("沉积", code="C1l")])[0] == "侵入接触"

def test_equal_or_unknown_age_cannot_self_support_intrusion():
    assert solid_side_contact_rule([u("侵入", code="γC1")], [u("沉积", code="C1d")]) == (
        "", "岩浆岩与地层时代关系不明（601≤601），禁止判侵入接触")
    assert solid_side_contact_rule([u("侵入")], [u("沉积", code="C1d")]) == (
        "", "岩浆岩或地层时代不明，不能证明侵入或角度不整合关系")


def test_unknown_or_empty_sides_cannot_use_both_strata_rule():
    assert solid_side_contact_rule([u("?")], [u("沉积")]) == ("", "")
    assert solid_side_contact_rule([], [u("沉积")]) == ("", "")
    assert solid_side_contact_rule([u("沉积")], []) == ("", "")


def test_persisted_side_entity_rule_requires_both_probed_sides():
    from geosciml4china.calibrate.decisions import _side_entity_evidence_confirmed
    row = {"原标定语义": "整合接触", "状态": "标定通过",
           "证据": "(单实线两侧单元规则:两侧均为地层；LINESTY.lib:1|0)"}
    both = {"left_codes": '["C1x"]', "right_codes": '["D1a"]'}
    assert _side_entity_evidence_confirmed(row, both)
    assert not _side_entity_evidence_confirmed(row, dict(both, right_codes="[]"))
    assert not _side_entity_evidence_confirmed(row, None)
    assert not _side_entity_evidence_confirmed(
        dict(row, 证据="原生码01直接继承"), both)


def test_water_side_evidence_needs_water_outline_and_adjacent_land_entity():
    from geosciml4china.calibrate.decisions import _side_entity_evidence_confirmed
    row = {"原标定语义": "水体边界", "状态": "标定通过",
           "证据": "(水体边界核验:重合100%；属性=河流:哈巴河)"}
    land = {"left_codes": '["Qhal"]', "right_codes": "[]"}
    assert _side_entity_evidence_confirmed(row, land)
    assert not _side_entity_evidence_confirmed(
        row, {"left_codes": "[]", "right_codes": "[]"})
    assert not _side_entity_evidence_confirmed(
        dict(row, 证据="原生GZBD=00"), land)


def test_identical_unit_on_both_sides_does_not_prove_conformable_contact():
    same_left = u("沉积", code="C1q")
    same_right = u("沉积", code="C1q")
    semantic, why = solid_side_contact_rule([same_left], [same_right])
    assert semantic == "" and "同名同码" in why


def test_same_quaternary_unit_does_not_block_separate_quaternary_boundary_rule():
    left = u("沉积", True, code="Qp3X")
    right = u("沉积", True, code="Qp3X")
    assert solid_side_contact_rule([left], [right]) == ("第四系界线", "第四系侧")


def test_raycast_side_evidence_requires_valid_station_counts():
    from geosciml4china.calibrate.decisions import _side_entity_evidence_confirmed
    row = {"原标定语义": "侵入接触", "状态": "标定通过",
           "证据": "(单实线两侧单元规则:岩浆岩侧)"}
    side = {"left_codes": '["N"]', "right_codes": '["C1x"]',
            "probe_method": "normal_ray_first_interval_v1",
            "left_valid_station_count": "2", "right_valid_station_count": "2"}
    assert _side_entity_evidence_confirmed(row, side)
    assert not _side_entity_evidence_confirmed(
        row, dict(side, right_valid_station_count="0"))
    assert not _side_entity_evidence_confirmed(
        row, dict(side, probe_method="unknown_method"))


def test_large_strict_stratigraphic_gap_precedes_conformable_solid_line_rule():
    # C042: N2p 葡萄沟组 × C2q 奇尔古斯套组；严格区间分离600，
    # 应在单实线“整合接触”语境前进入既有间断通则。
    left = u("沉积", code="→N↓2→p")
    right = u("沉积", code="→C↓2→q")
    semantic, why = solid_side_contact_rule([left], [right])
    assert semantic == "不整合接触"
    assert "显著沉积间断" in why


def test_non_gap_stratigraphic_pair_remains_conformable():
    left = u("沉积", code="→N↓2→p")
    right = u("沉积", code="→N↓2→q")
    assert solid_side_contact_rule([left], [right]) == ("整合接触", "两侧均为地层")
