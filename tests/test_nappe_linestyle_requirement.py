"""推覆体边界 requires decoded triangular-tooth line support (2026-11-25)."""
from __future__ import annotations

import json
from dataclasses import replace

import pandas as pd

from geosciml4china.calibrate.decisions import build_decision_store
from geosciml4china.calibrate.graphics import GraphicEvidence, nappe_line_support
from geosciml4china.sheets import get_sheet, register_sheet


def test_nappe_line_support_rejects_single_solid_and_accepts_triangle():
    single = GraphicEvidence(domain="fault", status="resolved", semantic="推覆体边界",
                             form="实线", visual_family="单实线", guard="sha256",
                             fingerprint="a" * 64)
    triangle = replace(single, form="坐标列花样（填充多边形族）",
                       visual_family="实线+三角齿")
    assert not nappe_line_support(single)
    assert nappe_line_support(triangle)


def test_legacy_nappe_line_support_requires_guarded_filled_geometry():
    base = GraphicEvidence(domain="fault", status="resolved", semantic="推覆体边界",
                           form="坐标列花样（填充多边形族）", guard="sha256",
                           fingerprint="a" * 64)
    assert nappe_line_support(base)
    assert not nappe_line_support(replace(base, guard=""))
    assert not nappe_line_support(replace(base, form="实线"))


def _write_case(tmp_path, key: str, *, triangle=False, name=False):
    register_sheet(replace(get_sheet("kurgan"), key=key, root=tmp_path))
    code_sem = "断层泛称" if name else "推覆体边界"
    (tmp_path / f"codebook_{key}.json").write_text(json.dumps({
        "codebook": "geosciml4china/codebook/v1", "sheet": key,
        "codes": {"GZEEB": {"03": {"semantic": code_sem, "source": "MLE精化"}}},
    }, ensure_ascii=False), encoding="utf-8")
    fallback = "" if name else "推覆体边界"
    pd.DataFrame([{
        "idx": 30, "fault_id": "F073", "fault_name": "某逆冲推覆断层" if name else "",
        "GZEEB": "03", "gzeeb_eff": "03", "GZEEE": "101",
        "structural_type": "断层泛称" if name else "推覆体边界",
        "own_structural_type": "断层泛称" if name else "推覆体边界",
        "evidence_semantic": fallback,
        "evidence_votes": "正断层=2；逆断层=2；推覆体边界=1",
        "name_semantic": "推覆体边界" if name else "",
        "name_semantic_relation": "",
        "graphic_domain": "fault",
        "graphic_status": "resolved" if triangle else "ambiguous",
        "graphic_semantic": "推覆体边界" if triangle else "",
        "graphic_form": "坐标列花样（填充多边形族）" if triangle else "实线",
        "graphic_source": "linestyle_visual_semantics" if triangle else "",
        "graphic_guard": "visual_form" if triangle else "",
        "graphic_visual_status": "resolved" if triangle else "ambiguous",
        "graphic_visual_family": "实线+三角齿" if triangle else "单实线",
        "graphic_ref": "LINESTY.lib:41|0" if triangle else "LINESTY.lib:1|0",
        "graphic_fingerprint": "a" * 64,
    }]).to_csv(tmp_path / f"_gzeeb_calibration_{key}.csv", index=False)
    return build_decision_store(key)["decisions"][0]


def test_decision_store_blocks_single_solid_nappe_from_code_and_self_support(tmp_path):
    record = _write_case(tmp_path, "nappesinglegate")
    assert record["semantic"] == ""
    assert record["status"] == "unresolved" and record["review_required"]
    assert record["source"] == "unresolved"
    assert "nappe_linetype_required" in record["conflict_refs"]
    assert record["evidence_votes"] == [["正断层", 2.0], ["逆断层", 2.0],
                                        ["推覆体边界", 1.0]]


def test_decision_store_allows_nappe_with_decisive_triangle_line(tmp_path):
    record = _write_case(tmp_path, "nappetrianglegate", triangle=True)
    assert record["semantic"] == "推覆体边界"
    assert record["status"] == "resolved" and not record["review_required"]
    assert "nappe_linetype_required" not in record["conflict_refs"]


def test_fault_name_cannot_bypass_mandatory_nappe_line(tmp_path):
    record = _write_case(tmp_path, "nappenamegate", name=True)
    assert record["name_semantic"] == "推覆体边界"
    assert record["semantic"] == "" and record["status"] == "unresolved"
    assert record["review_required"]
    assert "nappe_linetype_required" in record["conflict_refs"]
    assert "fault_name_priority_contradiction" not in record["conflict_refs"]
