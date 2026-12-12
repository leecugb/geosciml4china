"""Deterministic, vertex-safe normal-ray probes for geological boundaries.

All geometries supplied to :class:`SideProbeEngine` must use the same local
metric CRS.  The engine never repairs native geometry.  It snaps a station only
to a uniquely aligned polygon boundary within ``snap_tolerance_m`` and reports
the first non-empty interval along each normal ray.  Stations at line or polygon
vertices, cusps, corners and competing boundary anchors fail closed.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from shapely.geometry import LineString, Point
from shapely.ops import nearest_points
from shapely.strtree import STRtree

PROBE_METHOD = "normal_ray_first_interval_v1"


@dataclass(frozen=True)
class MetricUnit:
    geometry: Any
    code: str
    tag: str
    name: str = ""
    ref: str = ""


def _rings(geometry):
    if geometry.geom_type == "Polygon":
        yield geometry.exterior
        yield from geometry.interiors
    elif geometry.geom_type == "MultiPolygon":
        for part in geometry.geoms:
            yield from _rings(part)


def _points_and_collinear(geometry, ray: LineString, out: list[float], flag: list[bool]) -> None:
    if geometry.is_empty:
        return
    kind = geometry.geom_type
    if kind == "Point":
        out.append(ray.project(geometry, normalized=True))
    elif kind in ("MultiPoint", "GeometryCollection"):
        for part in geometry.geoms:
            _points_and_collinear(part, ray, out, flag)
    elif kind in ("LineString", "LinearRing"):
        if geometry.length > 1e-9:
            flag[0] = True
        for point in (geometry.coords[0], geometry.coords[-1]):
            out.append(ray.project(Point(point), normalized=True))
    elif kind in ("MultiLineString",):
        for part in geometry.geoms:
            _points_and_collinear(part, ray, out, flag)


def _angle_from_line(tangent, other) -> float:
    dot = abs(tangent[0] * other[0] + tangent[1] * other[1])
    dot = min(1.0, max(-1.0, dot))
    return math.degrees(math.acos(dot))


class SideProbeEngine:
    """Probe immediate polygon neighbours along metric boundary normals."""

    def __init__(self, units: list[MetricUnit], *, snap_tolerance_m: float = 0.25,
                 clearance_m: float = 1.0, ray_length_m: float = 250.0,
                 tangent_tolerance_deg: float = 5.0):
        self.units = units
        self.snap_tolerance_m = float(snap_tolerance_m)
        self.clearance_m = float(clearance_m)
        self.ray_length_m = float(ray_length_m)
        self.tangent_tolerance_deg = float(tangent_tolerance_deg)
        self.geometries = [u.geometry for u in units]
        self.boundaries = [u.geometry.boundary for u in units]
        self.tree = STRtree(self.geometries)
        self.boundary_tree = STRtree(self.boundaries)
        self.vertices = []
        self.segments = []
        for unit_index, unit in enumerate(units):
            for ring in _rings(unit.geometry):
                coords = list(ring.coords)
                for point in coords[:-1]:
                    self.vertices.append(Point(point))
                for i in range(len(coords) - 1):
                    segment = LineString([coords[i], coords[i + 1]])
                    if segment.length > 1e-9:
                        self.segments.append((segment, unit_index))
        self.vertex_tree = STRtree(self.vertices) if self.vertices else None
        self.segment_tree = STRtree([x[0] for x in self.segments]) if self.segments else None

    def _hits_at(self, point: Point) -> list[int]:
        return [int(i) for i in self.tree.query(point, predicate="intersects")
                if self.geometries[int(i)].covers(point)]

    def _anchor(self, point: Point, tangent: tuple[float, float]) -> dict[str, Any]:
        if self.segment_tree is None:
            return {"valid": False, "reason": "no_polygon_boundary_segments"}
        window = point.buffer(self.snap_tolerance_m)
        candidates = []
        for index in self.segment_tree.query(window, predicate="intersects"):
            segment, unit_index = self.segments[int(index)]
            distance = segment.distance(point)
            if distance <= self.snap_tolerance_m:
                candidates.append((distance, int(index), segment, unit_index))
        if not candidates:
            return {"valid": False, "reason": "no_near_polygon_boundary_anchor"}
        minimum = min(x[0] for x in candidates)
        nearest = [x for x in candidates if x[0] <= minimum + 1e-6]
        anchors = []
        angles = []
        for distance, index, segment, unit_index in nearest:
            coords = list(segment.coords)
            other = (coords[1][0] - coords[0][0], coords[1][1] - coords[0][1])
            other = (other[0] / segment.length, other[1] / segment.length)
            angles.append(_angle_from_line(tangent, other))
            anchors.append(nearest_points(point, segment)[1])
        if max(angles, default=180.0) > self.tangent_tolerance_deg:
            return {"valid": False, "reason": "nonparallel_or_competing_boundary_tangent",
                    "tangent_angle_deg": max(angles, default=None)}
        # Coincident duplicate boundaries are legal; distinct equidistant anchors are not.
        first = anchors[0]
        if any(first.distance(other) > 1e-4 for other in anchors[1:]):
            return {"valid": False, "reason": "equidistant_boundary_anchor_tie"}
        anchor = nearest_points(point, self.boundaries[nearest[0][3]])[1]
        vertex_distance = None
        if self.vertex_tree is not None:
            nearest_vertex = int(self.vertex_tree.nearest(anchor))
            vertex_distance = anchor.distance(self.vertices[nearest_vertex])
            if vertex_distance <= self.clearance_m:
                return {"valid": False, "reason": "polygon_vertex_or_cusp_clearance",
                        "nearest_vertex_m": vertex_distance}
        return {"valid": True, "reason": "", "anchor": anchor,
                "snap_distance_m": point.distance(anchor),
                "nearest_vertex_m": vertex_distance,
                "tangent_angle_deg": max(angles, default=0.0)}

    def _first_interval(self, anchor: Point, direction: tuple[float, float]) -> dict[str, Any]:
        endpoint = Point(anchor.x + direction[0] * self.ray_length_m,
                         anchor.y + direction[1] * self.ray_length_m)
        ray = LineString([anchor, endpoint])
        breaks = [0.0, 1.0]
        collinear = [False]
        for index in self.tree.query(ray, predicate="intersects"):
            _points_and_collinear(ray.intersection(self.boundaries[int(index)]), ray,
                                  breaks, collinear)
        if collinear[0]:
            return {"valid": False, "reason": "collinear_boundary_on_normal_ray"}
        breaks = sorted({min(1.0, max(0.0, value)) for value in breaks})
        first = next((value for value in breaks if value > 1e-8), 1.0)
        interval_end_m = first * self.ray_length_m
        if interval_end_m <= 1e-6:
            return {"valid": False, "reason": "degenerate_first_ray_interval"}
        midpoint = Point(anchor.x + direction[0] * interval_end_m / 2,
                         anchor.y + direction[1] * interval_end_m / 2)
        hits = self._hits_at(midpoint)
        return {"valid": True, "reason": "" if hits else "no_unit_on_first_ray_interval",
                "first_interval_end_m": interval_end_m,
                "observation_m": interval_end_m / 2,
                "probe_x": midpoint.x, "probe_y": midpoint.y, "hit_indices": hits}

    def probe(self, line: LineString, *, feature_id: int, stations: int = 7) -> dict[str, Any]:
        if line is None or line.is_empty or line.geom_type != "LineString" or line.length <= 0:
            raise ValueError("SideProbeEngine requires a nonempty metric LineString")
        line_vertices = [Point(x) for x in line.coords]
        left_all, right_all = [], []
        station_rows = []
        valid_station_ids = []
        for k in range(stations):
            fraction = (k + 0.5) / stations
            distance = fraction * line.length
            point = line.interpolate(distance)
            nearest_line_vertex = min(point.distance(v) for v in line_vertices)
            eps = min(0.01, line.length / 1000)
            before = line.interpolate(max(0.0, distance - eps))
            after = line.interpolate(min(line.length, distance + eps))
            dx, dy = after.x - before.x, after.y - before.y
            length = math.hypot(dx, dy)
            if nearest_line_vertex <= self.clearance_m:
                anchor = {"valid": False, "reason": "line_vertex_or_endpoint_clearance",
                          "nearest_vertex_m": nearest_line_vertex}
            elif length <= 1e-12:
                anchor = {"valid": False, "reason": "degenerate_line_tangent"}
            else:
                tangent = (dx / length, dy / length)
                anchor = self._anchor(point, tangent)
            for side, sign in (("left", 1), ("right", -1)):
                row = {
                    "idx": int(feature_id), "station": k + 1, "fraction": fraction,
                    "side": side, "valid": bool(anchor["valid"]),
                    "reason": anchor.get("reason", ""),
                    "line_x": point.x, "line_y": point.y,
                    "line_vertex_distance_m": nearest_line_vertex,
                    "nearest_polygon_vertex_m": anchor.get("nearest_vertex_m"),
                    "snap_distance_m": anchor.get("snap_distance_m"),
                    "tangent_angle_deg": anchor.get("tangent_angle_deg"),
                    "codes": [], "names": [], "tags": [], "refs": [],
                }
                if anchor["valid"]:
                    tangent = (dx / length, dy / length)
                    direction = (-tangent[1] * sign, tangent[0] * sign)
                    result = self._first_interval(anchor["anchor"], direction)
                    row.update({
                        "anchor_x": anchor["anchor"].x, "anchor_y": anchor["anchor"].y,
                        "first_interval_end_m": result.get("first_interval_end_m"),
                        "observation_m": result.get("observation_m"),
                        "probe_x": result.get("probe_x"), "probe_y": result.get("probe_y"),
                    })
                    if not result["valid"]:
                        row["valid"] = False
                        row["reason"] = result["reason"]
                    else:
                        hits = [self.units[i] for i in result["hit_indices"]]
                        row["codes"] = sorted({u.code for u in hits})
                        row["names"] = sorted({u.name for u in hits if u.name})
                        row["tags"] = sorted({u.tag for u in hits})
                        row["refs"] = sorted({u.ref for u in hits if u.ref})
                        if not hits:
                            row["reason"] = result["reason"]
                        target = left_all if side == "left" else right_all
                        target.extend((u.code, u.tag) for u in hits)
                station_rows.append(row)
        valid_station_ids = [k for k in range(1, stations + 1)
                             if all(r["valid"] for r in station_rows if r["station"] == k)]
        left_codes = sorted({code for code, _ in left_all})
        right_codes = sorted({code for code, _ in right_all})
        quality = {
            "probe_method": PROBE_METHOD,
            "stations_total": stations,
            "stations_valid": len(valid_station_ids),
            "stations_invalid": stations - len(valid_station_ids),
            "valid_station_ids": valid_station_ids,
            "left_valid_station_count": sum(bool(r["codes"]) for r in station_rows
                                             if r["side"] == "left" and r["valid"]),
            "right_valid_station_count": sum(bool(r["codes"]) for r in station_rows
                                              if r["side"] == "right" and r["valid"]),
            "station_clearance_m": self.clearance_m,
            "boundary_snap_tolerance_m": self.snap_tolerance_m,
            "ray_length_m": self.ray_length_m,
            "tangent_tolerance_deg": self.tangent_tolerance_deg,
        }
        return {"left_codes": left_codes, "right_codes": right_codes,
                "quality": quality, "station_rows": station_rows}


__all__ = ["MetricUnit", "PROBE_METHOD", "SideProbeEngine"]
