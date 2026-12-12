"""Independent dashed certainty and strike-slip sense form a valid composite."""
from __future__ import annotations

import pandas as pd

from geosciml4china.calibrate.decisions import (
    apply_inferred_strike_slip_composite, strike_slip_sense_evidence)
from geosciml4china.calibrate.relations import semantic_relation
from geosciml4china.calibrate.visual_semantics import (
    SemanticDecision, is_first_visual_semantic)
from geosciml4china.convert.mapping import faulttype_by_semantics


def test_inferred_sinistral_composite_is_compatible_not_contradictory():
    decision = SemanticDecision(
        semantic="推测断层", source="visual_semantics", relation="visual_linestyle")
    result = apply_inferred_strike_slip_composite(decision, "左行")
    assert result.semantic == "推测左型走滑断层"
    assert result.source == "visual_semantics"
    assert result.relation == "visual_first_validated"
    assert not result.review_required
    assert semantic_relation("推测断层", result.semantic, domain="fault") == "compatible_refinement"
    assert semantic_relation("左型走滑断层", result.semantic, domain="fault") == "compatible_refinement"
    assert semantic_relation("走滑断层", result.semantic, domain="fault") == "compatible_refinement"
    assert semantic_relation("右型走滑断层", result.semantic, domain="fault") == "distinct"
    assert is_first_visual_semantic(result.semantic)


def test_composite_faulttype_preserves_direction_and_certainty_is_separate():
    assert faulttype_by_semantics("推测左型走滑断层") == "sinistral_strike_slip_fault"
    assert faulttype_by_semantics("推测右型走滑断层") == "dextral_strike_slip_fault"
    unchanged = SemanticDecision(semantic="推测断层", source="visual_semantics")
    assert apply_inferred_strike_slip_composite(unchanged, "") is unchanged


def test_strike_sense_evidence_uses_unique_senses_and_keeps_refs(tmp_path):
    key = "J44C004003"
    pd.DataFrame([
        {"hook_id": 341, "seg": 44, "sense": "左行"},
        {"hook_id": 342, "seg": 44, "sense": "左行"},
        {"hook_id": 343, "seg": 6, "sense": "右行"},
        {"hook_id": 344, "seg": 7, "sense": "左行"},
        {"hook_id": 345, "seg": 7, "sense": "右行"},
    ]).to_csv(tmp_path / f"_line_aux_slip_{key}.csv", index=False)
    pd.DataFrame([
        {"fault_id": "F022", "id1": "a", "id2": "b", "sense": "左行", "segs": "44"},
        {"fault_id": "F008", "id1": "c", "id2": "d", "sense": "右行", "segs": "8"},
    ]).to_csv(tmp_path / f"_fault_hooks_{key}.csv", index=False)
    result = strike_slip_sense_evidence(tmp_path, key)
    assert result[44][0] == "左行"
    assert len(result[44][1]) == 3
    assert result[6][0] == "右行"
    assert result[7][0] == ""
    assert result[8][0] == "右行"
