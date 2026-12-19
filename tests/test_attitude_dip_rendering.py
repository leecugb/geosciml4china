"""F02: attitude dip ranges, fractions, legal zero and missing/invalid rendering.

Hermetic synthetic regressions for Lite adaptation, semantic attitude rendering,
C5 mirror interval verification and render evidence/log surfacing.
"""
from __future__ import annotations

import json
import sys

import geopandas as gpd
import matplotlib
import pandas as pd
import pytest
from shapely.geometry import LineString, Point, Polygon

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from geosciml4china.render import pdf_writer as pw
from geosciml4china.render.adapters import adapt_site_observations
from geosciml4china.render.ir import Layer, Map
from geosciml4china.render.mirror import check_consistency
from geosciml4china.render.render import main as render_main
from geosciml4china.render.render import render_map_with_overlays


def _lite_feature(index: int, observed, *, sem_type: str = "地层产状") -> dict:
    return {
        "type": "Feature",
        "properties": {
            "identifier": {"value": f"https://example.org/attitude/{index}"},
            "symbolRotation": 300,
            "observedValue": observed,
            "observedProperty": "planar orientation",
            "sem_type": sem_type,
            "genericSymbolizer": sem_type,
        },
        "geometry": {"type": "Point", "coordinates": [74.0 + index * 0.01, 42.0]},
    }


def _draw_attitudes(gdf):
    fig, ax = plt.subplots()
    evidence = {}
    try:
        pw.render_attitude_layer(ax, gdf, meters_per_px=30.0,
                                 render_evidence=evidence)
        texts = [t.get_text() for t in ax.texts]
        n_lines = len(ax.lines)
        records = list(evidence.get("attitudes") or [])
    finally:
        plt.close(fig)
    return texts, n_lines, records


# ---------------------------------------------------------------------------
# 1. Lite adapter: preserve interval lower/upper/raw and tri-state dip
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("raw", "lower", "upper", "label"), [
    ("35–40", 35.0, 40.0, "35–40"),
    ("40～35", 35.0, 40.0, "35–40"),
    ("35-40", 35.0, 40.0, "35–40"),
    ("35.5–40.5", 35.5, 40.5, "35.5–40.5"),
])
def test_adapter_preserves_range_interval_raw_and_normalized_label(
        raw, lower, upper, label):
    gdf, report = adapt_site_observations([_lite_feature(0, raw)])
    row = gdf.iloc[0]
    assert row["dip"] == pytest.approx(lower)
    assert row["dip_hi"] == pytest.approx(upper)
    assert row["dip_raw"] == raw
    assert row["dip_label"] == label
    assert row["dip_kind"] == "range"
    assert row["dip_status"] == "valid"
    assert report["bad_dip"] == 0
    assert report.get("missing_dip", 0) == 0


def test_adapter_distinguishes_zero_fraction_missing_and_invalid():
    values = [0, "0", "35.5", "", None, "nan", "unknown", "abc", "30-", "20-95", "-5"]
    gdf, report = adapt_site_observations(
        [_lite_feature(i, v) for i, v in enumerate(values)])
    rows = list(gdf.iterrows())

    for i in (0, 1):
        row = rows[i][1]
        assert row["dip"] == 0.0
        assert pd.isna(row["dip_hi"])
        assert row["dip_label"] == "0"
        assert row["dip_kind"] == "single"
        assert row["dip_status"] == "valid"

    fraction = rows[2][1]
    assert fraction["dip"] == pytest.approx(35.5)
    assert pd.isna(fraction["dip_hi"])
    assert fraction["dip_label"] == "35.5"
    assert fraction["dip_status"] == "valid"

    for i in (3, 4, 5, 6):
        row = rows[i][1]
        assert pd.isna(row["dip"])
        assert pd.isna(row["dip_hi"])
        assert row["dip_label"] == ""
        assert row["dip_status"] == "missing"

    for i, raw in ((7, "abc"), (8, "30-"), (9, "20-95"), (10, "-5")):
        row = rows[i][1]
        assert pd.isna(row["dip"])
        assert pd.isna(row["dip_hi"])
        assert row["dip_label"] == ""
        assert row["dip_status"] == "invalid"
        assert row["dip_raw"] == raw

    assert report["bad_dip"] == 4
    assert report["missing_dip"] == 4
    assert [d["observedValue"] for d in report["bad_dip_details"]] == [
        "abc", "30-", "20-95", "-5"]


# ---------------------------------------------------------------------------
# 2. Semantic renderer: exact labels, zero vs missing/invalid, symbol retained
# ---------------------------------------------------------------------------


def test_render_attitude_layer_draws_exact_range_fraction_and_zero_labels():
    gdf, _ = adapt_site_observations([
        _lite_feature(0, "35–40"), _lite_feature(1, "35.5"), _lite_feature(2, "0")])
    texts, n_lines, records = _draw_attitudes(gdf)
    assert texts == ["35–40", "35.5", "0"]
    assert n_lines == 6  # strike + dip tick for every point
    assert [r["status"] for r in records] == ["rendered"] * 3
    assert records[0]["dip_label"] == "35–40"
    assert records[0]["dip_upper"] == pytest.approx(40.0)


def test_render_attitude_layer_missing_and_invalid_never_become_zero_and_keep_symbol():
    gdf, _ = adapt_site_observations([
        _lite_feature(0, ""), _lite_feature(1, None),
        _lite_feature(2, "abc"), _lite_feature(3, "20-95")])
    texts, n_lines, records = _draw_attitudes(gdf)
    assert texts == []
    assert n_lines == 8  # geometry is never silently dropped with the label
    assert [r["status"] for r in records] == [
        "missing_dip", "missing_dip", "invalid_dip", "invalid_dip"]
    assert [r["dip_text_drawn"] for r in records] == [False] * 4
    assert records[2]["dip_raw"] == "abc"


def test_render_attitude_layer_fold_hinge_draws_exact_dip_labels():
    gdf, _ = adapt_site_observations([
        _lite_feature(0, "35–40", sem_type="褶皱枢纽产状"),
        _lite_feature(1, "35.5", sem_type="褶皱枢纽产状"),
        _lite_feature(2, 0, sem_type="褶皱枢纽产状"),
        _lite_feature(3, "", sem_type="褶皱枢纽产状"),
    ])
    texts, _, records = _draw_attitudes(gdf)
    assert texts == ["35–40", "35.5", "0"]
    assert [r["status"] for r in records] == [
        "rendered", "rendered", "rendered", "missing_dip"]


def test_render_attitude_layer_legacy_l1_gzbbad_uses_shared_parser():
    gdf = gpd.GeoDataFrame([
        {"GZBBGA": "202001", "GZBBAC": 30.0, "GZBBAD": "40～35",
         "geometry": Point(74.0, 42.0)},
        {"GZBBGA": "202001", "GZBBAC": 30.0, "GZBBAD": "35.5",
         "geometry": Point(74.01, 42.0)},
        {"GZBBGA": "202001", "GZBBAC": 30.0, "GZBBAD": 0,
         "geometry": Point(74.02, 42.0)},
        {"GZBBGA": "202001", "GZBBAC": 30.0, "GZBBAD": "",
         "geometry": Point(74.03, 42.0)},
        {"GZBBGA": "202001", "GZBBAC": 30.0, "GZBBAD": "abc",
         "geometry": Point(74.04, 42.0)},
    ], geometry="geometry", crs="EPSG:4326")
    texts, n_lines, records = _draw_attitudes(gdf)
    assert texts == ["35–40", "35.5", "0"]
    assert n_lines == 10
    assert [r["status"] for r in records] == [
        "rendered", "rendered", "rendered", "missing_dip", "invalid_dip"]


# ---------------------------------------------------------------------------
# 3. Mirror C5: compare parsed intervals, never skip range strings
# ---------------------------------------------------------------------------


_COLORS_DOC = {
    "polygon_layers": {
        "LDZOFBB001.WP": {
            "units": {"C1": {"norm": "C1", "rgb": [200, 200, 200], "name": "测试单元"}},
        },
    },
}


def _write_geojson_layer(path, rows):
    doc_rows = []
    for row in rows:
        rec = {k: v for k, v in row.items() if k != "geometry"}
        geom = row["geometry"].__geo_interface__
        doc_rows.append({"type": "Feature", "properties": rec, "geometry": geom})
    path.write_text(json.dumps({
        "type": "FeatureCollection", "features": doc_rows}), encoding="utf-8")


def _write_lite_collection(path, features):
    path.write_text(json.dumps({
        "type": "FeatureCollection", "features": features}), encoding="utf-8")


def _write_consistency_fixture(tmp_path, l1_dips, lite_dips):
    root = tmp_path / "sheet"
    l1_dir = root / "geojson" / "L1"
    lite_dir = root / "lite"
    l1_dir.mkdir(parents=True)
    lite_dir.mkdir(parents=True)

    # GeoJSON is schemaless: keep one minimal non-attitude feature per layer so
    # Fiona/pyogrio round-trips every column used by C1-C8.
    poly = Polygon([(73.99, 41.99), (74.06, 41.99), (74.06, 42.01), (73.99, 42.01)])
    bnd = LineString([(74.0, 42.005), (74.02, 42.005)])
    flt = LineString([(74.0, 41.995), (74.02, 41.995)])
    fld = LineString([(74.0, 42.008), (74.02, 42.008)])
    _write_geojson_layer(l1_dir / "polygons.geojson", [{
        "_src_id": 0, "QDUECC": "C1", "QDUECC_eff": "C1",
        "_src_file": "LDZOFBB001.WP", "zorder": 4, "status": "normal",
        "geometry": poly,
    }])
    _write_geojson_layer(l1_dir / "boundaries.geojson", [{
        "_src_id": 0, "GZBD": "01", "GZBD_eff": "01", "status": "normal",
        "verdict": "整合接触", "sem_label": "整合接触", "geometry": bnd,
    }])
    _write_geojson_layer(l1_dir / "faults.geojson", [{
        "_src_id": 0, "fault_id": "F001", "GZEAB": "",
        "gzeeb_eff": "04", "structural_type": "断层泛称", "geometry": flt,
    }])
    _write_geojson_layer(l1_dir / "fault_aux.geojson", [{
        "_src_id": 0, "kind": "number", "sub_no": "50", "status": "normal",
        "geometry": Point(74.01, 41.995),
    }])
    _write_geojson_layer(l1_dir / "fold.geojson", [{
        "_src_id": 0, "GZCE": "02", "geometry": fld,
    }])
    _write_geojson_layer(
        l1_dir / "attitude.geojson",
        [{"_src_id": i, "GZBBGA": "202001", "GZBBAC": 30.0, "GZBBAD": dip,
          "status": "normal", "sem_type": "地层产状",
          "geometry": Point(74.0 + i * 0.01, 42.0)}
         for i, dip in enumerate(l1_dips)])

    _write_lite_collection(lite_dir / "geologic_unit_view.geojson", [{
        "type": "Feature",
        "properties": {
            "identifier": {"value": "https://example.org/gu/OFBB001C1A0001"},
            "specification_uri": "https://example.org/unit/C1",
            "genericSymbolizer": "#c8c8c8", "name": "测试单元",
        },
        "geometry": poly.__geo_interface__,
    }])
    _write_lite_collection(lite_dir / "contact_view.geojson", [{
        "type": "Feature",
        "properties": {
            "identifier": {"value": "https://example.org/c/01.1"},
            "contactType": "conformable_contact", "genericSymbolizer": "整合接触",
        },
        "geometry": bnd.__geo_interface__,
    }])
    _write_lite_collection(lite_dir / "shear_displacement_structure_view.geojson", [{
        "type": "Feature",
        "properties": {
            "identifier": {"value": "https://example.org/sds/F001.1"},
            "name": "", "faultType": "fault", "structural_type": "断层泛称",
        },
        "geometry": flt.__geo_interface__,
    }])
    _write_lite_collection(lite_dir / "fold_view.geojson", [{
        "type": "Feature",
        "properties": {"identifier": {"value": "https://example.org/fold/1"},
                       "profile": "anticline", "label": "测试背斜"},
        "geometry": fld.__geo_interface__,
    }])
    _write_lite_collection(lite_dir / "fault_attitude_point_view.geojson", [])
    _write_lite_collection(
        lite_dir / "site_observation_view.geojson",
        [_lite_feature(i, dip) for i, dip in enumerate(lite_dips)])
    colors = tmp_path / "colors.json"
    colors.write_text(json.dumps(_COLORS_DOC), encoding="utf-8")
    return lite_dir, l1_dir, colors


def _c5_line(lines):
    return next(ln for ln in lines if "C5 " in ln)


def test_mirror_c5_accepts_matching_interval_fraction_zero_and_missing(tmp_path):
    lite_dir, l1_dir, colors = _write_consistency_fixture(
        tmp_path, ["40～35", "35.5", "0", ""], ["35–40", "35.5", "0", ""])
    ok, lines = check_consistency(lite_dir, l1_dir, colors, expect_counts=None)
    c5 = _c5_line(lines)
    assert "[PASS] C5" in c5, "\n".join(lines)
    assert ok


@pytest.mark.parametrize(("l1_dip", "lite_dip"), [
    ("40～35", ""),        # range silently lost in Lite
    ("40～35", "35"),      # range collapsed to lower endpoint
    ("40～35", "35–41"),   # wrong upper endpoint
    ("", "0"),             # missing native dip turned into legal-looking zero
    ("35.5", "35"),        # fractional dip truncated
])
def test_mirror_c5_rejects_lost_collapsed_or_invented_dip_intervals(
        tmp_path, l1_dip, lite_dip):
    lite_dir, l1_dir, colors = _write_consistency_fixture(
        tmp_path, [l1_dip], [lite_dip])
    ok, lines = check_consistency(lite_dir, l1_dir, colors, expect_counts=None)
    c5 = _c5_line(lines)
    assert "[FAIL] C5" in c5, "\n".join(lines)
    assert "mismatch=1" in c5
    assert not ok


def test_mirror_c5_rejects_invalid_lite_dip_even_when_l1_also_unparseable(tmp_path):
    lite_dir, l1_dir, colors = _write_consistency_fixture(
        tmp_path, ["abc"], ["abc"])
    ok, lines = check_consistency(lite_dir, l1_dir, colors, expect_counts=None)
    c5 = _c5_line(lines)
    assert "[FAIL] C5" in c5 and "bad_dip=1" in c5, "\n".join(lines)
    assert not ok


# ---------------------------------------------------------------------------
# 4. Render evidence JSON and CLI log surface bad/missing dips
# ---------------------------------------------------------------------------


def _attitude_map(tmp_path):
    gdf, _ = adapt_site_observations([
        _lite_feature(0, "35–40"), _lite_feature(1, "0"),
        _lite_feature(2, ""), _lite_feature(3, "abc")])
    m = Map(title="F02 synthetic", figsize=(6.0, 4.0), dpi=80,
            bbox=(73.99, 41.99, 74.05, 42.01))
    m.add_layer(Layer(name="attitude|LDZOFBA016.WT", geodataframe=gdf,
                      zorder=18, role="attitude"))
    colors = tmp_path / "colors.json"
    faults = tmp_path / "faults.json"
    colors.write_text(json.dumps(_COLORS_DOC), encoding="utf-8")
    faults.write_text(json.dumps({"fault_types": {}}), encoding="utf-8")
    return m, colors, faults


def test_render_map_to_pdf_and_overlays_surface_dip_evidence(tmp_path):
    m, colors, faults = _attitude_map(tmp_path)
    for writer, name in ((pw.render_map_to_pdf, "direct"),
                         (render_map_with_overlays, "overlay")):
        out = tmp_path / f"{name}.pdf"
        if writer is pw.render_map_to_pdf:
            writer(m, out, color_mapping_path=colors, fault_styles_path=faults,
                   bare=True)
        else:
            writer(m, out, colors, faults, bare=True)
        payload = json.loads(out.with_suffix(".render-evidence.json").read_text(
            encoding="utf-8"))
        summary = payload["summary"]
        assert summary["attitudes"] == 4
        assert summary["attitude_dip_rendered"] == 2
        assert summary["attitude_dip_missing"] == 1
        assert summary["attitude_dip_invalid"] == 1
        statuses = [r["status"] for r in payload["attitudes"]]
        assert statuses == ["rendered", "rendered", "missing_dip", "invalid_dip"]


def test_render_main_logs_bad_and_missing_dip(monkeypatch, tmp_path, capsys):
    from geosciml4china.convert import config as convert_config
    from geosciml4china.render import pattern_engine

    # --no-pattern changes a process-global switch; restore it at test teardown
    # so this CLI regression cannot disable later native Fillgrph tests.
    monkeypatch.setattr(pattern_engine, "_PATTERN_ENABLED", True)

    lite_dir = tmp_path / "lite"
    lite_dir.mkdir()
    for view in ("contact_view", "shear_displacement_structure_view", "fold_view",
                 "fault_attitude_point_view", "waterline_view", "waterpoly_view",
                 "fossil_specimen_view"):
        _write_lite_collection(lite_dir / f"{view}.geojson", [])
    poly = Polygon([(73.99, 41.99), (74.06, 41.99), (74.06, 42.01), (73.99, 42.01)])
    _write_lite_collection(lite_dir / "geologic_unit_view.geojson", [{
        "type": "Feature",
        "properties": {
            "identifier": {"value": "https://example.org/gu/OFBB001C1A0001"},
            "specification_uri": "https://example.org/unit/C1",
            "genericSymbolizer": "#c8c8c8", "name": "测试单元",
        },
        "geometry": poly.__geo_interface__,
    }])
    _write_lite_collection(
        lite_dir / "site_observation_view.geojson",
        [_lite_feature(0, "35–40"), _lite_feature(1, ""), _lite_feature(2, "abc")])
    colors = tmp_path / "colors.json"
    faults = tmp_path / "faults.json"
    colors.write_text(json.dumps(_COLORS_DOC), encoding="utf-8")
    faults.write_text(json.dumps({"fault_types": {}}), encoding="utf-8")
    out = tmp_path / "cli.pdf"

    monkeypatch.setattr(convert_config, "init_sheet", lambda key: None)
    monkeypatch.setattr("geosciml4china.render.render._render_profile", lambda key: {
        "lite_dir": str(lite_dir), "l1_dir": str(tmp_path / "no_l1"),
        "root": str(tmp_path), "source_scale_denominator": 250000.0,
        "render_target_crs": None, "gml": str(tmp_path / "none.gml"),
        "color_mapping": str(colors), "fault_styles": str(faults),
        "epoch_manifest": str(tmp_path / "none.json"), "out": str(out),
        "expect_counts": None,
    })
    monkeypatch.setattr(sys, "argv", [
        "g4c-render", "--sheet", "kurgan", "--no-l1-check", "--skip-stylegen",
        "--no-overlay", "--no-pattern", "--source-crs", "EPSG:4326",
        "-o", str(out),
    ])
    assert render_main() == 0
    logged = capsys.readouterr().out
    assert "bad_dip=1" in logged
    assert "missing_dip=1" in logged
    assert "abc" in logged
