# -*- coding: utf-8 -*-
"""Confirmed native attitude data-structure defect contracts."""
from dataclasses import replace
import json

import pandas as pd

from geosciml4china.calibrate.attitude_adjudications import (
    load_attitude_data_quality_adjudications)
from geosciml4china.calibrate.decisions import build_decision_store
from geosciml4china.calibrate.quality import build_source_quality
from geosciml4china.sheets import get_sheet, register_sheet


def _write_ruling(root, idx=0):
    data = root / "data"; data.mkdir(exist_ok=True)
    (data / "attitude_data_quality_adjudications.json").write_text(json.dumps({
        "schema": "geosciml4china/attitude-data-quality-adjudications/v1",
        "entries": [{"idx": idx, "status": "confirmed_data_structure_defect",
                     "defect_type": "missing_dip", "native_value_preserved": True,
                     "evidence": "用户确认原生倾角缺失，保留点且不补值"}],
    }, ensure_ascii=False), encoding="utf-8")


def test_load_confirmed_data_structure_defect_without_exclusion(tmp_path):
    _write_ruling(tmp_path, 32)
    _doc, entries = load_attitude_data_quality_adjudications(tmp_path)
    assert entries[32]["defect_type"] == "missing_dip"
    _errors, excluded, _entries = __import__(
        "geosciml4china.calibrate.attitude_adjudications", fromlist=["load_attitude_cartographic_errors"]
    ).load_attitude_cartographic_errors(tmp_path)
    assert excluded == set()


def test_data_defect_reaches_decision_and_quality_without_changing_semantic(tmp_path):
    key = "attitude-data-defect"
    register_sheet(replace(get_sheet("kurgan"), key=key, root=tmp_path))
    (tmp_path / f"codebook_{key}.json").write_text(json.dumps({
        "codebook": "geosciml4china/codebook/v1", "sheet": key,
        "codes": {"GZBBGA": {"202001": {
            "semantic": "地层产状", "source": "code_prior", "user_semantic": ""}}},
    }, ensure_ascii=False), encoding="utf-8")
    pd.DataFrame([{"idx": 0, "GZBBGA": "202001", "sem_type": "地层产状",
                   "verdict": "标定（图形库直判）；确认数据结构缺陷（原生缺测保留）"}]).to_csv(
        tmp_path / "_attitude_calibration.csv", index=False)
    _write_ruling(tmp_path, 0)
    store = build_decision_store(key)
    record = next(r for r in store["decisions"] if r["domain"] == "GZBBGA")
    assert record["semantic"] == "地层产状" and record["source"] == "human_ruling"
    assert record["relation"] == "confirmed_data_structure_defect"
    assert record["status"] == "resolved" and not record["review_required"]
    assert record["conflict_refs"] == ["confirmed_data_structure_defect"]
    quality = build_source_quality(key)
    assert quality["domains"]["GZBBGA"]["confirmed"] == 1
    confirmed = next(r for r in quality["records"] if r["status"] == "confirmed")
    assert confirmed["conflict_type"] == "missing_dip"
    assert "unknown" in confirmed["expected_semantic"]
