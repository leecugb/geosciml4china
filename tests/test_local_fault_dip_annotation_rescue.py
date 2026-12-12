"""Ordinary-attitude and fault-dip annotations remain in separate semantic pools."""
from __future__ import annotations

import json

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import Point

from geosciml4china.calibrate.dip_adjudications import (
    build_dip_annotation_class_audit, load_dip_annotation_adjudications,
)


def wt_frame():
    return gpd.GeoDataFrame([
        {"_src_id": 0, "symbol_no": 1894, "CHFCEC": "断层性质", "CHFCED": "",
         "annotation_text": "", "CHFCAC": "000001", "geometry": Point(0, 0)},
        {"_src_id": 10, "symbol_no": 0, "CHFCEC": "产状注释", "CHFCED": "70",
         "annotation_text": "70", "CHFCAC": "001011", "geometry": Point(0.001, 0)},
        {"_src_id": 20, "symbol_no": 0, "CHFCEC": "断层性质", "CHFCED": "65",
         "annotation_text": "65", "CHFCAC": "001021", "geometry": Point(0.0011, 0)},
        {"_src_id": 30, "symbol_no": 0, "CHFCEC": "地质代码", "CHFCED": "40",
         "annotation_text": "40", "CHFCAC": "001031", "geometry": Point(0.0012, 0)},
    ], geometry="geometry", crs="EPSG:4326")


def general_frame(dip="70"):
    return gpd.GeoDataFrame([{"_src_id": 100, "CHFCAC": "000101", "GZBBAD": dip,
                              "geometry": Point(0.002, 0)}], geometry="geometry", crs="EPSG:4326")


def test_spatially_close_ordinary_annotation_never_enters_fault_pool():
    wt = wt_frame()
    before = wt.to_json()
    audit = build_dip_annotation_class_audit(wt, {20}, {}).set_index("num_idx")
    assert audit.loc[20, "fault_dip_eligible"]
    assert not audit.loc[10, "fault_dip_eligible"]
    assert audit.loc[10, "status"] == "excluded_non_fault_annotation_class"
    assert not audit.loc[30, "fault_dip_eligible"]
    assert not audit.spatial_cross_class_competition_used.any()
    assert wt.to_json() == before


def test_human_general_attitude_owner_is_not_a_fault_countervote(tmp_path):
    wt = wt_frame()
    doc = {"schema": "geosciml4china/fault-dip-annotation-adjudications/v1",
           "sheet": "synthetic", "entries": [{
               "annotation_CHFCAC": "001011", "annotation_feature_id": 10,
               "dip_raw": "70", "owner_layer": "LDZOFBA016.WT",
               "owner_CHFCAC": "000101", "owner_feature_id": 100,
               "disposition": "general_attitude", "status": "adjudicated",
               "fault_b_assignment": False}]}
    path = tmp_path / "data/fault_dip_annotation_adjudications_synthetic.json"
    path.parent.mkdir()
    path.write_text(json.dumps(doc), encoding="utf-8")
    rulings = load_dip_annotation_adjudications(tmp_path, "synthetic", wt, general_frame())
    assert rulings[10]["owner_CHFCAC"] == "000101"
    audit = build_dip_annotation_class_audit(wt, {20}, rulings).set_index("num_idx")
    assert audit.loc[10, "status"] == "adjudicated_general_attitude"
    assert not audit.loc[10, "fault_dip_eligible"]
    assert audit.loc[20, "fault_dip_eligible"]


def test_annotation_owner_dip_mismatch_fails_closed(tmp_path):
    wt = wt_frame()
    doc = {"schema": "geosciml4china/fault-dip-annotation-adjudications/v1",
           "sheet": "synthetic", "entries": [{
               "annotation_CHFCAC": "001011", "annotation_feature_id": 10,
               "dip_raw": "70", "owner_CHFCAC": "000101", "owner_feature_id": 100,
               "disposition": "general_attitude", "status": "adjudicated",
               "fault_b_assignment": False}]}
    path = tmp_path / "fault_dip_annotation_adjudications_synthetic.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(ValueError, match="dip mismatch"):
        load_dip_annotation_adjudications(tmp_path, "synthetic", wt, general_frame(dip="65"))


def test_synthetic_blank_chfcac_does_not_conflict_with_native_annotation_keys(tmp_path):
    wt = pd.concat([wt_frame(), gpd.GeoDataFrame([{
        "_src_id": 999, "symbol_no": 1894, "CHFCEC": "断层性质", "CHFCED": "",
        "annotation_text": "", "CHFCAC": "", "geometry": Point(0, 0)}])],
        ignore_index=True)
    doc = {"schema": "geosciml4china/fault-dip-annotation-adjudications/v1",
           "sheet": "synthetic", "entries": [{
               "annotation_CHFCAC": "001011", "annotation_feature_id": 10,
               "dip_raw": "70", "owner_CHFCAC": "000101", "owner_feature_id": 100,
               "disposition": "general_attitude", "status": "adjudicated",
               "fault_b_assignment": False}]}
    path = tmp_path / "fault_dip_annotation_adjudications_synthetic.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    result = load_dip_annotation_adjudications(tmp_path, "synthetic", wt, general_frame())
    assert result[10]["annotation_CHFCAC"] == "001011"
