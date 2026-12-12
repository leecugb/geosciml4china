"""Failed graphic atoms cannot be resurrected through visual_status/family."""
import pytest

from geosciml4china.calibrate.codebook import decision_with_graphic
from geosciml4china.calibrate.graphics import GraphicEvidence


@pytest.mark.parametrize("status", [
    "signature_mismatch", "form_mismatch", "recipe_mismatch", "decode_failed"])
@pytest.mark.parametrize("semantic,family", [
    ("角度不整合", "实线+侧点串"),
    ("平行不整合", "实线+平行断线"),
    ("推测界线", "纯虚线"),
    ("岩相接触", "点线"),
    ("脉动接触界线", "点-短线相间线"),
])
def test_failed_special_contact_graphic_cannot_resolve(status, semantic, family):
    graphic = GraphicEvidence(
        domain="contact", status=status, semantic=semantic, guard="",
        visual_status="resolved", visual_family=family, visual_semantic=semantic,
        candidates=(semantic,), fingerprint="a" * 64)
    decision = decision_with_graphic(
        {"codes": {"GZBD": {"04": {"semantic": "", "source": "MLE未决"}}}},
        "GZBD", "04", graphic, fallback="")
    assert graphic.decisive is False
    assert decision.semantic == ""
    assert decision.source == "unresolved"
    assert decision.review_required is True
    assert decision.visual_family == ""


def test_failed_graphic_family_cannot_validate_special_self_support():
    graphic = GraphicEvidence(
        domain="contact", status="signature_mismatch", semantic="角度不整合",
        guard="", visual_status="resolved", visual_family="实线+侧点串",
        visual_semantic="角度不整合", candidates=("角度不整合",),
        fingerprint="a" * 64)
    decision = decision_with_graphic(
        {"codes": {"GZBD": {"04": {"semantic": "", "source": "MLE未决"}}}},
        "GZBD", "04", graphic, fallback="角度不整合")
    assert decision.semantic == ""
    assert decision.relation == "missing_required_linestyle"
    assert decision.review_required is True
