"""MapGIS native code/visual/side-unit conflicts must be visibly registered."""
from __future__ import annotations

import json

from geosciml4china.calibrate.decisions import DecisionRecord, _sha, _store_payload
from geosciml4china.calibrate.gzbd import _native_structure_conflict
from geosciml4china.calibrate.quality import build_source_quality


def test_native_structure_conflict_is_registered_for_review_and_prior_rows():
    row = {
        "idx": "878", "GZBD原码": "02", "GZBD_eff": "02",
        "原码语义": "第四系松散沉积物界线", "状态": "分歧未裁定",
        "标定语义": "岩性过渡渐变界线（先验建议→43）",
        "graphic_status": "resolved", "graphic_semantic": "脉动接触界线",
        "graphic_ref": "LINESTY.lib:3|0", "graphic_visual_family": "点-短线相间线",
    }
    conflict = _native_structure_conflict(row, "第四系界线", lambda value: str(value))
    assert conflict["idx"] == "878"
    assert conflict["status"] == "pending_review"
    assert "MapGIS源数据结构矛盾" in conflict["issue"]
    assert "脉动接触界线" in conflict["evidence"]
    assert "第四系界线" in conflict["evidence"]
    assert "岩性过渡渐变界线" in conflict["evidence"]
    assert "LINESTY.lib:3|0" in conflict["evidence"]


def test_native_structure_conflict_rejects_missing_or_consistent_evidence():
    base = {"idx": "1", "状态": "分歧未裁定", "标定语义": "第四系界线",
            "graphic_semantic": "第四系界线", "GZBD原码": "02"}
    assert _native_structure_conflict(base, "第四系界线", lambda value: str(value)) is None
    assert _native_structure_conflict(
        {**base, "graphic_status": "ambiguous", "graphic_semantic": "脉动接触界线"},
        "第四系界线", lambda value: str(value)) is None


def test_source_quality_marks_native_structure_conflict_without_confirming_defect(tmp_path):
    key = "native_structure_quality"
    candidate = DecisionRecord(
        domain="GZBD", feature_id=878, native_code="02", calibrated_code="02",
        visual_family="点-短线相间线", candidates=("脉动接触界线",),
        graphic_semantic="脉动接触界线", self_support_semantic="岩性过渡渐变界线",
        semantic="脉动接触界线", status="review", source="visual_semantics",
        relation="tension", review_required=True,
        evidence_refs=("LINESTY.lib:3|0@abc",), conflict_refs=("prior_human_or_self_support",),
    ).with_hash()
    unresolved = DecisionRecord(
        domain="GZBD", feature_id=885, native_code="02", calibrated_code="02",
        visual_family="实线+侧点串", candidates=("角度不整合",),
        graphic_semantic="角度不整合", self_support_semantic="不整合接触",
        semantic="", status="unresolved", source="unresolved",
        relation="unresolved_unconformity_subtype", review_required=True,
        evidence_refs=("LINESTY.lib:17|0@def",),
    ).with_hash()
    payload = _store_payload(key, tmp_path / "codebook.json", "", [candidate, unresolved])
    payload["store_sha256"] = _sha(payload["decisions"])
    (tmp_path / f"decisions_{key}.json").write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    quality = build_source_quality(key, tmp_path)
    rows = {record["feature_id"]: record for record in quality["records"]}
    for idx in (878, 885):
        assert rows[idx]["conflict_type"] == "mapgis_native_structure_conflict"
        assert rows[idx]["source_origin"] == "mapgis_native_data_structure"
        assert rows[idx]["native_structure_conflict"] is True
        assert rows[idx]["status"] != "confirmed"
    assert quality["domains"]["GZBD"]["confirmed"] == 0
