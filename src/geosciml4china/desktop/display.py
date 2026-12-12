"""CRS-safe, immutable display snapshots for MapLibre.

Canonical GeoDataFrames never leave their native CRS.  GeoJSON produced here is
an editing/display projection only; existing L0/Lite files are not assumed to
be WGS84 merely because their metadata says so.
"""
from __future__ import annotations

import json
import math
from datetime import date, datetime
from typing import Any

import numpy as np
from pyproj import CRS, Transformer
from shapely.geometry import mapping, shape
from shapely.ops import transform

from .errors import EditError

WGS84 = CRS.from_epsg(4326)


def json_safe(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {str(key): json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(item) for item in value]
    if value.__class__.__name__ in {"NAType", "NaTType"}:
        return None
    return value


def _check_wgs84_geometry(geometry) -> None:
    if geometry.is_empty:
        raise EditError("不允许空几何")
    coordinates = geometry.coords[:] if geometry.geom_type in {"Point", "LineString"} else None
    if coordinates is None:
        from shapely import get_coordinates
        coordinates = get_coordinates(geometry)
    values = np.asarray(coordinates, dtype=float)
    if values.size == 0 or not np.isfinite(values).all():
        raise EditError("几何包含空值或非有限坐标")
    if (np.abs(values[:, 0]) > 180.000000001).any() or (
        np.abs(values[:, 1]) > 90.000000001
    ).any():
        raise EditError("显示几何超出 WGS84 经纬度范围")


def geometry_to_native(geojson_geometry: dict, source_crs) -> Any:
    """Validate a WGS84 edit and transform it back to the authoritative CRS."""
    if source_crs is None:
        raise EditError("该图层缺少 CRS，不能安全编辑显示坐标")
    try:
        geometry = shape(geojson_geometry)
    except Exception as exc:
        raise EditError(f"无法解析 GeoJSON 几何：{exc}") from exc
    if geometry.geom_type not in {"Point", "LineString", "Polygon"}:
        raise EditError(f"首版不支持编辑 {geometry.geom_type}")
    _check_wgs84_geometry(geometry)
    crs = source_crs if isinstance(source_crs, CRS) else CRS.from_user_input(source_crs)
    if crs.equals(WGS84):
        native = geometry
    else:
        transformer = Transformer.from_crs(WGS84, crs, always_xy=True)
        native = transform(transformer.transform, geometry)
    coordinates = getattr(native, "coords", None)
    if coordinates is not None:
        finite = np.isfinite(np.asarray(coordinates[:], dtype=float)).all()
    else:
        from shapely import get_coordinates
        finite = np.isfinite(get_coordinates(native)).all()
    if not finite:
        raise EditError("逆投影产生非有限坐标，已拒绝本次编辑")
    return native


def _bounds(geojson_features: list[dict]) -> list[float] | None:
    from shapely.geometry import shape
    bounds = []
    for feature in geojson_features:
        geometry = feature.get("geometry")
        if geometry:
            bounds.append(shape(geometry).bounds)
    if not bounds:
        return None
    values = np.asarray(bounds, dtype=float)
    return [
        float(values[:, 0].min()), float(values[:, 1].min()),
        float(values[:, 2].max()), float(values[:, 3].max()),
    ]


def layer_display(layer, native_style=None) -> dict:
    """Build a WGS84 FeatureCollection without modifying the canonical GDF."""
    if layer.crs is None:
        raise EditError(f"{layer.name} 缺少 CRS，不能用于地图定位")
    display = layer.gdf.to_crs(WGS84)
    features = []
    warnings = []
    for position, (_, row) in enumerate(display.iterrows()):
        geometry = row.geometry
        if geometry is None or geometry.is_empty:
            warnings.append(f"跳过空几何：{layer.feature_ids[position]}")
            continue
        _check_wgs84_geometry(geometry)
        feature_id = layer.feature_ids[position]
        # The native attribute table can contain sentinels or corrupt numeric
        # values that vector-tile encoders cannot represent.  The inspector
        # fetches full attributes from Python on selection, so the map source
        # deliberately carries only its interaction/style whitelist.
        properties = {
            "G4C_ID": feature_id,
            "_g4c_layer": layer.name,
            "_g4c_editable": layer.feature_editable(feature_id),
        }
        if native_style is not None:
            properties.update(native_style.feature_properties(layer, position))
        if not geometry.is_valid:
            warnings.append(f"原始几何无效，仅作预览：{feature_id}")
        features.append({
            "type": "Feature",
            "id": position,
            "geometry": mapping(geometry),
            "properties": properties,
        })
    collection = {"type": "FeatureCollection", "name": layer.name, "features": features}
    # Reject non-standard JSON NaN/Infinity before it reaches WebChannel.
    json.dumps(collection, ensure_ascii=False, allow_nan=False)
    return {
        "key": layer.key,
        "name": layer.name,
        "kind": layer.kind,
        "feature_count": len(features),
        "editable": not layer.edit_locked_reason,
        "read_only_reason": layer.edit_locked_reason,
        "crs": layer.crs.to_wkt(),
        "geojson": collection,
        "bounds": _bounds(features),
        "warnings": warnings,
        "semantic": False,
        "styleMode": "slib" if native_style is not None else "fallback",
    }


def lite_displays(project) -> tuple[list[dict], list[dict]]:
    """Read current Lite products, binding their native-sheet CRS explicitly.

    Current L0/L1/Lite writers pass native coordinates through.  A single,
    unambiguous native sheet CRS can therefore be used for the display copy.
    Mixed/unknown CRS products remain available as files, never guessed onto
    the map.
    """
    lite_dir = project.root / "output" / "geosciml" / "lite"
    files = sorted(lite_dir.glob("*_view.geojson")) if lite_dir.is_dir() else []
    summaries = []
    for path in files:
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
            count = len(document.get("features", []))
        except Exception:
            count = None
        summaries.append({"file": path.name, "feature_count": count})
    crs_values = {
        layer.get("crs_wkt") for layer in project.metadata.get("layers", {}).values()
        if layer.get("crs_wkt")
    }
    if len(crs_values) != 1:
        return [], summaries
    source_crs = CRS.from_wkt(next(iter(crs_values)))
    transformer = None if source_crs.equals(WGS84) else Transformer.from_crs(
        source_crs, WGS84, always_xy=True
    )
    displays = []
    for index, path in enumerate(files):
        document = json.loads(path.read_text(encoding="utf-8"))
        features = []
        for position, feature in enumerate(document.get("features", [])):
            geometry = shape(feature["geometry"])
            if transformer is not None:
                geometry = transform(transformer.transform, geometry)
            _check_wgs84_geometry(geometry)
            feature_id = str(feature.get("id") or f"{path.stem}:{position}")
            properties = dict(feature.get("properties") or {})
            properties.update({
                "G4C_ID": feature_id,
                "_g4c_layer": path.stem,
                "_g4c_editable": False,
            })
            features.append({
                "type": "Feature",
                "id": position,
                "geometry": mapping(geometry),
                "properties": properties,
            })
        collection = {"type": "FeatureCollection", "features": features}
        kind = (
            "polygon" if "unit" in path.stem or "waterpoly" in path.stem
            else "line" if any(word in path.stem for word in (
                "contact", "structure", "fold", "waterline"
            )) else "point"
        )
        displays.append({
            "key": f"S{index:03d}",
            "name": path.stem,
            "kind": kind,
            "feature_count": len(features),
            "editable": False,
            "read_only_reason": "GeoSciML Lite 是派生只读产品",
            "crs_binding": "native_sheet_crs",
            "geojson": collection,
            "bounds": _bounds(features),
            "warnings": [],
            "semantic": True,
        })
    return displays, summaries
