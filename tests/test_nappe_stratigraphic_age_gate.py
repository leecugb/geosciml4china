# -*- coding: utf-8 -*-
"""Loose Quaternary cover must not enter strict nappe age-order tests."""
from geosciml4china.calibrate.gzeeb import (
    is_loose_quaternary_unit, is_strict_stratigraphic_unit)


def test_loose_quaternary_cover_is_not_strict_stratigraphy():
    for code in ("Qp3pal", "→Qp↓3↑pal", "Qh", "→Qh↑al"):
        assert is_loose_quaternary_unit(code)
        assert not is_strict_stratigraphic_unit(code)


def test_bedrock_stratigraphic_units_remain_admissible():
    for code in ("ChSt.", "→ChSt.", "D2kz", "→D↓2→kz"):
        assert is_strict_stratigraphic_unit(code)
        assert not is_loose_quaternary_unit(code)


def test_registered_semi_consolidated_quaternary_exception_is_bedrock():
    assert not is_loose_quaternary_unit("中Qp↓1→X")
    assert is_strict_stratigraphic_unit("中Qp↓1→X")
    assert not is_loose_quaternary_unit(
        "Qp3pal", quaternary_exclude=("Qp3pal",))
    assert is_strict_stratigraphic_unit(
        "→Qp↓3↑pal", quaternary_exclude=("Qp3pal",))


def test_unknown_age_cannot_support_or_refute_nappe_age_order():
    assert not is_strict_stratigraphic_unit("")
    assert not is_strict_stratigraphic_unit("unknown-unit")
    assert not is_loose_quaternary_unit("unknown-unit")
