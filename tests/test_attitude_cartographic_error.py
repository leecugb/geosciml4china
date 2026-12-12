# -*- coding: utf-8 -*-
"""Confirmed attitude spatial-location error adjudication contracts."""
from dataclasses import replace
import json

import pandas as pd

from geosciml4china.calibrate.attitude_adjudications import (
    load_attitude_cartographic_errors)
from geosciml4china.calibrate.decisions import build_decision_store
from geosciml4china.calibrate.quality import build_source_quality
from geosciml4china.sheets import get_sheet, register_sheet


def _write_error(root, idx=0):
    data = root / "data"
    data.mkdir(exist_ok=True)
    doc = {
        "schema": "geosciml4china/attitude-cartographic-errors/v1",
        "excluded_ids": [idx],
        "entries": [{"idx": idx, "status": "confirmed_cartographic_error",
                     "error_type": "spatial_location", "native_code": "202005",
                     "evidence": "用户确认产状点空间位置错误"}],
    }
    (data / "attitude_cartographic_errors.json").write_text(
        json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    return data / "attitude_cartographic_errors.json"


def test_load_sheet_scoped_spatial_error_from_data_overlay(tmp_path):
    path = _write_error(tmp_path, 282)
    doc, excluded, entries = load_attitude_cartographic_errors(tmp_path)
    assert doc["schema"].endswith("attitude-cartographic-errors/v1")
    assert excluded == {282}
    assert entries[282]["error_type"] == "spatial_location"
    assert path.exists()
    assert load_attitude_cartographic_errors(tmp_path / "empty")[1] == set()


def test_spatial_error_reaches_decision_store_and_confirmed_quality(tmp_path):
    key = "attitude-location-error"
    register_sheet(replace(get_sheet("kurgan"), key=key, root=tmp_path))
    (tmp_path / f"codebook_{key}.json").write_text(json.dumps({
        "codebook": "geosciml4china/codebook/v1", "sheet": key,
        "codes": {"GZBBGA": {"202005": {
            "semantic": "片理产状", "source": "code_prior", "user_semantic": ""}}},
    }, ensure_ascii=False), encoding="utf-8")
    pd.DataFrame([{"idx": 0, "GZBBGA": "202005", "sem_type": "片理产状",
                   "verdict": "制图误差（空间位置错误，剔除）"}]).to_csv(
        tmp_path / "_attitude_calibration.csv", index=False)
    _write_error(tmp_path, 0)
    store = build_decision_store(key)
    record = next(r for r in store["decisions"] if r["domain"] == "GZBBGA")
    assert record["semantic"] == "片理产状"
    assert record["source"] == "human_ruling"
    assert record["relation"] == "confirmed_cartographic_error"
    assert record["status"] == "resolved" and not record["review_required"]
    assert record["conflict_refs"] == ["confirmed_cartographic_error"]
    assert "data/attitude_cartographic_errors.json#0" in record["evidence_refs"]
    quality = build_source_quality(key)
    assert quality["domains"]["GZBBGA"]["confirmed"] == 1
    confirmed = next(r for r in quality["records"] if r["status"] == "confirmed")
    assert confirmed["feature_id"] == 0
    assert confirmed["conflict_type"] == "spatial_location"
    assert confirmed["relation"] == "confirmed_cartographic_error"
    assert "unknown" in confirmed["expected_semantic"]
