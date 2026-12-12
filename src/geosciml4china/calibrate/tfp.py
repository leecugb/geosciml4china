# -*- coding: utf-8 -*-
"""Geometry fingerprints for automatic ductile t-group and t-pair discovery.

The fingerprint is evaluated from native geometry, not component IDs.  Human
adjudicated registries take precedence in tbt.py; this module supplies an
independent candidate channel with explicit rejection and ambiguity accounts.
"""
from __future__ import annotations

from itertools import combinations
import json
import math
from pathlib import Path
from statistics import median

import pyproj
from shapely.geometry import LineString, Point
from shapely.ops import unary_union

from ..data import data_path


def load_fingerprint() -> dict:
    return json.loads(data_path("t_fingerprint.json").read_text(encoding="utf-8"))


def _azimuth(p1, p2) -> float:
    return math.degrees(math.atan2(p2[0] - p1[0], p2[1] - p1[1])) % 180.0


def _angle_diff(a: float, b: float) -> float:
    value = abs(a - b) % 180.0
    return min(value, 180.0 - value)


def _host_angle(line, point, host) -> float:
    distance = host.project(point)
    p1 = host.interpolate(max(0.0, distance - 1.0))
    p2 = host.interpolate(min(host.length, distance + 1.0))
    return _angle_diff(_azimuth(line.coords[0], line.coords[-1]),
                       _azimuth((p1.x, p1.y), (p2.x, p2.y)))


def group_reasons(features: dict, config: dict | None = None) -> list[str]:
    """Return every failed group gate, without short-circuiting evidence."""
    cfg = (config or load_fingerprint())["group_gates"]
    reasons = []
    if len(features["member_CHFCAC"]) != cfg["member_count"]:
        reasons.append("member_count")
    if any(int(x) not in cfg["allowed_linetypes"] for x in features["linetypes"]):
        reasons.append("native_linetype")
    if any(int(x) != cfg["point_count_each"] for x in features["point_counts"]):
        reasons.append("point_count")
    if max(features["lengths_m"]) > cfg["max_member_length_m"]:
        reasons.append("member_length")
    if features["length_ratio"] > cfg["max_length_ratio_max_min"]:
        reasons.append("length_ratio")
    if features["parallel_diff_deg"] > cfg["max_parallel_diff_deg"]:
        reasons.append("parallel_diff")
    if features["max_pair_line_distance_m"] > cfg["max_pair_line_distance_m"]:
        reasons.append("pair_line_distance")
    if features["host_distance_max_m"] > cfg["max_host_distance_m"]:
        reasons.append("host_distance")
    lo, hi = cfg["host_angle_median_deg"]
    if not lo <= features["host_angle_median_deg"] <= hi:
        reasons.append("host_angle_median")
    if features["host_angle_spread_deg"] > cfg["max_host_angle_spread_deg"]:
        reasons.append("host_angle_spread")
    if len(features["host_fault_ids"]) != 1:
        reasons.append("host_not_unique")
    return reasons


def pair_reasons(group1: dict, group2: dict, config: dict | None = None) -> list[str]:
    cfg = (config or load_fingerprint())["pair_gates"]
    reasons = []
    if set(group1["member_CHFCAC"]) & set(group2["member_CHFCAC"]):
        reasons.append("member_overlap")
    if group1["host_fault_ids"] != group2["host_fault_ids"]:
        reasons.append("host_mismatch")
    if set(group1["linetypes"]) != set(group2["linetypes"]):
        reasons.append("linetype_mismatch")
    m1, m2 = median(group1["lengths_m"]), median(group2["lengths_m"])
    if max(m1, m2) / min(m1, m2) > cfg["max_group_median_length_ratio"]:
        reasons.append("group_length_ratio")
    if abs(group1["host_angle_median_deg"] - group2["host_angle_median_deg"]) \
            > cfg["max_group_host_angle_median_diff_deg"]:
        reasons.append("group_host_angle_diff")
    return reasons


def pair_score(group1: dict, group2: dict) -> tuple:
    """Continuous coherence score; lower is a more coherent t pair."""
    return (
        max(group1["host_angle_spread_deg"], group2["host_angle_spread_deg"]),
        max(group1["parallel_diff_deg"], group2["parallel_diff_deg"]),
        max(group1["length_ratio"], group2["length_ratio"]),
        abs(group1["host_angle_median_deg"] - group2["host_angle_median_deg"]),
        group1["max_pair_line_distance_m"] + group2["max_pair_line_distance_m"],
    )


def _feature_from_lines(members: list[dict]) -> dict:
    lengths = [m["length_m"] for m in members]
    parallel = max(_angle_diff(a["azimuth"], b["azimuth"])
                   for a, b in combinations(members, 2))
    pair_distance = max(a["geometry"].distance(b["geometry"])
                        for a, b in combinations(members, 2))
    host_angles = [m["host_angle_deg"] for m in members]
    return {
        "member_CHFCAC": [m["CHFCAC"] for m in members],
        "linetypes": [m["linetype"] for m in members],
        "point_counts": [m["point_count"] for m in members],
        "lengths_m": lengths,
        "length_ratio": max(lengths) / min(lengths),
        "parallel_diff_deg": parallel,
        "max_pair_line_distance_m": pair_distance,
        "host_distance_max_m": max(m["host_distance_m"] for m in members),
        "host_distance_min_m": min(m["host_distance_m"] for m in members),
        "host_distance_median_m": median(m["host_distance_m"] for m in members),
        "host_angles_deg": host_angles,
        "host_angle_median_deg": median(host_angles),
        "host_angle_spread_deg": max(host_angles) - min(host_angles),
        "host_fault_ids": sorted({m["fault_id"] for m in members}),
        "host_seg_indices": sorted({m["seg_idx"] for m in members}),
        "center": unary_union([m["geometry"] for m in members]).centroid,
    }


def discover_t_pairs(sheet_root: str | Path, config: dict | None = None,
                     entities_csv: str | None = None) -> dict:
    """Discover candidate t groups and unique t pairs from native BB098/BA003."""
    root = Path(sheet_root)
    cfg = config or load_fingerprint()
    bb098_path = root / "geojson/L0/LDZOFBB098.WL.geojson"
    faults_path = root / "geojson/L0/LDZOFBA003.WL.geojson"
    if not bb098_path.exists() or not faults_path.exists():
        return {"note": "no_layer", "pairs": [], "accepted_groups": [],
                "rejected_groups": [], "ambiguous_pairs": []}
    bb098 = json.loads(bb098_path.read_text(encoding="utf-8-sig"))["features"]
    faults = json.loads(faults_path.read_text(encoding="utf-8-sig"))["features"]
    entity_file = entities_csv or f"fault_entities_{Path(root).name}.csv"
    entities = __import__("pandas").read_csv(root / entity_file, dtype=str).fillna("")
    seg_to_fault = {int(r.seg_idx): str(r.fault_id)
                    for r in entities.itertuples()}
    all_lons = [c[0] for f in faults for c in f["geometry"]["coordinates"]]
    lon0 = sum(all_lons) / len(all_lons)
    epsg = 32600 + int((lon0 + 180) / 6) + 1
    to_utm = pyproj.Transformer.from_crs(4326, epsg, always_xy=True).transform
    fault_parts = []
    for seg, feature in enumerate(faults):
        if seg not in seg_to_fault:
            continue
        coords = [to_utm(x, y) for x, y in feature["geometry"]["coordinates"]]
        fault_parts.append({"seg_idx": seg, "fault_id": seg_to_fault[seg],
                            "geometry": LineString(coords)})

    candidates = []
    for feature in bb098:
        props = feature["properties"]
        if props.get("CHFCCD") != "断层性质":
            continue
        coords_ll = feature["geometry"]["coordinates"]
        coords = [to_utm(x, y) for x, y in coords_ll]
        geometry = LineString(coords)
        center = geometry.centroid
        nearest = None
        for part in fault_parts:
            distance = geometry.distance(part["geometry"])
            if nearest is None or distance < nearest["host_distance_m"]:
                nearest = dict(part)
                nearest["host_distance_m"] = distance
        if nearest is None:
            continue
        nearest = dict(nearest)
        nearest["host_angle_deg"] = _host_angle(geometry, center, nearest["geometry"])
        candidates.append({
            "CHFCAC": str(props.get("CHFCAC") or "").zfill(6),
            "linetype": int(props.get("linetype") or 0),
            "point_count": len(coords), "length_m": geometry.length,
            "azimuth": _azimuth(coords[0], coords[-1]),
            "geometry": geometry, **nearest,
        })

    # Spatial connected components come first.  A t is one spatial trio, never
    # an arbitrary combination of three lines sharing a host or a distance gate.
    parent = {m["CHFCAC"]: m["CHFCAC"] for m in candidates}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for a, b in combinations(candidates, 2):
        if a["geometry"].distance(b["geometry"]) <= cfg["group_gates"]["max_pair_line_distance_m"]:
            union(a["CHFCAC"], b["CHFCAC"])
    components = {}
    for member in candidates:
        components.setdefault(find(member["CHFCAC"]), []).append(member)
    accepted_groups, rejected_groups = [], []
    for component in components.values():
        if len(component) < 3 or len(component) > 40:
            rejected_groups.append({
                "member_CHFCAC": sorted(m["CHFCAC"] for m in component),
                "reasons": ["spatial_component_size"]})
            continue
        # Enumerate only within one spatial component; each candidate then has
        # to pass every group gate.  Pair selection below is an optimization,
        # not an assertion that all such trios are meaningful.
        for trio in combinations(component, 3):
            features = _feature_from_lines(list(trio))
            reasons = group_reasons(features, cfg)
            record = {**features, "reasons": reasons}
            if reasons:
                rejected_groups.append(record)
            else:
                accepted_groups.append(record)

    accepted_groups.sort(key=lambda g: tuple(g["member_CHFCAC"]))
    for index, group in enumerate(accepted_groups, 1):
        group["component_id"] = f"TFG{index:03d}"

    possible_pairs = []
    for g1, g2 in combinations(accepted_groups, 2):
        reasons = pair_reasons(g1, g2, cfg)
        if not reasons:
            possible_pairs.append((g1, g2))
    by_host = {}
    for pair in possible_pairs:
        host = tuple(pair[0]["host_fault_ids"])
        by_host.setdefault(host, []).append(pair)
    accepted_pairs, ambiguous = [], []
    for host, options in by_host.items():
        options.sort(key=lambda pair: pair_score(*pair))
        # Select only the unique best fingerprint-coherent pair per host.  A
        # tied optimum is genuinely ambiguous and must not be broken by IDs.
        if len(options) > 1 and pair_score(*options[0]) == pair_score(*options[1]):
            ambiguous.append({"host_fault_ids": list(host),
                              "reason": "best_pair_score_tied",
                              "option_count": len(options)})
            continue
        accepted_pairs.append(options[0])
    accepted_pairs.sort(key=lambda pair: (
        min(pair[0]["host_seg_indices"] + pair[1]["host_seg_indices"]),
        pair[0]["component_id"], pair[1]["component_id"]))

    pairs = []
    for index, (g1, g2) in enumerate(accepted_pairs, 1):
        pairs.append({
            "adjudicated_pair_id": f"AFP{index:02d}",
            "host_seg_indices": sorted(set(g1["host_seg_indices"] + g2["host_seg_indices"])),
            "groups": [
                {"component_id": g1["component_id"], "member_CHFCAC": g1["member_CHFCAC"]},
                {"component_id": g2["component_id"], "member_CHFCAC": g2["member_CHFCAC"]},
            ],
            "source": "fingerprint_self_support", "deformationStyle": "ductile",
            "fingerprint": {
                "group_median_length_ratio": max(median(g1["lengths_m"]), median(g2["lengths_m"]))
                    / min(median(g1["lengths_m"]), median(g2["lengths_m"])),
                "host_angle_median_diff_deg": abs(
                    g1["host_angle_median_deg"] - g2["host_angle_median_deg"]),
            },
        })
    return {"note": "fingerprint_self_support", "pairs": pairs,
            "accepted_groups": accepted_groups, "rejected_groups": rejected_groups,
            "ambiguous_pairs": ambiguous}
