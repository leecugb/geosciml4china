"""Conditional unit-pair fallback from direct visual unconformity siblings."""
from __future__ import annotations

import copy
import json

import pandas as pd
import pytest

from geosciml4china.calibrate.codebook import (
    _decision_product_projection, _project_record_product, semantic_from_decision)
from geosciml4china.calibrate.decisions import (
    DecisionRecord, SCHEMA as DECISION_SCHEMA, _sha)
from geosciml4china.convert.verify import conditional_fallback_provenance_issues


def _record(idx, *, semantic="", visual_family="单实线", status="unresolved",
            source="unresolved", relation="unresolved", review=True, native="01",
            candidates=()):
    return DecisionRecord(
        domain="GZBD", feature_id=idx, native_code=native, calibrated_code=native,
        visual_family=visual_family, semantic=semantic, status=status, source=source,
        relation=relation, review_required=review, candidates=tuple(candidates),
        self_support_semantic="不整合接触（先验建议→04/24）" if not semantic else semantic,
        evidence_refs=(f"synthetic#{idx}",), conflict_refs=()).with_hash()


def _project(tmp_path, second_semantic="角度不整合", second_family="实线+侧点串"):
    records = [
        _record(29, semantic="角度不整合", visual_family="实线+侧点串",
                status="resolved", source="visual_semantics", relation="validated",
                review=False, native="04"),
        _record(32, semantic=second_semantic, visual_family=second_family,
                status="resolved", source="visual_semantics", relation="validated",
                review=False, native="04"),
        _record(324, relation="unresolved_unconformity_subtype",
                candidates=("整合接触", "侵入接触")),
    ]
    decisions = [record.to_dict() for record in records]
    payload = {"schema": DECISION_SCHEMA, "sheet": "TEST", "decisions": decisions,
               "store_sha256": _sha(decisions)}
    (tmp_path / "decisions_TEST.json").write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    rows = [
        {"idx": 29, "left_codes": json.dumps(["ChA."]), "right_codes": json.dumps(["ChA.", "J1sh"])},
        {"idx": 32, "left_codes": json.dumps(["ChA."]), "right_codes": json.dumps(["ChA.", "J1sh"])},
        {"idx": 324, "left_codes": json.dumps(["J1sh"]), "right_codes": json.dumps(["ChA.", "J1sh"])},
    ]
    pd.DataFrame(rows).to_csv(tmp_path / "_boundary_sides.csv", index=False)
    codes = {"GZBD": {"01": {
        "semantic": "整合接触", "source": "MLE精化", "segs": 149,
        "mle_top_share": 1.0, "mle_mixed": False, "mle_tie": False,
        "confidence": "已决条件频率(149段·100%)",
    }}}
    projected = _decision_product_projection(tmp_path, "TEST", codes)
    return records, payload, codes, projected


def test_unit_pair_visual_siblings_create_thin_evidence_fallback(tmp_path):
    records, store, codes, projected = _project(tmp_path)
    product = projected["GZBD"]["324"]
    assert product["semantic"] == "角度不整合"
    assert product["product_basis"] == "codebook_fallback"
    assert product["fallback_source"] == "unit_pair_conditional_visual"
    assert product["evidence_status"] == "unresolved"
    assert product["unit_pair"] == "ChA|J1sh"
    assert product["unit_pair_donor_feature_ids"] == [29, 32]
    assert product["unit_pair_donor_decision_hashes"] == [records[0].decision_hash, records[1].decision_hash]
    assert product["unit_pair_thin_evidence"] is True
    assert product["codebook_sample_n"] == 2
    assert product["inheritance_conflict"] is True
    assert records[2].semantic == "" and records[2].status == "unresolved"

    conditional = projected["_conditional_unit_pairs"]
    decision_products = {family: value for family, value in projected.items()
                         if family != "_conditional_unit_pairs"}
    cb = {"sheet": "TEST", "codes": codes, "decision_products": decision_products,
          "conditional_unit_pair_products": conditional,
          "decision_store": {"sha256": store["store_sha256"]}}
    assert semantic_from_decision(cb, records[2], root=tmp_path) == "角度不整合"
    tampered = copy.deepcopy(cb)
    tampered["decision_products"]["GZBD"]["324"]["semantic"] = "整合接触"
    with pytest.raises(ValueError, match="semantic mismatch"):
        semantic_from_decision(tampered, records[2], root=tmp_path)
    tampered = copy.deepcopy(cb)
    tampered["conditional_unit_pair_products"]["324"]["sample_n"] = 99
    with pytest.raises(ValueError, match="Conditional unit-pair registry mismatch"):
        semantic_from_decision(tampered, records[2], root=tmp_path)
    with pytest.raises(ValueError, match="root required"):
        semantic_from_decision(cb, records[2])


def test_mixed_donor_semantics_cannot_create_unit_pair_fallback(tmp_path):
    records, _, codes, projected = _project(
        tmp_path, second_semantic="平行不整合", second_family="实线+平行断线")
    assert "_conditional_unit_pairs" not in projected
    product = projected["GZBD"]["324"]
    assert product["semantic"] == "整合接触"
    assert product["fallback_source"] == "codebook_native_code"
    assert product["codebook_sample_n"] == 149


def test_a31_conditional_provenance_validation_detects_registry_tampering(tmp_path):
    _, _, _, projected = _project(tmp_path)
    conditional = projected["_conditional_unit_pairs"]["324"]
    product = projected["GZBD"]["324"]
    assert conditional_fallback_provenance_issues("GZBD", "324", product, conditional) == []
    tampered = copy.deepcopy(product)
    tampered["codebook_sample_n"] = 149
    assert "GZBD#324:codebook_sample_n mismatch" in conditional_fallback_provenance_issues(
        "GZBD", "324", tampered, conditional)
    tampered = copy.deepcopy(product)
    tampered["unit_pair_donor_decision_hashes"][0] = "0" * 64
    assert "GZBD#324:unit_pair_donor_decision_hashes mismatch" in \
        conditional_fallback_provenance_issues("GZBD", "324", tampered, conditional)
    assert conditional_fallback_provenance_issues("GZBD", "324", product, {})
