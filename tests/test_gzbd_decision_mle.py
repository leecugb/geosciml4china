"""GZBD native-code empirical MLE and unresolved-exclusion contracts."""
from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from geosciml4china.calibrate.codebook import (
    _fit_gzbd_from_decisions, decision_with_graphic, semantic_of)
from geosciml4china.calibrate.graphics import GraphicEvidence
from geosciml4china.calibrate.decisions import DecisionRecord, _sha, decision_store_path


def _record(idx: int, *, native="01", calibrated=None, semantic="整合接触",
            status="resolved") -> DecisionRecord:
    return DecisionRecord(
        domain="GZBD", feature_id=idx, native_code=native,
        calibrated_code=calibrated or native, visual_family="单实线",
        semantic=semantic, status=status,
        source="unresolved" if status == "unresolved" else "self_support",
        relation="ambiguous_candidates" if status == "unresolved" else "validated",
        review_required=status == "unresolved",
        evidence_refs=(f"synthetic#{idx}",)).with_hash()


def _write(root: Path, key: str, records) -> None:
    payload = {"schema": "geosciml4china/decision-store/v2", "sheet": key,
               "decisions": [r.to_dict() for r in records]}
    payload["store_sha256"] = _sha(payload["decisions"])
    decision_store_path(root, key).write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_gzbd_code_with_only_unknown_clears_stale_semantic(tmp_path):
    key = "gzbdunknown"
    _write(tmp_path, key, [_record(14, native="24", semantic="", status="unresolved")])
    codes = {"GZBD": {"24": {"semantic": "整合接触", "source": "MLE精化", "segs": 1}}}
    _fit_gzbd_from_decisions(codes, tmp_path, key)
    entry = codes["GZBD"]["24"]
    assert entry["semantic"] == ""
    assert entry["source"] == "MLE未决"
    assert entry["segs"] == 0
    assert entry["native_total"] == 1
    assert entry["excluded_unresolved"] == 1
    assert entry["mle_tie"] is False


def test_gzbd_highest_vote_tie_is_unresolved(tmp_path):
    key = "gzbdtie"
    _write(tmp_path, key, [
        _record(0, native="04", semantic="角度不整合"),
        _record(1, native="04", semantic="平行不整合"),
    ])
    codes = {"GZBD": {}}
    _fit_gzbd_from_decisions(codes, tmp_path, key)
    entry = codes["GZBD"]["04"]
    assert entry["semantic"] == ""
    assert entry["source"] == "MLE未决"
    assert entry["mle_tie"] is True
    assert entry["segs"] == 2
    assert "角度不整合×1" in entry["label_distribution"]
    assert "平行不整合×1" in entry["label_distribution"]


def test_gzbd_effective_code_cannot_move_native_population(tmp_path):
    key = "gzbdnative"
    _write(tmp_path, key, [
        _record(0, native="81", calibrated="10", semantic="断层接触（断裂界线）"),
        _record(1, native="81", calibrated="81", semantic="冰雪区界线"),
        _record(2, native="81", calibrated="81", semantic="冰雪区界线"),
        _record(3, native="81", calibrated="81", semantic="", status="unresolved"),
    ])
    codes = {"GZBD": {}}
    _fit_gzbd_from_decisions(codes, tmp_path, key)
    entry = codes["GZBD"]["81"]
    assert entry["semantic"] == "冰雪区界线"
    assert entry["segs"] == 3
    assert entry["native_total"] == 4
    assert entry["excluded_unresolved"] == 1
    assert "断层接触（断裂界线）×1" in entry["label_distribution"]
    assert "10" not in codes["GZBD"]


def test_gzbd_code_prior_candidate_does_not_reenter_mle_as_own_proof(tmp_path):
    key = "gzbd_prior"
    record = replace(
        _record(0, native="00", semantic="冰雪区界线", status="review"),
        source="code_prior", relation="prior_candidate_selection",
        review_required=True).with_hash()
    _write(tmp_path, key, [record])
    codes = {"GZBD": {"00": {"semantic": "冰雪区界线", "source": "MLE精化"}}}
    _fit_gzbd_from_decisions(codes, tmp_path, key)
    entry = codes["GZBD"]["00"]
    assert entry["semantic"] == ""
    assert entry["source"] == "MLE未决"
    assert entry["segs"] == 0
    assert entry["native_total"] == 1
    assert entry["excluded_code_prior"] == 1
    assert entry["excluded_unresolved"] == 0


def test_gzbd_mle_excludes_review_and_records_without_evidence_refs(tmp_path):
    key = "gzbd_resolved_only"
    review = replace(
        _record(0, native="11", semantic="侵入接触"), status="review",
        source="self_support", review_required=True,
        conflict_refs=("level_tension",)).with_hash()
    no_reference = replace(
        _record(1, native="11", semantic="侵入接触"), evidence_refs=()).with_hash()
    open_conflict = replace(
        _record(3, native="11", semantic="侵入接触"),
        conflict_refs=("unresolved_contact_conflict",)).with_hash()
    bad_source = replace(
        _record(4, native="11", semantic="侵入接触"),
        source="code_prior").with_hash()
    valid = _record(2, native="11", semantic="侵入接触")
    human = replace(
        _record(5, native="11", semantic="侵入接触"),
        source="human_ruling").with_hash()
    _write(tmp_path, key, [review, no_reference, open_conflict, bad_source, valid, human])
    codes = {"GZBD": {}}
    _fit_gzbd_from_decisions(codes, tmp_path, key)
    entry = codes["GZBD"]["11"]
    assert entry["segs"] == 2
    assert entry["excluded_review"] == 1
    assert entry["excluded_missing_evidence_ref"] == 1
    assert entry["excluded_open_conflict"] == 2  # review and resolved conflict overlap
    assert entry["excluded_source_policy"] == 1
    assert entry["excluded_code_prior"] == 1
    assert entry["excluded_total"] == 4
    assert entry["resolved_coverage"] == round(2 / 6, 6)
    assert entry["human_ruling_count"] == 1
    assert entry["statistical_independence_claim"] is False
    assert "self_support×1" in entry["source_distribution"]
    assert "human_ruling×1" in entry["source_distribution"]
    assert entry["not_for_unresolved_backfill"] is True


def test_empty_contact_calibration_cannot_be_replaced_by_fitted_code_prior():
    cb = {"codes": {"GZBD": {"11": {
        "semantic": "侵入接触", "source": "MLE精化", "user_semantic": ""}}}}
    decision = decision_with_graphic(cb, "GZBD", "11", None, fallback="")
    assert decision.semantic == ""
    assert decision.source == "unresolved"
    assert decision.review_required is True

def test_decision_store_uses_preinheritance_label_for_gzbd(tmp_path):
    import pandas as pd
    from geosciml4china.calibrate.decisions import build_decision_store
    from geosciml4china.sheets import get_sheet, register_sheet
    key = "gzbd_store"
    register_sheet(replace(get_sheet("kurgan"), key=key, code=key, root=tmp_path))
    (tmp_path / f"codebook_{key}.json").write_text(json.dumps({
        "codebook": "geosciml4china/codebook/v1", "sheet": key,
        "codes": {"GZBD": {"00": {
            "semantic": "冰雪区界线", "source": "MLE精化", "user_semantic": ""}}},
    }, ensure_ascii=False), encoding="utf-8")
    pd.DataFrame([{
        "idx": 0, "GZBD原码": "00", "GZBD_eff": "00",
        "标定语义": "冰雪区界线", "原标定语义": "", "状态": "未解析（码域外）",
        "证据": "码义继承（冰雪区界线）",
        "graphic_domain": "contact", "graphic_status": "ambiguous",
        "graphic_visual_status": "ambiguous", "graphic_visual_family": "单实线",
        "graphic_candidates": "整合接触|冰雪区界线",
        "graphic_ref": "LINESTY.lib:1|0", "graphic_fingerprint": "a" * 64,
    }]).to_csv(tmp_path / "_gzbd_semantic_interpretation.csv", index=False)
    payload = build_decision_store(key)
    record = payload["decisions"][0]
    assert record["self_support_semantic"] == ""
    assert record["semantic"] == "冰雪区界线"
    assert record["source"] == "code_prior"
    assert record["relation"] == "prior_candidate_selection"
    assert record["review_required"] is True


def test_nan_code_semantic_is_missing_not_a_resolved_label():
    cb = {"codes": {"GZBD": {"14": {
        "semantic": "nan", "source": "MLE精化", "user_semantic": ""}}}}
    assert semantic_of(cb, "GZBD", "14") == ""
    dashed = GraphicEvidence(
        domain="contact", status="resolved", semantic="推测/推断表达",
        visual_status="resolved", visual_family="纯虚线",
        candidates=("推测界线",))
    decision = decision_with_graphic(cb, "GZBD", "14", dashed, fallback="")
    assert decision.semantic == "推测界线"
    assert decision.source == "visual_semantics"
    assert decision.review_required is False


def test_cross_code_dashed_visual_keeps_intrusive_self_support_as_tension():
    cb = {"codes": {"GZBD": {"02": {
        "semantic": "侵入接触", "source": "MLE精化", "user_semantic": ""}}}}
    dashed = GraphicEvidence(
        domain="contact", status="resolved", semantic="推测/推断表达",
        visual_status="resolved", visual_family="纯虚线",
        candidates=("推测界线",))
    decision = decision_with_graphic(cb, "GZBD", "02", dashed, fallback="侵入接触")
    assert decision.semantic == "推测界线"
    assert decision.source == "visual_semantics"
    assert decision.relation == "tension"
    assert decision.review_required is True
