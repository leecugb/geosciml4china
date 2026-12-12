"""A-class public helper consumes reviewed native auxiliary profiles without fallback."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from geosciml4china.calibrate.native_aux_profile import apply_native_aux_profile


def _values():
    return {
        "aux_filter": "断层辅助点", "b_symbol_raw": 1894,
        "b_dip_offset_deg": 0.0, "b_angle_remap_deg": 0.0,
        "aux_dip_annotation_categories": [],
        "aux_dip_annotation_style_match": False,
        "aux_dip_annotation_max_pair_m": 2000.0,
    }


def _frame():
    return pd.DataFrame([
        {"symbol_no": 1281, "CHFCEC": "花纹"},
        {"symbol_no": 1894, "CHFCEC": "花纹"},
        {"symbol_no": 0, "CHFCEC": "说明注释"},
    ])


def _loader(root, *args, **kwargs):
    return _frame()


def test_reviewed_nonliteral_native_category_is_applied(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    overlay = {
        "schema": "geosciml4china/fault-aux-profile/v1",
        "sheet": "I44C001001", "aux_filter": "花纹",
        "aux_dip_annotation_categories": ["说明注释"],
        "aux_dip_annotation_style_match": True,
        "aux_dip_annotation_max_pair_m": 500.0,
    }
    (data / "fault_aux_profile_I44C001001.json").write_text(
        json.dumps(overlay, ensure_ascii=False), encoding="utf-8")
    values = _values()
    audit = apply_native_aux_profile(
        tmp_path, "I44C001001", values, layer_loader=_loader)
    assert values["aux_filter"] == "花纹"
    assert values["aux_dip_annotation_categories"] == ["说明注释"]
    assert values["aux_dip_annotation_style_match"] is True
    assert values["aux_dip_annotation_max_pair_m"] == 500.0
    assert audit["selected_category_symbol_count"] == 2
    assert audit["profile_overlay"]["sha256"]


def test_reviewed_category_cannot_silently_select_empty_pool(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "fault_aux_profile_I44C001001.json").write_text(json.dumps({
        "sheet": "I44C001001", "aux_filter": "不存在"}), encoding="utf-8")
    with pytest.raises(ValueError, match="has no registered native symbols"):
        apply_native_aux_profile(
            tmp_path, "I44C001001", _values(), layer_loader=_loader)


def test_native_layer_and_review_overlay_use_separate_roots(tmp_path):
    native = tmp_path / "native"
    work = tmp_path / "work"
    native.mkdir()
    (work / "data").mkdir(parents=True)
    (work / "data/fault_aux_profile_I44C001001.json").write_text(json.dumps({
        "sheet": "I44C001001", "aux_filter": "花纹"}), encoding="utf-8")
    calls = []

    def read(root, *args, **kwargs):
        calls.append(Path(root))
        return _frame()

    values = _values()
    apply_native_aux_profile(
        work, "I44C001001", values, native_root=native, layer_loader=read)
    assert calls == [native]
    assert values["aux_filter"] == "花纹"
