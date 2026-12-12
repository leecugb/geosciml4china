"""推测断层 requires an explicit dashed line style at both product gates."""
import pytest

from geosciml4china.calibrate.codebook import _project_record_product, semantic_from_decision
from geosciml4china.calibrate.decisions import (
    DecisionRecord, enforce_inferred_linestyle)
from geosciml4china.calibrate.fault_linestyles import inferred_linestyle_supported
from geosciml4china.calibrate.visual_semantics import SemanticDecision


def test_inferred_linestyle_family_is_explicit_not_cover_or_pulsating():
    assert inferred_linestyle_supported("纯虚线")
    assert inferred_linestyle_supported("虚线")
    assert inferred_linestyle_supported("虚线", allowed_families={"虚线变体"}) is False
    assert inferred_linestyle_supported("虚线变体", allowed_families={"虚线变体"})
    assert not inferred_linestyle_supported("单实线")
    assert not inferred_linestyle_supported("点-短线相间线")
    assert not inferred_linestyle_supported("")


def test_direct_inferred_decision_fails_closed_without_dashed_line():
    decision = SemanticDecision(
        semantic="推测断层", source="self_support",
        relation="self_support_context", note="q_interior")
    gated = enforce_inferred_linestyle(decision, "单实线")
    assert gated.semantic == ""
    assert gated.source == "unresolved"
    assert gated.relation == "inferred_linetype_required"
    assert gated.review_required
    assert "q_interior" in gated.note


def _record(family, semantic, status):
    return DecisionRecord(
        domain="GZEEB", feature_id=1, native_code="01", calibrated_code="01",
        visual_family=family,
        semantic=semantic, status=status, source="self_support",
        relation="self_support_context", review_required=False,
        evidence_refs=("native",)).with_hash()


def _codebook():
    return {"codes": {"GZEEB": {"01": {
        "semantic": "推测断层", "source": "MLE精化", "segs": 1,
        "mle_top_share": 1.0, "mle_mixed": False, "mle_tie": False,
    }}}, "decision_products": {"GZEEB": {}}}


def test_codebook_inferred_inheritance_requires_dashed_line():
    codebook = _codebook()
    solid = _project_record_product(_record("单实线", "", "unresolved"), codebook["codes"])
    dashed = _project_record_product(_record("纯虚线", "", "unresolved"), codebook["codes"])
    assert solid["semantic"] == "断层泛称"
    assert solid["product_basis"] == "generic_fallback"
    assert solid["linestyle_gate_rejected"]
    assert solid["linestyle_gate_reason"] == "inferred_linetype_required"
    assert dashed["semantic"] == "推测断层"
    assert dashed["product_basis"] == "codebook_fallback"
    assert not dashed["linestyle_gate_rejected"]


def test_codebook_projection_rejects_solid_direct_inferred_and_tampering():
    codebook = _codebook()
    record = _record("单实线", "推测断层", "resolved")
    product = _project_record_product(record, codebook["codes"])
    assert product["semantic"] == "断层泛称"
    assert product["product_basis"] == "generic_fallback"
    codebook["decision_products"]["GZEEB"]["1"] = product
    assert semantic_from_decision(codebook, record) == "断层泛称"
    codebook["decision_products"]["GZEEB"]["1"] = dict(
        product, semantic="推测断层", product_basis="segment_evidence")
    with pytest.raises(ValueError):
        semantic_from_decision(codebook, record)
