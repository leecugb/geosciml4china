# -*- coding: utf-8 -*-
"""Sheet-identity gate (PKIGJ map title × registered sheet code) tests."""
from geosciml4china.preflight import (
    _norm_map_title,
    pkigj_identity_verdict,
)


def test_identity_verdict_pass_for_kurgan_style_title():
    vals = ["1∶250000 库尔干幅(J43C001002)建造构造图"] * 3
    ok, note = pkigj_identity_verdict(vals, "J43C001002")
    assert ok is True
    assert "J43C001002" in note


def test_identity_verdict_fails_on_cross_sheet_data():
    ok, note = pkigj_identity_verdict(
        ["1∶250000 英吉沙幅(J43C002003)建造构造图"], "J43C001002")
    assert ok is False
    assert "跨幅" in note


def test_identity_verdict_none_when_unfilled():
    ok, note = pkigj_identity_verdict([], "J43C001002")
    assert ok is None
    ok2, _ = pkigj_identity_verdict(["", "  "], "J43C001002")
    assert ok2 is None
    ok3, _ = pkigj_identity_verdict(["x"], "")
    assert ok3 is None


def test_norm_unifies_colons_and_whitespace():
    s = _norm_map_title("1∶250000 库尔干幅(J43C001002)建造构造图")
    assert " " not in s
    assert "∶" not in s
    assert "1:250000" in s


def test_identity_accepts_equivalent_legacy_sheet_number():
    ok, note = pkigj_identity_verdict(
        ["K-44-03、K-44-04、K-44-05、K-44-09"], "K44C001003",
        "K44C001003新疆伊宁市")
    assert ok is True
    assert "旧编号" in note
    ok2, _ = pkigj_identity_verdict(["J-43-07英吉沙县幅"], "J43C002003")
    assert ok2 is True


def test_identity_accepts_registered_geographic_alias_and_county_omission():
    ok, _ = pkigj_identity_verdict(
        ["1:25万英吉沙县幅"], "J43C002003", "J43C002003新疆英吉沙县")
    assert ok is True
    ok2, _ = pkigj_identity_verdict(
        ["1:25万哈巴河幅建造构造图"], "M45C004002", "M45C004002新疆哈巴河县")
    assert ok2 is True
    ok3, _ = pkigj_identity_verdict(
        ["L-46I,VII德柳青河幅区域地质调查报告"], "L46C002001",
        "L46C002001新疆青河县")
    assert ok3 is True


def test_identity_prose_without_map_identity_is_undecidable_not_cross_sheet():
    ok, note = pkigj_identity_verdict(
        ["1952-1953年苏联地质保矿部第十三航空地质大队实测修编而成"],
        "K44C003003", "K44C003003新疆拜城县")
    assert ok is None
    assert "无法判定" in note


def test_identity_still_rejects_other_new_or_legacy_sheet():
    ok, _ = pkigj_identity_verdict(
        ["1:25万英吉沙县幅(J43C002003)"], "J43C001002",
        "J43C001002新疆库尔干")
    assert ok is False
    ok2, _ = pkigj_identity_verdict(["K-44-04幅"], "K44C001003")
    assert ok2 is False


def test_identity_positive_match_tolerates_non_map_historical_provenance():
    ok, note = pkigj_identity_verdict(
        ["K-44-03、K-44-04、K-44-05、K-44-09",
         "K-44-Ⅳ,1:20万区域地质调查报告"],
        "K44C001003", "K44C001003新疆伊宁市")
    assert ok is True
    assert "历史来源" in note
    bad, _ = pkigj_identity_verdict(
        ["K-44-03区域资料", "J43C002003英吉沙县幅"],
        "K44C001003", "K44C001003新疆伊宁市")
    assert bad is False


def test_identity_other_scale_bibliography_is_not_current_map_contradiction():
    values = [
        "1952-1953年苏联地质保矿部第十三航空地质大队第四、五、六中队实测修编而成",
        "1∶20万喀什地质专报；1∶20万黑英山地质图；1∶22万地质图。",
        "1∶25万地质图及图例；1∶20万黑英山地质图；1∶20万扎木台地质图及说明书。",
        "1∶2万地质图；1∶20万喀什地区专报；1∶20万拜城帽地质图；1∶20万乌什幅地质图及说明书。",
        "1∶2万地质图；1∶20万扎木台幅地质图。",
    ]
    ok, note = pkigj_identity_verdict(values, "K44C003003", "K44C003003新疆拜城县")
    assert ok is None
    assert "无法判定" in note
