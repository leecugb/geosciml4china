"""Deterministic fold-limb arrow pairs for anticline/syncline evidence.

Only native open fold axes and paired 1894 ``褶皱辅助`` arrows participate.
Two opposite-side arrows at nearly the same axial chainage must both point
inward (syncline) or both outward (anticline).  Host ties, shared-point
pairings, mixed directions and closed geometries fail closed.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import itertools
import math
from typing import Any

import geopandas as gpd


PARAMETERS = {
    "minimum_axis_distance_m": 20.0,
    "maximum_axis_distance_m": 1000.0,
    "maximum_pair_arc_separation_m": 100.0,
    "maximum_pair_distance_ratio": 1.5,
    "minimum_dip_axis_angle_deg": 70.0,
    "maximum_inward_outward_residual_deg": 45.0,
    "local_tangent_half_window_m": 50.0,
}


def _angle_difference(a: float, b: float) -> float:
    return abs((float(a) - float(b) + 180.0) % 360.0 - 180.0)


def _auto_metric_crs(frame: gpd.GeoDataFrame) -> str:
    geographic = frame.to_crs(4326)
    centre = geographic.geometry.union_all().centroid
    zone = min(60, max(1, int((centre.x + 180.0) // 6.0) + 1))
    return f"EPSG:{32600 + zone if centre.y >= 0 else 32700 + zone}"


def _open_line(geometry):
    if geometry is None or geometry.is_empty or geometry.geom_type != "LineString":
        return None
    coords = list(geometry.coords)
    if len(coords) < 2 or getattr(geometry, "is_ring", False) or coords[0] == coords[-1]:
        return None
    return geometry


def infer_fold_auxiliary(folds: gpd.GeoDataFrame, points: gpd.GeoDataFrame, *,
                         target_crs: str | None = None,
                         dip_offset_deg: float = 0.0) -> dict[str, Any]:
    """Return native point/pair evidence and per-CHFCAC fold-type results."""
    if folds.crs is None or points.crs is None:
        raise ValueError("Fold and fold-auxiliary layers require declared CRS")
    target_crs = target_crs or _auto_metric_crs(folds)
    folds_m = folds.to_crs(target_crs).copy()
    points_m = points.to_crs(target_crs).copy()
    folds_m["_fold_position"] = folds_m.index

    open_axes = {}
    for idx, row in folds_m.iterrows():
        line = _open_line(row.geometry)
        feature_id = str(row.get("CHFCAC") or "").strip()
        if line is not None and feature_id:
            if feature_id in open_axes:
                raise ValueError(f"Duplicate open fold CHFCAC={feature_id}")
            open_axes[idx] = (feature_id, line)
    if not open_axes:
        return {"parameters": dict(PARAMETERS), "target_crs": target_crs,
                "points": [], "pairs": [], "folds": {}, "summary": {"pairs": 0}}

    point_rows = []
    for idx, row in points_m.iterrows():
        if str(row.get("CHFCEC") or "").strip() != "褶皱辅助":
            continue
        try:
            if int(float(row.get("symbol_no"))) != 1894:
                continue
        except (TypeError, ValueError):
            continue
        point_id = str(row.get("CHFCAC") or "").strip()
        native: dict[str, Any] = {
            "CHFCAC": point_id,
            "_src_id": int(row.get("_src_id", idx)),
            "status": "candidate",
            "reason": "",
        }
        geometry = row.geometry
        if geometry is None or geometry.is_empty or geometry.geom_type != "Point" or not point_id:
            native.update(status="rejected", reason="invalid_point_or_blank_id")
            point_rows.append(native)
            continue
        try:
            angle = float(row.get("angle"))
            if not math.isfinite(angle):
                raise ValueError
        except (TypeError, ValueError):
            native.update(status="rejected", reason="invalid_native_angle")
            point_rows.append(native)
            continue

        distances = {idx: float(line.distance(geometry))
                     for idx, (_, line) in open_axes.items()}
        ordered = sorted(distances.items(), key=lambda item: (item[1], str(item[0])))
        host_idx, distance = ordered[0]
        if len(ordered) > 1 and math.isclose(distance, ordered[1][1], abs_tol=1e-6):
            native.update(status="rejected", reason="ambiguous_nearest_fold")
            point_rows.append(native)
            continue
        if not PARAMETERS["minimum_axis_distance_m"] <= distance <= PARAMETERS["maximum_axis_distance_m"]:
            native.update(status="rejected", reason="axis_distance_outside_band")
            point_rows.append(native)
            continue

        feature_id, line = open_axes[host_idx]
        arc = float(line.project(geometry))
        foot = line.interpolate(arc)
        dx, dy = geometry.x - foot.x, geometry.y - foot.y
        window = PARAMETERS["local_tangent_half_window_m"]
        p0 = line.interpolate(max(0.0, arc - window))
        p1 = line.interpolate(min(float(line.length), arc + window))
        tx, ty = p1.x - p0.x, p1.y - p0.y
        if math.hypot(tx, ty) <= 1e-9:
            native.update(status="rejected", reason="degenerate_fold_tangent")
            point_rows.append(native)
            continue
        tangent_az = math.degrees(math.atan2(tx, ty)) % 360.0
        dip_az = (360.0 - angle + float(dip_offset_deg)) % 360.0
        dip_axis_angle = min(_angle_difference(dip_az, tangent_az),
                             180.0 - _angle_difference(dip_az, tangent_az))
        if dip_axis_angle < PARAMETERS["minimum_dip_axis_angle_deg"]:
            native.update(status="rejected", reason="dip_not_high_angle_to_axis")
            point_rows.append(native)
            continue
        outward_ray = math.degrees(math.atan2(dx, dy)) % 360.0
        inward_ray = (outward_ray + 180.0) % 360.0
        outward_residual = _angle_difference(dip_az, outward_ray)
        inward_residual = _angle_difference(dip_az, inward_ray)
        if min(outward_residual, inward_residual) > PARAMETERS["maximum_inward_outward_residual_deg"]:
            native.update(status="rejected", reason="direction_not_inward_or_outward")
            point_rows.append(native)
            continue
        side = "left" if tx * dy - ty * dx > 0 else "right"
        mode = "inward" if inward_residual < outward_residual else "outward"
        native.update({
            "host_CHFCAC": feature_id,
            "native_angle_deg": angle,
            "dip_az_deg": dip_az,
            "axis_distance_m": distance,
            "axis_arc_s_m": arc,
            "side": side,
            "direction_mode": mode,
            "outward_residual_deg": outward_residual,
            "inward_residual_deg": inward_residual,
            "dip_axis_angle_deg": dip_axis_angle,
        })
        point_rows.append(native)

    candidates = [p for p in point_rows if p["status"] == "candidate"]
    by_host = defaultdict(list)
    for point in candidates:
        by_host[point["host_CHFCAC"]].append(point)
    pair_rows = []
    fold_results = {}
    for feature_id, members in by_host.items():
        pairs = []
        for left, right in itertools.combinations(members, 2):
            if left["side"] == right["side"] or left["direction_mode"] != right["direction_mode"]:
                continue
            arc_separation = abs(left["axis_arc_s_m"] - right["axis_arc_s_m"])
            ratio = max(left["axis_distance_m"], right["axis_distance_m"]) / \
                min(left["axis_distance_m"], right["axis_distance_m"])
            if (arc_separation > PARAMETERS["maximum_pair_arc_separation_m"]
                    or ratio > PARAMETERS["maximum_pair_distance_ratio"]):
                continue
            semantic = "向斜" if left["direction_mode"] == "inward" else "背斜"
            profile = "syncline" if semantic == "向斜" else "anticline"
            pairs.append({
                "pair_id": f"{feature_id}:{left['CHFCAC']}/{right['CHFCAC']}",
                "host_CHFCAC": feature_id,
                "left_CHFCAC": left["CHFCAC"],
                "right_CHFCAC": right["CHFCAC"],
                "direction_mode": left["direction_mode"],
                "semantic": semantic,
                "profile": profile,
                "arc_separation_m": arc_separation,
                "distance_ratio": ratio,
                "accepted": True,
                "reason": "",
            })
        if not pairs:
            continue
        usage = Counter(p[key] for p in pairs for key in ("left_CHFCAC", "right_CHFCAC"))
        types = {p["profile"] for p in pairs}
        if any(n > 1 for n in usage.values()):
            reason = "ambiguous_shared_point_pairing"
            for pair in pairs:
                pair.update(accepted=False, reason=reason)
            fold_results[feature_id] = {
                "status": "conflict", "semantic": "", "profile": "",
                "pair_ids": [p["pair_id"] for p in pairs], "reason": reason,
            }
        elif len(types) != 1:
            reason = "conflicting_fold_auxiliary_types"
            for pair in pairs:
                pair.update(accepted=False, reason=reason)
            fold_results[feature_id] = {
                "status": "conflict", "semantic": "", "profile": "",
                "pair_ids": [p["pair_id"] for p in pairs], "reason": reason,
            }
        else:
            fold_results[feature_id] = {
                "status": "resolved", "semantic": pairs[0]["semantic"],
                "profile": pairs[0]["profile"],
                "pair_ids": [p["pair_id"] for p in pairs], "reason": "",
            }
        pair_rows.extend(pairs)

    return {
        "schema": "geosciml4china/fold-auxiliary-evidence/v1",
        "parameters": dict(PARAMETERS),
        "dip_offset_deg": float(dip_offset_deg),
        "target_crs": target_crs,
        "points": point_rows,
        "pairs": pair_rows,
        "folds": fold_results,
        "summary": {
            "native_fold_arrows": len(point_rows),
            "candidate_points": len(candidates),
            "legal_pairs": len(pair_rows),
            "resolved_folds": sum(r["status"] == "resolved" for r in fold_results.values()),
            "conflict_folds": sum(r["status"] == "conflict" for r in fold_results.values()),
        },
    }


__all__ = ["PARAMETERS", "infer_fold_auxiliary"]
