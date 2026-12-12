"""Exact b-foot projection keeps a-b-a tick anchors symmetric."""
import geopandas as gpd
import matplotlib.pyplot as plt
from shapely.geometry import LineString

from geosciml4china.render import fault_measure


def test_tick_anchors_use_exact_projection_not_coarse_nearest_sample():
    # total=20,000 m; the old 101-sample search chose s=10,000 rather than
    # the exact projection s=10,099, producing unequal visual arms.
    host = LineString([(0, 0), (20000, 0)])
    gdf = gpd.GeoDataFrame({"FEATUREID": ["X"], "geometry": [host]})
    point = {
        "x": 10099.0, "y": 0.0, "az": 90.0, "dip": 65.0,
        "dip_label": "65", "dip_kind": "single",
        "mode": "a-b-a·逆断层产状点", "sds_uri": "X",
    }
    fig, ax = plt.subplots()
    stats = fault_measure.draw_fault_measure_points(
        ax, [point], gdf, lon_m=1.0, lat_m=1.0, meters_per_px=1.0)
    anchors = sorted(t.get_position()[0] for t in ax.texts if t.get_text() == "=")
    assert anchors == [10099.0 - 700.0, 10099.0 + 700.0]
    assert stats["ticks"] == 2 and stats["side_violations"] == 0
    assert fault_measure.projected_arc_s(
        [(0, 0), (20000, 0)], 10099.0, 0.0) == 10099.0
    plt.close(fig)
