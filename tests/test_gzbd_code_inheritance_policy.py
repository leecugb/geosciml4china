"""Sheet-scoped native-code inheritance can be disabled without changing direct evidence."""
from __future__ import annotations

import json

from geosciml4china.calibrate.codebook import (
    _code_fallback_from_entry, _load_registry, _project_record_product)
from geosciml4china.calibrate.decisions import DecisionRecord


def _codes():
    return {"GZBD": {"02": {
        "semantic": "第四系界线", "source": "MLE精化", "segs": 202,
        "mle_mixed": False, "mle_tie": False,
        "code_level_inheritance_allowed": False,
    }}}


def test_registry_loads_gzbd_inheritance_policy(tmp_path):
    key = "J44C004003"
    (tmp_path / f"fault_semantics_{key}.json").write_text(json.dumps({
        "gzbd_semantics": {"02": {
            "semantic": "", "code_level_inheritance_allowed": False,
            "code_level_inheritance_note": "native miscoding",
        }}
    }), encoding="utf-8")
    registry = _load_registry(tmp_path, key)
    entry = registry["GZBD"]["02"]
    assert entry["code_level_inheritance_allowed"] is False
    assert entry["code_level_inheritance_note"] == "native miscoding"


def test_code_fallback_is_disabled_by_sheet_policy():
    entry = _codes()["GZBD"]["02"]
    assert _code_fallback_from_entry(entry, "GZBD") == ""
    assert _code_fallback_from_entry(
        {**entry, "code_level_inheritance_allowed": True}, "GZBD") == "第四系界线"


def test_unresolved_and_review_products_do_not_inherit_miscoded_quaternary():
    unresolved = DecisionRecord(
        domain="GZBD", feature_id=885, native_code="02", calibrated_code="02",
        visual_family="实线+侧点串", graphic_semantic="角度不整合",
        semantic="", status="unresolved", source="unresolved",
        relation="unresolved_unconformity_subtype", review_required=True,
        evidence_refs=("LINESTY.lib:17|0@abc",),
    ).with_hash()
    review = DecisionRecord(
        domain="GZBD", feature_id=878, native_code="02", calibrated_code="02",
        visual_family="点-短线相间线", graphic_semantic="脉动接触界线",
        self_support_semantic="岩性过渡渐变界线", semantic="脉动接触界线",
        status="review", source="visual_semantics", relation="tension",
        review_required=True, evidence_refs=("LINESTY.lib:3|0@def",),
        conflict_refs=("prior_human_or_self_support",),
    ).with_hash()
    for record in (unresolved, review):
        product = _project_record_product(record, _codes())
        assert product["product_basis"] == "unresolved"
        assert product["semantic"] == ""
        assert product["codebook_semantic"] == ""
        assert product["inheritance_conflict"] is False
    review_product = _project_record_product(review, _codes())
    assert review_product["segment_semantic"] == "脉动接触界线"


def test_direct_quaternary_decision_is_not_disabled():
    record = DecisionRecord(
        domain="GZBD", feature_id=1, native_code="02", calibrated_code="02",
        visual_family="单实线", semantic="第四系界线", status="resolved",
        source="self_support", relation="solid_side_context", review_required=False,
        evidence_refs=("_boundary_sides.csv#1",),
    ).with_hash()
    product = _project_record_product(record, _codes())
    assert product["product_basis"] == "segment_evidence"
    assert product["semantic"] == "第四系界线"
