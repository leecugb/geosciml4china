"""Synthetic contracts for mixed-side geological-unit topology resolution."""
import geopandas as gpd
from shapely.geometry import LineString, Polygon
import pytest

from geosciml4china.convert.contact_topology import MetricUnitTopology


def resolver(parts):
    frame = gpd.GeoDataFrame(
        {"QDUECC_eff": [code for code, _ in parts]},
        geometry=[geom for _, geom in parts], crs="EPSG:4326")
    return MetricUnitTopology(frame, {code: code for code, _ in parts})


def test_exact_shared_rings_and_probes_resolve_left_and_right():
    left = Polygon([(-1, 0), (0, 0), (0, 1), (-1, 1), (-1, 0)])
    right = Polygon([(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)])
    line = LineString([(0, 0), (0, 1)])
    topo = resolver([("L", left), ("R", right)])
    left_result = topo.resolve(line, "left", {"L", "R"})
    right_result = topo.resolve(line, "right", {"L", "R"})
    assert left_result.semantic == "L" and right_result.semantic == "R"
    assert left_result.exact_coverage == pytest.approx(1.0)
    assert right_result.exact_coverage == pytest.approx(1.0)
    assert left_result.probe_support == 9 and right_result.probe_support == 9


def test_partial_exact_coverage_is_allowed_only_with_nonconflicting_probes():
    # The left polygon shares only 0..0.4 exactly, but its interior remains
    # left of the whole target; this is the seg907-type topology gap.
    left = Polygon([(-1, 0), (0, 0), (0, 0.4), (-0.1, 0.4),
                    (-0.1, 1), (-1, 1), (-1, 0)])
    right = Polygon([(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)])
    line = LineString([(0, 0), (0, 0.4), (0, 1)])
    topo = resolver([("L", left), ("R", right)])
    result = topo.resolve(line, "left", {"L", "R"})
    assert result.semantic == "L"
    assert result.exact_coverage == pytest.approx(0.4)
    # The concave notch leaves five probes unknown, not contradictory.
    assert result.probe_support == 4


def test_multiple_exact_candidates_remain_ambiguous():
    left = Polygon([(-1, 0), (0, 0), (0, 1), (-1, 1), (-1, 0)])
    duplicate = Polygon([(-2, 0), (0, 0), (0, 1), (-2, 1), (-2, 0)])
    line = LineString([(0, 0), (0, 1)])
    topo = resolver([("L", left), ("L2", duplicate)])
    result = topo.resolve(line, "left", {"L", "L2"})
    assert not result.semantic
    assert result.status == "ambiguous"


def test_near_shared_centimetre_offset_requires_unique_side_probes():
    left = Polygon([(-1, 0), (0.0000002, 0), (0.0000002, 1),
                    (-1, 1), (-1, 0)])
    right = Polygon([(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)])
    line = LineString([(0, 0), (0, 1)])
    topo = resolver([("L", left), ("R", right)])
    left_result = topo.resolve(line, "left", {"L", "R"})
    right_result = topo.resolve(line, "right", {"L", "R"})
    assert left_result.semantic == "L"
    assert left_result.match_type == "near_shared"
    assert left_result.max_gap_m <= 0.1
    assert left_result.probe_support == 9
    assert right_result.semantic == "R"
    assert right_result.match_type == "exact_shared"


def test_near_shared_beyond_tolerance_does_not_resolve():
    left = Polygon([(-1, 0), (0.000002, 0), (0.000002, 1),
                    (-1, 1), (-1, 0)])
    right = Polygon([(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)])
    line = LineString([(0, 0), (0, 1)])
    topo = resolver([("L", left), ("R", right)])
    result = topo.resolve(line, "left", {"L", "R"})
    assert not result.semantic


def test_disjoint_age_intervals_can_supply_direction_without_young_side():
    from types import SimpleNamespace
    from geosciml4china.convert.build import younger_by_disjoint_age
    def unit(pair):
        return SimpleNamespace(event=SimpleNamespace(
            numeric_pair=pair, older_ma=None, younger_ma=None))
    assert younger_by_disjoint_age(unit((100, 50)), unit((1000, 900))) == "left"
    assert younger_by_disjoint_age(unit((1000, 900)), unit((100, 50))) == "right"
    assert younger_by_disjoint_age(unit((100, 50)), unit((80, 20))) == ""
    assert younger_by_disjoint_age(unit(None), unit((100, 50))) == ""
