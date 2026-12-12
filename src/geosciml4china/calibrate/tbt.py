# -*- coding: utf-8 -*-
"""Ductile t-b-t combinations from adjudicated BB098 three-line pairs.

A ``t`` is one user-accepted group of three approximately equal, approximately
parallel short lines at roughly 45 degrees to its fault.  Two such groups form a
pair.  This module does not re-adjudicate that geological rule; it only tests
whether a unique native BB099 b arrow on the same current fault entity forms a
valid t-b-t.  The result is an independent deformationStyle=ductile evidence
axis, never an a/b faultType vote or a movementSense override.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import pandas as pd
import pyproj
from shapely.geometry import LineString, Point
from shapely.ops import transform, unary_union

from ..sheets import get_sheet
from ..semantics.profile import get_profile
from .auxchain import (_chain_of, directional_chain_metric,
                       outband_long_arm_cap_m)

SIDE_NOISE_M = 20.0
MIN_ARM_M = 200.0


def tbt_verdict(t1_side, t2_side, b_side, t1_arc, b_arc, t2_arc,
                t1_sheet_arm, t2_sheet_arm, fault_length_m,
                b_direction_measure) -> bool:
    """Whether two paired t centers and b form a legal t-b-t."""
    try:
        ts1, ts2, bs = int(t1_side), int(t2_side), int(b_side)
        arcs = [float(t1_arc), float(b_arc), float(t2_arc)]
        sheet = [float(t1_sheet_arm), float(t2_sheet_arm)]
        measure = float(b_direction_measure)
    except (TypeError, ValueError):
        return False
    if not all(math.isfinite(x) for x in arcs + sheet + [measure]):
        return False
    if ts1 != ts2 or bs == ts1:
        return False
    if not min(arcs[0], arcs[2]) < arcs[1] < max(arcs[0], arcs[2]):
        return False
    arc_arms = [abs(arcs[1] - arcs[0]), abs(arcs[2] - arcs[1])]
    cap = outband_long_arm_cap_m(fault_length_m)
    if min(sheet + arc_arms) < MIN_ARM_M or max(sheet + arc_arms) > cap:
        return False
    if measure > 45.0:
        return False
    return True


def _point_chain_info(point_m, chain_m):
    arc = chain_m.project(point_m)
    foot = chain_m.interpolate(arc)
    p1 = chain_m.interpolate(max(0.0, arc - 1.0))
    p2 = chain_m.interpolate(min(chain_m.length, arc + 1.0))
    tx, ty = p2.x - p1.x, p2.y - p1.y
    cross = tx * (point_m.y - foot.y) - ty * (point_m.x - foot.x)
    perp = math.hypot(point_m.x - foot.x, point_m.y - foot.y)
    side = None if perp < SIDE_NOISE_M else (1 if cross > 0 else -1)
    return arc, side, perp


def eligible_b_candidates(aux, fault_id: str, used_b):
    """Return unique-support, unused native b rows with string-safe role matching."""
    return aux[(aux["fault_id"] == fault_id)
               & (aux["sub_no"].astype(str) == "1894")
               & (aux["glyph_identity"] == "consistent")
               & (aux["direction_status"] == "unique_support")
               & (~aux["aux_idx"].isin(used_b))]


def calibrate_ductile_tbt(sheet_key: str, out_dir=None) -> dict:
    sh = get_sheet(sheet_key)
    root = Path(out_dir) if out_dir else sh.root
    root.mkdir(parents=True, exist_ok=True)
    out_path = root / f"_fault_tbt_{sheet_key}.csv"
    rejected_path = root / f"_fault_tbt_rejected_{sheet_key}.csv"
    registry_path = sh.root / "data" / f"ductile_pairs_{sheet_key}.json"
    ablate = {x.strip() for x in __import__("os").environ.get("G4C_ABLATE", "").split(",")
              if x.strip()}
    use_registry = registry_path.exists() and "ductile_registry" not in ablate
    discovery_path = root / f"_t_fingerprint_{sheet_key}.json"
    if use_registry:
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
        if discovery_path.exists():
            discovery_path.unlink()  # 人工裁定优先，不混用自动候选
    else:
        from .tfp import discover_t_pairs
        discovery = discover_t_pairs(
            sh.root, entities_csv=get_profile(sheet_key).entities_csv)
        discovery_path.write_text(json.dumps(discovery, ensure_ascii=False, indent=2,
                                             default=str), encoding="utf-8")
        registry = {"sheet": sheet_key, "pairs": discovery["pairs"]}
        if not discovery["pairs"]:
            for path in (out_path, rejected_path):
                if path.exists():
                    path.unlink()
            print(f"无可用t对（注册表或几何指纹）——t-b-t通道休眠")
            return {"pairs": 0, "tbt": 0, "rejected": 0,
                    "note": discovery.get("note", "no_pair")}
    if registry.get("sheet") != sheet_key:
        raise ValueError(f"t-b-t registry sheet mismatch: {registry_path}")
    faults = json.loads((sh.root / "geojson/L0/LDZOFBA003.WL.geojson").read_text(
        encoding="utf-8-sig"))["features"]
    bb098 = json.loads((sh.root / "geojson/L0/LDZOFBB098.WL.geojson").read_text(
        encoding="utf-8-sig"))["features"]
    bb099 = json.loads((sh.root / "geojson/L0/LDZOFBB099.WT.geojson").read_text(
        encoding="utf-8-sig"))["features"]
    entities = pd.read_csv(
        sh.root / (get_profile(sheet_key).entities_csv or "fault_entities.csv"),
        dtype=str).fillna("")
    aux = pd.read_csv(sh.root / f"fault_aux_{sheet_key}.csv", dtype=str).fillna("")
    triplet_path = sh.root / f"_fault_triplets_{sheet_key}.csv"
    used_b = set()
    if triplet_path.exists():
        used_b = set(pd.read_csv(triplet_path, dtype=str)["a1894"].astype(str))

    lat0 = float(get_profile(sheet_key).center_lat_hint)
    lon_m = 111320.0 * math.cos(math.radians(lat0))
    lat_m = 111320.0
    all_lons = [c[0] for f in faults for c in f["geometry"]["coordinates"]]
    lon0 = sum(all_lons) / len(all_lons)
    epsg = 32600 + int((lon0 + 180) / 6) + 1
    to_utm = pyproj.Transformer.from_crs(4326, epsg, always_xy=True).transform
    from_utm = pyproj.Transformer.from_crs(epsg, 4326, always_xy=True).transform
    by_chfcac = {str(f["properties"].get("CHFCAC") or "").zfill(6): f for f in bb098}

    def group_center(member_ids):
        geometries = []
        for member in member_ids:
            feature = by_chfcac[str(member).zfill(6)]
            coords = [to_utm(x, y) for x, y in feature["geometry"]["coordinates"]]
            geometries.append(LineString(coords))
        center = unary_union(geometries).centroid
        return Point(*from_utm(center.x, center.y))

    rows, rejected = [], []
    for pair in registry.get("pairs", []):
        pair_id = str(pair["adjudicated_pair_id"])
        host_segs = sorted({int(x) for x in pair["host_seg_indices"]})
        entity_rows = entities[entities["seg_idx"] == str(host_segs[0])]
        if len(entity_rows) != 1 or len(pair.get("groups", [])) != 2:
            rejected.append({"pair_id": pair_id, "reason": "host_or_pair_registry_invalid"})
            continue
        fault_id = str(entity_rows.iloc[0]["fault_id"])
        chain = _chain_of([LineString(faults[i]["geometry"]["coordinates"])
                           for i in host_segs], host_segs)
        chain_m = transform(lambda x, y, z=None: (x * lon_m, y * lat_m), chain)
        centers = [group_center(g["member_CHFCAC"]) for g in pair["groups"]]
        candidates = eligible_b_candidates(aux, fault_id, used_b)
        if len(candidates) != 1:
            rejected.append({"pair_id": pair_id, "host_fault_id": fault_id,
                             "reason": f"b_candidate_count={len(candidates)}"})
            continue
        b = candidates.iloc[0]
        b_idx = int(b["aux_idx"])
        b_native = bb099[b_idx]
        b_xy = b_native["geometry"]["coordinates"]
        b_point_m = Point(b_xy[0] * lon_m, b_xy[1] * lat_m)
        b_arc, b_side, b_perp = _point_chain_info(b_point_m, chain_m)
        b_measure = directional_chain_metric(
            1894, b["dip_az"], b_point_m, chain_m)[0]
        infos = []
        for group, center in zip(pair["groups"], centers):
            point_m = Point(center.x * lon_m, center.y * lat_m)
            arc, side, perp = _point_chain_info(point_m, chain_m)
            infos.append({"component_id": group["component_id"],
                          "member_CHFCAC": group["member_CHFCAC"],
                          "center": center, "arc": arc, "side": side,
                          "distance_to_host_m": perp,
                          "sheet_arm_m": point_m.distance(b_point_m)})
        infos.sort(key=lambda x: x["arc"])
        cap = outband_long_arm_cap_m(chain_m.length)
        legal = tbt_verdict(
            infos[0]["side"], infos[1]["side"], b_side,
            infos[0]["arc"], b_arc, infos[1]["arc"],
            infos[0]["sheet_arm_m"], infos[1]["sheet_arm_m"],
            chain_m.length, b_measure)
        if not legal:
            rejected.append({
                "pair_id": pair_id, "host_fault_id": fault_id, "b_aux_idx": b_idx,
                "reason": "t_side/b_center/arm_cap/direction/occupancy constraint failed",
                "t_sides": f"{infos[0]['side']}/{infos[1]['side']}", "b_side": b_side,
                "b_arc_m": round(b_arc, 3), "cap_m": round(cap, 1)})
            continue
        row = {
            "tbt_id": f"TBT{len(rows) + 1:02d}",
            "pair_id": pair_id, "host_fault_id": fault_id,
            "host_seg_indices": "/".join(str(x) for x in sorted({*host_segs, int(b["seg_idx"])})),
            "form": "t-b-t", "deformationStyle": "ductile",
            "source": "self_support",
            "pair_source": pair.get("source", "human_ruling"),
            "group_ids": "/".join(x["component_id"] for x in infos),
            "member_CHFCAC": " | ".join("/".join(x["member_CHFCAC"]) for x in infos),
            "b_aux_idx": b_idx,
            "b_CHFCAC": str(b_native["properties"]["CHFCAC"]).zfill(6),
            "b_dip": b["dip"], "b_dip_az": b["dip_az"],
            "t_sides": f"{infos[0]['side']}/{infos[1]['side']}", "b_side": b_side,
            "b_arc_m": round(b_arc, 3),
            "t1_arc_m": round(infos[0]["arc"], 3),
            "t2_arc_m": round(infos[1]["arc"], 3),
            "t1_b_sheet_m": round(infos[0]["sheet_arm_m"], 3),
            "t2_b_sheet_m": round(infos[1]["sheet_arm_m"], 3),
            "t1_b_arc_m": round(abs(b_arc - infos[0]["arc"]), 3),
            "t2_b_arc_m": round(abs(infos[1]["arc"] - b_arc), 3),
            "cap_m": round(cap, 1),
            "t1_host_distance_m": round(infos[0]["distance_to_host_m"], 3),
            "t2_host_distance_m": round(infos[1]["distance_to_host_m"], 3),
            "b_direction_measure_deg": round(b_measure, 3) if b_measure is not None else "",
            "direction_check": "通过", "b_between": True,
            "faultType_overwritten": False, "movementSense_overwritten": False,
            "native_modified": False,
        }
        rows.append(row)
        print(f"t-b-t {pair_id}: {row['group_ids']}＋b{b_idx} → {fault_id} "
              f"(deformationStyle=ductile)")

    if rows:
        pd.DataFrame(rows).to_csv(out_path, index=False, encoding="utf-8-sig")
    elif out_path.exists():
        out_path.unlink()
    if rejected:
        pd.DataFrame(rejected).to_csv(rejected_path, index=False, encoding="utf-8-sig")
    elif rejected_path.exists():
        rejected_path.unlink()
    print(f"t-b-t组合: {len(rows)}；拒绝: {len(rejected)}")
    return {"pairs": len(registry.get("pairs", [])), "tbt": len(rows),
            "rejected": len(rejected), "path": str(out_path) if rows else ""}


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(prog="g4c ductile-tbt")
    parser.add_argument("--sheet", required=True)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()
    print(calibrate_ductile_tbt(args.sheet, out_dir=args.out))
