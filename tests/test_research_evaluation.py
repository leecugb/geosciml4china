# -*- coding: utf-8 -*-
"""Research evaluation keeps operational rates separate from independent accuracy."""
import pytest

from geosciml4china.semantics.evaluation import (
    decision_changes,
    evaluate_selective_semantics,
    operational_metrics,
    operational_metrics_by_domain,
)


def record(feature_id, semantic, status="resolved", source="self_support",
           review=False, relation="self_support_context", domain="GZBD"):
    return {
        "domain": domain, "feature_id": feature_id, "semantic": semantic,
        "status": status, "source": source, "relation": relation,
        "review_required": review, "evidence_refs": ["evidence#1"],
        "conflict_refs": [], "decision_hash": f"h{feature_id}",
    }


def test_operational_metrics_are_not_accuracy_claims():
    metrics = operational_metrics([
        record(1, "侵入接触"),
        record(2, "", status="unresolved", source="unresolved", review=True),
        record(3, "整合接触", source="human_ruling"),
        record(4, "断层接触", status="review", review=True),
    ])
    assert metrics["metric_type"] == "operational_not_geological_accuracy"
    assert metrics["total"] == 4
    assert metrics["final_resolved"] == 2
    assert metrics["not_final_or_abstained"] == 2
    assert metrics["human_ruling"] == 1
    assert metrics["self_support"] == 2
    assert metrics["final_resolution_rate"] == 0.5
    assert metrics["evidence_ref_coverage"] == 1.0
    assert "accuracy" not in metrics


def test_selective_evaluation_counts_incorrect_and_abstention_separately():
    records = [
        record(1, "侵入接触"),
        record(2, "整合接触"),
        record(3, "", status="unresolved", source="unresolved", review=True),
        record(4, "侵入接触", status="review", review=True),
        record(5, "侵入接触", source="human_ruling"),
    ]
    gold = {("GZBD", i): "侵入接触" for i in range(1, 6)}
    result = evaluate_selective_semantics(
        records, gold, eligible=lambda r: r["source"] != "human_ruling")
    assert result["gold_total"] == 4
    assert result["resolved_gold"] == 2
    assert result["correct"] == 1
    assert result["incorrect"] == 1
    assert result["abstained_or_review"] == 2
    assert result["coverage"] == 0.5
    assert result["selective_risk"] == 0.5
    assert result["resolved_precision"] == 0.5
    assert result["abstention_rate"] == 0.5
    assert result["all_gold_exact_match_with_abstention_penalized"] == 0.25
    assert not any(r["feature_id"] == 5 for r in result["records"])


def test_gold_and_decision_integrity_fail_closed():
    with pytest.raises(ValueError, match="duplicate decision"):
        operational_metrics([record(1, "x"), record(1, "y")])
    with pytest.raises(ValueError, match="empty concrete gold"):
        evaluate_selective_semantics([record(1, "x")], {("GZBD", 1): ""})
    with pytest.raises(ValueError, match="has no decision"):
        evaluate_selective_semantics([record(1, "x")], {("GZBD", 2): "x"})
    with pytest.raises(ValueError, match="duplicate decision key"):
        evaluate_selective_semantics(
            [record(1, "x"), record(1, "x")], {("GZBD", 1): "x"})


def test_optional_semantic_normalizer_is_explicit():
    records = [record(1, "断层接触（断裂界线）")]
    result = evaluate_selective_semantics(
        records, {("GZBD", 1): "断层接触"},
        normalizer=lambda value: value.split("（")[0])
    assert result["correct"] == 1
    assert result["selective_risk"] == 0.0


def test_decision_diff_requires_same_cohort_and_preserves_changes():
    before = [record(1, "", status="unresolved", source="unresolved", review=True),
              record(2, "整合接触")]
    after = [record(1, "侵入接触"), record(2, "整合接触")]
    changes = decision_changes(before, after)
    assert len(changes) == 1
    assert changes[0]["feature_id"] == 1
    assert changes[0]["changes"]["source"] == {
        "before": "unresolved", "after": "self_support"}
    with pytest.raises(ValueError, match="cohort mismatch"):
        decision_changes(before, after[:1])


def test_operational_metrics_by_domain_do_not_mix_denominators():
    result = operational_metrics_by_domain([
        record(1, "侵入接触", domain="GZBD"),
        record(1, "地层产状", domain="GZBBGA"),
        record(2, "", domain="GZBBGA", status="unresolved",
               source="unresolved", review=True),
    ])
    assert result["GZBD"]["total"] == 1
    assert result["GZBBGA"]["total"] == 2
    assert result["GZBBGA"]["final_resolution_rate"] == 0.5
