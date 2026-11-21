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
