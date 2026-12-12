"""First-visual-semantic products lead over names, signatures and codebook priors."""
from geosciml4china.calibrate.codebook import decision_with_graphic
from geosciml4china.calibrate.decisions import apply_fault_name_priority
from geosciml4china.calibrate.graphics import GraphicEvidence
from geosciml4china.calibrate.visual_semantics import (
    SemanticDecision, VisualSemantic, first_fault_visual_semantic,
    integrate_visual_semantics, is_first_visual_semantic)


def test_first_visual_family_to_fault_semantics_mapping():
    assert first_fault_visual_semantic("纯虚线") == "推测断层"
    assert first_fault_visual_semantic("单实线", "正断层产状点") == "正断层"
    assert first_fault_visual_semantic("单实线", "逆断层产状点") == "逆断层"
    assert first_fault_visual_semantic("实线+三角齿") == "推覆体边界"
    assert first_fault_visual_semantic("单实线", "") == ""
    assert is_first_visual_semantic("左型走滑断层")
    assert is_first_visual_semantic("右型走滑断层")
    assert not is_first_visual_semantic("复合断层（逆-右行）")


def test_dashed_visual_product_precedes_human_reverse_label():
    visual = VisualSemantic(domain="fault", status="resolved",
                            family="纯虚线", visual_semantic="推测/推测表达")
    decision = integrate_visual_semantics(
        visual, human_semantic="逆断层", self_support_semantic="逆断层")
    assert decision.semantic == "推测断层"
    assert decision.source == "visual_semantics"
    assert decision.relation == "tension"
    assert decision.review_required


def test_solid_normal_attitude_precedes_human_reverse_label():
    visual = VisualSemantic(domain="fault", status="resolved", family="单实线",
                            visual_semantic="")
    decision = integrate_visual_semantics(
        visual, product_override="正断层", human_semantic="逆断层",
        self_support_semantic="逆断层")
    assert decision.semantic == "正断层"
    assert decision.source == "visual_semantics"
    assert decision.relation == "tension"


def test_decision_with_graphic_maps_aux_attitude_to_first_visual_fault_type():
    graphic = GraphicEvidence(
        domain="fault", status="resolved", semantic="", visual_family="单实线",
        visual_status="resolved", guard="visual_form", fingerprint="a" * 64)
    for verdict, expected in (("正断层产状点", "正断层"), ("逆断层产状点", "逆断层")):
        decision = decision_with_graphic(
            {"codes": {}}, "GZEEB", "01", graphic,
            fallback="", aux_verdict=verdict)
        assert decision.semantic == expected
        assert decision.source == "visual_semantics"


def test_name_priority_is_validation_only_for_first_visual_products():
    decision = SemanticDecision(
        semantic="逆断层", source="visual_semantics", relation="visual_first",
        review_required=False, note="")
    result = apply_fault_name_priority(
        decision, fault_name="某逆冲推覆断层", name_semantic="正断层")
    assert result.semantic == "逆断层"
    assert result.source == "visual_semantics"
    assert result.relation == "tension"
    assert result.review_required
    compatible = apply_fault_name_priority(
        decision, fault_name="某逆断层", name_semantic="逆断层")
    assert compatible.relation == "visual_first_validated"


def test_composite_name_priority_is_preserved_outside_first_visual_products():
    decision = SemanticDecision(
        semantic="断层泛称", source="self_support", relation="self_support_context",
        review_required=False, note="")
    result = apply_fault_name_priority(
        decision, fault_name="可支塔格右旋逆冲断裂F30", name_semantic="复合断层（逆-右行）")
    assert result.semantic == "复合断层（逆-右行）"
    assert result.source == "self_support"
    assert result.relation == "fault_name_priority"
