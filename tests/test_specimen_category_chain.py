"""Custom specimen categories must survive calibration and L1 materialization."""
from __future__ import annotations

from dataclasses import asdict

import geopandas as gpd
import pandas as pd
from shapely.geometry import Point

from geosciml4china.calibrate import fossils
from geosciml4china.semantics import materialize
from geosciml4china.semantics.profile import SheetProfile


def _profile(**changes):
    values = dict(
        sheet="test", sheet_title="Test", center_lat_hint=40.0,
        bbox_margin_frac=0.05, aux_filter="断层辅助点", b_symbol_raw=1894,
        b_dip_offset_deg=0.0, char_dists={}, b_angle_remap_deg=0.0,
        color_mapping="colors.json", fault_styles="faults.json",
        svg_pattern_registry="", assoc_csv="assoc.csv", entities_csv="entities.csv",
        fossil_categories=["化石", "古生物"], mudvolcano_categories=["泥火山", "泥火山点"],
    )
    values.update(changes)
    return SheetProfile(**values)


def test_profile_persists_distinct_specimen_category_axes():
    profile = asdict(_profile())
    assert profile["fossil_categories"] == ["化石", "古生物"]
    assert profile["mudvolcano_categories"] == ["泥火山", "泥火山点"]


def test_calibration_maps_custom_labels_to_canonical_kind():
    mapping = fossils.specimen_category_map(_profile())
    assert mapping == {"化石": "fossil", "古生物": "fossil",
                       "泥火山": "mudvolcano", "泥火山点": "mudvolcano"}


def test_materialization_uses_calibrated_src_id_and_kind_not_raw_label():
    wt = gpd.GeoDataFrame([
        {"_src_id": 0, "CHFCEC": "古生物", "geometry": Point(0, 0)},
        {"_src_id": 1, "CHFCEC": "泥火山点", "geometry": Point(1, 1)},
        {"_src_id": 2, "CHFCEC": "其他", "geometry": Point(2, 2)},
    ], geometry="geometry", crs="EPSG:4326")
    calibration = pd.DataFrame([
        {"idx": 0, "kind": "fossil"}, {"idx": 1, "kind": "mudvolcano"}])
    fossil = materialize.specimen_subset(wt, "fossil", _profile(), calibration)
    mud = materialize.specimen_subset(wt, "mudvolcano", _profile(), calibration)
    assert fossil["_src_id"].tolist() == [0]
    assert mud["_src_id"].tolist() == [1]


def test_legacy_calibration_without_kind_uses_declared_categories():
    wt = gpd.GeoDataFrame([
        {"_src_id": 0, "CHFCEC": "古生物", "geometry": Point(0, 0)},
        {"_src_id": 1, "CHFCEC": "其他", "geometry": Point(1, 1)},
    ], geometry="geometry", crs="EPSG:4326")
    calibration = pd.DataFrame([{"idx": 0, "category": "古生物"}])
    selected = materialize.specimen_subset(wt, "fossil", _profile(), calibration)
    assert selected["_src_id"].tolist() == [0]
