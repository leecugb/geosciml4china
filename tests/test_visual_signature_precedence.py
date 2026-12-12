"""Dashed visual evidence and code-level signatures have different MLE roles."""
from geosciml4china.calibrate.codebook import _eligible_mle_records
from geosciml4china.calibrate.decisions import (
    DecisionRecord, apply_code_signature_provenance)
from geosciml4china.calibrate.graphics import GraphicEvidence
from geosciml4china.calibrate.visual_semantics import SemanticDecision


def _decision(relation="code_level_signature"):
    return SemanticDecision(
        semantic="推测断层", source="code_signature", relation=relation,
        review_required=False, note="")


def _graphic():
    return GraphicEvidence(
        domain="fault", status="resolved", semantic="推测断层",
        visual_family="纯虚线", visual_status="resolved",
        visual_semantic="推测/推测表达", guard="visual_form",
        fingerprint="cc79ef5eb938")


def test_decisive_dashed_visual_evidence_enters_mle_as_visual_semantics():
    decision = apply_code_signature_provenance(
        _decision(), signature_hit=True, graphic=_graphic())
    assert decision.source == "visual_semantics"
    assert decision.relation == "visual_linestyle"
    record = DecisionRecord(
        domain="GZEEB", feature_id=40, native_code="02", calibrated_code="02",
        visual_family="纯虚线", semantic="推测断层", status="resolved",
        source=decision.source, relation=decision.relation,
        review_required=False, evidence_refs=("LINESTY.lib:2|0@cc79ef5eb938",)).with_hash()
    assert _eligible_mle_records([record], "GZEEB") == [record]


def test_signature_without_decisive_visual_support_is_not_an_mle_sample():
    decision = apply_code_signature_provenance(
        _decision(), signature_hit=True, graphic=None)
    assert decision.source == "code_signature"
    assert decision.relation == "code_level_signature"
    record = DecisionRecord(
        domain="GZEEB", feature_id=40, native_code="02", calibrated_code="02",
        semantic="推测断层", status="resolved", source=decision.source,
        relation=decision.relation, review_required=False,
        evidence_refs=("code-signature",)).with_hash()
    assert _eligible_mle_records([record], "GZEEB") == []


def test_visual_signature_provenance_does_not_erase_tension():
    decision = apply_code_signature_provenance(
        _decision("tension"), signature_hit=True, graphic=_graphic())
    assert decision.source == "visual_semantics"
    assert decision.relation == "tension"
