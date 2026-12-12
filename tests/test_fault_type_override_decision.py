"""Feature-level fault rulings must reach DecisionRecord semantics and provenance."""
from __future__ import annotations

import json
from dataclasses import replace

import pandas as pd

from geosciml4china.calibrate.decisions import build_decision_store
from geosciml4china.sheets import get_sheet, register_sheet


def test_feature_fault_override_freezes_semantic_and_human_source(tmp_path):
    key = "featurefaultoverride"
    register_sheet(replace(get_sheet("kurgan"), key=key, root=tmp_path))
    (tmp_path / f"codebook_{key}.json").write_text(json.dumps({
        "codebook": "geosciml4china/codebook/v1", "sheet": key,
        "codes": {"GZEEB": {"03": {"semantic": "推覆体边界", "source": "MLE精化"}}},
    }, ensure_ascii=False), encoding="utf-8")
    pd.DataFrame([{
        "idx": 41, "fault_id": "F030", "fault_name": "",
        "GZEEB": "03", "gzeeb_eff": "03", "GZEEE": "101",
        "structural_type": "逆断层", "own_structural_type": "逆断层",
        "evidence_semantic": "逆断层", "evidence_votes": "正断层=2；逆断层=1",
        "graphic_domain": "fault", "graphic_status": "ambiguous",
        "graphic_semantic": "", "graphic_visual_family": "单实线",
        "graphic_form": "实线", "graphic_ref": "LINESTY.lib:1|0",
        "graphic_fingerprint": "a" * 64,
    }]).to_csv(tmp_path / f"_gzeeb_calibration_{key}.csv", index=False)
    (tmp_path / "data").mkdir()
    (tmp_path / "data/fault_type_overrides.json").write_text(json.dumps({
        "overrides": {"41": {
            "original": "03", "effective": "03", "structural_type": "逆断层",
            "effective_semantic": "逆断层", "status": "adjudicated",
            "evidence": "用户确认a1012/a1013-b1009为逆断层产状组合",
        }},
    }, ensure_ascii=False), encoding="utf-8")
    record = build_decision_store(key)["decisions"][0]
    assert record["semantic"] == "逆断层"
    assert record["source"] == "human_ruling"
    assert record["relation"] == "human_ruling"
    assert record["own_segment_semantic"] == "逆断层"
    assert record["evidence_votes"] == [["正断层", 2.0], ["逆断层", 1.0]]
    assert "data/fault_type_overrides.json#41" in record["evidence_refs"]
