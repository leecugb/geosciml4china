"""Special-line gates must also revalidate every fallback semantic."""
from __future__ import annotations

import json
from dataclasses import replace

import pandas as pd

from geosciml4china.calibrate.decisions import build_decision_store
from geosciml4china.sheets import get_sheet, register_sheet


def _write_case(tmp_path, key: str, *, name_semantic: str, fallback: str,
                activity_supported=False):
    register_sheet(replace(get_sheet("kurgan"), key=key, root=tmp_path))
    (tmp_path / f"codebook_{key}.json").write_text(json.dumps({
        "codebook": "geosciml4china/codebook/v1", "sheet": key,
        "codes": {"GZEEB": {"03": {"semantic": fallback, "source": "MLE精化"}}},
    }, ensure_ascii=False), encoding="utf-8")
    name = {"推覆体边界": "某逆冲推覆断层", "复活断层": "某复活断层"}.get(
        name_semantic, "某逆断层")
    pd.DataFrame([{
        "idx": 30, "fault_id": "F030", "fault_name": name,
        "GZEEB": "03", "gzeeb_eff": "03", "GZEEE": "101",
        "structural_type": name_semantic, "own_structural_type": name_semantic,
        "evidence_semantic": fallback, "name_semantic": name_semantic,
        "name_semantic_relation": "",
        "graphic_domain": "fault",
        "graphic_status": "resolved" if activity_supported else "ambiguous",
        "graphic_semantic": "活动断层" if activity_supported else "",
        "graphic_form": "活动专用" if activity_supported else "实线",
        "graphic_source": "linestyle_visual_semantics" if activity_supported else "",
        "graphic_guard": "visual_form" if activity_supported else "",
        "graphic_visual_status": "resolved" if activity_supported else "ambiguous",
        "graphic_visual_semantic": "活动断层" if activity_supported else "",
        "graphic_visual_family": "活动专用" if activity_supported else "单实线",
        "graphic_ref": "LINESTY.lib:1|0", "graphic_fingerprint": "a" * 64,
    }]).to_csv(tmp_path / f"_gzeeb_calibration_{key}.csv", index=False)
    return build_decision_store(key)["decisions"][0]


def test_nappe_gate_cannot_restore_unsupported_activity(tmp_path):
    record = _write_case(tmp_path, "nappeactivityfallback",
                         name_semantic="推覆体边界", fallback="活动断层")
    assert record["semantic"] == ""
    assert record["status"] == "unresolved" and record["review_required"]
    assert "nappe_linetype_required" in record["conflict_refs"]
    assert "activity_linetype_required" in record["conflict_refs"]


def test_revived_gate_cannot_restore_unsupported_nappe(tmp_path):
    record = _write_case(tmp_path, "revivednappefallback",
                         name_semantic="复活断层", fallback="推覆体边界")
    assert record["semantic"] == ""
    assert "revived_linetype_required" in record["conflict_refs"]
    assert "nappe_linetype_required" in record["conflict_refs"]


def test_nappe_gate_cannot_restore_unsupported_revived(tmp_path):
    record = _write_case(tmp_path, "napperevivedfallback",
                         name_semantic="推覆体边界", fallback="复活断层")
    assert record["semantic"] == ""
    assert "nappe_linetype_required" in record["conflict_refs"]
    assert "revived_linetype_required" in record["conflict_refs"]


def test_unrestricted_reverse_fallback_remains_available_with_review(tmp_path):
    record = _write_case(tmp_path, "napreversefallback",
                         name_semantic="推覆体边界", fallback="逆断层")
    assert record["semantic"] == "逆断层"
    assert record["status"] == "review" and record["review_required"]
    assert "nappe_linetype_required" in record["conflict_refs"]
    assert "activity_linetype_required" not in record["conflict_refs"]
    assert "revived_linetype_required" not in record["conflict_refs"]


def test_activity_fallback_is_allowed_only_with_explicit_style_support(tmp_path):
    record = _write_case(tmp_path, "nappeactivitysupported",
                         name_semantic="推覆体边界", fallback="活动断层",
                         activity_supported=True)
    assert record["semantic"] == "活动断层"
    assert record["status"] == "review" and record["review_required"]
    assert "nappe_linetype_required" in record["conflict_refs"]
    assert "activity_linetype_required" not in record["conflict_refs"]
