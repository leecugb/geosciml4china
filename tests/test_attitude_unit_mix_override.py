# -*- coding: utf-8 -*-
"""Sheet+unit-specific attitude mixture adjudication tests."""
import json

import pytest

from geosciml4china.calibrate.attitude_adjudications import (
    load_attitude_unit_mix_overrides)
from geosciml4china.calibrate.attitudes import allowed_attitude_categories


def _write(tmp_path, code="ChSt"):
    data = tmp_path / "data"; data.mkdir()
    (data / "attitude_unit_mix_overrides.json").write_text(json.dumps({
        "schema": "geosciml4china/attitude-unit-mix-overrides/v1",
        "overrides": {code: {"status": "adjudicated",
                             "allowed_categories": ["层理", "片理", "片麻理"]}},
    }, ensure_ascii=False), encoding="utf-8")


def test_load_and_apply_chst_mix_without_relaxing_cha(tmp_path):
    _write(tmp_path, "→ChSt.")
    _doc, overrides = load_attitude_unit_mix_overrides(tmp_path)
    assert set(overrides) == {"ChSt"}
    assert allowed_attitude_categories(
        "metamorphic", "Pc", "→ChSt.", overrides) == {"层理", "片理", "片麻理"}
    # The ruling is unit-specific: ChA does not inherit the relaxation.
    assert allowed_attitude_categories(
        "metamorphic", "Pc", "→ChA.", overrides) == {"片理", "片麻理"}
    assert not allowed_attitude_categories("sediment", "Pz", "D2kz", overrides)


def test_pending_or_invalid_override_is_not_applied(tmp_path):
    data = tmp_path / "data"; data.mkdir()
    path = data / "attitude_unit_mix_overrides.json"
    path.write_text(json.dumps({
        "schema": "geosciml4china/attitude-unit-mix-overrides/v1",
        "overrides": {"ChSt": {"status": "pending", "allowed_categories": ["层理"]}},
    }), encoding="utf-8")
    assert load_attitude_unit_mix_overrides(tmp_path)[1] == {}
    path.write_text(json.dumps({
        "schema": "geosciml4china/attitude-unit-mix-overrides/v1",
        "overrides": {"ChSt": {"status": "adjudicated", "allowed_categories": ["未知类"]}},
    }), encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid attitude unit-mix"):
        load_attitude_unit_mix_overrides(tmp_path)


def test_missing_override_file_preserves_default_rule(tmp_path):
    _doc, overrides = load_attitude_unit_mix_overrides(tmp_path)
    assert overrides == {}
    assert allowed_attitude_categories(
        "metamorphic", "Pc", "→ChSt.", overrides) == {"片理", "片麻理"}
