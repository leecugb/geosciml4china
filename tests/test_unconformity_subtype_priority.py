"""Depositional-gap priority over line-specific unconformity subtypes."""
from geosciml4china.calibrate.visual_semantics import SemanticDecision, enforce_contact_evidence


def _gap_decision():
    return SemanticDecision(
        semantic="不整合接触", source="self_support", visual_family="单实线",
        relation="self_support_context", candidates=("整合接触",), review_required=False,
        note="显著沉积间断（间断通则）")


def test_gap_without_guarded_line_preserves_unknown_subtype():
    result = enforce_contact_evidence(
        _gap_decision(), guarded_graphic_semantic="")
    assert result.semantic == ""
    assert result.relation == "unresolved_unconformity_subtype"
    assert result.review_required


def test_gap_with_guarded_angle_line_supports_angle_subtype():
    result = enforce_contact_evidence(
        _gap_decision(), guarded_graphic_semantic="角度不整合")
    assert result.semantic == "角度不整合"
    assert result.relation == "self_support_context"


def test_gap_with_guarded_parallel_line_supports_parallel_subtype():
    result = enforce_contact_evidence(
        _gap_decision(), guarded_graphic_semantic="平行不整合")
    assert result.semantic == "平行不整合"
    assert result.relation == "self_support_context"


def test_unrelated_guarded_line_cannot_override_gap_family():
    result = enforce_contact_evidence(
        _gap_decision(), guarded_graphic_semantic="整合接触")
    assert result.semantic == ""
    assert result.relation == "unresolved_unconformity_subtype"
