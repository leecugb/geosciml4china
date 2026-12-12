# -*- coding: utf-8 -*-
"""Fault-name full-semantics and absolute-priority contracts (2026-11-24)."""
from __future__ import annotations

import json
from dataclasses import replace

import pandas as pd

from geosciml4china.calibrate.decisions import build_decision_store
from geosciml4china.calibrate.gzeeb import (
    dip_expectation_violation,
    fault_name_semantic_relation,
    name_sem,
    segment_evidence_argmax,
    structural_self_support_branch,
)
from geosciml4china.calibrate.relations import broad_kin_compatible
from geosciml4china.convert.mapping import faulttype_by_semantics
from geosciml4china.sheets import get_sheet, register_sheet


NAME = "可支塔格右旋逆冲断裂F30"
COMPOSITE = "复合断层（逆-右行）"


def test_fault_name_extracts_all_declared_components():
    assert name_sem(NAME) == COMPOSITE
    assert name_sem("某左旋正断层") == "复合断层（正-左行）"
    assert name_sem("某右行逆冲推覆断层") == "复合断层（推覆-右行）"
    # Existing single-component declarations keep their controlled vocabulary.
    assert name_sem("刀峰山逆冲推覆断层") == "推覆体边界"
    assert name_sem("双伍山正断层") == "正断层"
    assert name_sem("2号大石头北西逆断裂") == "逆断层"
    assert name_sem("某正断裂") == "正断层"
    assert name_sem("F48") == ""


def test_parameterized_composite_stays_out_of_discovery_and_maps_to_oblique():
    assert structural_self_support_branch(COMPOSITE) == "none"
    assert broad_kin_compatible("断层泛称", COMPOSITE)
    assert broad_kin_compatible("边界断裂", COMPOSITE)
    assert fault_name_semantic_relation(NAME, "断层泛称") == "compatible_refinement"
    assert fault_name_semantic_relation(NAME, "逆断层") == "compatible_refinement"
    assert fault_name_semantic_relation(NAME, "右型走滑断层") == "compatible_refinement"
    assert fault_name_semantic_relation(NAME, "正断层") == "distinct"
    assert fault_name_semantic_relation(NAME, "推覆体边界") == "distinct"
    assert faulttype_by_semantics(COMPOSITE) == "oblique_slip_fault"


def test_segment_name_priority_is_not_a_vote_against_other_channels():
    votes = {"右型走滑断层": 3.0, "逆断层": 1.0, "推测断层": 2.0}
    assert segment_evidence_argmax(votes, name_semantic=COMPOSITE) == COMPOSITE
    assert segment_evidence_argmax(votes, name_semantic="") == "右型走滑断层"


def _write_decision_case(tmp_path, key: str, *, contradictory_graphic: bool):
    register_sheet(replace(get_sheet("kurgan"), key=key, root=tmp_path))
    (tmp_path / f"codebook_{key}.json").write_text(json.dumps({
        "codebook": "geosciml4china/codebook/v1", "sheet": key,
        "codes": {"GZEEB": {"01": {
            "semantic": "断层泛称", "source": "registry", "user_semantic": ""}}},
    }, ensure_ascii=False), encoding="utf-8")
    graphic = contradictory_graphic
    pd.DataFrame([{
        "idx": 111, "fault_id": "F042", "fault_name": NAME,
        "GZEEB": "01", "gzeeb_eff": "01", "GZEEE": "101",
        "structural_type": COMPOSITE, "own_structural_type": COMPOSITE,
        "evidence_semantic": COMPOSITE,
        "evidence_votes": f"{COMPOSITE}=2；逆断层=1",
        "name_semantic": COMPOSITE,
        "name_semantic_relation": "compatible_refinement",
        "graphic_domain": "fault",
        "graphic_status": "resolved" if graphic else "ambiguous",
        "graphic_semantic": "推覆体边界" if graphic else "",
        "graphic_source": "linestyle_library_registry" if graphic else "",
        "graphic_guard": "sha256" if graphic else "",
        "graphic_visual_status": "resolved" if graphic else "ambiguous",
        "graphic_visual_family": "实线+三角齿" if graphic else "单实线",
        "graphic_ref": "LINESTY.lib:41|0" if graphic else "LINESTY.lib:1|0",
        "graphic_fingerprint": "a" * 64,
    }]).to_csv(tmp_path / f"_gzeeb_calibration_{key}.csv", index=False)
    return build_decision_store(key)["decisions"][0]


def test_decision_store_freezes_full_name_semantic_above_codebook(tmp_path):
    record = _write_decision_case(tmp_path, "faultnamepriority", contradictory_graphic=False)
    assert record["semantic"] == COMPOSITE
    assert record["own_segment_semantic"] == COMPOSITE
    assert record["self_support_semantic"] == COMPOSITE
    assert record["name_semantic"] == COMPOSITE
    assert record["source"] == "self_support"
    assert record["relation"] == "fault_name_priority"
    assert record["status"] == "resolved" and not record["review_required"]
    assert record["native_code"] == "01" and record["calibrated_code"] == "01"
    assert "LDZOFBA003.WL:GZEAB#111" in record["evidence_refs"]


def test_name_priority_preserves_contradictory_graphic_as_review(tmp_path):
    record = _write_decision_case(tmp_path, "faultnamecounter", contradictory_graphic=True)
    assert record["semantic"] == "推覆体边界"  # first visual product leads over the name
    assert record["graphic_semantic"] == "推覆体边界"
    assert record["source"] == "visual_semantics"
    assert record["relation"] == "visual_first_validated"
    assert record["status"] == "review" and record["review_required"]
    assert record["conflict_refs"] == []


def test_name_ablation_does_not_enter_name_priority_channel(tmp_path, monkeypatch):
    monkeypatch.setenv("G4C_ABLATE", "name")
    record = _write_decision_case(tmp_path, "faultnameablate", contradictory_graphic=False)
    assert record["relation"] != "fault_name_priority"
    assert "fault_name_priority_contradiction" not in record["conflict_refs"]


def test_thrust_gzece_is_reference_only_not_a23_conflict():
    # 2026-11-24 用户裁定：推覆倾角期望仅作参考，40°乃至其他正值均不生成冲突。
    assert dip_expectation_violation("推覆体边界", 40.0) == ""
    assert dip_expectation_violation("推覆体边界", 90.0) == ""
    assert dip_expectation_violation("推覆体边界", None) == ""
    assert dip_expectation_violation("推覆体边界", 0.0) == ""
    # 2026-12-05：所有结构类型的倾角均只作参考，不产生性质冲突。
    assert dip_expectation_violation("逆断层", 90.0) == ""
    assert dip_expectation_violation("正断层", 40.0) == ""
    assert dip_expectation_violation("逆断层", 40.0) == ""


def test_thrust_and_reverse_attitude_are_compatible_not_conflict():
    # 2026-11-25 用户裁定：推覆构造与逆产状是相容细化，不形成 A23 冲突。
    assert broad_kin_compatible("推覆体边界", "逆断层")
    assert broad_kin_compatible("逆断层", "推覆体边界") is False  # 逆不是推覆的广义容器
    assert fault_name_semantic_relation(
        "鳄鱼梁逆冲推覆断层F18", "逆断层") == "compatible_refinement"
    # 正/逆运动学对立仍按冲突处理，不能借相容规则消解。
    assert fault_name_semantic_relation("某逆冲推覆断层", "正断层") == "distinct"