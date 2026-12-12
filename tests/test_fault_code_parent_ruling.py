"""Explicit strike-slip parent code rulings never create or erase segment direction."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from geosciml4china.calibrate.codebook import (
    _eligible_mle_records, _fit_gzeeb_from_decisions, decision_with_graphic,
    _gzeeb_code_fallback_from_entry, _project_record_product)
from geosciml4china.calibrate.decisions import DecisionRecord, _sha, _store_payload
from geosciml4china.calibrate.relations import semantic_relation
from geosciml4china.calibrate.gzeeb import code_direction_optional
from geosciml4china.calibrate.registry import direction_policy


def cb():
    return {"codes": {"GZEEB": {"11": {
        "semantic": "走滑断层", "source": "registry",
        "segment_refinement_policy": "preserve_directional_evidence",
    }}}}


def test_strike_slip_parent_is_compatible_with_both_directions():
    for sense in ("左型走滑断层", "右型走滑断层"):
        assert semantic_relation("走滑断层", sense, domain="fault") == "compatible_refinement"
        decision = decision_with_graphic(cb(), "GZEEB", "11 ", fallback=sense)
        assert decision.semantic == sense
        assert decision.source == "self_support"
        assert not decision.review_required and decision.relation != "tension"


def test_parent_only_code_ruling_resolves_type_but_not_direction_or_mle():
    decision = decision_with_graphic(cb(), "GZEEB", "11 ", fallback="")
    assert decision.semantic == "走滑断层"
    assert decision.source == "human_ruling"
    assert decision.relation == "code_level_parent_ruling"
    assert not decision.review_required
    parent = SimpleNamespace(semantic="走滑断层", status="resolved", review_required=False,
                             conflict_refs=(), evidence_refs=("registry#11",),
                             source="human_ruling", relation="code_level_parent_ruling")
    assert _eligible_mle_records([parent], "GZEEB") == []


def test_feature_level_human_direction_remains_mle_eligible():
    record = SimpleNamespace(semantic="右型走滑断层", status="resolved", review_required=False,
                             conflict_refs=(), evidence_refs=("override#1",),
                             source="human_ruling", relation="human_ruling")
    assert _eligible_mle_records([record], "GZEEB") == [record]


def test_unknown_direction_exemption_requires_explicit_code_ruling():
    entry = {"semantic": "走滑断层", "direction_semantics": "none_at_code_level",
             "segment_refinement_policy": "preserve_directional_evidence"}
    assert code_direction_optional({"11 ": entry}, "11 ")
    assert not code_direction_optional({"11": {"semantic": "走滑断层"}}, "11")
    assert not code_direction_optional({"03": entry}, "11")


def test_native_trailing_space_does_not_create_parallel_mle_code(tmp_path):
    key = "normalizedgzeeb"
    record = DecisionRecord(
        domain="GZEEB", feature_id=0, native_code="11 ", calibrated_code="11 ",
        semantic="左型走滑断层", status="resolved", source="self_support",
        relation="self_support_context", review_required=False,
        evidence_refs=("native-098#1",)).with_hash()
    payload = _store_payload(key, Path("codebook.json"), "", [record])
    payload["store_sha256"] = _sha(payload["decisions"])
    (tmp_path / f"decisions_{key}.json").write_text(json.dumps(payload), encoding="utf-8")
    codes = {"GZEEB": {}}
    _fit_gzeeb_from_decisions(codes, tmp_path, key)
    assert list(codes["GZEEB"]) == ["11"]
    assert codes["GZEEB"]["11"]["segs"] == 1


def test_declared_parent_code_is_admissible_for_product_inheritance():
    entry = {"semantic": "走滑断层", "source": "registry",
             "code_level_parent_only": True}
    assert _gzeeb_code_fallback_from_entry(entry) == "走滑断层"
    record = DecisionRecord(
        domain="GZEEB", feature_id=59, native_code="11", calibrated_code="11",
        semantic="", status="unresolved", source="unresolved", relation="tension",
        review_required=True, evidence_refs=("native-098#59",)).with_hash()
    product = _project_record_product(record, {"GZEEB": {"11": entry}})
    assert product["semantic"] == "走滑断层"
    assert product["product_basis"] == "codebook_fallback"
    assert product["segment_semantic"] == ""
    assert product["evidence_status"] == "unresolved"


def test_direction_policy_separates_directional_and_parent_models():
    assert direction_policy({"semantic": "左型走滑断层",
                             "direction_semantics": "left_right_at_code_level"}) == "directional"
    assert direction_policy({"semantic": "右型走滑断层",
                             "direction_semantics": "left_right_at_code_level"}) == "directional"
    assert direction_policy({"semantic": "走滑断层",
                             "direction_semantics": "none_at_code_level",
                             "segment_refinement_policy": "preserve_directional_evidence"}) == "parent_only"
    assert direction_policy({"semantic": "走滑断层"}) == "unspecified"


def test_direction_policy_rejects_contradictory_or_unknown_contracts():
    import pytest
    with pytest.raises(ValueError, match="left- or right-lateral"):
        direction_policy({"semantic": "走滑断层",
                          "direction_semantics": "left_right_at_code_level"})
    with pytest.raises(ValueError, match="segment_refinement_policy"):
        direction_policy({"semantic": "走滑断层",
                          "direction_semantics": "none_at_code_level"})
    with pytest.raises(ValueError, match="unsupported direction_semantics"):
        direction_policy({"semantic": "走滑断层", "direction_semantics": "sometimes"})
