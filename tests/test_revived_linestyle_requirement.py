"""Revived-fault labels require their specific native line family."""
from __future__ import annotations

import json
from dataclasses import replace

import pandas as pd

from geosciml4china.calibrate.decisions import build_decision_store
from geosciml4china.calibrate.graphics import GraphicEvidence, revived_line_support
from geosciml4china.sheets import get_sheet, register_sheet


def test_revived_line_support_requires_perpendicular_ticks():
    base = GraphicEvidence(
        domain="fault", status="resolved", semantic="复活断层",
        visual_family="单实线", guard="visual_form", fingerprint="a" * 64)
    assert not revived_line_support(base)
    assert revived_line_support(replace(base, visual_family="实线+垂直短线"))
    assert not revived_line_support(replace(
        base, visual_family="纯虚线", semantic="推测断层"))


def _write_case(tmp_path, key: str, *, special=False, name=""):
    register_sheet(replace(get_sheet("kurgan"), key=key, root=tmp_path))
    name_semantic = ("复活断层" if "复活" in name else
                     "逆断层" if "逆断层" in name else "")
    fallback = name_semantic
    (tmp_path / f"codebook_{key}.json").write_text(json.dumps({
        "codebook": "geosciml4china/codebook/v1", "sheet": key,
        "codes": {"GZEEB": {"03": {
            "semantic": name_semantic or "复活断层", "source": "MLE精化"}}},
    }, ensure_ascii=False), encoding="utf-8")
    pd.DataFrame([{
        "idx": 30, "fault_id": "F030", "fault_name": name,
        "GZEEB": "03", "gzeeb_eff": "03", "GZEEE": "101",
        "structural_type": name_semantic or "复活断层",
        "own_structural_type": name_semantic or "复活断层",
        "evidence_semantic": fallback,
        "name_semantic": name_semantic,
        "name_semantic_relation": "",
        "graphic_domain": "fault",
        "graphic_status": "resolved" if special else "ambiguous",
        "graphic_semantic": "复活断层" if special else "",
        "graphic_form": "线+点复合" if special else "实线",
        "graphic_source": "linestyle_visual_semantics" if special else "",
        "graphic_guard": "visual_form" if special else "",
        "graphic_visual_status": "resolved" if special else "ambiguous",
        "graphic_visual_family": "实线+垂直短线" if special else "单实线",
        "graphic_ref": "LINESTY.lib:18|0" if special else "LINESTY.lib:1|0",
        "graphic_fingerprint": "a" * 64,
    }]).to_csv(tmp_path / f"_gzeeb_calibration_{key}.csv", index=False)
    return build_decision_store(key)["decisions"][0]


def test_revived_name_cannot_bypass_specific_line(tmp_path):
    record = _write_case(tmp_path, "revivednamegate", name="某复活断层")
    assert record["name_semantic"] == "复活断层"
    assert record["semantic"] == ""
    assert record["status"] == "unresolved" and record["review_required"]
    assert "revived_linetype_required" in record["conflict_refs"]


def test_revived_specific_line_allows_product(tmp_path):
    record = _write_case(tmp_path, "revivedlineok", special=True, name="某复活断层")
    assert record["semantic"] == "复活断层"
    assert record["status"] == "resolved" and not record["review_required"]
    assert "revived_linetype_required" not in record["conflict_refs"]


def test_revived_line_does_not_overwrite_explicit_attribute_semantic(tmp_path):
    record = _write_case(tmp_path, "revivednamefirst", special=True, name="某逆断层")
    assert record["name_semantic"] == "逆断层"
    assert record["semantic"] == "逆断层"
    assert record["relation"] != "revived_linetype_required"
    assert "revived_linetype_required" not in record["conflict_refs"]
