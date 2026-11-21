"""Fault entity grouping geometry and empty-sheet regressions."""
from types import SimpleNamespace

import geopandas as gpd
import pandas as pd
from shapely.geometry import LineString

from geosciml4china.calibrate import entities


def test_single_interior_crossing_is_not_an_endpoint_join():
    a = LineString([(0, 0), (2, 0)])
    crossing = LineString([(1, -1), (1, 1)])
    touching = LineString([(2, 0), (3, 0)])
    assert entities.interiors_cross(a, crossing)
    assert not entities.interiors_cross(a, touching)


def test_t_contact_and_overlap_are_not_continuation():
    trunk = LineString([(0, 0), (2, 0)])
    branch = LineString([(1, 0), (1, 2)])
    overlap = LineString([(1, 0), (3, 0)])
    assert entities.interiors_cross(trunk, branch)
    assert entities.interiors_cross(trunk, overlap)


def test_type_compatibility_is_explicit_not_implicit():
    assert entities.fault_type_compatible("05", "05")
    assert entities.fault_type_compatible("01", "05")
    assert entities.fault_type_compatible("04", "41")
    assert not entities.fault_type_compatible("05", "28")
    assert entities.fault_type_compatible("05", "28", compat={frozenset(("05", "28"))})


def test_empty_fault_layer_writes_empty_products(monkeypatch, tmp_path):
    empty = gpd.GeoDataFrame(geometry=[], crs="EPSG:4326")
    sheet = SimpleNamespace(root=tmp_path, key="empty")
    profile = SimpleNamespace(center_lat_hint=40.0,
                              entities_csv="fault_entities.csv")
    monkeypatch.setattr(entities, "get_sheet", lambda key: sheet)
    monkeypatch.setattr(entities, "get_profile", lambda key: profile)
    monkeypatch.setattr(entities, "load_source_layer", lambda *args, **kwargs: empty)
    result = entities.calibrate_entities("empty")
    assert result["entities"] == 0 and result["links"] == 0
    assert (tmp_path / "fault_entities.csv").exists()
    assert (tmp_path / "_fault_entity_links.csv").exists()
    assert len(pd.read_csv(tmp_path / "fault_entities.csv")) == 0
    assert len(pd.read_csv(tmp_path / "_fault_entity_links.csv")) == 0
