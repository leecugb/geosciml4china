"""C8 fold semantic-render consistency checks."""
import json

import geopandas as gpd
import matplotlib
from shapely.geometry import LineString, MultiLineString

matplotlib.use("Agg")

from geosciml4china.render.mirror import check_fold_render_consistency


def _products(tmp_path, *, closed=False, mismatch=False):
    coords = ([(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 0.0)]
              if closed else [(0.0, 0.0), (1.0, 0.0)])
    (tmp_path / "l1").mkdir(exist_ok=True)
    (tmp_path / "lite").mkdir(exist_ok=True)
    native = ([(0.0, 0.0), (2.0, 0.0)] if mismatch else coords)
    gpd.GeoDataFrame([{
        "GZCAB": "穹隆" if closed else "未决褶皱", "GZCE": "25",
        "geometry": LineString(native),
    }], geometry="geometry", crs="EPSG:4326").to_file(
        tmp_path / "l1" / "fold.geojson", driver="GeoJSON")
    feature = {
        "type": "Feature",
        "properties": {
            "identifier": {"value": "https://example.org/fold/1"},
            "label": "穹隆" if closed else "未决褶皱", "profile": "pending",
        },
        "geometry": {"type": "LineString", "coordinates": coords},
    }
    (tmp_path / "lite" / "fold_view.geojson").write_text(json.dumps({
        "type": "FeatureCollection", "features": [feature],
    }), encoding="utf-8")


def test_c8_accepts_pending_open_and_closed_neutral_folds(tmp_path):
    _products(tmp_path, closed=False)
    ok, detail = check_fold_render_consistency(tmp_path / "lite", tmp_path / "l1")
    assert ok, detail
    _products(tmp_path, closed=True)
    ok, detail = check_fold_render_consistency(tmp_path / "lite", tmp_path / "l1")
    assert ok, detail


def test_c8_rejects_geometry_mismatch(tmp_path):
    _products(tmp_path, mismatch=True)
    ok, detail = check_fold_render_consistency(tmp_path / "lite", tmp_path / "l1")
    assert not ok
    assert "几何多重集不一致" in detail


def test_c8_rejects_pending_directional_render_branch(tmp_path, monkeypatch):
    _products(tmp_path, closed=False)

    def old_fail_open_renderer(ax, gdf, *, render_evidence=None, **kwargs):
        records = []
        for idx, row in gdf.iterrows():
            records.append({
                "feature_id": str(idx), "profile": "pending",
                "geometry_closure": "open", "render_mode": "anticline_open_axis",
                "lens_patches": 1, "directional_arrow_lines": 6,
            })
        render_evidence["folds"] = records

    monkeypatch.setattr(
        "geosciml4china.render.pdf_writer.render_fold_layer",
        old_fail_open_renderer)
    ok, detail = check_fold_render_consistency(tmp_path / "lite", tmp_path / "l1")
    assert not ok
    assert "pending误入方向轴" in detail


def test_c8_accepts_multiple_parts_of_one_fold_feature(tmp_path):
    (tmp_path / "l1").mkdir()
    (tmp_path / "lite").mkdir()
    parts = [[(0.0, 0.0), (1.0, 0.0)], [(2.0, 0.0), (3.0, 0.0)]]
    gpd.GeoDataFrame([{
        "GZCAB": "多部件褶皱", "GZCE": "25",
        "geometry": MultiLineString(parts),
    }], geometry="geometry", crs="EPSG:4326").to_file(
        tmp_path / "l1" / "fold.geojson", driver="GeoJSON")
    feature = {
        "type": "Feature",
        "properties": {
            "identifier": {"value": "https://example.org/fold/1"},
            "label": "多部件褶皱", "profile": "pending",
        },
        "geometry": {"type": "MultiLineString", "coordinates": parts},
    }
    (tmp_path / "lite" / "fold_view.geojson").write_text(json.dumps({
        "type": "FeatureCollection", "features": [feature],
    }), encoding="utf-8")
    ok, detail = check_fold_render_consistency(tmp_path / "lite", tmp_path / "l1")
    assert ok, detail
