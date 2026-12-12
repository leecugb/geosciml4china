"""Native fold-limb arrow pairs infer type only under strict pair geometry."""
from __future__ import annotations

import geopandas as gpd
import pandas as pd
from shapely.geometry import LineString, Point

from geosciml4china.calibrate.fold_aux import infer_fold_auxiliary


def _folds(geometry=None, feature_id="F1"):
    return gpd.GeoDataFrame([{
        "CHFCAC": feature_id,
        "geometry": geometry or LineString([(0, 0), (1000, 0)]),
    }], geometry="geometry", crs="EPSG:32644")


def _points(north_dip, south_dip, *, north_x=500, south_x=500):
    rows = []
    for idx, (x, y, dip) in enumerate([
        (north_x, 100, north_dip), (south_x, -100, south_dip),
    ]):
        rows.append({
            "CHFCAC": f"P{idx}", "_src_id": idx, "CHFCEC": "褶皱辅助",
            "symbol_no": 1894, "angle": (360 - dip) % 360,
            "geometry": Point(x, y),
        })
    return gpd.GeoDataFrame(rows, geometry="geometry", crs="EPSG:32644")


def test_inward_limb_pair_supports_syncline():
    result = infer_fold_auxiliary(
        _folds(), _points(180, 0), target_crs="EPSG:32644")
    fold = result["folds"]["F1"]
    assert fold["status"] == "resolved"
    assert fold["semantic"] == "向斜" and fold["profile"] == "syncline"
    assert len(result["pairs"]) == 1
    assert result["pairs"][0]["direction_mode"] == "inward"


def test_outward_limb_pair_supports_anticline():
    result = infer_fold_auxiliary(
        _folds(), _points(0, 180), target_crs="EPSG:32644")
    fold = result["folds"]["F1"]
    assert fold["status"] == "resolved"
    assert fold["semantic"] == "背斜" and fold["profile"] == "anticline"
    assert result["pairs"][0]["direction_mode"] == "outward"


def test_mixed_direction_and_same_side_do_not_form_a_pair():
    assert infer_fold_auxiliary(
        _folds(), _points(180, 180), target_crs="EPSG:32644")["pairs"] == []
    assert infer_fold_auxiliary(
        _folds(), _points(180, 0, south_x=520), target_crs="EPSG:32644"
    )["folds"]["F1"]["profile"] == "syncline"
    # Both points on the north side cannot constitute two limbs.
    frame = _points(180, 0)
    frame.loc[1, "geometry"] = Point(500, 120)
    frame.loc[1, "angle"] = 180.0  # also inward, but on the same limb side
    assert infer_fold_auxiliary(
        _folds(), frame, target_crs="EPSG:32644")["pairs"] == []


def test_host_tie_and_closed_geometry_fail_closed():
    folds = gpd.GeoDataFrame([
        {"CHFCAC": "F1", "geometry": LineString([(0, 0), (1000, 0)])},
        {"CHFCAC": "F2", "geometry": LineString([(0, 0), (1000, 0)])},
    ], geometry="geometry", crs="EPSG:32644")
    result = infer_fold_auxiliary(
        folds, _points(180, 0), target_crs="EPSG:32644")
    assert result["pairs"] == [] and result["folds"] == {}
    closed = LineString([(0, 0), (1000, 0), (1000, 1000), (0, 0)])
    assert infer_fold_auxiliary(
        _folds(closed), _points(180, 0), target_crs="EPSG:32644")["pairs"] == []


def test_auxiliary_feature_products_do_not_redefine_code_prior(tmp_path):
    from geosciml4china.calibrate.codebook import _load_attitude_entries

    pd.DataFrame([
        {"CHFCAC": "000001", "GZCE": "12", "semantic": "向斜",
         "profile": "syncline", "source": "fold_auxiliary"},
        {"CHFCAC": "000042", "GZCE": "12", "semantic": "向斜",
         "profile": "syncline", "source": "fold_auxiliary"},
    ]).to_csv(tmp_path / "_fold_calibration_test.csv", index=False)
    entry = _load_attitude_entries(tmp_path, "test")["GZCE"]["12"]
    assert entry["semantic"] == ""
    assert entry["segs"] == 2
    assert entry["feature_auxiliary"] == 2
