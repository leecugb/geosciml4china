"""Resolve mixed boundary-side labels from real polygon topology.

Exact directed shared sublines are primary evidence.  Multi-position,
multi-scale strict-interior probes only corroborate partial shared coverage;
they never replace the exact topology requirement or use a 100 m shortcut.
"""
from __future__ import annotations

from dataclasses import dataclass
import math

import pandas as pd
from pyproj import Transformer
from shapely.geometry import Point
from shapely.ops import shared_paths, transform, unary_union

NEAR_SHARED_TOLERANCE_M = 0.1
NEAR_SHARED_SAMPLE_STEP_M = 5.0


@dataclass(frozen=True)
class SideResolution:
    semantic: str
    status: str
    exact_length_m: float
    exact_coverage: float
    probe_support: int
    probe_total: int
    detail: str
    match_type: str = ""
    max_gap_m: float = 0.0
    median_gap_m: float = 0.0
    tolerance_m: float = 0.0


class MetricUnitTopology:
    """Lazy polygon topology index for mixed-side boundary disambiguation."""

    def __init__(self, polygons, raw_to_norm: dict):
        self.polygons = polygons
        self.raw_to_norm = raw_to_norm
        self._records = None
        self._transformer = None
        self.target_epsg = None

    def _prepare(self, line):
        if self._records is not None:
            return self._transformer.transform
        if line is None or line.is_empty:
            raise ValueError("Cannot resolve a side from an empty boundary")
        centre = line.centroid
        zone = min(60, max(1, int((centre.x + 180.0) // 6) + 1))
        self.target_epsg = (32600 if centre.y >= 0 else 32700) + zone
        self._transformer = Transformer.from_crs(
            4326, self.target_epsg, always_xy=True)
        records = []
        for _, row in self.polygons.iterrows():
            raw = row.get("QDUECC_eff") or row.get("QDUECC") or ""
            if not isinstance(raw, str):
                raw = "" if pd.isna(raw) else str(raw)
            norm = self.raw_to_norm.get(raw.strip())
            geom = row.geometry
            if not norm or geom is None or geom.is_empty:
                continue
            geom = transform(self._transformer.transform, geom)
            for part in ([geom] if geom.geom_type == "Polygon" else list(geom.geoms)):
                if part.geom_type == "Polygon" and not part.is_empty:
                    records.append((norm, part))
        self._records = records
        return self._transformer.transform

    @staticmethod
    def _normal(line, distance):
        a = line.interpolate(max(0.0, distance - 1.0))
        b = line.interpolate(min(line.length, distance + 1.0))
        dx, dy = b.x - a.x, b.y - a.y
        length = math.hypot(dx, dy)
        if length <= 1e-12:
            return None
        return -dy / length, dx / length  # left of digitized direction

    def _probe(self, line, side, candidates, expected):
        distances = (1.0, 5.0, 10.0, 25.0, 50.0)
        support = contradictions = 0
        total = 9
        for i in range(total):
            distance = line.length * (i + 0.5) / total
            normal = self._normal(line, distance)
            if normal is None:
                continue
            sign = 1 if side == "left" else -1
            nx, ny = normal[0] * sign, normal[1] * sign
            point = line.interpolate(distance)
            nearest = None
            for d in distances:
                probe = Point(point.x + nx * d, point.y + ny * d)
                hits = {norm for norm, poly in self._records
                        if norm in candidates and poly.contains(probe)}
                if hits:
                    nearest = hits
                    break
            if nearest is None:
                continue  # unknown is not fabricated into support/conflict
            if nearest == {expected}:
                support += 1
            elif expected not in nearest:
                contradictions += 1
            else:
                contradictions += 1  # another candidate is equally near
        return support, total, contradictions

    def _near_shared(self, line, candidates):
        """Unique sub-decimetre boundary match, independently probe-verified later."""
        import numpy as np
        n_samples = max(101, int(line.length / NEAR_SHARED_SAMPLE_STEP_M) + 1)
        distances = np.linspace(0.0, line.length, n_samples)
        points = [line.interpolate(float(d)) for d in distances]
        present = {}
        for code in candidates:
            boundaries = [poly.boundary for norm, poly in self._records if norm == code]
            if not boundaries:
                continue
            samples = [min(point.distance(boundary) for boundary in boundaries)
                       for point in points]
            max_gap = float(max(samples))
            if max_gap <= NEAR_SHARED_TOLERANCE_M:
                present[code] = {
                    "max_gap_m": max_gap,
                    "median_gap_m": float(np.median(samples)),
                    "samples": n_samples,
                }
        return present

    def resolve(self, line, side: str, candidates) -> SideResolution:
        """Resolve one side only when exact topology and probes agree."""
        candidates = {str(x) for x in candidates if str(x)}
        if side not in ("left", "right") or not candidates:
            raise ValueError("side and candidate units are required")
        try:
            projector = self._prepare(line)
        except ValueError as exc:
            return SideResolution("", "unresolved", 0, 0, 0, 0, str(exc))
        line = transform(projector, line)
        if line.is_empty or line.length <= 0:
            return SideResolution("", "unresolved", 0, 0, 0, 0, "空界线")
        exact = {code: [] for code in candidates}
        for code, poly in self._records:
            if code not in candidates:
                continue
            for ring_no, ring in enumerate([poly.exterior, *poly.interiors]):
                paths = shared_paths(ring, line).geoms
                # Standalone ring interior, reversed for polygon holes.
                interior = "left" if ring.is_ccw else "right"
                if ring_no:
                    interior = "right" if interior == "left" else "left"
                for direction, collection in enumerate(paths):
                    for shared in collection.geoms:
                        if shared.is_empty or shared.length <= 1e-9:
                            continue
                        actual = interior if direction == 0 else (
                            "right" if interior == "left" else "left")
                        if actual == side:
                            exact[code].append(shared)
        exact = {code: unary_union(parts).length for code, parts in exact.items()}
        present = {code: length for code, length in exact.items() if length > 0}
        if len(present) != 1:
            near = self._near_shared(line, candidates)
            verified = {}
            probe_results = {}
            for code, metric in near.items():
                support, total, contradictions = self._probe(
                    line, side, candidates, code)
                probe_results[code] = (support, total, contradictions)
                if support >= 2 and not contradictions:
                    verified[code] = metric
            if len(verified) == 1:
                expected = next(iter(verified))
                metric = verified[expected]
                support, total, contradictions = probe_results[expected]
                detail = (
                    f"{side}={expected}；精确共享0m；近共线容差≤"
                    f"{NEAR_SHARED_TOLERANCE_M:.3f}m；最大间距{metric['max_gap_m']:.6f}m；"
                    f"中位间距{metric['median_gap_m']:.6f}m；采样{metric['samples']}点；"
                    f"严格内部探针支持{support}/{total}，冲突{contradictions}；"
                    "同侧近共线候选经探针唯一确认")
                return SideResolution(
                    expected, "near_shared_topology_probe", 0.0, 0.0,
                    support, total, detail, "near_shared",
                    metric["max_gap_m"], metric["median_gap_m"],
                    NEAR_SHARED_TOLERANCE_M)
            detail = (f"精确共享候选={present}；近共线候选={near}；"
                      f"同侧探针通过={list(verified)}；不唯一或缺席")
            return SideResolution("", "ambiguous" if present or near else "unresolved",
                                  sum(present.values()), sum(present.values()) / line.length,
                                  0, 0, detail)
        expected = next(iter(present))
        support, total, contradictions = self._probe(
            line, side, candidates, expected)
        coverage = present[expected] / line.length
        detail = (f"{side}={expected}；精确共享 {present[expected]:.3f}m/"
                  f"{coverage:.1%}；严格内部探针支持 {support}/{total}，"
                  f"冲突 {contradictions}；auto EPSG:{self.target_epsg}")
        if support < 2 or contradictions:
            return SideResolution("", "ambiguous", present[expected], coverage,
                                  support, total, detail)
        return SideResolution(expected, "unique_topology_probe", present[expected],
                              coverage, support, total, detail, "exact_shared")


__all__ = ["MetricUnitTopology", "SideResolution"]
