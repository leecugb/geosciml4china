"""Public synthetic MapGIS projects generated at test time; no native binaries bundled."""
from __future__ import annotations

from pathlib import Path
import hashlib

import geopandas as gpd
from pymapgis import Writer
from shapely.geometry import LineString, Point, Polygon

LAYER_NAMES = (
    "LDZOFBB001.WP", "LDZOFBB002.WP", "LDZOFBB003.WP", "LDZOFBB004.WP",
    "LDLYAAE002.WP", "LDLYAAE001.WL", "LDZOFBA002.WL", "LDZOFBA005.WL",
    "LDZOFBA003.WL", "LDZOFBB099.WT", "LDZOFBA016.WT",
)


def _frame(attributes: dict, geometry, crs="EPSG:4326"):
    return gpd.GeoDataFrame([attributes], geometry=[geometry], crs=crs)


def _write(frame, path: Path) -> None:
    Writer(frame, map_scale=1000, preserve_utm=False, graphic_params=True,
           on_empty="error").to_file(path)


def generate_synthetic_sheet(directory: str | Path) -> dict[str, str]:
    """Generate all 11 base layers into a caller-owned directory and hash them."""
    root = Path(directory)
    root.mkdir(parents=True, exist_ok=True)
    if any(root.iterdir()):
        raise ValueError(f"synthetic sheet destination must be empty: {root}")
    polygon = Polygon([(74.0, 39.5), (74.01, 39.5), (74.01, 39.51),
                       (74.0, 39.51), (74.0, 39.5)])
    for index, name in enumerate(("LDZOFBB001.WP", "LDZOFBB002.WP",
                                  "LDZOFBB003.WP", "LDZOFBB004.WP"), start=1):
        _write(_frame({
            "CHFCAC": f"{index:06d}", "CHFCCD": "合成地质单元",
            "QDUECD": f"U{index}", "QDUECC": f"合成单元{index}",
            "fill_color": 100 + index, "pattern": 0, "pattern_color": 0,
        }, polygon), root / name)
    _write(_frame({
        "CHFCAC": "000005", "CHFCCD": "合成水体", "GB": 21000,
        "fill_color": 510, "pattern": 0, "pattern_color": 0,
    }, polygon), root / "LDLYAAE002.WP")
    line = LineString([(74.0, 39.5), (74.01, 39.51)])
    _write(_frame({
        "CHFCAC": "000006", "CHFCCD": "合成水线", "GB": 21001,
        "linetype": 1, "aux_linetype": 0, "color": 510, "width": 0.2,
        "x_coef": 1.0, "y_coef": 1.0,
    }, line), root / "LDLYAAE001.WL")
    _write(_frame({
        "CHFCAC": "000001", "CHFCCD": "地质界线", "GZBD": "01",
        "linetype": 1, "aux_linetype": 0, "color": 1, "width": 0.2,
        "x_coef": 1.0, "y_coef": 1.0,
    }, line), root / "LDZOFBA002.WL")
    _write(_frame({
        "CHFCAC": "000001", "CHFCCD": "合成褶皱", "GZCE": "", "GZCAB": "合成褶皱轴",
        "linetype": 1, "aux_linetype": 0, "color": 1, "width": 0.2,
        "x_coef": 1.0, "y_coef": 1.0,
    }, line), root / "LDZOFBA005.WL")
    _write(_frame({
        "CHFCAC": "000001", "CHFCCD": "断层", "GZEEB": "01",
        "GZEAB": "合成断层", "GZELD": "", "GZECD": "", "GZECE": "",
        "linetype": 1, "aux_linetype": 0, "color": 1, "width": 0.3,
        "x_coef": 1.0, "y_coef": 1.0,
    }, line), root / "LDZOFBA003.WL")
    point = Point(74.005, 39.505)
    _write(_frame({
        "CHFCAC": "000001", "CHFCEC": "其他注记", "CHFCED": "合成注记",
        "point_type": 1, "symbol_no": 0, "height": 2.0, "width": 2.0,
        "spacing": 0.0, "angle": 0.0, "color": 1,
    }, point), root / "LDZOFBB099.WT")
    _write(_frame({
        "CHFCAC": "000001", "CHFCEC": "产状", "GZBBGA": "10",
        "GZBBAC": 45, "GZBBAD": 45, "GZBBAB": 30, "GZBBGB": 30, "GZBBGC": 45, "point_type": 1, "symbol_no": 1011,
        "height": 2.0, "width": 2.0, "spacing": 0.0, "angle": 45.0,
        "color": 1,
    }, point), root / "LDZOFBA016.WT")
    return native_hashes(root)


def native_hashes(root: str | Path) -> dict[str, str]:
    root = Path(root)
    return {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.iterdir())
        if path.is_file() and path.suffix.upper() in (".WT", ".WL", ".WP")
    }
