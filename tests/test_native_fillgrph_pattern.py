"""Native Fillgrph pattern_ref must reach the native vector pattern renderer."""
import matplotlib.pyplot as plt
from pymapgis import testing
from shapely.geometry import MultiPolygon, Polygon

from geosciml4china.render.pattern_engine import apply_svg_tile_pattern

SLIB = testing.slib_path()


def test_mapgis_fillgrph_pattern_ref_uses_native_geometry():
    polygon = Polygon([(80.0, 43.0), (80.001, 43.0),
                       (80.001, 43.001), (80.0, 43.001), (80.0, 43.0)])
    fig, ax = plt.subplots()
    result = apply_svg_tile_pattern(
        ax, polygon, (0.8, 0.8, 0.8),
        {"family": "mapgis_fillgrph", "code": 232, "slib": str(SLIB),
         "width": 250.0, "height": 250.0, "color": (0.2, 0.2, 0.2)})
    assert result == "rendered"
    multi = MultiPolygon([polygon, Polygon([(80.002, 43.0), (80.003, 43.0),
                                           (80.003, 43.001), (80.002, 43.001)])])
    assert apply_svg_tile_pattern(
        ax, multi, (0.8, 0.8, 0.8),
        {"family": "mapgis_fillgrph", "code": 232, "slib": str(SLIB),
         "width": 250.0, "height": 250.0, "color": (0.2, 0.2, 0.2)}) == "rendered"
    plt.close(fig)
