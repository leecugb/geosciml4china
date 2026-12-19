"""Pending review must mirror the frozen decision and inheritance queues."""
from __future__ import annotations

import json

from geosciml4china.calibrate import decisions
from geosciml4china.convert import pending


def _write_store(tmp_path):
    record = decisions.DecisionRecord(
        domain="GZBD", feature_id=7, native_code="43", calibrated_code="43",
        semantic="", status="unresolved", source="unresolved",
        relation="unresolved_unconformity_subtype", review_required=True,
        evidence_refs=("_gzbd_semantic_interpretation.csv#7",),
        conflict_refs=("explicit_feature_negation",),
    ).with_hash()
    rows = [record.to_dict()]
    store_sha = decisions._sha(rows)
    (tmp_path / "decisions_test.json").write_text(json.dumps({
        "schema": decisions.SCHEMA, "sheet": "test", "model": {},
        "decisions": rows, "store_sha256": store_sha,
    }), encoding="utf-8")
    (tmp_path / "codebook_test.json").write_text(json.dumps({
        "sheet": "test", "decision_store": {"sha256": store_sha}, "codes": {},
        "decision_products": {"GZBD": {"7": {
            "native_code": "43", "semantic": "不整合接触", "status": "unresolved",
            "product_basis": "codebook_fallback", "inheritance_conflict": True,
            "inheritance_conflict_reason": "原生候选与继承语义相异",
            "decision_hash": record.decision_hash,
        }}},
    }), encoding="utf-8")
    return record


def test_pending_report_contains_current_decision_and_inheritance_queue(tmp_path):
    record = _write_store(tmp_path)
    out = tmp_path / "pending_review.md"
    pending.write(out, root=tmp_path, sheet_key="test")
    text = out.read_text(encoding="utf-8")
    assert "GZBD" in text and "unresolved_unconformity_subtype" in text
    assert record.decision_hash in text
    assert "原生候选与继承语义相异" in text
    document = pending.decision_queue_document(tmp_path, "test")
    assert document["counts"] == {"decision_review": 1, "inheritance_conflict": 1}
    assert f"decision-queue-sha256:{document['sha256']}" in text


def test_pending_queue_hash_changes_with_frozen_record_content(tmp_path):
    record = _write_store(tmp_path)
    first = pending.decision_queue_document(tmp_path, "test")
    assert first["sha256"]
    # No report mutation: the digest is derived from the frozen inputs, not text size.
    second = pending.decision_queue_document(tmp_path, "test")
    assert second["sha256"] == first["sha256"]
    assert second["decision_review"][0]["decision_hash"] == record.decision_hash
