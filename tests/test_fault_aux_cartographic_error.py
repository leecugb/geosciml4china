"""Sheet-scoped auxiliary-glyph cartographic-error adjudication contracts."""
from __future__ import annotations

import json
from dataclasses import replace

import pandas as pd
from shapely.geometry import Point

from geosciml4china.calibrate.auxchain import (
    point_exclusion_entries, write_excluded_aux_ledger,
    write_point_excluded_aux_ledger)
from geosciml4china.calibrate.decisions import _sha, decision_store_path
from geosciml4china.calibrate.quality import build_source_quality
from geosciml4china.sheets import get_sheet, register_sheet


def test_confirmed_aux_error_is_excluded_by_code_and_retained_in_quality(tmp_path):
    key = "aux_cartographic_error"
    register_sheet(replace(get_sheet("kurgan"), key=key, code=key, root=tmp_path))
    registry = {
        "175": {
            "role": "exclude", "class": "cartographic_symbol_error",
            "status": "confirmed_cartographic_error",
            "glyph_class": "fishbone_arrow", "provisional": True,
            "reason": "用户暂定175鱼骨状箭头为编图错误",
        },
        "176": {"role": "exclude", "class": "non_auxiliary_marker"},
    }
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / f"fault_aux_code_semantics_{key}.json").write_text(
        json.dumps({"codes": registry}, ensure_ascii=False), encoding="utf-8")
    native = pd.DataFrame([
        {"_src_id": 140, "symbol_no": 175, "FEATUREID": "F099",
         "_src_file": "LDZOFBB099.WT", "geometry": Point(76.0, 38.0)},
        {"_src_id": 141, "symbol_no": 176, "FEATUREID": "F100",
         "_src_file": "LDZOFBB099.WT", "geometry": Point(76.1, 38.1)},
        {"_src_id": 142, "symbol_no": 1894, "FEATUREID": "F101",
         "_src_file": "LDZOFBB099.WT", "geometry": Point(76.2, 38.2)},
    ])
    before = native.copy(deep=True)
    ledger = write_excluded_aux_ledger(
        tmp_path, key, native, registry, {"175", "176"})
    assert ledger["aux_idx"].tolist() == [140, 141]
    assert native.equals(before)  # audit generation never mutates native rows

    payload = {
        "schema": "geosciml4china/decision-store/v2", "sheet": key,
        "generated": "2026-11-23T00:00:00",
        "model": {"codebook": f"codebook_{key}.json", "sha256": "model"},
        "decisions": [],
    }
    payload["store_sha256"] = _sha([])
    decision_store_path(tmp_path, key).write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    quality = build_source_quality(key)
    domain = quality["domains"]["FAULT_AUX"]
    assert domain["total"] == 2
    assert domain["confirmed"] == 1  # ordinary exclusion is not a source defect
    assert domain["by_code"]["175"]["confirmed"] == 1
    assert domain["by_code"]["176"]["confirmed"] == 0
    confirmed = [r for r in quality["records"] if r["domain"] == "FAULT_AUX"]
    assert len(confirmed) == 1
    row = confirmed[0]
    assert row["feature_id"] == "140" and row["native_code"] == "175"
    assert row["graphic_semantic"] == "fishbone_arrow"
    assert row["provisional"] is True
    assert row["relation"] == "confirmed_cartographic_error"
    assert row["original_value_preserved"] is True
    assert any("aux_idx=140" in ref for ref in row["conflict_refs"])


def test_other_geologic_point_is_not_a_confirmed_error_or_code_wide_exclusion(tmp_path):
    key = "aux_other_geologic"
    register_sheet(replace(get_sheet("kurgan"), key=key, code=key, root=tmp_path))
    native = pd.DataFrame([
        {"_src_id": 49, "symbol_no": 1281, "FEATUREID": "F081",
         "_src_file": "LDZOFBB099.WT", "geometry": Point(87.0, 36.7)},
        {"_src_id": 50, "symbol_no": 1281, "FEATUREID": "F081",
         "_src_file": "LDZOFBB099.WT", "geometry": Point(87.1, 36.7)},
    ])
    before = native.copy(deep=True)
    overrides = {
        "49": {"role": "other_geologic", "status": "adjudicated_non_attitude",
               "class": "non_fault_attitude_marker", "reason": "平行断层，代表其他地质含义"},
        "50": {"seg_lock": 117},
    }
    selected = point_exclusion_entries(overrides)
    assert set(selected) == {"49"}  # seg_lock is not an exclusion and code1281 is untouched
    write_excluded_aux_ledger(tmp_path, key, native, {}, set())
    current = write_point_excluded_aux_ledger(tmp_path, key, native, selected)
    assert current["aux_idx"].tolist() == [49]
    assert current.iloc[0]["exclusion_scope"] == "point"
    assert current.iloc[0]["status"] == "adjudicated_non_attitude"
    assert native.equals(before)
    combined = pd.read_csv(tmp_path / f"_fault_aux_excluded_{key}.csv", dtype=str)
    assert combined["aux_idx"].tolist() == ["49"]

    payload = {"schema": "geosciml4china/decision-store/v2", "sheet": key,
               "generated": "2026-11-24T00:00:00",
               "model": {"codebook": f"codebook_{key}.json", "sha256": "model"},
               "decisions": []}
    payload["store_sha256"] = _sha([])
    decision_store_path(tmp_path, key).write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    domain = build_source_quality(key)["domains"]["FAULT_AUX"]
    assert domain["total"] == 1 and domain["confirmed"] == 0
    assert domain["resolved"] == 1 and domain["adjudicated_non_attitude"] == 1
    assert domain["by_code"]["1281"]["adjudicated_non_attitude"] == 1
    assert "其他地质含义" in domain["by_code"]["1281"]["reason"]
