"""Tick variants must use their registered/earned rotation conventions."""
from types import SimpleNamespace
import math

import pandas as pd
import pytest
from shapely.geometry import LineString, Point

from geosciml4china.calibrate.auxchain import (
    _dip_az_of, apply_glyph_rotation_defaults, apply_slib_tick_rotation_bases,
    registered_aux_conventions, unoriented_angle_diff)
from geosciml4china.calibrate.auxconv import CONVENTIONS, earn_aux_codes
from geosciml4china.calibrate.glyphcls import (
    parallel_stroke_base_azimuth, parallel_tick_base_azimuth)


def test_registered_tick_and_arrow_conventions_both_reach_axis_conversion():
    registry = {
        "1519": {"role": "tick_variant", "family": "1281",
                 "rotation_convention": "E-CCW"},
        "1290": {"role": "tick_variant", "family": "1281"},
        "1282": {"role": "arrow_variant", "family": "1894",
                 "rotation_convention": "E-CCW"},
        "999": {"role": "hook_variant", "rotation_convention": "W-CCW"},
    }
    conventions = registered_aux_conventions(registry)
    assert conventions["1519"] == ("CCW", 90.0)
    assert conventions["1290"] == ("CCW", 0.0)  # documented default
    assert conventions["1282"] == ("CCW", 90.0)
    assert "999" not in conventions
    profile = SimpleNamespace(b_dip_offset_deg=0.0)
    assert _dip_az_of("1519", 310.450562, profile, conventions) == 139.5
    # 90-degree convention change turns the former ~0.6° parallel misreading
    # into the registered high-angle measurement; native angle is untouched.


def test_earned_tick_variant_returns_its_winning_convention(tmp_path):
    chain = LineString([(0.0, 0.0), (1000.0, 1732.0508075688772)])  # strike≈30°
    points = []
    for fraction, phi in ((0.4, 30.0), (0.6, 31.0)):
        center = chain.interpolate(fraction, normalized=True)
        tangent = Point(1000.0, 1732.0508075688772)
        length = math.hypot(tangent.x, tangent.y)
        nx, ny = -tangent.y / length, tangent.x / length
        points.append({"symbol_no": 1599, "angle": phi,
                       "geometry": Point(center.x + 100.0 * nx,
                                         center.y + 100.0 * ny)})
    sheet = SimpleNamespace(root=tmp_path, key="earned_tick")
    profile = SimpleNamespace(b_symbol_raw=1894)
    tick, arrow, conventions = earn_aux_codes(
        sheet, pd.DataFrame(points), {"F001": chain}, lambda point: point,
        {}, profile, log=lambda *_args: None)
    assert tick == {"1599"} and arrow == {}
    assert conventions["1599"] == CONVENTIONS["E-CW"]


def test_missing_arrow_convention_uses_glyph_base_and_primary_profile_offset():
    registry = {"1851": {"role": "arrow_variant", "family": "1894"}}
    conventions = registered_aux_conventions(registry)
    apply_glyph_rotation_defaults(
        conventions, registry,
        {"rotations": {"1851": {"conv": "CCW", "base": 180.0}}},
        b_symbol_raw=1851, b_dip_offset_deg=180.0)
    assert conventions["1851"] == ("CCW", 180.0)
    profile = SimpleNamespace(b_dip_offset_deg=180.0)
    assert _dip_az_of("1851", 112.05918884277344, profile, conventions) == 67.9

    # Without a glyph rotation entry, only the primary b symbol may use its
    # native profile offset; an unrelated variant retains the N-CCW default.
    registry["182"] = {"role": "arrow_variant", "family": "1894"}
    conventions = registered_aux_conventions(registry)
    apply_glyph_rotation_defaults(conventions, registry, {},
                                  b_symbol_raw=1851, b_dip_offset_deg=180.0)
    assert conventions["182"] == ("CCW", 0.0)

    # An explicit registered convention is never overwritten by glyph defaults.
    registry["1851"]["rotation_convention"] = "N-CCW"
    conventions = registered_aux_conventions(registry)
    apply_glyph_rotation_defaults(
        conventions, registry,
        {"rotations": {"1851": {"conv": "CCW", "base": 180.0}}},
        b_symbol_raw=1851, b_dip_offset_deg=180.0)
    assert conventions["1851"] == ("CCW", 0.0)


def test_parallel_tick_base_comes_from_actual_slib_axis():
    assert parallel_tick_base_azimuth({"n_strokes": 2, "azimuths": [90.0, 90.0]}) == 90.0
    assert parallel_tick_base_azimuth({"n_strokes": 2, "azimuths": [0.0, 0.0]}) == 0.0
    assert parallel_tick_base_azimuth({"n_strokes": 2, "azimuths": [0.0, 45.0]}) is None
    assert parallel_tick_base_azimuth({"n_strokes": 3, "azimuths": [0.0, 0.0, 0.0]}) is None


def _two_stroke_geometry(horizontal: bool) -> dict:
    if horizontal:
        points = [[[-0.5, 0.15], [0.5, 0.15]], [[-0.5, -0.15], [0.5, -0.15]]]
    else:
        points = [[[0.15, -0.5], [0.15, 0.5]], [[-0.15, -0.5], [-0.15, 0.5]]]
    return {"subpaths": [{"points": pts, "closed": False} for pts in points],
            "bbox": [-0.5, -0.5, 0.5, 0.5]}


def test_slib_tick_bases_fill_only_missing_conventions(monkeypatch):
    geometries = {"1519": _two_stroke_geometry(True), "1281": _two_stroke_geometry(False)}
    monkeypatch.setattr("pymapgis.slib.symbol_geometries",
                        lambda _lib, code: geometries[str(code)])
    registry = {
        "1519": {"role": "tick_variant", "family": "1281"},
        "1281": {"role": "tick_variant", "family": "1281"},
    }
    conventions = {"1519": ("CCW", 0.0), "1281": ("CCW", 0.0)}
    metadata = apply_slib_tick_rotation_bases(
        conventions, {"1519", "1281"}, object(), registry)
    assert conventions["1519"] == ("CCW", 90.0)
    assert conventions["1281"] == ("CCW", 0.0)
    assert metadata["1519"]["rotation_source"] == "slib_geometry"
    profile = SimpleNamespace(b_dip_offset_deg=0.0)
    assert _dip_az_of("1519", 232.68283081054688, profile, conventions) == 217.3
    corrected = (90.0 - 232.68283081054688) % 360.0
    assert unoriented_angle_diff(corrected, 123.55750896493736) == \
        pytest.approx(86.24033977548423)


def test_slib_tick_bases_preserve_explicit_earned_and_glyph_conventions(monkeypatch):
    geometries = {"1519": _two_stroke_geometry(True)}
    monkeypatch.setattr("pymapgis.slib.symbol_geometries",
                        lambda _lib, code: geometries[str(code)])
    registry = {"1519": {"role": "tick_variant", "family": "1281",
                         "rotation_convention": "N-CCW"}}
    conventions = {"1519": ("CCW", 0.0)}
    metadata = apply_slib_tick_rotation_bases(conventions, {"1519"}, object(), registry)
    assert conventions["1519"] == ("CCW", 0.0)
    assert metadata["1519"]["rotation_source"] == "registered"

    registry["1519"].pop("rotation_convention")
    conventions = {"1519": ("CCW", 45.0)}
    metadata = apply_slib_tick_rotation_bases(
        conventions, {"1519"}, object(), registry,
        earned_conventions={"1519": ("CCW", 45.0)})
    assert conventions["1519"] == ("CCW", 45.0)
    assert metadata["1519"]["rotation_source"] == "earned"

    conventions = {"1519": ("CCW", 180.0)}
    metadata = apply_slib_tick_rotation_bases(
        conventions, {"1519"}, object(), registry,
        glyph_cfg={"rotations": {"1519": {"conv": "CCW", "base": 180.0}}})
    assert conventions["1519"] == ("CCW", 180.0)
    assert metadata["1519"]["rotation_source"] == "glyph_registry"


def test_parallel_stroke_base_supports_triple_lines_without_role_assignment():
    vertical = {"n_strokes": 3, "straight_strokes": 3, "curved_strokes": 0,
                "closed_polys": 0, "azimuths": [0.0, 0.0, 0.0]}
    horizontal = dict(vertical, azimuths=[90.0, 90.0, 90.0])
    assert parallel_stroke_base_azimuth(vertical) == 0.0
    assert parallel_stroke_base_azimuth(horizontal) == 90.0
    assert parallel_stroke_base_azimuth(dict(vertical, curved_strokes=1)) is None
    assert parallel_stroke_base_azimuth(
        dict(vertical, azimuths=[0.0, 45.0, 0.0])) is None


def test_all_glyph_geometry_accounting_handles_complex_parallel_and_unresolved(monkeypatch):
    triple = {"subpaths": [
        {"points": [[x, -0.5], [x, 0.5]], "closed": False}
        for x in (-0.5, 0.0, 0.5)], "bbox": [-0.5, -0.5, 0.5, 0.5]}
    tee = {"subpaths": [
        {"points": [[0.0, -0.5], [0.0, 0.5]], "closed": False},
        {"points": [[-0.25, 0.0], [0.25, 0.0]], "closed": False}],
        "bbox": [-0.5, -0.5, 0.5, 0.5]}
    geometries = {"1289": triple, "1894": tee}
    monkeypatch.setattr("pymapgis.slib.symbol_geometries",
                        lambda _lib, code: geometries[str(code)])
    conventions = {"1289": ("CCW", 0.0), "1894": ("CCW", 0.0)}
    metadata = apply_slib_tick_rotation_bases(
        conventions, set(), object(), {}, all_glyphs={"1289", "1894"})
    assert conventions["1289"] == ("CCW", 0.0)
    assert conventions["1894"] == ("CCW", 0.0)
    assert metadata["1289"]["rotation_source"] == "slib_geometry"
    assert metadata["1289"]["slib_axis_status"] == "parallel_strokes"
    assert metadata["1894"]["rotation_source"] == "slib_axis_unresolved"
    assert metadata["1894"]["slib_axis_status"] == "non_parallel_or_curved"


def test_glyph_decode_failure_is_explicit_not_a_new_convention(monkeypatch):
    monkeypatch.setattr("pymapgis.slib.symbol_geometries",
                        lambda _lib, code: (_ for _ in ()).throw(ValueError("bad decode")))
    conventions = {"1289": ("CCW", 0.0)}
    metadata = apply_slib_tick_rotation_bases(
        conventions, set(), object(), {}, all_glyphs={"1289"})
    assert conventions["1289"] == ("CCW", 0.0)
    assert metadata["1289"]["rotation_source"] == "slib_decode_failed"
    assert metadata["1289"]["slib_axis_status"] == "decode_failed"
