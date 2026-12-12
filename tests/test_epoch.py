# -*- coding: utf-8 -*-
"""Conversion epoch manifest and formal-render product pinning tests."""
import json

import pytest
from geosciml4china.convert.epoch import (
    SCHEMA, build_epoch_manifest, verify_epoch_for_certification, verify_epoch_products,
)
from geosciml4china.render.sources import VIEWS
from geosciml4china.sheets import Sheet, register_sheet


def _sheet(tmp_path):
    key = "epoch-test"
    register_sheet(Sheet(key=key, code="E", title="E", root=tmp_path))
    (tmp_path / "geojson/manifest").mkdir(parents=True)
    (tmp_path / "geojson/L0").mkdir(parents=True)
    (tmp_path / "geojson/L1").mkdir(parents=True)
    (tmp_path / "geojson/manifest/l0_manifest.json").write_text("{}")
    (tmp_path / f"codebook_{key}.json").write_text("{}")
    (tmp_path / "geojson/L0/a.geojson").write_text("{}")
    (tmp_path / "geojson/L1/a.geojson").write_text("{}")
    out = tmp_path / "output/geosciml"
    lite = out / "lite"
    lite.mkdir(parents=True)
    for view in VIEWS:
        (lite / f"{view}.geojson").write_text("{}")
    (out / f"{key}_geosciml_full.gml").write_text("<gml/>")
    (out / f"{key}_style_generated.json").write_text("{}")
    (out / f"{key}_fault_styles_generated.json").write_text("{}")
    (out / "graphic_census.json").write_text("{}")
    (out / "pending_review.md").write_text("pending")
    (out / "reconciliation_report.md").write_text(
        "PASS 26 / WARN 0 / FAIL 3\n"
        "| A22 | FAIL | x |\n| A23 | FAIL | x |\n| A25 | FAIL | x |")
    return key, out


def test_epoch_build_and_verify_products(tmp_path):
    key, out = _sheet(tmp_path)
    doc = build_epoch_manifest(key)
    assert doc["epoch"] == SCHEMA
    assert doc["verification"]["fail"] == 3
    assert doc["verification"]["failing_ids"] == ["A22", "A23", "A25"]
    assert not doc["verification"]["canonical_semantics_accepted"]
    info = verify_epoch_products(
        out / f"{key}_epoch_manifest.json", tmp_path,
        gml_path=out / f"{key}_geosciml_full.gml",
        color_mapping_path=out / f"{key}_style_generated.json",
        fault_styles_path=out / f"{key}_fault_styles_generated.json")
    assert info["status"] == "verified"
    assert not info["certification_eligible"]
    assert info["epoch_id"] == doc["epoch_id"]
    with pytest.raises(ValueError, match="hash-verified but not certification-eligible"):
        verify_epoch_for_certification(
            out / f"{key}_epoch_manifest.json", tmp_path,
            gml_path=out / f"{key}_geosciml_full.gml",
            color_mapping_path=out / f"{key}_style_generated.json",
            fault_styles_path=out / f"{key}_fault_styles_generated.json")


def test_epoch_certification_accepts_clean_structural_verification(tmp_path):
    key, out = _sheet(tmp_path)
    (out / "reconciliation_report.md").write_text("PASS 26 / WARN 0 / FAIL 0\n")
    doc = build_epoch_manifest(key)
    info = verify_epoch_for_certification(
        out / f"{key}_epoch_manifest.json", tmp_path,
        gml_path=out / f"{key}_geosciml_full.gml",
        color_mapping_path=out / f"{key}_style_generated.json",
        fault_styles_path=out / f"{key}_fault_styles_generated.json")
    assert info["integrity_status"] == "verified"
    assert info["certification_status"] == "eligible"
    assert info["epoch_id"] == doc["epoch_id"]


def test_epoch_detects_product_drift_and_manifest_tampering(tmp_path):
    key, out = _sheet(tmp_path)
    build_epoch_manifest(key)
    contact = out / "lite/contact_view.geojson"
    contact.write_text('{"changed":true}')
    with pytest.raises(ValueError, match="contact_view.geojson"):
        verify_epoch_products(
            out / f"{key}_epoch_manifest.json", tmp_path,
            gml_path=out / f"{key}_geosciml_full.gml",
            color_mapping_path=out / f"{key}_style_generated.json",
            fault_styles_path=out / f"{key}_fault_styles_generated.json")
    contact.write_text("{}")
    path = out / f"{key}_epoch_manifest.json"
    doc = json.loads(path.read_text())
    doc["products"][0]["sha256"] = "0" * 64
    path.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="Epoch ID mismatch"):
        verify_epoch_products(
            path, tmp_path, gml_path=out / f"{key}_geosciml_full.gml",
            color_mapping_path=out / f"{key}_style_generated.json",
            fault_styles_path=out / f"{key}_fault_styles_generated.json")
    build_epoch_manifest(key)
    doc = json.loads(path.read_text())
    doc["verification"]["fail"] = 0
    doc["verification"]["canonical_semantics_accepted"] = True
    path.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="Epoch ID mismatch"):
        verify_epoch_products(
            path, tmp_path, gml_path=out / f"{key}_geosciml_full.gml",
            color_mapping_path=out / f"{key}_style_generated.json",
            fault_styles_path=out / f"{key}_fault_styles_generated.json")
    doc["sheet"] = "other-sheet"
    path.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="Epoch ID mismatch"):
        verify_epoch_products(
            path, tmp_path, gml_path=out / f"{key}_geosciml_full.gml",
            color_mapping_path=out / f"{key}_style_generated.json",
            fault_styles_path=out / f"{key}_fault_styles_generated.json")


def test_epoch_binds_visual_semantic_configuration(tmp_path):
    key, out = _sheet(tmp_path)
    config = tmp_path / "data" / f"graphic_semantics_{key}.json"
    config.parent.mkdir(exist_ok=True)
    config.write_text(json.dumps({"visual_semantics": False}))
    build_epoch_manifest(key)
    config.write_text(json.dumps({"visual_semantics": True}))
    with pytest.raises(ValueError, match="graphic_semantics"):
        verify_epoch_products(
            out / f"{key}_epoch_manifest.json", tmp_path,
            gml_path=out / f"{key}_geosciml_full.gml",
            color_mapping_path=out / f"{key}_style_generated.json",
            fault_styles_path=out / f"{key}_fault_styles_generated.json")


def test_epoch_binds_aux_code_ruling_and_exclusion_ledger(tmp_path):
    key, out = _sheet(tmp_path)
    data = tmp_path / "data"
    data.mkdir(exist_ok=True)
    registry = data / f"fault_aux_code_semantics_{key}.json"
    registry.write_text(json.dumps({"codes": {"175": {
        "role": "exclude", "status": "confirmed_cartographic_error"}}}))
    (tmp_path / f"_fault_aux_excluded_{key}.csv").write_text(
        "aux_idx,sub_no,status\n140,175,confirmed_cartographic_error\n",
        encoding="utf-8")
    (data / f"fault_aux_point_overrides_{key}.json").write_text(json.dumps({
        "points": {"49": {"role": "other_geologic"}}, "pairs": {}}))
    doc = build_epoch_manifest(key)
    roles = {row["role"] for row in doc["sources"]}
    assert "human_rulings:aux_code_semantics" in roles
    assert "human_rulings:aux_point_overrides" in roles
    assert "aux:excluded_points" in roles
    registry.write_text(json.dumps({"codes": {"175": {"role": "exclude"}}}))
    with pytest.raises(ValueError, match="fault_aux_code_semantics"):
        verify_epoch_products(
            out / f"{key}_epoch_manifest.json", tmp_path,
            gml_path=out / f"{key}_geosciml_full.gml",
            color_mapping_path=out / f"{key}_style_generated.json",
            fault_styles_path=out / f"{key}_fault_styles_generated.json")


def test_epoch_checks_actual_render_lite_directory(tmp_path):
    import shutil
    key, out = _sheet(tmp_path)
    build_epoch_manifest(key)
    alternate = tmp_path / "alternate-lite"
    shutil.copytree(out / "lite", alternate)
    (alternate / "contact_view.geojson").write_text('{"foreign":true}')
    with pytest.raises(ValueError, match="alternate-lite"):
        verify_epoch_products(
            out / f"{key}_epoch_manifest.json", tmp_path,
            gml_path=out / f"{key}_geosciml_full.gml",
            color_mapping_path=out / f"{key}_style_generated.json",
            fault_styles_path=out / f"{key}_fault_styles_generated.json",
            lite_dir=alternate)


def test_missing_epoch_is_fail_closed_with_remedy(tmp_path):
    with pytest.raises(FileNotFoundError, match="g4c epoch"):
        verify_epoch_products(
            tmp_path / "missing.json", tmp_path,
            gml_path=tmp_path / "a.gml", color_mapping_path=tmp_path / "a.json",
            fault_styles_path=tmp_path / "f.json")
