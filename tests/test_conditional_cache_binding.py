"""Conditional unit-pair cache must be bound to boundary-sides content."""
from __future__ import annotations

import json

from geosciml4china.calibrate import codebook, decisions


def _record(feature_id, *, semantic, status, relation, visual_family=""):
    return decisions.DecisionRecord(
        domain="GZBD", feature_id=feature_id, native_code="04",
        calibrated_code="04", visual_family=visual_family,
        semantic=semantic, status=status, source=(
            "visual_semantics" if status == "resolved" else "unresolved"),
        relation=relation, review_required=False,
        evidence_refs=("_gzbd_semantic_interpretation.csv#0",),
    ).with_hash()


def test_conditional_products_track_boundary_side_content_in_one_process(
        tmp_path, monkeypatch):
    records = {
        0: _record(0, semantic="角度不整合", status="resolved",
                   relation="visual", visual_family="实线+侧点串"),
        1: _record(1, semantic="", status="unresolved",
                   relation="unresolved_unconformity_subtype"),
    }
    monkeypatch.setattr(decisions, "load_decision_store", lambda *args: object())
    monkeypatch.setattr(decisions, "records_by_domain", lambda store, domain: records)
    path = tmp_path / "_boundary_sides.csv"

    def write(right_for_target):
        rows = [
            {"idx": 0, "left_codes": json.dumps(["C1"]),
             "right_codes": json.dumps(["P1"])},
            {"idx": 1, "left_codes": json.dumps(["C1"]),
             "right_codes": json.dumps([right_for_target])},
        ]
        import pandas as pd
        pd.DataFrame(rows).to_csv(path, index=False)

    write("P1")
    first = codebook._conditional_unit_pair_products(str(tmp_path), "test", "same-store")
    assert first["1"]["semantic"] == "角度不整合"

    write("P2")
    second = codebook._conditional_unit_pair_products(str(tmp_path), "test", "same-store")
    assert "1" not in second
