# -*- coding: utf-8 -*-
"""Segment-local fault-attitude evidence contracts, including F005/seg14."""
from __future__ import annotations

import json
from dataclasses import replace

import pandas as pd

from geosciml4china.calibrate.aux_segments import (
    assign_triplet_segments, triplet_segment_ids)
from geosciml4china.calibrate.decisions import build_decision_store
from geosciml4china.calibrate.gzeeb import triplet_aux_vote_weights_by_segment
from geosciml4china.sheets import get_sheet, register_sheet


F005_ASSOC = [
    {"aux_idx": 831, "seg_idx": 23, "arc_s": 1000.0},
    {"aux_idx": 832, "seg_idx": 23, "arc_s": 2000.0},
    {"aux_idx": 833, "seg_idx": 23, "arc_s": 1500.0},
    {"aux_idx": 1009, "seg_idx": 14, "arc_s": 5000.0},
]
F005_TRIPLET = {
    "fault_id": "F005", "src": "chain_extracted", "a1281": "831/832",
    "a1894": 833, "verdict": "正断层产状点", "form": "a-b-a",
    "gzeeb_check": "", "direction_check": "通过",
}


def test_f005_triplet_is_bound_to_seg23_not_whole_entity():
    rows = assign_triplet_segments([F005_TRIPLET], F005_ASSOC, {})
    assert rows[0]["segs"] == "23"
    assert triplet_segment_ids(F005_TRIPLET, F005_ASSOC) == (23,)
    assert triplet_aux_vote_weights_by_segment([F005_TRIPLET], F005_ASSOC) == {23: 2.0}


def test_multi_segment_triplet_covers_arc_interval_and_member_segments():
    assoc = [
        {"aux_idx": 1, "seg_idx": 1, "arc_s": 100.0},
        {"aux_idx": 2, "seg_idx": 2, "arc_s": 200.0},
        {"aux_idx": 3, "seg_idx": 3, "arc_s": 300.0},
    ]
    row = {"fault_id": "F009", "a1281": "1/3", "a1894": 2}
    seg_arc = {("F009", 1): (0.0, 150.0), ("F009", 2): (150.0, 250.0),
               ("F009", 3): (250.0, 350.0), ("F009", 4): (350.0, 500.0)}
    assigned = assign_triplet_segments([row], assoc, seg_arc)
    assert assigned[0]["segs"] == "1,2,3"


def test_legacy_triplet_without_scope_never_falls_back_to_entity_vote():
    assert triplet_segment_ids(F005_TRIPLET, assoc=F005_ASSOC) == (23,)
    orphan = dict(F005_TRIPLET, a1281="999", a1894=998)
    assert triplet_segment_ids(orphan, assoc=None) == ()
    assert triplet_aux_vote_weights_by_segment([orphan], assoc=None) == {}


def test_decision_store_f005_seg14_is_unresolved_while_seg23_stays_normal(tmp_path):
    key = "segmentauxf005"
    register_sheet(replace(get_sheet("kurgan"), key=key, root=tmp_path))
    (tmp_path / f"codebook_{key}.json").write_text(json.dumps({
        "codebook": "geosciml4china/codebook/v1", "sheet": key,
        "codes": {"GZEEB": {"05": {
            "semantic": "逆断层", "source": "MLE精化", "user_semantic": ""}}},
    }, ensure_ascii=False), encoding="utf-8")
    pd.DataFrame([
        {"idx": 14, "fault_id": "F005", "GZEEB": "05", "gzeeb_eff": "05",
         "evidence_semantic": "", "structural_type": "断层泛称",
         "own_structural_type": "断层泛称", "evidence_votes": "正断层=1；逆断层=1；推测断层=1",
         "aux_verdict": "正断层产状点", "graphic_domain": "fault", "graphic_status": "ambiguous"},
        {"idx": 23, "fault_id": "F005", "GZEEB": "05", "gzeeb_eff": "05",
         "evidence_semantic": "正断层", "structural_type": "正断层",
         "own_structural_type": "正断层", "evidence_votes": "正断层=3；逆断层=1",
         "aux_verdict": "正断层产状点", "graphic_domain": "fault", "graphic_status": "ambiguous"},
    ]).to_csv(tmp_path / f"_gzeeb_calibration_{key}.csv", index=False)
    pd.DataFrame([F005_TRIPLET]).to_csv(tmp_path / f"_fault_triplets_{key}.csv", index=False)
    pd.DataFrame([
        {"aux_idx": 831, "seg_idx": 23, "direction_status": "unique_support"},
        {"aux_idx": 832, "seg_idx": 23, "direction_status": "unique_support"},
        {"aux_idx": 833, "seg_idx": 23, "direction_status": "unique_support"},
        {"aux_idx": 1009, "seg_idx": 14, "direction_status": "unique_support"},
    ]).to_csv(tmp_path / f"fault_aux_{key}.csv", index=False)

    payload = build_decision_store(key)
    records = {r["feature_id"]: r for r in payload["decisions"]}
    seg14, seg23 = records[14], records[23]
    assert seg14["semantic"] == "" and seg14["status"] == "unresolved"
    assert seg14["aux_verdict"] == "" and seg14["aux_vote_weight"] == 0.0
    assert seg14["aux_group_count"] == 0 and seg14["aux_strength"] == "not_evaluated"
    assert not any("三联体" in ref or "triplets" in ref for ref in seg14["evidence_refs"])
    assert seg23["semantic"] == "正断层" and seg23["status"] == "resolved"
    assert seg23["aux_verdict"] == "正断层产状点" and seg23["aux_vote_weight"] == 2.0
    assert seg23["aux_group_count"] == 1 and seg23["aux_strength"] == "strong"
