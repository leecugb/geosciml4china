"""Role-aware native geologic-unit code and attribute resolution."""
from geosciml4china.temporal import (
    is_magmatic_unit, is_quaternary_loose_unit, resolve_unit_age)


def test_q_lambda_p1_uses_permian_terminal_code_and_native_attributes():
    unit = {"code": "→QλP↓1", "name": "二叠纪潜流纹岩", "layer": "侵入"}
    result = resolve_unit_age(unit)
    assert result.span == (701.0, 701.0)
    assert result.rank == 701
    assert result.selected_code == "P1"
    assert result.source == "terminal_code+name+layer"
    assert result.full_code_span == (1300.0, 1340.0)
    assert result.terminal_code_span == (701.0, 701.0)
    assert result.conflict == ""
    assert is_magmatic_unit(unit)
    assert not is_quaternary_loose_unit(unit)


def test_native_qduecc_qduecd_layer_role_fields_are_supported():
    unit = {"QDUECC": "→QλP↓1", "QDUECD": "二叠纪潜流纹岩",
            "layer_role": "侵入岩", "QDUEAQ": "242002"}
    result = resolve_unit_age(unit)
    assert result.span == (701.0, 701.0)
    assert result.name_rank == 700
    assert result.layer == "侵入岩"


def test_q_prefix_with_non_quaternary_name_but_no_layer_fails_closed():
    result = resolve_unit_age({"code": "QλP1", "name": "二叠纪潜流纹岩"})
    assert result.span is None and result.rank is None
    assert "不一致" in result.conflict
    assert not is_quaternary_loose_unit(
        {"code": "QλP1", "name": "二叠纪潜流纹岩"})


def test_magmatic_q_prefix_without_name_age_fails_closed_when_terminal_differs():
    result = resolve_unit_age({"code": "QλP1", "name": "", "layer": "侵入"})
    assert result.span is None
    assert "缺名称时代证据" in result.conflict


def test_magmatic_name_conflicting_with_terminal_age_fails_closed():
    result = resolve_unit_age({"code": "QλP1", "name": "石炭纪花岗岩", "layer": "侵入"})
    assert result.span is None and result.rank is None
    assert result.conflict


def test_normal_quaternary_code_remains_quaternary():
    unit = {"code": "Qp3X", "name": "新疆群", "layer": "沉积"}
    result = resolve_unit_age(unit)
    assert result.span == (1330.0, 1330.0)
    assert result.conflict == ""
    assert is_quaternary_loose_unit(unit)


def test_quaternary_volcanic_unit_is_not_loose_quaternary():
    unit = {"code": "Qh", "name": "全新世火山岩", "layer": "火山"}
    assert is_quaternary_loose_unit(unit) is False


def test_valid_cross_era_intrusive_span_is_preserved_without_name():
    result = resolve_unit_age({"code": "γC-P", "name": "", "layer": "侵入"})
    assert result.span == (600.0, 703.0)
    assert result.conflict == ""
    assert result.source == "full_code+layer_unverified"


def test_ordinary_stratigraphic_code_behavior_is_preserved():
    result = resolve_unit_age({"code": "C2qj2", "name": "祁家沟组第二段", "layer": "沉积"})
    assert result.span == (602.0, 602.0)
    assert result.rank == 602
    assert result.conflict == ""
