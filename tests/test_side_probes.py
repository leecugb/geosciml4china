"""Vertex-safe, first-interval side-probe regression tests."""
from shapely.geometry import LineString, Point, Polygon

from geosciml4china.calibrate.side_probes import MetricUnit, SideProbeEngine


def narrow_vein_engine():
    units = [
        MetricUnit(Polygon([(0, 0), (100, 0), (100, 10), (0, 10)]),
                   "N", "侵入", "基性岩脉", "vein:1"),
        MetricUnit(Polygon([(0, -100), (100, -100), (100, 0), (0, 0)]),
                   "C1x", "沉积", "下地层", "lower:1"),
        MetricUnit(Polygon([(0, 10), (100, 10), (100, 100), (0, 100)]),
                   "C1x", "沉积", "上覆地层", "upper:1"),
    ]
    return SideProbeEngine(units)


def test_first_ray_interval_does_not_jump_over_narrow_vein():
    result = narrow_vein_engine().probe(LineString([(20, 0), (80, 0)]), feature_id=7, stations=1)
    assert result["left_codes"] == ["N"]
    assert result["right_codes"] == ["C1x"]
    row = next(r for r in result["station_rows"] if r["side"] == "left")
    assert row["valid"] and row["names"] == ["基性岩脉"]
    assert row["first_interval_end_m"] == 10


def test_subdecimetre_line_offset_is_snapped_before_probing():
    result = narrow_vein_engine().probe(LineString([(20, 0.08), (80, 0.08)]),
                                        feature_id=8, stations=1)
    assert result["left_codes"] == ["N"] and result["right_codes"] == ["C1x"]
    row = result["station_rows"][0]
    assert row["snap_distance_m"] == 0.08


def test_vertex_cusp_station_fails_closed_instead_of_creating_unit_pair():
    result = narrow_vein_engine().probe(LineString([(0.1, 0), (0.9, 0)]),
                                        feature_id=9, stations=1)
    assert result["left_codes"] == [] and result["right_codes"] == []
    assert result["quality"]["stations_valid"] == 0
    assert result["quality"]["left_valid_station_count"] == 0
    assert all(not r["valid"] for r in result["station_rows"])


def test_missing_boundary_anchor_fails_closed():
    result = narrow_vein_engine().probe(LineString([(20, 500), (80, 500)]),
                                        feature_id=10, stations=1)
    assert result["left_codes"] == [] and result["right_codes"] == []
    assert all(r["reason"] == "no_near_polygon_boundary_anchor" for r in result["station_rows"])


def test_polygon_vertex_guard_uses_actual_probe_clearance():
    engine = narrow_vein_engine()
    invalid = engine._anchor(Point(0.5, 0), (1.0, 0.0))
    assert not invalid["valid"]
    assert invalid["reason"] == "polygon_vertex_or_cusp_clearance"
    assert invalid["nearest_vertex_m"] == 0.5
