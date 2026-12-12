"""Wavy strike/dip attitude symbols resolve from geometry, not host priors."""
from __future__ import annotations

import copy
import math

from pymapgis import testing
from pymapgis.slib import SubgraphLib, symbol_geometries

from geosciml4china.calibrate.graphics import classify_attitude_geometry, geometry_fingerprint
from geosciml4china.semantics.attitude_orientation import (
    ccw_angle_from_trend, trend_from_ccw_angle)


def test_real_1251_is_gneissic_layering():
    lib = SubgraphLib(str(testing.slib_path() / "Subgraph.lib"))
    evidence = classify_attitude_geometry(symbol_geometries(lib, 1251))
    assert evidence.status == "resolved"
    assert evidence.semantic == "片麻理产状"
    assert evidence.form == "wavy_strike_dip"


def test_1249_user_ruling_matches_native_geometry_fingerprint():
    lib = SubgraphLib(str(testing.slib_path() / "Subgraph.lib"))
    geometry = symbol_geometries(lib, 1249)
    expected = "31eb39be7e55cdc5169df2f2a48a36d8a1c225c45d07fe1ae1f1afd11f04453c"
    assert geometry_fingerprint(geometry) == expected


def test_real_1249_is_schistosity_and_1255_remains_foliation():
    lib = SubgraphLib(str(testing.slib_path() / "Subgraph.lib"))
    double = classify_attitude_geometry(symbol_geometries(lib, 1249))
    triangle = classify_attitude_geometry(symbol_geometries(lib, 1255))
    assert double.status == "resolved"
    assert double.semantic == "片理产状"
    assert double.form == "double_strike_dip"
    assert triangle.semantic == "面理产状"


def _curved_geometry(points, tick=((0.0, 0.0), (-0.06, -0.20))):
    return {"subpaths": [
        {"points": points, "closed": False},
        {"points": tick, "closed": False},
    ]}


def test_wavy_rule_requires_slope_reversals_and_tick_attachment():
    arch = [(x / 10.0, (x / 10.0) ** 2) for x in range(-5, 6)]
    evidence = classify_attitude_geometry(_curved_geometry(arch))
    assert evidence.semantic != "片麻理产状"
    wavy = [(-0.5, 0.0), (-0.4, 0.04), (-0.3, 0.0), (-0.2, -0.04),
            (-0.1, 0.0), (0.0, 0.04), (0.1, 0.0), (0.2, -0.04),
            (0.3, 0.0), (0.4, 0.04), (0.5, 0.0)]
    detached = classify_attitude_geometry(
        _curved_geometry(wavy, tick=((0.0, 0.5), (-0.06, 0.3))))
    assert detached.semantic != "片麻理产状"


def test_real_1273_is_fold_hinge_with_registered_east_ccw_convention():
    lib = SubgraphLib(str(testing.slib_path() / "Subgraph.lib"))
    geometry = symbol_geometries(lib, 1273)
    expected = "a9bfb01662895d7254cdab8af15a28f9fbe7e902c05701ebff2beb01dd26d952"
    assert geometry_fingerprint(geometry) == expected
    evidence = classify_attitude_geometry(geometry)
    assert evidence.status == "resolved"
    assert evidence.semantic == "褶皱枢纽产状"
    assert evidence.form == "fold_hinge_arc_arrow"
    trend = trend_from_ccw_angle(evidence.form, 220.3191680908203)
    assert math.isclose(trend, 229.6808319091797, abs_tol=1e-9)
    assert math.isclose(ccw_angle_from_trend(evidence.form, trend),
                        220.3191680908203, abs_tol=1e-9)


def test_fold_hinge_form_is_rotation_invariant_and_requires_the_arc():
    lib = SubgraphLib(str(testing.slib_path() / "Subgraph.lib"))
    geometry = symbol_geometries(lib, 1273)
    rotated = copy.deepcopy(geometry)
    angle = math.radians(37.0)
    ca, sa = math.cos(angle), math.sin(angle)
    for subpath in rotated["subpaths"]:
        subpath["points"] = [
            [ca * x - sa * y + 3.0, sa * x + ca * y - 2.0]
            for x, y in subpath["points"]]
    evidence = classify_attitude_geometry(rotated)
    assert evidence.semantic == "褶皱枢纽产状"
    without_arc = copy.deepcopy(geometry)
    without_arc["arcs"] = []
    assert classify_attitude_geometry(without_arc).semantic != "褶皱枢纽产状"
    assert classify_attitude_geometry(symbol_geometries(lib, 1255)).semantic != "褶皱枢纽产状"
