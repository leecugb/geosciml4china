# -*- coding: utf-8 -*-
"""GZEEB segment-first empirical MLE and unresolved-exclusion contracts."""
from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from geosciml4china.calibrate.codebook import (
    _fit_gzeeb_from_decisions, decision_with_graphic)
from geosciml4china.calibrate.decisions import (
    DecisionRecord, _sha, decision_store_path)
from geosciml4china.calibrate.graphics import GraphicEvidence
from geosciml4china.sheets import get_sheet, register_sheet


def _record(idx=0, *, semantic="逆断层", source="self_support",
            native="01", calibrated="01", family="单实线"):
    return DecisionRecord(
        domain="GZEEB", feature_id=idx, native_code=native,
        calibrated_code=calibrated, visual_family=family,
        candidates=(semantic,) if semantic else (),
        graphic_semantic=semantic if source == "visual_semantics" else "",
        self_support_semantic=semantic if source != "visual_semantics" else "",
        semantic=semantic, status="resolved" if semantic else "unresolved",
        source=source, relation="visual_uncorroborated" if semantic else "unresolved",
        review_required=not bool(semantic), evidence_refs=(f"synthetic#{idx}",)).with_hash()


def _write(root: Path, key: str, records):
    payload = {"schema": "geosciml4china/decision-store/v1", "sheet": key,
               "decisions": [r.to_dict() for r in records]}
    payload["store_sha256"] = _sha(payload["decisions"])
    decision_store_path(root, key).write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_gzeeb_mle_excludes_unknown_and_preserves_segment_decisions(tmp_path):
    key = "gzeebmle"
    register_sheet(replace(get_sheet("kurgan"), key=key, root=tmp_path))
    reverse1 = _record(0)
    reverse2 = _record(1)
    visual_nappe = replace(
        _record(2, semantic="推覆体边界", source="visual_semantics",
                family="实线+三角齿"), native_code="01", calibrated_code="41").with_hash()
    unknown = _record(3, semantic="", source="unresolved")
    _write(tmp_path, key, [reverse1, reverse2, visual_nappe, unknown])
    codes = {"GZEEB": {"01": {"semantic": "断层", "source": "registry"}}}
    _fit_gzeeb_from_decisions(codes, tmp_path, key)
    entry = codes["GZEEB"]["01"]
    assert entry["semantic"] == "逆断层"
    assert entry["source"] == "MLE精化"
    assert entry["validation_semantic"] == "断层"
    assert entry["validation_source"] == "registry"
    assert entry["segs"] == 3
    assert entry["native_total"] == 4
    assert entry["excluded_unresolved"] == 1
    assert "逆断层×2" in entry["label_distribution"]
    assert "推覆体边界×1" in entry["label_distribution"]
    # Effective code 41 cannot move native 01 evidence into another population.
    assert "41" not in codes["GZEEB"]
    assert unknown.semantic == "" and unknown.product_semantic == "断层泛称"
    assert visual_nappe.semantic == "推覆体边界"


def test_explicit_feature_negation_survives_broad_category_compatibility():
    from geosciml4china.calibrate.decisions import fault_override_negations
    override = {"evidence": "seg33 不属于推覆体边界", "status": "adjudicated"}
    assert fault_override_negations(override) == ("推覆体边界",)
    cb = {"codes": {"GZEEB": {"01": {
        "semantic": "断层泛称", "source": "registry"}}}}
    thrust = GraphicEvidence(
        domain="fault", status="resolved", semantic="推覆体边界",
        guard="visual_form", visual_status="resolved", visual_family="实线+三角齿",
        candidates=("推覆体边界",))
    decided = decision_with_graphic(
        cb, "GZEEB", "01", thrust, fallback="推覆体边界",
        feature_human_semantic="断层泛称",
        feature_negated_semantics=fault_override_negations(override))
    # 泛称×推覆本身相容，但人工明确否定必须独立形成张力。
    assert decided.semantic == "推覆体边界"
    assert decided.relation == "tension"
    assert decided.review_required
    assert "明确否定" in decided.note
    record = DecisionRecord(
        domain="GZEEB", feature_id=33, native_code="07", calibrated_code="01",
        visual_family="实线+三角齿", graphic_semantic="推覆体边界",
        self_support_semantic="推覆体边界", semantic=decided.semantic,
        status="review", source=decided.source, relation=decided.relation,
        review_required=True, conflict_refs=("explicit_feature_negation",)).with_hash()
    # 当前契约：视觉证据、段级决策和产品输出均为推覆；否定是复核状态，
    # 不能自动派生一个“断层泛称”的正向产品override。
    assert record.graphic_semantic == "推覆体边界"
    assert record.semantic == "推覆体边界"
    assert record.product_semantic == "推覆体边界"
    assert record.review_required


def test_gzeeb_code_mle_tie_is_unresolved_not_dictionary_order(tmp_path):
    key = "gzeebtie"
    register_sheet(replace(get_sheet("kurgan"), key=key, root=tmp_path))
    _write(tmp_path, key, [_record(0, native="02", semantic="正断层"),
                           _record(1, native="02", semantic="逆断层")])
    codes = {"GZEEB": {}}
    _fit_gzeeb_from_decisions(codes, tmp_path, key)
    entry = codes["GZEEB"]["02"]
    assert entry["semantic"] == ""
    assert entry["source"] == "MLE未决"
    assert entry["mle_tie"] is True
    assert entry["segs"] == 2


def test_gzeeb_visual_decision_is_not_overwritten_by_registry_or_code_mle():
    cb = {"codes": {"GZEEB": {
        "05": {"semantic": "逆断层", "source": "registry"},
        "01": {"semantic": "断层", "source": "registry"},
    }}}
    dashed = GraphicEvidence(
        domain="fault", status="resolved", semantic="推测断层",
        guard="visual_form", visual_status="resolved", visual_family="纯虚线",
        visual_semantic="推测/推断表达", candidates=("推测断层",))
    decided = decision_with_graphic(
        cb, "GZEEB", "05", dashed, fallback="逆断层")
    assert decided.semantic == "推测断层"
    assert decided.source == "visual_semantics"
    assert decided.relation == "tension"
    assert decided.review_required

    solid = GraphicEvidence(
        domain="fault", status="ambiguous", visual_status="ambiguous",
        visual_family="单实线", visual_semantic="通用表达")
    unknown = decision_with_graphic(cb, "GZEEB", "01", solid, fallback="")
    assert unknown.semantic == ""
    assert unknown.source == "unresolved"
    assert unknown.review_required


def test_fault_level_tension_is_candidate_but_does_not_change_type_sample(tmp_path):
    from geosciml4china.calibrate.quality import build_source_quality
    key = "gzeeblevel"
    register_sheet(replace(get_sheet("kurgan"), key=key, root=tmp_path))
    record = replace(
        _record(0, semantic="逆断层"), visual_level="三级", attribute_level="一级",
        level_relation="tension", review_required=True,
        conflict_refs=("graphic_vs_GZEEE_level",)).with_hash()
    _write(tmp_path, key, [record])
    quality = build_source_quality(key)
    assert quality["domains"]["GZEEB"]["candidate"] == 1
    assert quality["domains"]["GZEEB"]["unresolved"] == 0
    row = quality["records"][0]
    assert row["status"] == "candidate"
    assert row["conflict_type"] == "graphic_vs_attribute_level"
    assert row["visual_level"] == "三级" and row["attribute_level"] == "一级"
    assert record.semantic == "逆断层"  # 级别张力不清空段级性质样本


def test_decision_store_carries_width_and_gzeee_level_axes(tmp_path):
    import pandas as pd
    from geosciml4china.calibrate.decisions import build_decision_store
    key = "gzeeblevelwire"
    register_sheet(replace(get_sheet("kurgan"), key=key, root=tmp_path))
    (tmp_path / f"codebook_{key}.json").write_text(json.dumps({
        "codebook": "geosciml4china/codebook/v1", "sheet": key,
        "codes": {"GZEEB": {"01": {"semantic": "断层", "source": "code_prior"}}},
    }, ensure_ascii=False), encoding="utf-8")
    pd.DataFrame([{
        "idx": 0, "fault_id": "F001", "GZEEB": "01", "gzeeb_eff": "01", "GZEEE": "101",
        "evidence_semantic": "逆断层", "structural_type": "逆断层",
        "own_structural_type": "推覆体边界", "evidence_votes": "逆断层=1；推测断层=2",
        "aux_verdict": "逆断层产状点", "name_semantic": "", "name_semantic_relation": "",
        "graphic_domain": "fault", "graphic_status": "ambiguous",
        "graphic_visual_status": "ambiguous", "graphic_visual_family": "单实线",
        "graphic_native_width": "0.8", "graphic_visual_level": "三级",
    }]).to_csv(tmp_path / f"_gzeeb_calibration_{key}.csv", index=False)
    pd.DataFrame([{"fault_id": "F001", "a1281": "1/2", "a1894": "3",
                   "gzeeb_check": "成员方向unsupported降信"}]).to_csv(
        tmp_path / f"_fault_triplets_{key}.csv", index=False)
    pd.DataFrame([{"aux_idx": "1", "direction_status": "unique_support"},
                  {"aux_idx": "2", "direction_status": "unique_support"},
                  {"aux_idx": "3", "direction_status": "unsupported"}]).to_csv(
        tmp_path / f"fault_aux_{key}.csv", index=False)
    payload = build_decision_store(key)
    record = payload["decisions"][0]
    assert record["semantic"] == "逆断层"
    assert record["visual_level"] == "三级"
    assert record["attribute_level"] == "一级"
    assert record["level_relation"] == "tension"
    assert record["review_required"]
    assert "graphic_vs_GZEEE_level" in record["conflict_refs"]
    assert record["own_segment_semantic"] == "推覆体边界"
    assert ["逆断层", 1.0] in record["evidence_votes"]
    assert record["aux_strength"] == "weak" and record["aux_vote_weight"] == 1.0
    assert record["aux_group_count"] == 1
    assert "aux3:unsupported" in record["weak_aux_evidence"]
    assert any("组合及降信证据" in x for x in record["evidence_refs"])


def test_segment_evidence_argmax_allows_refusal_and_no_code_self_proof():
    from geosciml4china.calibrate.gzeeb import segment_evidence_argmax
    assert segment_evidence_argmax({"逆断层": 3, "推覆体边界": 2}) == "逆断层"
    assert segment_evidence_argmax({"逆断层": 2, "正断层": 2}) == ""
    assert segment_evidence_argmax({"逆断层": 1}) == ""
    assert segment_evidence_argmax({}) == ""
    assert segment_evidence_argmax({"推测断层": 2, "逆断层": 2}) == "逆断层"
