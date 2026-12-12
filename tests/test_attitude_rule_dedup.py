# -*- coding: utf-8 -*-
"""R1'/R2' shared-cause adjudication deduplication tests."""
from geosciml4china.calibrate.attitudes import _r1_r2_violation


def test_mz_cz_schistosity_is_one_r1_issue_with_r2_explanation():
    result = _r1_r2_violation("Mz-Cz", "sediment", "202005")
    assert result is not None
    rule, reason = result
    assert rule == "R1'"
    assert "Mz/Cz" in reason and "R2'" in reason
    assert "不重复登记" in reason


def test_standalone_r2_remains_available_outside_r1_scope():
    assert _r1_r2_violation("Mz-Cz", "intrusive", "202005") == (
        "R2'", "片理产状允许于古生代/前寒武纪地层")


def test_allowed_hosts_and_normal_bedding_do_not_raise_r1_r2():
    assert _r1_r2_violation("Pz", "sediment", "202005") is None
    assert _r1_r2_violation("Pc", "metamorphic", "202005") is None
    assert _r1_r2_violation("Mz-Cz", "sediment", "202001") is None
    assert _r1_r2_violation("Mz-Cz", "sediment", "202004") is None


def test_other_mz_cz_stratigraphic_violation_stays_a_single_r1():
    rule, reason = _r1_r2_violation("Mz-Cz", "volcanic", "202011")
    assert rule == "R1'" and "R2'" not in reason
