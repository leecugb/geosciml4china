"""Confirmed contact cartographic-error adjudication contracts."""
from __future__ import annotations

import json
from dataclasses import replace

import pandas as pd

from geosciml4china.calibrate.decisions import build_decision_store
from geosciml4china.calibrate.quality import build_source_quality
from geosciml4china.sheets import get_sheet, register_sheet


def test_confirmed_contact_error_preserves_graphic_counterevidence(tmp_path):
    key = "contact_error"
    register_sheet(replace(get_sheet("kurgan"), key=key, code=key, root=tmp_path))
    (tmp_path / f"codebook_{key}.json").write_text(json.dumps({
        "codebook": "geosciml4china/codebook/v1", "sheet": key,
        "codes": {"GZBD": {"02": {
            "semantic": "第四系界线", "source": "MLE精化", "user_semantic": ""}}},
    }, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "data").mkdir()
    (tmp_path / "data/gzbd_overrides.json").write_text(json.dumps({
        "semantic_overrides": {"723": {
            "semantic": "侵入接触", "status": "confirmed_cartographic_error",
            "native_graphic_pair": "2|1", "evidence": "用户核实虚线为编图错误",
        }},
    }, ensure_ascii=False), encoding="utf-8")
    pd.DataFrame([{
        "idx": 723, "GZBD原码": "02", "GZBD_eff": "02",
        "标定语义": "侵入接触", "原标定语义": "侵入接触",
        "状态": "用户裁定语义（编图错误）", "证据": "用户核实虚线为编图错误",
        "graphic_domain": "contact", "graphic_status": "resolved",
        "graphic_semantic": "推测界线", "graphic_visual_status": "resolved",
        "graphic_visual_family": "纯虚线", "graphic_candidates": "推测界线",
        "graphic_guard": "visual_form", "graphic_ref": "LINESTY.lib:2|1",
        "graphic_fingerprint": "a" * 64,
    }]).to_csv(tmp_path / "_gzbd_semantic_interpretation.csv", index=False)
    payload = build_decision_store(key)
    record = payload["decisions"][0]
    assert record["native_code"] == "02" and record["calibrated_code"] == "02"
    assert record["graphic_semantic"] == "推测界线"
    assert record["semantic"] == "侵入接触"
    assert record["source"] == "human_ruling"
    assert record["relation"] == "confirmed_cartographic_error"
    assert record["status"] == "resolved" and record["review_required"] is False
    assert record["conflict_refs"] == ["confirmed_cartographic_error"]
    quality = build_source_quality(key)
    assert quality["domains"]["GZBD"]["confirmed"] == 1
    assert quality["domains"]["GZBD"]["candidate"] == 0
    row = quality["records"][0]
    assert row["status"] == "confirmed"
    assert row["graphic_semantic"] == "推测界线"
    assert row["codebook_semantic"] == "侵入接触"
    assert row["original_value_preserved"] is True


def test_ordinary_semantic_adjudication_is_not_a_confirmed_source_defect(tmp_path):
    key = "contact_semantic"
    register_sheet(replace(get_sheet("kurgan"), key=key, code=key, root=tmp_path))
    (tmp_path / f"codebook_{key}.json").write_text(json.dumps({
        "codebook": "geosciml4china/codebook/v1", "sheet": key,
        "codes": {"GZBD": {"00": {
            "semantic": "水体边界", "source": "MLE精化", "user_semantic": ""}}},
    }, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "data").mkdir()
    (tmp_path / "data/gzbd_overrides.json").write_text(json.dumps({
        "semantic_overrides": {"312": {
            "semantic": "第四系界线", "status": "adjudicated_semantic",
            "native_graphic_pair": "1|0", "evidence": "用户核实一侧第四系、一侧侵入体",
        }},
    }, ensure_ascii=False), encoding="utf-8")
    pd.DataFrame([{
        "idx": 312, "GZBD原码": "00", "GZBD_eff": "00",
        "标定语义": "第四系界线", "原标定语义": "第四系界线",
        "状态": "用户裁定语义", "证据": "用户核实一侧第四系、一侧侵入体",
        "graphic_domain": "contact", "graphic_status": "ambiguous",
        "graphic_semantic": "", "graphic_visual_status": "ambiguous",
        "graphic_visual_family": "单实线",
        "graphic_candidates": "水体边界|第四系界线|侵入接触",
        "graphic_ref": "LINESTY.lib:1|0", "graphic_fingerprint": "a" * 64,
    }]).to_csv(tmp_path / "_gzbd_semantic_interpretation.csv", index=False)
    pd.DataFrame([{
        "idx": 312, "left_codes": '["Qhal"]', "right_codes": '["γD"]',
    }]).to_csv(tmp_path / "_boundary_sides.csv", index=False)
    payload = build_decision_store(key)
    record = payload["decisions"][0]
    assert record["semantic"] == "第四系界线"
    assert record["source"] == "human_ruling"
    assert record["relation"] == "human_ruling"
    assert record["status"] == "resolved" and record["review_required"] is False
    assert record["conflict_refs"] == []
    quality = build_source_quality(key)
    assert quality["domains"]["GZBD"]["confirmed"] == 0
    assert quality["domains"]["GZBD"]["candidate"] == 0
    assert quality["records"] == []


def test_confirmed_error_without_type_closes_source_quality_but_not_semantics(tmp_path):
    key = "contact_error_unknown"
    register_sheet(replace(get_sheet("kurgan"), key=key, code=key, root=tmp_path))
    (tmp_path / f"codebook_{key}.json").write_text(json.dumps({
        "codebook": "geosciml4china/codebook/v1", "sheet": key,
        "codes": {"GZBD": {"16": {"semantic": "", "source": "MLE未决"}}},
    }, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "data").mkdir()
    (tmp_path / "data/gzbd_overrides.json").write_text(json.dumps({
        "semantic_overrides": {"1225": {
            "semantic": "", "status": "confirmed_cartographic_error",
            "native_graphic_pair": "2|0", "evidence": "专家仅确认编图错误，未裁接触类型",
        }},
    }, ensure_ascii=False), encoding="utf-8")
    pd.DataFrame([{
        "idx": 1225, "GZBD原码": "16", "GZBD_eff": "16",
        "标定语义": "", "原标定语义": "", "状态": "用户裁定语义（编图错误）",
        "证据": "专家仅确认编图错误，未裁接触类型",
        "graphic_domain": "contact", "graphic_status": "resolved",
        "graphic_semantic": "推测界线", "graphic_visual_status": "resolved",
        "graphic_visual_family": "纯虚线", "graphic_candidates": "推测界线",
        "graphic_guard": "visual_form", "graphic_ref": "LINESTY.lib:2|0",
        "graphic_fingerprint": "b" * 64,
    }]).to_csv(tmp_path / "_gzbd_semantic_interpretation.csv", index=False)
    record = build_decision_store(key)["decisions"][0]
    assert record["semantic"] == "" and record["status"] == "unresolved"
    assert record["source"] == "human_ruling"
    assert record["relation"] == "confirmed_cartographic_error"
    assert record["review_required"] is False
    assert record["graphic_semantic"] == "推测界线"
    assert record["conflict_refs"] == ["confirmed_cartographic_error"]
    quality = build_source_quality(key)
    assert quality["domains"]["GZBD"]["confirmed"] == 1
    assert quality["domains"]["GZBD"]["unresolved"] == 1


def test_unconformity_gap_suggestion_preserves_subtype_review_reason(tmp_path):
    key = "contact_unconformity_gap"
    register_sheet(replace(get_sheet("kurgan"), key=key, code=key, root=tmp_path))
    (tmp_path / f"codebook_{key}.json").write_text(json.dumps({
        "codebook": "geosciml4china/codebook/v1", "sheet": key,
        "codes": {"GZBD": {"01": {"semantic": "整合接触", "source": "MLE精化"}}},
    }, ensure_ascii=False), encoding="utf-8")
    pd.DataFrame([{
        "idx": 408, "GZBD原码": "01", "GZBD_eff": "01",
        "标定语义": "不整合接触（先验建议→04/24）",
        "原标定语义": "不整合接触（先验建议→04/24）",
        "状态": "分歧未裁定", "证据": "显著沉积间断（间断通则）",
        "graphic_domain": "contact", "graphic_status": "ambiguous",
        "graphic_semantic": "", "graphic_visual_status": "ambiguous",
        "graphic_visual_family": "单实线", "graphic_candidates": "整合接触|侵入接触",
        "graphic_ref": "LINESTY.lib:1|0", "graphic_fingerprint": "a" * 64,
    }]).to_csv(tmp_path / "_gzbd_semantic_interpretation.csv", index=False)
    record = build_decision_store(key)["decisions"][0]
    assert record["semantic"] == "" and record["status"] == "unresolved"
    assert record["relation"] == "unresolved_unconformity_subtype"
    assert record["review_required"] is True
    assert record["self_support_semantic"] == "不整合接触（先验建议→04/24）"
