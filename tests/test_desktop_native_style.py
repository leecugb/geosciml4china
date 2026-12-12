# -*- coding: utf-8 -*-
"""Public-SLIB native preview contracts; no restricted survey data required."""
import base64
import copy
import io
import os
import struct
from pathlib import Path

import geopandas as gpd
import pytest
from shapely.geometry import LineString, Point, Polygon

from geosciml4china.desktop.document import Layer, ProjectDocument
from geosciml4china.desktop.native_style import PX_PER_MM, NativeStyleService
from geosciml4china.desktop.project import (
    ProjectError, create_project, discover_slib, slib_binding, validate_slib_binding,
)
from pymapgis import Writer


def _slib_path():
    from pymapgis.testing import slib_path
    configured = os.environ.get("G4C_TEST_SLIB")
    if configured:
        return Path(configured)
    try:
        return slib_path()
    except FileNotFoundError:
        pytest.skip("公共 MapGIS SLIB 测试库不可用")


def _service():
    return NativeStyleService(slib_binding(_slib_path()))


def _layer(frame, name):
    ids = [f"id-{index}" for index in range(len(frame))]
    frame = frame.copy()
    frame["G4C_ID"] = ids
    return Layer("L000", name, frame, frame.crs, 1000, True, ids)


def test_pcolor_and_simple_line_rhythm_match_public_anchors():
    service = _service()
    polygon = gpd.GeoDataFrame({
        "class": [1], "fill_color": [602], "pattern": [0],
    }, geometry=[Polygon([(0, 0), (1, 0), (1, 1), (0, 0)])], crs=32650)
    polygon_style = service.feature_properties(_layer(polygon, "units.WP"), 0)
    assert polygon_style["_native_fill"] == "#ffffb2"
    assert polygon_style["_native_status"] == "exact"

    lines = gpd.GeoDataFrame({
        "linetype": [1, 2], "aux_linetype": [0, 0], "aux_flag": [0, 0],
        "color": [1, 1], "width": [0.2, 0.4], "x_coef": [1.0, 1.0],
    }, geometry=[LineString([(0, 0), (1, 1)]), LineString([(0, 0), (2, 1)])], crs=32650)
    layer = _layer(lines, "boundaries.WL")
    solid = service.feature_properties(layer, 0)
    dashed = service.feature_properties(layer, 1)
    assert solid["_native_dash"] == ""
    assert solid["_native_status"] == "exact"
    assert dashed["_native_dash"]
    assert dashed["_native_status"] == "exact"
    assert dashed["_native_line_width"] == pytest.approx(0.4 * PX_PER_MM)


def test_subgraph_png_preserves_origin_and_ccw_rotation():
    service = _service()
    points = gpd.GeoDataFrame({
        "point_type": [1], "symbol_no": [1281], "height": [2.0], "width": [2.0],
        "angle": [45.0], "color": [1], "pen_width": [0.0],
    }, geometry=[Point(500000, 4000000)], crs=32650)
    style = service.feature_properties(_layer(points, "attitudes.WT"), 0)
    assert style["_native_icon"]
    assert style["_native_icon_rotation"] == 315.0
    image = service.images[style["_native_icon"]]
    assert image["anchor_px"] == [image["width"] // 2, image["height"] // 2]
    assert image["width"] % 2 == 1 and image["height"] % 2 == 1
    png = base64.b64decode(image["dataUrl"].split(",", 1)[1])
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    assert struct.unpack(">II", png[16:24]) == (image["width"], image["height"])
    from matplotlib.image import imread
    pixels = imread(io.BytesIO(png))
    assert pixels.shape[:2] == (image["height"], image["width"])
    assert pixels[..., 3].min() == 0
    assert pixels[..., 3].max() > 0


def test_fill_pattern_is_power_of_two_transparent_png():
    service = _service()
    image = service._pattern_image(220, (1.0, 0.0, 0.0))
    assert image is not None
    image_id, metadata = image
    assert metadata["width"] == metadata["height"] == 128
    assert metadata["pixelRatio"] == 1
    png = base64.b64decode(metadata["dataUrl"].split(",", 1)[1])
    assert struct.unpack(">II", png[16:24]) == (128, 128)
    assert image_id.startswith("native-")


def test_slib_hash_drift_requires_explicit_rebind():
    config = slib_binding(_slib_path())
    validate_slib_binding(config)
    config["files"]["Colorlib.lib"]["sha256"] = "0" * 64
    with pytest.raises(ProjectError, match="内容已变化"):
        validate_slib_binding(config)


def test_document_binding_persists_without_touching_data_revision(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    frame = gpd.GeoDataFrame({
        "ID": [1], "point_type": [1], "symbol_no": [1281],
        "height": [2.0], "width": [2.0], "angle": [45.0], "color": [1],
    }, geometry=[Point(500000, 4000000)], crs=32650)
    Writer(frame, map_scale=1000, preserve_utm=True).to_file(source / "points.WT")
    project = create_project(source, tmp_path / "project", code="SLIB-TEST")
    document = ProjectDocument(project)
    document.set_slib(_slib_path())
    assert document.revision == 0 and not document.dirty
    snapshot = document.snapshot()
    assert snapshot["styleRevision"] == 1
    assert snapshot["nativeStyle"]["mode"] == "slib"
    assert len(snapshot["images"]) == 1
    symbol_layer = next(layer for layer in snapshot["style"]["layers"] if layer["id"].endswith("-symbol"))
    assert symbol_layer["layout"]["icon-rotate"] == ["get", "_native_icon_rotation"]

    reopened = ProjectDocument.open(project.root)
    assert reopened.revision == 0 and not reopened.dirty
    assert reopened.snapshot()["images"]
    metadata = copy.deepcopy(reopened.project.metadata)
    metadata["slib"]["files"]["Colorlib.lib"]["sha256"] = "0" * 64
    reopened.project.write_metadata(metadata)
    degraded = ProjectDocument.open(project.root)
    assert degraded.snapshot()["nativeStyle"]["mode"] == "fallback"
    assert "内容已变化" in degraded.native_style_error


def test_slib_discovery_is_explicit_and_local(tmp_path):
    assert discover_slib(tmp_path) is None
    root = tmp_path / "SLIB"
    root.mkdir()
    for name in ("Subgraph.lib", "LINESTY.lib", "Fillgrph.lib", "Colorlib.lib"):
        (root / name).write_bytes(b"test")
    assert discover_slib(tmp_path) == root
