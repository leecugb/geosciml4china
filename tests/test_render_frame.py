# -*- coding: utf-8 -*-
"""RenderFrame projection, explicit-scale and renderer integration tests."""
import json
from pathlib import Path

import geopandas as gpd
import pyproj
import pytest
from geosciml4china.render.frame import (
    RenderFrame,
    ScaleNotConfirmedError,
)
from geosciml4china.render.map_builder import (
    _scale_anchored_figsize,
    build_geosciml_map,
)
from geosciml4china.sheets import Sheet
from shapely.geometry import Point


def test_identity_matches_legacy_figsize_and_dpi_independence():
    bbox = (73.6, 39.7, 74.1, 40.1)
    frame = RenderFrame.resolve().with_extent(bbox, dpi=200)
    assert frame.figsize == pytest.approx(_scale_anchored_figsize(bbox, 200))
    assert frame.meters_per_px == pytest.approx(250000 * 0.0254 / 200)
    assert RenderFrame.resolve().with_extent(bbox, dpi=300).figsize == \
        pytest.approx(frame.figsize)
    assert frame.scale_status == "legacy-default-preview"


def test_output_scale_confirmation_and_validation():
    with pytest.raises(ValueError, match="co-required"):
        RenderFrame.resolve(output_scale_denominator=100000)
    with pytest.raises(ValueError, match="co-required"):
        RenderFrame.resolve(scale_confirmed=True)
    with pytest.raises(ValueError):
        RenderFrame.resolve(output_scale_denominator=0, scale_confirmed=True)
    with pytest.raises(ValueError, match="geographic"):
        RenderFrame.resolve(target_crs="EPSG:4490")
    with pytest.raises(ValueError):
        RenderFrame.resolve(target_crs="not-a-crs")
    with pytest.raises(ValueError, match="zone_width"):
        RenderFrame.resolve(zone_width=5)
    with pytest.raises(ScaleNotConfirmedError):
        RenderFrame.resolve().require_confirmed_scale()


def test_projected_math_and_explicit_units():
    bbox = (400000.0, 4400000.0, 410000.0, 4410000.0)
    frame = RenderFrame.resolve(
        target_crs="EPSG:32643",
        output_scale_denominator=100000,
        scale_confirmed=True,
    ).with_extent(bbox, dpi=200)
    assert frame.map_units_per_mm == pytest.approx(100.0)
    assert frame.figsize == pytest.approx((10000 / 2540.0, 10000 / 2540.0))
    assert frame.meters_per_px == pytest.approx(100000 * 0.0254 / 200)
    override = RenderFrame.resolve(
        target_crs="EPSG:32643", output_scale_denominator=100000,
        scale_confirmed=True,
    ).with_extent(bbox, dpi=200, map_units_per_mm=50.0)
    assert override.map_units_per_mm == 50.0
    assert override.meters_per_px == pytest.approx(50.0 * 25.4 / 200)
    assert override.figsize[0] == pytest.approx(10000 / (50.0 * 25.4))


def _gdf():
    return gpd.GeoDataFrame(
        {"name": ["a"]},
        geometry=[Point(74.0, 39.5)], crs="EPSG:4326")


def test_projection_is_single_and_native_source_is_preserved():
    frame = RenderFrame.resolve(target_crs="EPSG:32643", source_crs="EPSG:4326")
    projected, target, _ = frame.project_layers([_gdf()])
    assert target.to_epsg() == 32643
    expected = pyproj.Transformer.from_crs(4326, 32643, always_xy=True).transform(74.0, 39.5)
    assert projected[0].geometry.iloc[0].x == pytest.approx(expected[0], abs=1e-6)
    assert projected[0].geometry.iloc[0].y == pytest.approx(expected[1], abs=1e-6)
    already = projected[0]
    with pytest.raises(ValueError, match="second implicit projection"):
            frame.project_layers([already])


def test_auto_target_crs_infers_gauss_kruger_after_layer_bounds():
    layers = gpd.GeoDataFrame(
        {"name": ["a", "b"]},
        geometry=[Point(73.9, 39.6), Point(74.1, 39.7)], crs="EPSG:4326")
    frame = RenderFrame.resolve(
        target_crs=" AUTO ", source_crs="EPSG:4326",
        output_scale_denominator=100000, scale_confirmed=True)
    assert not frame.is_identity
    assert frame.target_crs is None
    assert frame.target_crs_mode == "auto"
    assert frame.provenance()["target_crs"] == "auto"
    with pytest.raises(ValueError, match="Map-unit conversion is unresolved"):
        _ = frame.unit_scale_xy
    with pytest.raises(ValueError, match="Automatic target CRS is unresolved"):
        frame.transform_xy(74.0, 39.65)
    projected, target, metadata = frame.project_layers([layers])
    assert target.is_projected
    assert metadata["target_source"] == "default_gauss_kruger"
    assert metadata["central_meridian"] == 75.0
    frame = frame.with_extent(
        projected[0].total_bounds, dpi=200,
        projection_report=metadata, target_crs=target)
    assert frame.unit_scale_xy == (1.0, 1.0)
    assert frame.target_crs_mode == "auto"
    assert frame.transform_xy(73.9, 39.6) == pytest.approx(
        (projected[0].geometry.iloc[0].x, projected[0].geometry.iloc[0].y))


def test_identity_performs_no_reprojection(monkeypatch):
    frame = RenderFrame.resolve(source_crs="EPSG:4326")
    layer = _gdf()
    monkeypatch.setattr(layer, "to_crs", lambda *args, **kwargs: (_ for _ in ()).throw(
        AssertionError("identity path must not call to_crs")))
    assert frame.project_layers([layer])[0] is layer
    assert frame.transform_xy(74.0, 39.5) == (74.0, 39.5)


def _lite(tmp_path):
    line = {"type": "LineString", "coordinates": [[74.0, 39.5], [74.01, 39.51]]}
    poly = {"type": "Polygon", "coordinates": [[
        [74.0, 39.5], [74.01, 39.5], [74.01, 39.51], [74.0, 39.5],
    ]]}
    point = {"type": "Point", "coordinates": [74.0, 39.5]}
    views = {
        "waterpoly_view": (poly, {}),
        "waterline_view": (line, {}),
        "contact_view": (line, {}),
        "shear_displacement_structure_view": (line, {}),
        "site_observation_view": (point, {}),
        "fossil_specimen_view": (point, {"specimenType": "化石"}),
        "fold_view": (line, {"profile": "anticline"}),
    }
    for view, (geometry, properties) in views.items():
        feature = {"type": "Feature", "properties": properties, "geometry": geometry}
        (tmp_path / f"{view}.geojson").write_text(
            json.dumps({"type": "FeatureCollection", "features": [feature]}),
            encoding="utf-8")
    feature = {
        "type": "Feature",
        "properties": {
            "specification_uri": "gu/TEST",
            "genericSymbolizer": "#112233",
            "identifier_value": "mf.TEST.1",
            "name": "synthetic",
        },
        "geometry": {"type": "Polygon", "coordinates": [[
            [74.0, 39.5], [74.01, 39.5], [74.01, 39.51], [74.0, 39.5],
        ]]},
    }
    (tmp_path / "geologic_unit_view.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": [feature]}), encoding="utf-8")
    mapping = {"polygon_layers": {"LDZOFBB001.WP": {"units": {
        "TEST": {"norm": "TEST", "rgb": [17, 34, 51], "name": "synthetic"},
    }}}}
    (tmp_path / "colors.json").write_text(json.dumps(mapping), encoding="utf-8")


def test_map_builder_projects_before_bbox_and_injects_frame(tmp_path):
    _lite(tmp_path)
    m, report = build_geosciml_map(
        tmp_path,
        color_mapping_path=tmp_path / "colors.json",
        target_crs="EPSG:32643",
        source_crs="EPSG:4326",
        output_scale_denominator=100000,
        scale_confirmed=True,
    )
    layer = m.layers[0]
    assert layer.geodataframe.crs.to_epsg() == 32643
    assert m.crs == "EPSG:32643"
    assert m.unit_scale_xy == (1.0, 1.0)
    assert m.meters_per_px == pytest.approx(100000 * 0.0254 / 200)
    assert report["frame"]["scale_status"] == "explicit-confirmed"
    assert report["frame"]["source_crs_origin"] == "explicit"
    assert m.render_frame.provenance() == report["frame"]


def test_map_builder_resolves_auto_target_before_bbox(tmp_path):
    _lite(tmp_path)
    m, report = build_geosciml_map(
        tmp_path,
        color_mapping_path=tmp_path / "colors.json",
        target_crs="auto",
        source_crs="EPSG:4326",
        output_scale_denominator=100000,
        scale_confirmed=True,
    )
    assert m.target_crs.is_projected
    assert m.unit_scale_xy == (1.0, 1.0)
    projection = report["frame"]["projection_report"]
    assert projection["target_source"] == "default_gauss_kruger"
    assert projection["central_meridian"] == 75.0
    assert report["frame"]["target_crs_mode"] == "auto"


def test_projected_map_can_be_drawn_by_legacy_renderer(tmp_path):
    _lite(tmp_path)
    m, _ = build_geosciml_map(
        tmp_path,
        color_mapping_path=tmp_path / "colors.json",
        target_crs="EPSG:32643",
        source_crs="EPSG:4326",
        output_scale_denominator=100000,
        scale_confirmed=True,
    )
    from geosciml4china.render import render_map_to_pdf
    (tmp_path / "fault.json").write_text("{}", encoding="utf-8")
    output = render_map_to_pdf(
        m,
        tmp_path / "synthetic.pdf",
        color_mapping_path=tmp_path / "colors.json",
        fault_styles_path=tmp_path / "fault.json",
        bare=True,
    )
    assert output.exists() and output.stat().st_size > 0
    assert output.with_suffix(".png").exists()


def test_sheet_has_target_hint_but_no_silent_output_scale():
    sheet = Sheet(key="x", code="X", title="x", root=Path('.'))
    assert sheet.render_target_crs is None
    assert not hasattr(sheet, "output_scale_denominator")


def test_fault_measure_points_use_frame_transform(tmp_path):
    from geosciml4china.render.fault_measure import load_measure_points
    doc = {"type": "FeatureCollection", "features": [{
        "type": "Feature",
        "properties": {"symbolRotation": 45, "observedValue": "30"},
        "geometry": {"type": "Point", "coordinates": [74.0, 39.5]},
    }]}
    (tmp_path / "fault_attitude_point_view.geojson").write_text(
        json.dumps(doc), encoding="utf-8")
    frame = RenderFrame.resolve(target_crs="EPSG:32643", source_crs="EPSG:4326")
    point = load_measure_points(tmp_path, frame=frame)[0]
    expected = frame.transform_xy(74.0, 39.5)
    assert (point["x"], point["y"]) == pytest.approx(expected, abs=1e-6)


def test_pdf_writer_consumes_frame_unit_scale_and_mpp(monkeypatch):
    from geosciml4china.render import pdf_writer as pw
    from geosciml4china.render.ir import Layer, Map
    m = Map(bbox=(0.0, 0.0, 1.0, 1.0), figsize=(10.0, 10.0), dpi=100,
            unit_scale_xy=(1.0, 1.0), meters_per_px=100.0)
    m.add_layer(Layer(name="attitude|test", geodataframe=_gdf(), role="attitude"))
    seen = {}
    monkeypatch.setattr(pw, "set_geo_latitude", lambda value: (_ for _ in ()).throw(
        AssertionError("projected frame must not enter degree-scale setup")))
    monkeypatch.setattr(pw, "render_attitude_layer",
                        lambda ax, gdf, **kwargs: seen.update(kwargs))
    pw.draw_map_layers(object(), m, {}, {})
    assert seen["meters_per_px"] == 100.0
    assert pw._geo_scale() == (1.0, 1.0)
    pw.set_unit_scale(None)


@pytest.mark.parametrize("flags", [
    ["--scale-denominator", "250000"],
    ["--confirm-scale"],
])
def test_cli_requires_scale_and_confirmation_together(monkeypatch, flags):
    import sys

    from geosciml4china.render.render import main
    monkeypatch.setattr(sys, "argv", ["g4c", "render", "--sheet", "kurgan", *flags])
    assert main() == 2
