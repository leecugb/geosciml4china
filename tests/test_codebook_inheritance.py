"""Unified codebook inheritance, conflict audit and provenance validation."""
from __future__ import annotations

import copy

import pytest

from geosciml4china.calibrate.codebook import (
    _project_record_product, semantic_from_decision)
from geosciml4china.calibrate.decisions import DecisionRecord


def _record(family="GZBD", idx=0, *, semantic="", status="unresolved",
            source="unresolved", relation="unresolved", review=True,
            self_support="", own="", conflicts=(), candidates=()):
    return DecisionRecord(
        domain=family, feature_id=idx, native_code="01", calibrated_code="01",
        visual_family="单实线", candidates=tuple(candidates), semantic=semantic, status=status, source=source,
        relation=relation, review_required=review, self_support_semantic=self_support,
        own_segment_semantic=own, evidence_refs=(f"synthetic#{idx}",),
        conflict_refs=tuple(conflicts)).with_hash()


def _codes(family="GZBD", semantic="整合接触"):
    return {family: {"01": {
        "semantic": semantic, "source": "MLE精化" if semantic else "MLE未决",
        "segs": 5 if semantic else 0, "mle_mixed": False, "mle_tie": False,
        "mle_top_share": 1.0 if semantic else 0.0,
        "confidence": "已决薄样本(5段·100%；已决样本<10)" if semantic else "未决",
    }}}


def test_gzbd_missing_evidence_inherits_codebook_without_changing_record():
    record = _record(relation="missing_required_side_entities",
                     candidates=("整合接触", "侵入接触"))
    assert record.product_semantic  # candidate audit label must not block inheritance
    product = _project_record_product(record, _codes())
    assert product["semantic"] == "整合接触"
    assert product["product_basis"] == "codebook_fallback"
    assert product["code_fallback"] and not product["generic_fallback"]
    assert product["segment_semantic"] == "" and product["specific_semantic"] == ""
    assert product["evidence_status"] == "unresolved"
    assert product["inheritance_conflict"] is False
    assert product["codebook_sample_n"] == 5
    assert record.semantic == "" and record.status == "unresolved"


def test_gzbd_conflicting_evidence_still_inherits_and_preserves_conflict():
    record = _record(
        semantic="角度不整合", self_support="角度不整合", status="review",
        source="self_support", relation="tension", review=True,
        conflicts=("native_angle_vs_codebook",))
    product = _project_record_product(record, _codes())
    assert product["semantic"] == "整合接触"
    assert product["product_basis"] == "codebook_fallback"
    assert product["segment_semantic"] == "角度不整合"
    assert product["specific_semantic"] == ""
    assert product["evidence_status"] == "review"
    assert product["inheritance_conflict"] is True
    assert "角度不整合≠整合接触" in product["inheritance_conflict_reason"]
    assert product["conflict_refs"] == ["native_angle_vs_codebook"]


def test_gzbd_depositional_gap_counterevidence_survives_codebook_inheritance():
    record = _record(
        self_support="不整合接触（先验建议→04/24）",
        relation="unresolved_unconformity_subtype")
    product = _project_record_product(record, _codes())
    assert product["semantic"] == "整合接触"
    assert product["inheritance_conflict"] is True
    assert "不整合接触≠整合接触" in product["inheritance_conflict_reason"]


def test_undefined_gzbd_codebook_remains_unknown():
    product = _project_record_product(_record(), _codes(semantic=""))
    assert product["semantic"] == ""
    assert product["product_basis"] == "unresolved"
    assert not product["code_fallback"]


def test_gzeeb_plain_solid_inherits_nappe_and_retains_gate_counterevidence():
    record = _record(family="GZEEB", relation="nappe_linetype_required")
    codes = _codes(family="GZEEB", semantic="推覆体边界")
    product = _project_record_product(record, codes)
    assert product["semantic"] == "推覆体边界"
    assert product["product_basis"] == "codebook_fallback"
    assert product["inheritance_conflict"] is True
    assert "nappe_linetype_required" in product["inheritance_conflict_reason"]
    assert record.semantic == "" and record.status == "unresolved"


def _cb_for(record, codes):
    return {"codes": codes, "decision_products": {record.domain: {
        str(record.feature_id): _project_record_product(record, codes)}}}


@pytest.mark.parametrize("field,value", [
    ("status", "resolved"),
    ("source", "self_support"),
    ("specific_semantic", "逆断层"),
    ("fallback_source", "generic_fault"),
    ("codebook_sample_n", 99),
    ("inheritance_conflict", True),
])
def test_code_fallback_provenance_tampering_is_rejected(field, value):
    record = _record(family="GZEEB")
    codes = _codes(family="GZEEB", semantic="逆断层")
    cb = _cb_for(record, codes)
    assert semantic_from_decision(cb, record) == "逆断层"
    tampered = copy.deepcopy(cb)
    tampered["decision_products"]["GZEEB"]["0"][field] = value
    with pytest.raises(ValueError, match=field):
        semantic_from_decision(tampered, record)


@pytest.mark.parametrize("field,value", [
    ("generic_fallback", False),
    ("fallback_source", "codebook_native_code"),
    ("specific_semantic", "断层泛称"),
])
def test_generic_fallback_provenance_tampering_is_rejected(field, value):
    record = _record(family="GZEEB")
    codes = _codes(family="GZEEB", semantic="")
    cb = _cb_for(record, codes)
    assert semantic_from_decision(cb, record) == "断层泛称"
    tampered = copy.deepcopy(cb)
    tampered["decision_products"]["GZEEB"]["0"][field] = value
    with pytest.raises(ValueError, match=field):
        semantic_from_decision(tampered, record)
