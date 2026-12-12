# -*- coding: utf-8 -*-
"""断层辅助点实体链判别（geosciml4china.calibrate 第 1.5 域，2026-09-29 泛化优化）。

**总纲（2026-10-11 用户裁定）**：准确性优先——可以保留疑问，不能冒进错误
解析。本域一切判别遵循：证据不足/角色歧义/证据冲突/oracle 缺省 → 降级
疑问态（存疑/无法解析）并登记，疑问的解除只有补证据或用户裁定两路。

**实体基础原则（用户裁定）**：辅助点归属判别建立在断层实体基础上——b/a 归属、
弧长、三联体均以实体链（而非单段）为上下文：跨段三元组恢复成组、fault_id 取
实体号（F%03d）、实体级 aux 汇总随之可写回。

**距离成员资格原则（2026-10-11 用户裁定）**：断层辅助点/性质点的识别是解析
断层性质的关键——辅助点/性质点**必须位于断层一定距离范围内**；分布过于离
散偏离断层的点**不应归为断层辅助点/性质点**。落地：编图噪声距离闸——距归
属断层链 >500m（钩线带顶=国标样式最大合法测量距离）者无测量角色，归编图
错误项（editing_noise）出池并记入置信度文件；符号码排除册（码级裁定，如
L45C003004-1630 飞来峰/构造窗位置标记案）与之互补。

判别链（全部裁定在案）：
  · b/a 归属：实体链折线上最近点（米制）→ 弧长 s、垂直距、侧别（<20m 噪声→None）
  · 距离带：逐类（1894/1281）中位带（下限统一 -20%；上限 a(1281)+75%/
    b(1894)+40%，2026-09-30 系列裁定——a1739/a1742/b1745 三案）
  · 注释配对：注释依附 b、1:1、≤2km（共享库 pair_dip_annotations；本幅无倾角
    注释类别→跳过，倾角留空——不继承 GZECE，用户裁定）
  · 三联体：链弧长上 b 上下游最近 a（臂长≤4km）→ 判别序：带外→存疑 /
    a-b<200m→存疑 / 侧别 None→存疑 / 1281 异侧→存疑 / 同侧=正、异侧=逆
  · 断层产状测量点组合标识所属断层运动性质（2026-11-21 用户裁定）：
    a-b/a-b-a经身份、归属、配对和方向闸后，b与a同侧=正断层、异侧=逆断层；
    未组合的孤立a/b不伪造正逆运动语义。
  · GZEEB 互验（05/07→逆期望）：互证/冲突如实登记；存疑入审查册——零自动改码
  · 孤立的 a 无意义（不成组不入运动语义）

CLI: python -m geosciml4china.calibrate.auxchain --sheet <key> [--out DIR]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from collections import Counter
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import LineString, MultiLineString, Point
from shapely.ops import nearest_points as _np_pts
from shapely.ops import substring as _substring
from shapely.ops import transform as _st, unary_union

# pymapgis 完整地质栈导入守卫（2026-10-04 CI 泛化：PyPI mapgis2shp 仅含
# 极简读取器——rendering/semantics 子包未发布；缺席时绑定 None 使模块
# import 安全，执行路径首用自然报错；完整栈在场行为不变）
try:
    from geosciml4china.render.aux_logic import (chain_arc_position,
                                              identify_strike_slip_hooks,
                                              pair_dip_annotations)
    from geosciml4china.semantics.profile import get_profile
except ModuleNotFoundError:  # PyPI-minimal 环境
    chain_arc_position = identify_strike_slip_hooks = None
    pair_dip_annotations = get_profile = None

from ..sheets import get_sheet
from .aux_segments import assign_triplet_segments
from .auxconv import CONVENTIONS as _AUX_CONV, earn_aux_codes
from .glyphcls import canonical_glyph_identity, hook_shape_gate
from .registry import load_gzeeb_semantics, reverse_codes
from ..semantics.dip import parse_fault_dip_annotation

SIDE_NOISE_M = 20.0      # 侧别噪声阈值（点垂直距<20m 侧别不可判）
MIN_AB_M = 200.0         # a-b 最小间距（符号重叠级）
BAND_FRAC = 0.2          # （保留名）b(1894) 带下限基准
B_BAND_LO_FRAC = 0.61    # b(1894) 带下限（2026-09-30 用户裁定，b1722 案）：
                         # 初始 -60%（失真中位口径）；发现 A 度量归真后中位数
                         # 225.5→276.2，b1722（109.4m）被顶出 1.1m——同日裁定
                         # 「b1722 不能出带」兑现为 -61%（107.7m，真值口径）
A_BAND_LO_FRAC = 0.40    # a(1281) 带下限 -40%（2026-10-13 用户裁定，
                         # K46C001003-a1747 案：71.5m 贴线 tick 合法——
                         # 「1747应参与组合，下调带下限使得其入带」；
                         # 旧值 -35%（2026-09-30 a1849 案 62.5m）下调后
                         # 库尔干 59 组三联体逐字节回归验证在案）
B_BAND_HI_FRAC = 0.4     # b(1894) 带上限 +40%（2026-09-30 用户裁定，b1745 案：
                         # 夹缝点——F052 80.3m 太近带外、F129 291.3m 擦边带外；
                         # 取 +40%（315.7m）兼容发现 A 修复后真值 305.3m 双口径同带籍）
A_BAND_HI_FRAC = 0.75    # a(1281) 带上限（下限维持 -20%）：
                         # 2026-09-30 +50%（a1739 案：唯一非孤儿链带外 a 合法化）→
                         # 2026-09-30 +75%（a1742 案：跨段三元组成员 153.2m 合法化；
                         # 选 +75% 非最小拟合 +60%——兼容发现 A 度量修复后真值
                         # 167.9m，两种口径同带籍）
B_SECOND_HI_FRAC = 0.5   # 二次判别带 b(1894) 上限（2026-09-30 用户裁定，
                         # b1714 案）：孤立 b（本链带外超上限、非孤儿、臂内有
                         # 带内 a）允许二次判别——上限上调至 (1+本值)×中位；
                         # 下限不动、孤儿闸（>2×中位）不动；a 伙伴仍须首判带内
ARM_MAX_M = 4000.0       # 三联体臂长上限
PAIR_MAX_M = 2000.0      # 注释配对硬约束
EXPECT_REVERSE = {}   # GZEEB 逆断层期望码——注册表驱动（2026-10-01 泛化）：
                     # 语义∈{逆断层,推覆体边界}的码，装载期自注册表推导；
                     # 2026-10-02 泛化审计：按 sheet key 缓存（原全局单值
                     # 同进程先后跑两幅会串码）


def _band_limits(sub_no: str, med: float) -> tuple[float, float]:
    """逐类距离带（2026-09-30 非对称带系列裁定）：a(1281)=下限
    (1−A_BAND_LO_FRAC)/上限 (1+A_BAND_HI_FRAC)；b(1894)=±BAND_FRAC 下限/
    (1+B_BAND_HI_FRAC) 上限。"""
    if str(sub_no) == "1281":
        return (med * (1 - A_BAND_LO_FRAC), med * (1 + A_BAND_HI_FRAC))
    return (med * (1 - B_BAND_LO_FRAC), med * (1 + B_BAND_HI_FRAC))


def unoriented_angle_diff(a: float, b: float) -> float:
    """Smallest angle between two unoriented axes, in [0, 90] degrees."""
    d = abs((float(a) - float(b)) % 180.0)
    return min(d, 180.0 - d)


def tick_angle_status(angle: float | None) -> str:
    """Double-tick/fault relation: 70°以下复核，45°以下明显近平行异常。"""
    if angle is None:
        return "not_evaluated"
    if angle < 45.0:
        return "near_parallel_conflict"
    if angle < 70.0:
        return "high_angle_review"
    if angle < 85.0:
        return "high_angle"
    return "perpendicular"


def directional_chain_metric(symbol_no, dip_az, point_m, chain_m):
    """Return (directional_measure, strong_support) for an a/b candidate chain.

    1894 uses ray≈dip with <=45° as strong support; 1281 uses a high-angle
    tick/fault relation >=70°.  These measures disambiguate or constrain
    attribution; they never create geological semantics by themselves.
    """
    if chain_m is None or chain_m.is_empty or point_m is None:
        return None, False
    sn = int(symbol_no)
    if sn not in (1894, 1281):
        return None, False
    foot = chain_m.interpolate(chain_m.project(point_m))
    d = chain_m.project(point_m)
    if sn == 1894:
        dx, dy = point_m.x - foot.x, point_m.y - foot.y
        if math.hypot(dx, dy) <= 1e-9:
            return None, False
        ray = math.degrees(math.atan2(dx, dy)) % 360.0
        residual = min(abs(ray - float(dip_az)),
                       360.0 - abs(ray - float(dip_az)))
        return residual, direction_member_supported(sn, residual)
    p_a = chain_m.interpolate(max(0.0, d - 10.0))
    p_b = chain_m.interpolate(min(chain_m.length, d + 10.0))
    if math.hypot(p_b.x - p_a.x, p_b.y - p_a.y) <= 1e-9:
        return None, False
    tangent = math.degrees(math.atan2(p_b.x - p_a.x, p_b.y - p_a.y))
    angle = unoriented_angle_diff(float(dip_az), tangent)
    return angle, direction_member_supported(sn, angle)


def direction_status_from_candidates(distance_n: int, strong_fids,
                                     current_fid: str) -> str:
    """Classify directional support without changing distance-based ambiguity."""
    strong_fids = list(strong_fids)
    if distance_n == 0:
        return "not_evaluated"
    if not strong_fids:
        return "unsupported"
    if len(strong_fids) > 1:
        return "ambiguous"
    return ("unique_support" if strong_fids[0] == current_fid
            else "unique_elsewhere_review")


def triplet_strength_note(existing: str, member_statuses) -> str:
    """Append explicit weak-member provenance before a triplet is emitted."""
    statuses = {str(x or "") for x in member_statuses}
    text = str(existing or "")
    if "unsupported" in statuses and "unsupported降信" not in text:
        text += "；成员方向unsupported降信"
    if "ambiguous" in statuses and "歧义降信" not in text \
            and "ambiguous降信" not in text:
        text += "；成员方向ambiguous降信"
    return text.lstrip("；")


def apply_triplet_direction_gate(trip_rows, direction_metric_map,
                                 direction_status_by_aux, review, *, stage=""):
    """Apply the same hard direction guard to every emitted combination path.

    The final pass is intentionally repeated after late spatial/adjudicated
    fallbacks.  Strength notes are idempotent; a previously checked row is still
    rechecked rather than trusted merely because it carries ``direction_check``.
    """
    valid = []
    for trip in trip_rows:
        bad_direction = []
        membership = [(int(trip["a1894"]), 1894)]
        membership += [(int(x), 1281)
                       for x in str(trip["a1281"]).split("/") if x]
        for member_id, symbol_no in membership:
            measure = direction_metric_map.get(member_id, {}).get(trip["fault_id"])
            if direction_member_violation(symbol_no, measure):
                bad_direction.append((member_id, measure))
        if bad_direction:
            prefix = f"{stage}：" if stage else ""
            review.append({
                "aux_idx": int(trip["a1894"]), "sub_no": 1894,
                "note": f"{prefix}方向末端闸禁止组合：{bad_direction}；"
                        "反侧箭头/近平行双短线不构成地质语义"})
            continue
        trip["direction_check"] = "通过"
        trip["gzeeb_check"] = triplet_strength_note(
            trip.get("gzeeb_check", ""),
            [direction_status_by_aux.get(member_id, "")
             for member_id, _ in membership])
        valid.append(trip)
    return valid


def hook_head_movement_sense(hook_head_azimuth, fault_strike, host_side) -> str:
    """Left/right slip from a hook head and the block on which it sits.

    2026-11-21 user ruling: the hook head points in the movement direction of
    its own block.  ``host_side`` is +1 for the left side of the directed fault
    chain and -1 for the right side.  A head with no along-fault component is
    an explicit non-result, never an arbitrary left/right decision.
    """
    try:
        head = float(hook_head_azimuth)
        strike = float(fault_strike)
        side = int(host_side)
    except (TypeError, ValueError, OverflowError):
        return ""
    if side not in (-1, 1) or not all(np.isfinite(v) for v in (head, strike)):
        return ""
    along = math.cos(math.radians(head - strike))
    if abs(along) <= 1e-9:
        return ""
    movement = 1 if along > 0 else -1
    return "左行" if movement == -side else "右行"


def direction_member_violation(symbol_no, measure) -> bool:
    """Final hard guard for any a-b/a-b-a production path."""
    if measure is None:
        return False  # unknown is not fabricated into a conflict
    sn = int(symbol_no)
    return (sn == 1894 and measure > 90.0) or (sn == 1281 and measure < 45.0)


def direction_member_supported(symbol_no, measure) -> bool:
    """Strong directional support used to rank otherwise legal candidates."""
    if measure is None:
        return False
    sn = int(symbol_no)
    return (sn == 1894 and measure <= 45.0) or (sn == 1281 and measure >= 70.0)


def structural_candidate_rank(form, direction_support_n, span_m, distance_m):
    """Lexicographic, ID-independent rank for legal attribution candidates.

    Complete opposite-arm a-b-a structure first, then the number of members
    with strong direction support, then compact span and point-chain distance.
    Entity IDs and dictionary/iteration order are deliberately excluded.
    """
    return (2 if str(form) == "a-b-a" else 1, int(direction_support_n),
            -float(span_m), -float(distance_m))


def select_structural_candidate(candidates):
    """Return (best, tied); an exactly tied best rank remains ambiguous."""
    if not candidates:
        return None, []
    ranked = [(structural_candidate_rank(
        c["form"], c["direction_support_n"], c["span_m"], c["distance_m"]), c)
              for c in candidates]
    best_rank = max(rank for rank, _ in ranked)
    tied = [c for rank, c in ranked if rank == best_rank]
    return (None, tied) if len(tied) > 1 else (tied[0], [])


def lower_band_completion_ok(*, existing_side, candidate_side,
                             existing_arc, candidate_arc, b_arc,
                             distance_m, lower_bound_m,
                             tick_fault_angle_deg) -> bool:
    """Whether an out-of-band a has enough structure for lower-band review.

    This waives only the empirical lower distance limit.  The candidate must
    complete a unique a-b-a structure: same wall side as the existing a, the
    opposite arc side of b, and a high-angle tick/fault relation.  It never
    waives the upper limit, side legality, orphan/identity gates, or direction
    conflicts.  Final geological acceptance remains subject to adjudication.
    """
    numeric = (existing_arc, candidate_arc, b_arc, distance_m,
               lower_bound_m, tick_fault_angle_deg)
    try:
        if not all(np.isfinite(float(x)) for x in numeric):
            return False
    except (TypeError, ValueError):
        return False
    if existing_side is None or candidate_side is None \
            or pd.isna(existing_side) or pd.isna(candidate_side):
        return False
    if int(existing_side) != int(candidate_side):
        return False
    if not 0.0 <= float(distance_m) < float(lower_bound_m):
        return False
    if float(tick_fault_angle_deg) < 70.0:
        return False
    return ((float(candidate_arc) < float(b_arc))
            != (float(existing_arc) < float(b_arc)))


def write_excluded_aux_ledger(outdir, sheet_key: str, aux_cat, code_reg: dict,
                              excluded: set[str]):
    """Preserve every code-level exclusion as native-source audit evidence.

    Exclusion is a semantic-routing decision, not deletion from the MapGIS WT.
    Only an explicit ``confirmed_cartographic_error`` status is a confirmed
    source defect; other excluded roles remain ordinary adjudicated routing.
    """
    columns = ["aux_idx", "sub_no", "source_feature_id", "source_file",
               "longitude", "latitude", "role", "class", "status", "reason",
               "provisional", "original_value_preserved"]
    rows = []
    selected = aux_cat[aux_cat["symbol_no"].astype(str).isin(excluded)]
    for _, row in selected.iterrows():
        code = str(row["symbol_no"])
        entry = code_reg.get(code) or {}
        point = row.geometry
        rows.append({
            "aux_idx": int(row["_src_id"]), "sub_no": code,
            "source_feature_id": str(row.get("FEATUREID") or ""),
            "source_file": str(row.get("_src_file") or ""),
            "longitude": float(point.x) if point is not None else None,
            "latitude": float(point.y) if point is not None else None,
            "role": str(entry.get("role") or ""),
            "class": str(entry.get("class") or ""),
            "status": str(entry.get("status") or ""),
            "reason": str(entry.get("reason") or entry.get("semantics") or ""),
            "provisional": bool(entry.get("provisional", False)),
            "original_value_preserved": True,
        })
    frame = pd.DataFrame(rows, columns=columns)
    frame.to_csv(Path(outdir) / f"_fault_aux_excluded_{sheet_key}.csv",
                 index=False, encoding="utf-8-sig")
    return frame


def point_exclusion_entries(points: dict) -> dict:
    """Select only point-level non-attitude rulings, never seg/pair locks."""
    return {str(idx): entry for idx, entry in (points or {}).items()
            if isinstance(entry, dict)
            and str(entry.get("role") or "") in ("exclude", "other_geologic")}


SPATIAL_FB_LONG_ARM_MAX_M = 20000.0


def outband_long_arm_cap_m(fault_length_m: float) -> float:
    """Bounded adaptive cap for each arm of a same-entity a-b-a fallback."""
    try:
        length = float(fault_length_m)
    except (TypeError, ValueError):
        return 8000.0
    if not math.isfinite(length) or length <= 0:
        return 8000.0
    return min(max(8000.0, 0.5 * length), SPATIAL_FB_LONG_ARM_MAX_M)


def is_long_arm_ab_a_candidate(span_m: float, member_arcs, member_segs,
                               fault_length_m: float) -> bool:
    """Require a-b-a, same fault entity and b between a along the chain.

    The cap applies to each a-b arm, not to the full a-a span.  Segment scope is
    assigned later from the members' arc interval, so a single fault entity may
    legitimately span multiple native segments.
    """
    try:
        span = float(span_m)
        arcs = [float(x) for x in member_arcs]
        segs = {int(x) for x in member_segs}
    except (TypeError, ValueError):
        return False
    if span <= 8000.0 or len(arcs) != 3 or not segs:
        return False
    a1, b, a2 = arcs
    if not min(a1, a2) <= b <= max(a1, a2):
        return False
    return span <= outband_long_arm_cap_m(fault_length_m)


def second_pass_long_arm_verdict(
        a_sides, b_side, member_arcs, sheet_arms, fault_length_m,
        a_direction_measures, b_direction_measure,
        base_arm_m: float = ARM_MAX_M) -> str:
    """Qualified b-out second-pass a-b-a with two bounded long arms.

    This channel is available only when the ordinary 4 km second pass has no
    partner.  Both a members must be in-band (enforced by the caller), share one
    side, and have unique nearest up/down positions (also caller-enforced).
    Here b must lie strictly between them, both sheet and arc arms must respect
    the entity-adaptive cap, the geometry must be non-degenerate, and all three
    direction measures must carry strong support.  The result is deliberately
    marked weak by the caller; an existing shorter a-b is never replaced.
    """
    try:
        sides = [int(float(x)) for x in a_sides]
        sb = int(float(b_side))
        arcs = [float(x) for x in member_arcs]
        sheet = [float(x) for x in sheet_arms]
        measures = [float(x) for x in a_direction_measures]
        bm = float(b_direction_measure)
    except (TypeError, ValueError):
        return ""
    if len(sides) != 2 or len(arcs) != 3 or len(sheet) != 2 or len(measures) != 2:
        return ""
    if sides[0] != sides[1] or not all(math.isfinite(x) for x in arcs + sheet + measures + [bm]):
        return ""
    a1, b, a2 = arcs
    if not min(a1, a2) < b < max(a1, a2):
        return ""
    arc_arms = [abs(a1 - b), abs(a2 - b)]
    cap = outband_long_arm_cap_m(fault_length_m)
    if min(sheet) < MIN_AB_M or max(sheet) > cap or max(arc_arms) > cap:
        return ""
    if max(sheet + arc_arms) <= base_arm_m:
        return ""
    if any(not direction_member_supported(1281, x) for x in measures) \
            or not direction_member_supported(1894, bm):
        return ""
    return "正断层产状点" if sb in sides else "逆断层产状点"


def resolve_long_arm_sides(pair_results, native_a_sides, native_b_side):
    """Resolve two a-b side pairs, with a narrowly scoped local-gap fallback.

    Only a pair whose own failure is a >500 m gap between two native segments
    of the same fault entity may reuse the members' existing native sides.
    Valid pairs keep their independently derived sides.  Missing/invalid sides,
    conflicting b sides and all other failure modes remain unresolved.
    """
    try:
        if len(pair_results) != 2 or len(native_a_sides) != 2:
            return None
    except TypeError:
        return None
    resolved_a = []
    resolved_b = []
    gap_fallback = False
    for index, result in enumerate(pair_results):
        try:
            side_a, side_b, note = result
        except (TypeError, ValueError):
            return None
        if side_a is None or side_b is None:
            reason = str(note or "")
            if ("两段局部无连接" not in reason
                    or any(x in reason for x in ("两法冲突", "退化", "跨实体"))):
                return None
            try:
                side_a = int(float(native_a_sides[index]))
                side_b = int(float(native_b_side))
            except (TypeError, ValueError):
                return None
            gap_fallback = True
        else:
            try:
                side_a = int(float(side_a))
                side_b = int(float(side_b))
            except (TypeError, ValueError):
                return None
        if side_a not in (-1, 1) or side_b not in (-1, 1):
            return None
        resolved_a.append(side_a)
        resolved_b.append(side_b)
    if len(set(resolved_b)) != 1:
        return None
    return resolved_a, resolved_b[0], gap_fallback


def inband_ab_augmentation_verdict(existing_a_side, candidate_a_side, b_side,
                                   existing_a_arc, candidate_a_arc, b_arc,
                                   existing_arm_m, candidate_arm_m,
                                   arm_cap_m=8000.0) -> str:
    """Return the a-b-a verdict for an in-band augmentation of a strong a-b.

    Both a members must be on the same wall side, b must lie strictly between
    their chain arc positions, and both Euclidean a-b arms must be within cap.
    The full a-a span is audit evidence, not a rejection threshold.
    """
    try:
        existing_side = int(float(existing_a_side))
        candidate_side = int(float(candidate_a_side))
        other_side = int(float(b_side))
        arcs = [float(existing_a_arc), float(candidate_a_arc), float(b_arc)]
        arms = [float(existing_arm_m), float(candidate_arm_m)]
        cap = float(arm_cap_m)
    except (TypeError, ValueError):
        return ""
    if (existing_side not in (-1, 1) or candidate_side not in (-1, 1)
            or other_side not in (-1, 1) or existing_side != candidate_side):
        return ""
    if not all(math.isfinite(x) for x in [*arcs, *arms, cap]) or cap <= 0:
        return ""
    if not min(arcs[0], arcs[1]) < arcs[2] < max(arcs[0], arcs[1]):
        return ""
    if any(arm <= 0.0 or arm > cap for arm in arms):
        return ""
    return "正断层产状点" if candidate_side == other_side else "逆断层产状点"


def lower_band_extended_augmentation_verdict(
        existing_a_side, candidate_a_side, b_side,
        existing_a_arc, candidate_a_arc, b_arc,
        existing_arm_m, candidate_arm_m,
        existing_arc_arm_m, candidate_arc_arm_m,
        distance_m, lower_bound_m, tick_fault_angle_deg,
        arm_cap_m=8000.0) -> str:
    """Verdict for a unique lower-band isolated-a extended-arm augmentation.

    This combines, but does not independently loosen, the existing lower-band
    structural predicate and the strong a-b-a geometry guards.  Both metric and
    chain-arc arms must be within cap; only the empirical lower distance band
    is waived.  Candidate uniqueness is enforced by the caller across hosts.
    """
    verdict = inband_ab_augmentation_verdict(
        existing_a_side, candidate_a_side, b_side,
        existing_a_arc, candidate_a_arc, b_arc,
        existing_arm_m, candidate_arm_m, arm_cap_m)
    if not verdict:
        return ""
    try:
        arc_arms = [float(existing_arc_arm_m), float(candidate_arc_arm_m)]
        cap = float(arm_cap_m)
    except (TypeError, ValueError):
        return ""
    if (not all(math.isfinite(x) for x in [*arc_arms, cap]) or cap <= 0
            or any(x <= 0 or x > cap for x in arc_arms)
            or min(float(existing_arm_m), float(candidate_arm_m)) < MIN_AB_M):
        return ""
    if not lower_band_completion_ok(
            existing_side=existing_a_side, candidate_side=candidate_a_side,
            existing_arc=existing_a_arc, candidate_arc=candidate_a_arc, b_arc=b_arc,
            distance_m=distance_m, lower_bound_m=lower_bound_m,
            tick_fault_angle_deg=tick_fault_angle_deg):
        return ""
    return verdict


def weak_long_arm_augmentation_verdict(
        existing_a_side, candidate_a_side, b_side,
        existing_a_arc, candidate_a_arc, b_arc,
        existing_arm_m, candidate_arm_m,
        existing_arc_arm_m, candidate_arc_arm_m,
        fault_length_m, candidate_tick_angle_deg,
        short_arm_cap_m=8000.0) -> str:
    """Verdict for a unique weak short a-b plus one isolated long-arm a.

    The existing arm must remain within the short-arm cap; only the candidate
    uses the entity-adaptive long-arm cap.  Strength remains weak in the caller.
    Both chain-arc arms are capped and both metric arms must be non-degenerate.
    """
    try:
        short_cap = float(short_arm_cap_m)
        candidate_angle = float(candidate_tick_angle_deg)
    except (TypeError, ValueError):
        return ""
    long_cap = outband_long_arm_cap_m(fault_length_m)
    if (not math.isfinite(candidate_angle) or candidate_angle < 70.0
            or not math.isfinite(short_cap) or short_cap <= 0):
        return ""
    try:
        arc_arms = [float(existing_arc_arm_m), float(candidate_arc_arm_m)]
        if (float(existing_arm_m) <= 0 or float(existing_arm_m) > short_cap
                or float(candidate_arm_m) <= short_cap
                or min(float(existing_arm_m), float(candidate_arm_m)) < MIN_AB_M
                or not all(math.isfinite(x) and 0 < x <= long_cap for x in arc_arms)):
            return ""
    except (TypeError, ValueError):
        return ""
    return inband_ab_augmentation_verdict(
        existing_a_side, candidate_a_side, b_side,
        existing_a_arc, candidate_a_arc, b_arc,
        existing_arm_m, candidate_arm_m, long_cap)


def max_pair_span_m(points) -> float:
    """Maximum pairwise distance for points already in a metric CRS."""
    pts = list(points)
    return max((pa.distance(pb) for i, pa in enumerate(pts)
                for pb in pts[i + 1:]), default=0.0)


def pair_override_aux_ids(entry: dict) -> list[int]:
    """Return one or two a-member ids from an adjudicated a-b/a-b-a entry."""
    raw = (entry or {}).get("a")
    values = raw if isinstance(raw, (list, tuple)) else [raw]
    ids = [int(x) for x in values]
    if len(ids) not in (1, 2):
        raise ValueError(f"Adjudicated pair accepts one or two a members: {ids}")
    return ids


def pair_override_member_ids(entry: dict) -> set[int]:
    """All a/b members whose automatic reassignment/exclusion is ruled out."""
    return {*pair_override_aux_ids(entry), int((entry or {})["b"])}


def write_point_excluded_aux_ledger(outdir, sheet_key: str, aux_cat, points: dict):
    """Append/replace point-level non-attitude exclusions in the shared ledger."""
    out_path = Path(outdir) / f"_fault_aux_excluded_{sheet_key}.csv"
    columns = ["aux_idx", "sub_no", "source_feature_id", "source_file",
               "longitude", "latitude", "role", "class", "status", "reason",
               "provisional", "original_value_preserved", "exclusion_scope"]
    if out_path.exists():
        existing = pd.read_csv(out_path, dtype=str).fillna("")
        if "exclusion_scope" not in existing:
            existing["exclusion_scope"] = "code"
        existing = existing[existing["exclusion_scope"] != "point"]
    else:
        existing = pd.DataFrame(columns=columns)
    rows = []
    selected = aux_cat[aux_cat["_src_id"].astype(str).isin(set(points))]
    for _, row in selected.iterrows():
        idx = int(row["_src_id"])
        entry = points[str(idx)]
        point = row.geometry
        rows.append({
            "aux_idx": idx, "sub_no": str(row["symbol_no"]),
            "source_feature_id": str(row.get("FEATUREID") or ""),
            "source_file": str(row.get("_src_file") or ""),
            "longitude": float(point.x) if point is not None else None,
            "latitude": float(point.y) if point is not None else None,
            "role": str(entry.get("role") or ""),
            "class": str(entry.get("class") or ""),
            "status": str(entry.get("status") or "adjudicated_non_attitude"),
            "reason": str(entry.get("reason") or entry.get("semantics") or ""),
            "provisional": bool(entry.get("provisional", False)),
            "original_value_preserved": True, "exclusion_scope": "point",
        })
    current = pd.DataFrame(rows, columns=columns)
    for column in columns:
        if column not in existing:
            existing[column] = ""
    existing = existing[columns]
    combined = (current.copy() if existing.empty
                else pd.concat([existing, current], ignore_index=True))
    combined.to_csv(out_path, index=False, encoding="utf-8-sig")
    return current


def native_annotation_text(row) -> str:
    """Prefer decoded WT text-pool content; retain CHFCED legacy fallback."""
    text = str(row.get("annotation_text_pool") or "").strip()
    if not text:
        text = str(row.get("annotation_text") or "").strip()
    return text or str(row.get("CHFCED") or "").strip()


def configured_dip_annotation_pool(wt: pd.DataFrame, aux_cat: pd.DataFrame,
                                   profile) -> pd.DataFrame:
    """Return explicitly configured sheet-scoped fault-dip annotations.

    Generic categories such as ``说明注释`` are never searched globally.  A
    sheet profile must name the category; when ``style_match`` is enabled the
    text must also share ``color + layer`` with a native auxiliary symbol.
    This keeps the I44 50/60/70 annotations traceable without reclassifying
    unrelated annotation layers in other sheets.
    """
    categories = {str(x) for x in
                  (getattr(profile, "aux_dip_annotation_categories", None) or [])
                  if str(x)}
    if not categories:
        return wt.iloc[0:0]
    mask = (wt["CHFCEC"].astype(str).isin(categories)
            & (wt["symbol_no"].astype(int) == 0)
            & (wt.apply(native_annotation_text, axis=1).str.strip() != ""))
    selected = wt[mask]
    if not getattr(profile, "aux_dip_annotation_style_match", False):
        return selected
    symbols = aux_cat[aux_cat["symbol_no"].astype(int) != 0]
    styles = {(str(row.get("color") or ""), str(row.get("layer") or ""))
              for _, row in symbols.iterrows()}
    if not styles:
        return wt.iloc[0:0]
    style_mask = selected.apply(
        lambda row: (str(row.get("color") or ""), str(row.get("layer") or ""))
        in styles, axis=1)
    return selected[style_mask]


def local_general_dip_annotation_rescue(wt: pd.DataFrame, assoc: pd.DataFrame,
                                        general_attitudes: pd.DataFrame | None,
                                        *, lon_m: float, lat_m: float,
                                        max_pair_m: float = 500.0,
                                        same_value_clearance_m: float = 1000.0):
    """Select locally unique fault-dip labels from the general annotation class.

    A fault-class label elsewhere on the sheet must not globally suppress every
    ``产状注释`` label.  Conversely, an ordinary attitude number must not be
    copied to a fault merely because it is nearby.  A general-class annotation
    is rescued only when all of the following hold:

    * exactly one valid native b symbol is within ``max_pair_m``;
    * that b has no other valid numeric annotation within the same distance;
    * an ordinary-attitude layer is present, and no ordinary-attitude symbol is
      within ``max_pair_m`` of the annotation;
    * no same-value ordinary-attitude symbol is within
      ``same_value_clearance_m`` of the annotation;
    * the b symbol is strictly closer than the nearest ordinary-attitude symbol.

    The returned audit table retains every rejection and all distances.  No
    GZECE value is consumed, and no input frame is modified.
    """
    ordinary = wt[(wt["CHFCEC"].astype(str) == "产状注释")
                  & (wt["symbol_no"].astype(int) == 0)]
    columns = ["num_idx", "text_raw", "nearest_b_idx", "nearest_b_dist_m",
               "b_candidates", "numeric_competitors", "nearest_general_idx",
               "nearest_general_dist_m", "nearest_general_GZBBAD",
               "same_value_as_nearest_general", "status", "reason", "pair_rule"]
    if not len(ordinary):
        return wt.iloc[0:0].copy(), pd.DataFrame(columns=columns)
    wt_by_id = {int(row._src_id): row for _, row in wt.iterrows()}
    b_rows = []
    for _, row in assoc[assoc["sub_no"].astype(int) == 1894].iterrows():
        source = wt_by_id.get(int(row["aux_idx"]))
        if source is not None and source.geometry is not None and not source.geometry.is_empty:
            b_rows.append((int(row["aux_idx"]), source.geometry))
    numeric = []
    for _, row in wt[wt["symbol_no"].astype(int) == 0].iterrows():
        text = native_annotation_text(row)
        measurement = parse_fault_dip_annotation(text)
        if measurement is not None and row.geometry is not None and not row.geometry.is_empty:
            numeric.append((int(row["_src_id"]), row.geometry, measurement))
    general = [] if general_attitudes is None else [
        (int(row._src_id), row.geometry, str(row.get("GZBBAD") or ""))
        for _, row in general_attitudes.iterrows()
        if row.geometry is not None and not row.geometry.is_empty]

    def distance(a, b):
        return math.hypot((a.x - b.x) * lon_m, (a.y - b.y) * lat_m)

    accepted_ids = []
    audit = []
    for num_id, point, measurement in numeric:
        if int(wt_by_id[num_id]["symbol_no"]) != 0 \
                or str(wt_by_id[num_id]["CHFCEC"]) != "产状注释":
            continue
        b_distances = sorted((distance(point, geometry), b_id) for b_id, geometry in b_rows)
        near_b = [(d, b_id) for d, b_id in b_distances if d <= max_pair_m]
        nearest_b_d, nearest_b = b_distances[0] if b_distances else (None, None)
        numeric_competitors = []
        if len(near_b) == 1:
            numeric_competitors = [
                (other_id, distance(wt_by_id[nearest_b].geometry, other_point))
                for other_id, other_point, _ in numeric if other_id != num_id
                and distance(wt_by_id[nearest_b].geometry, other_point) <= max_pair_m]
        general_distances = sorted((distance(point, geometry), idx, dip)
                                   for idx, geometry, dip in general)
        general_d, general_id, general_dip = (general_distances[0]
                                              if general_distances else (None, None, ""))
        general_measurement = (parse_fault_dip_annotation(general_dip)
                               if general_dip else None)
        same_general = bool(general_measurement
                            and abs(general_measurement.lower - measurement.lower) < 1e-9
                            and general_measurement.upper == measurement.upper)
        status, reason = "rejected", ""
        if not b_rows:
            reason = "no_valid_b_symbols"
        elif not general:
            reason = "ordinary_attitude_layer_unavailable_or_empty"
        elif not near_b:
            reason = "no_b_within_limit"
        elif len(near_b) > 1:
            reason = "competing_b_symbols"
        elif numeric_competitors:
            reason = "competing_numeric_annotations_for_b"
        elif general_d <= max_pair_m:
            reason = "ordinary_attitude_symbol_within_limit"
        elif same_general and general_d <= same_value_clearance_m:
            reason = "same_value_ordinary_attitude_within_1000m"
        elif nearest_b_d >= general_d:
            reason = "ordinary_attitude_symbol_not_farther_than_b"
        else:
            status, reason = "accepted_local_unique", "bidirectionally_unique_and_b_closer"
            accepted_ids.append(num_id)
        audit.append({
            "num_idx": num_id, "text_raw": measurement.raw,
            "nearest_b_idx": nearest_b, "nearest_b_dist_m": nearest_b_d,
            "b_candidates": ";".join(f"{b_id}:{d:.3f}m" for d, b_id in near_b),
            "numeric_competitors": ";".join(f"{idx}:{d:.3f}m" for idx, d in numeric_competitors),
            "nearest_general_idx": general_id, "nearest_general_dist_m": general_d,
            "nearest_general_GZBBAD": general_dip,
            "same_value_as_nearest_general": same_general,
            "status": status, "reason": reason,
            "pair_rule": "local_unique_b_general_clearance",
        })
    selected = ordinary[ordinary._src_id.astype(int).isin(accepted_ids)].copy()
    selected["pair_rule"] = "local_unique_b_general_clearance"
    return selected, pd.DataFrame(audit, columns=columns)


def a_role_competition_allowed(glyph_class: str) -> bool:
    """Only double-tick-compatible or unknown geometry may compete with a/1281.

    Closed markers (including the 168 triangle), arrows, hooks and complex
    glyphs cannot become a merely because their display size resembles 1281.
    Empty/complex/decode-failed classes retain the conservative size-based
    fallback because their geometry is not yet sufficiently resolved.
    """
    value = str(glyph_class or "")
    return value in ("", "double_tick", "decode_failed", "complex")


def ensure_association_schema(assoc: pd.DataFrame) -> pd.DataFrame:
    """Guarantee columns whose later writes are conditional on candidate hits."""
    if "reattrib_basis" not in assoc.columns:
        assoc["reattrib_basis"] = ""
    defaults = {"dip_hi": None, "dip_raw": "", "dip_kind": ""}
    for column, default in defaults.items():
        if column not in assoc.columns:
            assoc[column] = default
    return assoc


def promote_lower_band_structural_member(assoc: pd.DataFrame, aux_idx: int,
                                         fault_id: str, angle: float) -> None:
    """Let validated structure, not the empirical lower limit, finish attribution.

    Raw distance and raw distance-band candidate count stay unchanged.  The
    pre-structural ``out`` flag is preserved separately; final eligibility and
    direction fields record the actually evaluated host chain.
    """
    idx = assoc.index[assoc["aux_idx"].astype(int) == int(aux_idx)]
    if len(idx) != 1:
        raise ValueError(f"Structural member aux_idx={aux_idx} must exist once")
    row = idx[0]
    if "pre_structural_dist_band" not in assoc.columns:
        assoc["pre_structural_dist_band"] = ""
    assoc.at[row, "pre_structural_dist_band"] = str(assoc.at[row, "dist_band_ok"])
    assoc.at[row, "dist_band_ok"] = "structural_override"
    assoc.at[row, "method"] = "structural_completion"
    assoc.at[row, "reattrib_basis"] = "lower_band_structure"
    assoc.at[row, "direction_n"] = 1
    assoc.at[row, "direction_fids"] = str(fault_id)
    assoc.at[row, "direction_metrics"] = f"{fault_id}:{float(angle):.3f}"
    assoc.at[row, "direction_status"] = "unique_support"


def registered_aux_conventions(code_reg: dict) -> dict:
    """Return registered rotation conventions for both a and b variants.

    Tick direction checks now consume the drawn axis just as arrow direction
    checks do.  Omitting tick variants here silently reinterpreted registered
    E-CCW symbols such as 1519 as N-CCW and manufactured near-parallel WARNs.
    """
    out = {}
    for code, entry in code_reg.items():
        if not isinstance(entry, dict):
            continue
        role = str(entry.get("role") or "")
        family = str(entry.get("family") or "")
        if not ((role == "tick_variant" and family == "1281")
                or (role == "arrow_variant" and family == "1894")):
            continue
        convention = str(entry.get("rotation_convention", "N-CCW"))
        out[str(code)] = _AUX_CONV.get(convention, ("CCW", 0.0))
    return out


def apply_glyph_rotation_defaults(conv_map: dict, code_reg: dict, glyph_cfg: dict,
                                  b_symbol_raw, b_dip_offset_deg) -> dict:
    """Fill missing registered conventions from the sheet's glyph rotation registry.

    Explicit ``rotation_convention`` always wins.  Otherwise the SLIB rotation
    entry supplies its own base; the primary b symbol may then use the native
    profile offset.  A blanket N-CCW default is valid only when none exists.
    """
    rotations = glyph_cfg.get("rotations") or {}
    for code, entry in code_reg.items():
        if not isinstance(entry, dict) or entry.get("rotation_convention"):
            continue
        role = str(entry.get("role") or "")
        family = str(entry.get("family") or "")
        if not ((role == "tick_variant" and family == "1281")
                or (role == "arrow_variant" and family == "1894")):
            continue
        rotation = rotations.get(str(code)) or {}
        if "base" in rotation:
            conv_map[str(code)] = (str(rotation.get("conv") or "CCW"),
                                   float(rotation["base"]))
        elif role == "arrow_variant" and str(code) == str(b_symbol_raw):
            conv_map[str(code)] = ("CCW", float(b_dip_offset_deg))
    return conv_map


def apply_slib_tick_rotation_bases(conv_map: dict, tick_variants, lib,
                                   code_reg: dict, earned_conventions=None,
                                   glyph_cfg=None, all_glyphs=None) -> dict:
    """Resolve SLIB rotation bases while keeping geological roles separate.

    Explicit sheet registration > geometry-earned convention > glyph rotation
    registry > decoded parallel-stroke axis > legacy N-CCW default.  Any number
    of straight parallel strokes may supply a base.  Curved, non-parallel,
    closed or undecodable shapes retain an explicit unresolved/decode status.
    ``all_glyphs`` enables geometry accounting for complex symbols without
    admitting them into any semantic pool; it never changes their role.
    """
    from pymapgis.slib import symbol_geometries
    from .glyphcls import glyph_features, parallel_stroke_base_azimuth

    earned = set(earned_conventions or {})
    rotations = (glyph_cfg or {}).get("rotations") or {}
    variants = set(tick_variants) | {"1281"} | set(all_glyphs or ())
    metadata = {}
    for code in sorted({str(value) for value in variants}):
        entry = code_reg.get(code) if isinstance(code_reg.get(code), dict) else {}
        if entry.get("rotation_convention"):
            source = "registered"
        elif code in earned:
            source = "earned"
        elif "base" in (rotations.get(code) or {}):
            source = "glyph_registry"
        else:
            source = ""
        if source:
            sense, base = conv_map.get(code, ("CCW", 0.0))
            metadata[code] = {
                "rotation_convention": sense, "rotation_base": base,
                "rotation_source": source, "slib_axis_status": "convention_override",
            }
            continue
        try:
            features = glyph_features(symbol_geometries(lib, int(code)))
            base = parallel_stroke_base_azimuth(features)
            if base is None:
                sense, current_base = conv_map.get(code, ("CCW", 0.0))
                metadata[code] = {
                    "rotation_convention": sense, "rotation_base": current_base,
                    "rotation_source": "slib_axis_unresolved",
                    "slib_axis_status": "non_parallel_or_curved",
                    "slib_initial_azimuths": list(features.get("azimuths") or []),
                }
                continue
            conv_map[code] = ("CCW", base)
            metadata[code] = {
                "rotation_convention": "CCW", "rotation_base": base,
                "rotation_source": "slib_geometry",
                "slib_axis_status": "parallel_strokes",
                "slib_initial_azimuths": list(features.get("azimuths") or []),
            }
        except Exception:
            sense, current_base = conv_map.get(code, ("CCW", 0.0))
            metadata[code] = {
                "rotation_convention": sense, "rotation_base": current_base,
                "rotation_source": "slib_decode_failed",
                "slib_axis_status": "decode_failed",
            }
    return metadata


def _dip_az_of(sn_str: str, ang, prof, conv_map):
    """按码换算倾向方位（2026-12-11 用户定版逻辑）：基于 SLIB 子图初始方向与 MapGIS 逆时针旋转角计算真实倾向。
    dip_az = (slib_initial_azimuth − ang) % 360，其中 slib_initial_azimuth 为 SLIB 子图初始方向
    （如子图1851的初始方向为正南 180°，1894为正北 0°），ang 为 MapGIS 逆时针旋转角。
    箭头变体码用其注册/挣得约定 (sense, base)——θ=(base−φ)%360（CCW）或 (base+φ)%360（CW）。
    正典 b 码及缺省走 SLIB 初始方向公式，不再使用 360° 基准或偏移量反转。"""
    if ang is None:
        return None
    c = conv_map.get(sn_str)
    if c is not None:
        sense, base = c
        return round((base - ang) % 360.0 if sense == "CCW"
                     else (base + ang) % 360.0, 1)
    # SLIB 子图初始方向：1851=正南 180°，1894=正北 0°，其他码按注册表或默认 0°
    slib_initial_azimuth = 180.0 if sn_str == "1851" else 0.0
    return round((slib_initial_azimuth - ang) % 360.0, 1)


def _chain_of(seg_geoms: list, seg_idx: list[int]) -> LineString | None:
    """实体段集 → 链折线（端点相接拼接、必要时反向；单段=自身）。"""
    segs = {i: list(g.coords) for i, g in zip(seg_idx, seg_geoms)}
    if len(segs) == 1:
        return LineString(next(iter(segs.values())))
    eps = {}
    for i, c in segs.items():
        eps[(i, 0)] = c[0]
        eps[(i, 1)] = c[-1]
    used = set()
    chains = []
    for (i, w), p in eps.items():
        if (i, w) in used:
            continue
        used.add((i, 0))  # 段级双端点消耗（发现 C-① 定版恢复）
        used.add((i, 1))
        coords = list(segs[i]) if w == 0 else list(reversed(segs[i]))
        cur_i, cur_w = i, (0 if w == 1 else 1)
        while True:
            nxt = None
            for (j, wj), pj in eps.items():
                if j == cur_i or (j, wj) in used:
                    continue
                if math.hypot(pj[0] - coords[-1][0], pj[1] - coords[-1][1]) < 1e-4:
                    nxt = (j, wj)
                    break
            if nxt is None:
                break
            j, wj = nxt
            used.add((j, 0))
            used.add((j, 1))
            cj = list(segs[j]) if wj == 0 else list(reversed(segs[j]))
            if math.hypot((cj[0][0] - coords[-1][0]), (cj[0][1] - coords[-1][1])) > \
               math.hypot((cj[-1][0] - coords[-1][0]), (cj[-1][1] - coords[-1][1])):
                cj = list(reversed(cj))
            coords += cj[1:]
            cur_i, cur_w = j, (0 if wj == 1 else 1)
        chains.append(LineString(coords))
    u = unary_union(chains) if len(chains) > 1 else chains[0]
    if u.geom_type == "MultiLineString":
        # 碎段最小缺口遍历序在链构建时一次完成（发现 C-②b；_arc_side 不再重复排序）
        u = MultiLineString(_order_parts(list(u.geoms)))
    return u


def _part_len_m(part: LineString, LON_M: float, LAT_M: float) -> float:
    """单 part 逐轴米制长度。"""
    cs = list(part.coords)
    return sum(math.hypot((cs[i + 1][0] - cs[i][0]) * LON_M,
                          (cs[i + 1][1] - cs[i][1]) * LAT_M)
               for i in range(len(cs) - 1))


def _order_parts(parts: list) -> list:
    """MultiLineString 碎段排成最小缺口遍历序（发现 C-②b：union 输出序
    任意，碎段线性参考须按物理邻接定向——F029 案 seg170 尾≈seg168 首
    ~450m 数字化缺口，乱序致弧距虚增 15km）。
    实现：端点坐标一次性缓存为浮点元组（枚举期不触 shapely 坐标序列）；
    N≤40 全锚点×双朝向贪心取总缺口最小者；N>40 端点极径启发
    （最远端点对即遍历两端）单锚贪心——F002 型 207 碎段实体由 229s 降至毫秒级。"""
    if len(parts) <= 1:
        return parts
    from shapely.geometry import LineString as _LS2
    E = [(p_.coords[0], p_.coords[-1]) for p_ in parts]

    def _d2(c1, c2):
        return (c1[0] - c2[0]) ** 2 + (c1[1] - c2[1]) ** 2

    def _greedy(ai, rev0):
        pool = set(range(len(parts)))
        pool.discard(ai)
        order = [(ai, rev0)]
        tail = E[ai][0] if rev0 else E[ai][1]
        gap = 0.0
        while pool:
            bi = min(pool, key=lambda i: min(_d2(tail, E[i][0]),
                                             _d2(tail, E[i][1])))
            pool.discard(bi)
            if _d2(tail, E[bi][1]) < _d2(tail, E[bi][0]):
                order.append((bi, True))
                gap += _d2(tail, E[bi][1])
                tail = E[bi][0]
            else:
                order.append((bi, False))
                gap += _d2(tail, E[bi][0])
                tail = E[bi][1]
        return order, gap

    if len(parts) <= 40:
        best = None
        for i in range(len(parts)):
            for rev in (False, True):
                cand = _greedy(i, rev)
                if best is None or cand[1] < best[1]:
                    best = cand
        order = best[0]
    else:
        # 端点极径启发：最远端点对所在 part 即遍历两端
        ends = [(i, w) for i in range(len(parts)) for w in (0, 1)]
        i0, w0 = max(ends, key=lambda x: max(_d2(E[x[0]][x[1]], E[j][w])
                                             for j in range(len(parts)) for w in (0, 1)))
        order = _greedy(i0, w0 == 1)[0]
    return [_LS2(list(reversed(parts[i].coords))) if r else parts[i]
            for i, r in order]
def _arc_side(chain: LineString, pt, LON_M: float, LAT_M: float):
    """点 → 链折线（米制）弧长/侧别/垂直距（细采样独立实现）。
    MultiLineString：取最近 part 段内弧位 + 前置 part 真实长度累加——
    碎段间不跨跳累加（发现 C-② 修复，2026-09-30：union 碎化链上
    采样跳变曾致弧长虚增 ~2×，a1917/b1868 假 37km 弧距案）。"""
    if chain.geom_type == "MultiLineString":
        parts = list(chain.geoms)  # 构建时已排最小缺口遍历序（C-②b）
        k = min(range(len(parts)), key=lambda i: parts[i].distance(pt))
        s_pre = sum(_part_len_m(pp, LON_M, LAT_M) for pp in parts[:k])
        s_in, side, dperp = _arc_side(parts[k], pt, LON_M, LAT_M)
        return s_pre + s_in, side, dperp
    n = 400
    pts = [chain.interpolate(i / n, normalized=True) for i in range(n + 1)]
    best = min(range(n + 1), key=lambda i:
               ((pts[i].x - pt.x) * LON_M) ** 2 + ((pts[i].y - pt.y) * LAT_M) ** 2)
    s = 0.0
    for i in range(best):
        s += math.hypot((pts[i + 1].x - pts[i].x) * LON_M,
                        (pts[i + 1].y - pts[i].y) * LAT_M)
    d = chain.project(pt)
    e = 1e-9
    p1 = chain.interpolate(min(chain.length, d + e))
    p2 = chain.interpolate(max(0.0, d - e))
    tx = (p1.x - p2.x) * LON_M
    ty = (p1.y - p2.y) * LAT_M
    px = (pt.x - chain.interpolate(d).x) * LON_M
    py = (pt.y - chain.interpolate(d).y) * LAT_M
    cross = tx * py - ty * px
    dperp = math.hypot(px, py)
    side = None if dperp < SIDE_NOISE_M else (1 if cross > 0 else -1)
    return s, side, dperp


def calibrate_auxchain(sheet_key: str, out_dir=None) -> dict:
    global EXPECT_REVERSE
    sh = get_sheet(sheet_key)
    prof = get_profile(sh.key)
    if EXPECT_REVERSE.get(sh.key) is None:
        # 注册表驱动（2026-10-01 泛化）：逆期望码=语义∈{逆断层,推覆体边界}
        # 的码——推覆=逆冲分量，aux 组期望逆判（库尔干 05/07、英吉沙 05/35）
        import re as _re

        def _nsem(x):
            return _re.sub(r"[（(].*?[)）]", "", str(x)).strip()

        _gsem, _ = load_gzeeb_semantics(sh.root, sh.key)
        EXPECT_REVERSE[sh.key] = reverse_codes(_gsem, _nsem)
        print(f"GZEEB 逆期望码集（注册表驱动）: {sorted(EXPECT_REVERSE[sh.key])}")
    lat = float(prof.center_lat_hint)
    LON_M = 111320.0 * math.cos(math.radians(lat))
    LAT_M = 111320.0
    outdir = Path(out_dir) if out_dir else sh.root
    outdir.mkdir(parents=True, exist_ok=True)

    wt = gpd.read_file(sh.root / "geojson" / "L0" / "LDZOFBB099.WT.geojson")
    # 线层合成点注入（2026-10-13 用户裁定链：线对中心/杆中点合成 a/b 点融入
    # 点层同权判别——K46C001003 案）。合成表由线层配对生成器产出
    # （_line_aux_synth_<key>.csv）；_src_id 接续原生位置序号保 wt.iloc 兼容；
    # b 的 angle 按 dip_az 反演回填（与 _dip_az_of 公式互逆）；
    # FEATUREID=LINE_SYNTH_* 溯源，构件明细见合成表 components 列
    _ls = sh.root / f"_line_aux_synth_{sh.key}.csv"
    if _ls.exists():
        _sdf = pd.read_csv(_ls)
        _n0 = len(wt)
        _syn_rows = []
        for _k, _sr in _sdf.iterrows():
            _is_b = str(_sr["role"]) == "b"
            _dip = _sr.get("dip_az")
            _ang = ((360.0 - float(_dip) + float(prof.b_dip_offset_deg)) % 360.0
                    if _is_b and pd.notna(_dip) and str(_dip).strip() else 0.0)
            _syn_rows.append({
                "_src_id": _n0 + _k,
                "symbol_no": 1894 if _is_b else 1281,
                "point_type": 1, "angle": _ang,
                "height": 1.5 if _is_b else 1.2, "width": 1.5 if _is_b else 1.2,
                "spacing": None, "CHFCEC": prof.aux_filter, "CHFCED": "",
                "CHFCAC": "", "FEATUREID": f"LINE_SYNTH_{int(_sr['synth_id'])}",
                "ID": "", "_src_file": "LDZOFBB098.WL",
                "geometry": Point(float(_sr["lon"]), float(_sr["lat"])),
            })
        if _syn_rows:
            wt = pd.concat(
                [wt, gpd.GeoDataFrame(_syn_rows, crs=wt.crs,
                                      geometry="geometry")],
                ignore_index=True)
            print(f"线层合成点注入: {len(_syn_rows)} 点"
                  f"（a {sum(1 for r in _syn_rows if r['symbol_no'] == 1281)} / "
                  f"b {sum(1 for r in _syn_rows if r['symbol_no'] == 1894)}，"
                  f"src=line_pair，构件表 {_ls.name}）")
    fl = gpd.read_file(sh.root / "geojson" / "L1" / "faults.geojson").sort_values("_src_id")
    fl = fl.reset_index(drop=True)
    ent_csv = sh.root / (prof.entities_csv or "fault_entities.csv")
    ent = pd.read_csv(ent_csv, dtype=str)

    chains = {}
    for fid, sub in ent.groupby("fault_id"):
        idxs = [int(x) for x in sub["seg_idx"]]
        ch = _chain_of([fl.geometry[i] for i in idxs], idxs)
        if ch is not None:
            chains[fid] = ch
    print(f"实体链: {len(chains)}（实体 {ent['fault_id'].nunique()}）")
    # 发现 A 修复（2026-09-30 用户裁定）：归属/带/重归属距离一律逐轴米制
    # （原 ch.distance(pt)*LON_M 纬度向 ×0.77 压缩各向异性失真——a1690
    # 61.9m 伪带外 vs 真值 77.5m 案）。度制链仍供 _arc_side（内部逐轴）。
    _scale = lambda g: _st(lambda x, y: (x * LON_M, y * LAT_M), g)
    chains_m = {fid: _scale(ch) for fid, ch in chains.items()}
    fl_m = fl.geometry.apply(_scale)

    def _pm(pt):
        return Point(pt.x * LON_M, pt.y * LAT_M)

    aux_cat = wt[wt["CHFCEC"].astype(str) == prof.aux_filter]
    # 符号码排除注册册（2026-10-11 用户裁定 L45C003004-1630 案）：某符号码
    # 经裁定不属断层辅助要素（如飞来峰/构造窗位置标记——脱线远距点）时，
    # 注册册 role=exclude 整码排除出辅助点池，不误消费、不改源数据
    _code_reg = {}
    for _rp in (sh.root / "data" / f"fault_aux_code_semantics_{sh.key}.json",
                sh.root / f"fault_aux_code_semantics_{sh.key}.json"):
        if _rp.exists():
            _code_reg = json.loads(_rp.read_text(encoding="utf-8"))
            _code_reg = _code_reg.get("codes", _code_reg)  # 解 codes 包装
            break
    _excl = {str(c) for c, e in _code_reg.items()
             if isinstance(e, dict) and e.get("role") == "exclude"}
    # 正向注册（2026-10-12 用户裁定 1519 案）：role=tick_variant 且
    # family=1281 的符号码=双短线变体——归一为 a 码 1281 消费
    # （sub_no_raw 保原码溯源；其旋转约定 E-CCW 经全舰队 ⊥ 实测挣得。
    # a 的侧别只消费 side/dist，但双短线—断层夹角与方向支持消费 dip_az，
    # 因此 tick 变体也必须经 registered_aux_conventions 应用本幅约定；
    # 约定不跨幅继承，逐幅注册册生效）
    _tick_var = {str(c) for c, e in _code_reg.items()
                 if isinstance(e, dict) and e.get("role") == "tick_variant"
                 and str(e.get("family")) == "1281"}
    if _tick_var:
        print(f"   双短线变体注册：{sorted(_tick_var)} 归一为 1281 入 a 池")
    # 用户册箭头变体注册（role=arrow_variant, family=1894；约定缺省 N-CCW）
    _arrow_var = {str(c): str(e.get("rotation_convention", "N-CCW"))
                  for c, e in _code_reg.items()
                  if isinstance(e, dict) and e.get("role") == "arrow_variant"
                  and str(e.get("family")) == "1894"}
    if _arrow_var:
        print(f"   倾向箭头变体注册：{sorted(_arrow_var)} 归一为 1894 入 b 池")
    _conv_map = registered_aux_conventions(_code_reg)
    # 不解析册（2026-10-13 用户裁定 K46C002002 1539/238 孤点案）：孤立点不做
    # 解析、codebook 语义留空值——点留池（距离/侧别照常计量），五类闸不再
    # 报警（已裁定态，区别于 exclude 出池/noise 编图错误）
    _no_parse = {str(c) for c, e in _code_reg.items()
                 if isinstance(e, dict) and e.get("role") == "no_parse"}
    # 已裁定注册码全集（任何角色）——歧义闸同族扫描与五类合法集核验的
    # 共同豁免集：裁定落地即语义已定，不重复立案（2026-10-13）
    _adjud = {int(c) for c in _code_reg if str(c).lstrip("-").isdigit()}
    # 走滑钩族注册仍只作候选与旋转配置。2026-12-05用户定版：自动钩识别
    # 务必读取子图几何；注册码不得绕过hook_shape_gate。特殊人工裁定另走
    # human_ruling，不在空间配对通道直接放行。
    _hook_var = {str(c) for c, e in _code_reg.items()
                 if isinstance(e, dict) and e.get("role") == "hook_variant"}
    if _hook_var:
        print(f"   走滑钩族注册：{sorted(_hook_var)}（仍须逐点通过Subgraph字形闸）")
    if _no_parse:
        print(f"   不解析册：{sorted(_no_parse)} 语义置空留池（裁定）")
    if _excl:
        _n0 = len(aux_cat)
        _excluded_ledger = write_excluded_aux_ledger(
            outdir, sh.key, aux_cat, _code_reg, _excl)
        aux_cat = aux_cat[~aux_cat["symbol_no"].astype(str).isin(_excl)]
        print(f"   符号码排除注册：{sorted(_excl)} 整码出辅助点池"
              f"（{_n0 - len(aux_cat)} 点排除，{len(aux_cat)} 点留存；"
              f"原生保留，排除册 {len(_excluded_ledger)} 行）")
    else:
        write_excluded_aux_ledger(outdir, sh.key, aux_cat, _code_reg, _excl)
    # 异常册装载（2026-10-02 泛化修复——jws 全管线测试暴露）：图幅裁定
    # confirmed_error 点（1700/1701 弃对剔除等）不参与判别/配对/钩识别
    _anom_ids = set()
    if prof.anomaly_csv:
        _anom_p = sh.root / prof.anomaly_csv
        if _anom_p.exists():
            # 空表/缺列容忍（2026-10-05 x1 全新项目案）：首跑空异常册为
            # 无表头 5 字节文件——read_csv 崩；容忍为空集
            try:
                _adf = pd.read_csv(_anom_p, dtype=str)
            except Exception:
                _adf = pd.DataFrame()
            if "aux_idx" in _adf.columns:
                # 2026-10-03 修复（自引用振荡案）：排除通道只认人工裁定
                # 剔除——status=confirmed_error 列或 reason 含「裁定」；
                # 机器再生异常项（不可解析/配对异常等）不排除，否则
                # 上轮机器异常会误排除下轮点致配对结果轮间翻转
                # （b295/b296 配对 125↔129 行振荡案）
                def _adjudicated(rr):
                    if str(rr.get("status") or "") == "confirmed_error":
                        return True
                    return "裁定" in str(rr.get("reason") or "")
                _anom_ids = {int(rr["aux_idx"]) for _, rr in _adf.iterrows()
                             if str(rr["aux_idx"]).strip().lstrip("-").isdigit()
                             and _adjudicated(rr)}
    aux_cat = aux_cat[~aux_cat["_src_id"].astype(int).isin(_anom_ids)]
    if _anom_ids:
        print(f"异常册排除: {len(_anom_ids)} 点（confirmed_error 裁定）")

    # 重复数字化剔除（2026-10-12 用户裁定规则化）：同码同坐标（1e-9°≈0.1mm
    # 级全等）的重复采集点仅留首现（_src_id 最小），其余出池+审查册登记；
    # 文本点键含注记内容防误伤（同位异文不剔）。确定性规则、逐 run 重算
    # 幂等，与噪声距离闸同构；K46C002002 F003 区 b1708≡1716 /
    # a1709≡1717 / a1710≡1718 三对同位重复案
    _dup_notes = []
    _seen = {}
    for _, _r in aux_cat.iterrows():
        if _r.geometry is None:
            continue
        _ix = int(_r["_src_id"])
        _sn0 = int(_r["symbol_no"])
        _key = (_sn0, round(float(_r.geometry.x), 9),
                round(float(_r.geometry.y), 9),
                str(_r.get("CHFCED") or "") if _sn0 == 0 else "")
        if _key in _seen:
            _dup_notes.append(
                {"aux_idx": _ix, "sub_no": _sn0,
                 "note": f"重复数字化剔除：与 #{_seen[_key]} 同码同坐标"
                         f"（保留首现，2026-10-12 规则）"})
        else:
            _seen[_key] = _ix
    if _dup_notes:
        _dup_ids = {n["aux_idx"] for n in _dup_notes}
        aux_cat = aux_cat[~aux_cat["_src_id"].astype(int).isin(_dup_ids)]
        print(f"重复数字化剔除: {len(_dup_notes)} 点（同码同坐标留首现）")

    # 变体码约定扫描自动挣得（2026-10-12 用户裁定链产品化，通道 B）：
    # 池中未解析符号码经 8 约定扫描+几何一致性判定挣得 tick/arrow 身份
    # （inferred 级，机挣册 fault_aux_code_earned_<key>.json 登记）；
    # 红线——正典码在场禁变体化（防 1283/1281 歧义闸旁路）、约定不跨幅
    # 继承、用户册条目跳过不挣、证据不足存疑留池
    _tick_e, _arrow_e, _conv_e = earn_aux_codes(
        sh, aux_cat, chains_m, _pm, _code_reg, prof)
    _tick_var |= _tick_e
    _arrow_var.update(_arrow_e)
    _conv_map.update(_conv_e)

    # 字形兜底分类（2026-10-16 字形几何通道，glyphcls 模块）：未注册且
    # 未被行为挣得（通道 B）的符号码，经 SLIB 字形结构分类归一 a/b 池
    # （double_tick→1281 族 / strike_dip→1894 族，旋转约定缺省 N-CCW
    # 同 arrow_var 缺省）——证据优先级：用户册 > 行为挣得 > 字形结构；
    # sub_no_raw 保原码溯源。注册 glyph_semantics_<key>.json 的 "lib"
    # 指向符号库（缺省幅根 SLIB/Subgraph.lib）；幅无库整通道跳过（退化
    # 现行符号码注册表，同 lineaux 缺席语义）。非产状类（closed_marker
    # /single_stroke/complex）不入池，打印备查。
    _gcfg = {}
    _cls = {}
    _tick_rotation_meta = {}
    for _gp in (sh.root / "data" / f"glyph_semantics_{sh.key}.json",
                sh.root / f"glyph_semantics_{sh.key}.json"):
        if _gp.exists():
            try:
                _gcfg = json.loads(_gp.read_text(encoding="utf-8"))
            except Exception:
                _gcfg = {}
            break
    _conv_map = apply_glyph_rotation_defaults(
        _conv_map, _code_reg, _gcfg, prof.b_symbol_raw, prof.b_dip_offset_deg)
    _glp = (Path(_gcfg["lib"]) if _gcfg.get("lib")
            else sh.root / "SLIB" / "Subgraph.lib")
    if not _glp.is_absolute():
        _glp = sh.root / _glp
    if not _glp.exists():
        # Copied legacy registries may retain a path from another machine.  The
        # isolated sheet's own SLIB is the safe fallback; never borrow another
        # sheet's library implicitly.
        _glp = sh.root / "SLIB" / "Subgraph.lib"
    if _glp.exists():
        try:
            from .glyphcls import load_glyph_classes
            from pymapgis.slib import SubgraphLib
            _lib = SubgraphLib(str(_glp))
            # 对全部符号码分类：正典码做逐点身份核验，未注册码仍可经
            # 字形归一入池。识别结果只是后续归属的输入，不是最终地质语义。
            _all_codes = sorted({str(s) for s in aux_cat["symbol_no"].unique()})
            _cls = load_glyph_classes(_lib, _all_codes)
            _unk = sorted(set(_all_codes)
                          - {str(prof.b_symbol_raw), "1281"}
                          - set(_code_reg) - set(_tick_var)
                          - set(_arrow_var))
            if _unk:
                _gt = {c for c in _unk if _cls.get(c) == "double_tick"}
                _ga = {c for c in _unk if _cls.get(c) == "strike_dip"}
                _tick_var |= _gt
                for c in _ga:
                    _arrow_var[c] = "N-CCW"
                    _conv_map.setdefault(c, _AUX_CONV.get("N-CCW",
                                                          ("CCW", 0.0)))
                if _gt or _ga:
                    print(f"   字形兜底分类: {sorted(_gt)} →a 池 / "
                          f"{sorted(_ga)} →b 池（SLIB 结构证据）")
                _gother = {c: _cls.get(c) for c in _unk
                           if _cls.get(c) not in ("double_tick", "strike_dip")}
                if _gother:
                    print(f"   字形识别非产状类 {len(_gother)} 码（不入池备查）: "
                          f"{sorted(_gother.items())[:5]}")
            _canon = {str(prof.b_symbol_raw): "strike_dip",
                      "1281": "double_tick"}
            _canon_ok = sum(1 for c, expect in _canon.items()
                            if _cls.get(c) == expect)
            _canon_bad = {c: _cls.get(c) for c in _canon
                          if _cls.get(c) != _canon[c]}
            print(f"   正典字形身份核验: {_canon_ok}/{len(_canon)} 类一致"
                  + (f"；不一致 {_canon_bad}" if _canon_bad else ""))
            _tick_rotation_meta = apply_slib_tick_rotation_bases(
                _conv_map, _tick_var, _lib, _code_reg,
                earned_conventions=_conv_e, glyph_cfg=_gcfg,
                all_glyphs=_all_codes)
            _slib_bases = {code: meta["rotation_base"]
                           for code, meta in _tick_rotation_meta.items()
                           if meta["rotation_source"] == "slib_geometry"}
            if _slib_bases:
                print(f"   SLIB双短线初始轴旋转基准: {_slib_bases}")
        except Exception as _e:
            print(f"   ⚠ 字形兜底分类跳过（{_e}）")

    # 点级段锁定册（2026-10-12 用户裁定 K46C002002-a1710 案）：双股汇聚带
    # 实体链最近距离可能被邻股误吸（1710 对 seg137 26.8m 贴线带外，对本属股
    # seg153 139.7m 带内）——seg_lock 点：距离/侧别按锁定段计量（侧别约定与
    # _arc_side 同源：链切向×点向），弧位经锁定段垂足投回实体链。点级裁定
    # 数据件，不改源数据
    _pt_ovr = {}
    _pair_ovr = {}
    _op = sh.root / "data" / f"fault_aux_point_overrides_{sh.key}.json"
    if _op.exists():
        _od = json.loads(_op.read_text(encoding="utf-8"))
        _pt_ovr = _od.get("points", {})
        _pair_ablate = "pair_override" in {
            x.strip() for x in os.environ.get("G4C_ABLATE", "").split(",") if x.strip()}
        if _pair_ablate:
            print("   人工组合锁定册: G4C_ABLATE=pair_override 消融（仅用于规则自证）")
        _pair_ovr = {} if _pair_ablate else _od.get("pairs", {})
        if _pt_ovr:
            _seg_lock_ids = [k for k, v in _pt_ovr.items()
                             if isinstance(v, dict) and v.get("seg_lock") is not None]
            if _seg_lock_ids:
                print(f"   点级段锁定册：{sorted(_seg_lock_ids)} 按锁定段计量")
        if _pair_ovr:
            print(f"   组合锁定册：{sorted(_pair_ovr)} 裁定组合")
    _pair_member_ids = set()
    for _pe in _pair_ovr.values():
        _pair_member_ids.update(pair_override_member_ids(_pe))
    _point_excl = point_exclusion_entries(_pt_ovr)
    _point_excl_deferred = False
    if _point_excl:
        _point_ledger = write_point_excluded_aux_ledger(
            outdir, sh.key, aux_cat, _point_excl)
        _point_remaining = aux_cat[~aux_cat["_src_id"].astype(str).isin(set(_point_excl))]
        if _point_remaining.empty:
            aux_cat = _point_remaining
            print(f"   点级非断层产状角色裁定：{sorted(_point_excl)} 退出辅助点语义池"
                  f"（{len(_point_ledger)} 点；原生保留，具体其他地质含义不臆测）")
        else:
            # 点级语义排除不得重算全幅距离带并冲掉其他既有组合。先保留这些
            # 原生点完成距离参考群体计量，再在孤儿/归属/组合阶段前出池。
            _point_excl_deferred = True
            print(f"   点级非断层产状角色裁定：{sorted(_point_excl)} 将在距离带基线计量后出池"
                  f"（{len(_point_ledger)} 点；原生保留，距离带参考群体不变）")
    _seg2fid = {int(_er["seg_idx"]): str(_er["fault_id"])
                for _, _er in ent.iterrows()}

    def _seg_measure(_sg, pt, pt_m):
        """段级计量（seg_lock 册/汇聚带带籍恢复共用）：距离按指定段、侧别
        与 _arc_side 同约定（链切向×点向，防链反向段侧别翻转）、弧位经
        段垂足投回实体链。段不属任何实体 → None。"""
        fid = _seg2fid.get(int(_sg))
        if fid is None:
            return None
        _segm = fl_m.iloc[int(_sg)]
        dm = float(_segm.distance(pt_m))
        _fp = _segm.interpolate(_segm.project(pt_m))
        ch = chains[fid]
        _fpd = Point(_fp.x / LON_M, _fp.y / LAT_M)
        s_, _, _ = _arc_side(ch, _fpd, LON_M, LAT_M)
        _d0 = ch.project(_fpd)
        _e = 1e-9
        _p1 = ch.interpolate(min(ch.length, _d0 + _e))
        _p2 = ch.interpolate(max(0.0, _d0 - _e))
        _tx = (_p1.x - _p2.x) * LON_M
        _ty = (_p1.y - _p2.y) * LAT_M
        _px = (pt.x - _fpd.x) * LON_M
        _py = (pt.y - _fpd.y) * LAT_M
        dperp = math.hypot(_px, _py)
        side = None if dperp < SIDE_NOISE_M else (
            1 if _tx * _py - _ty * _px > 0 else -1)
        return dm, fid, s_, side, dperp

    review = list(_dup_notes)  # 审查册（含重复剔除登记；行循环段锁定登记
    # 亦用——提前至行循环前，2026-10-12）

    def _glyph_identity(sn):
        """Canonical a/b glyph gate applied before attribution and grouping."""
        return canonical_glyph_identity(sn, prof.b_symbol_raw, _cls)

    rows = []
    for _, r in aux_cat.iterrows():
        idx = int(r["_src_id"])
        sn = int(r["symbol_no"])
        pt = r.geometry
        pt_m = _pm(pt)
        _ovr = _pt_ovr.get(str(idx))
        _m = None
        if _ovr is not None and _ovr.get("seg_lock") is not None:
            _m = _seg_measure(int(_ovr["seg_lock"]), pt, pt_m)
        if _m is not None:
            # 段级锁定（裁定）：距离/侧别按锁定段，弧位经锁定段垂足投回链
            dm, fid, s_, side, dperp = _m
            _seg = int(_ovr["seg_lock"])
            _mth = "seg_lock"
            review.append({"aux_idx": idx, "sub_no": sn,
                           "note": f"段级锁定（裁定）：锁定 seg{_seg}，距离 "
                                   f"{dm:.1f}m 按锁定段计量（实体链最近 "
                                   f"{float(chains_m[fid].distance(pt_m)):.1f}m"
                                   f" 邻股误吸解除）"})
        else:
            best = None
            for fid, ch in chains_m.items():
                dm = ch.distance(pt_m)
                if best is None or dm < best[0]:
                    best = (dm, fid)
            dm, fid = best
            ch = chains[fid]
            s_, side, dperp = _arc_side(ch, pt, LON_M, LAT_M)
            # b 最近段（build 键接/互验用）——fl_m/pt_m 均为米制（Finding A
            # 修复），GeoSeries 仅 CRS 元数据未更新致告警；距离计算正确，
            # 局部静默该元数据告警（2026-10-05 泛化提速清理）
            import warnings as _w
            with _w.catch_warnings():
                _w.simplefilter("ignore")
                _seg = int(fl_m.distance(pt_m).idxmin())
            _mth = "chain_nearest"
        _ang = float(r["angle"]) if str(r["angle"]).strip() else None
        _gid = _glyph_identity(sn)
        if _gid in ("mismatch", "decode_failed"):
            review.append({
                "aux_idx": idx, "sub_no": sn,
                "note": f"正典码与字形身份不一致（{_cls.get(str(sn)) or _gid}）——"
                        "保留归属计量，禁止进入 a-b/a-b-a 组合，交人工裁定"})
        _identity_ok = _gid not in ("mismatch", "decode_failed")
        _rotation = dict(_tick_rotation_meta.get(str(sn)) or {})
        _conv = _conv_map.get(str(sn))
        if _conv is not None:
            _rotation.setdefault("rotation_convention", _conv[0])
            _rotation.setdefault("rotation_base", _conv[1])
        _rotation.setdefault("rotation_convention", "CCW")
        _rotation.setdefault("rotation_base", float(prof.b_dip_offset_deg))
        if not _rotation.get("rotation_source"):
            _reg_entry = _code_reg.get(str(sn))
            _reg_entry = _reg_entry if isinstance(_reg_entry, dict) else {}
            _glyph_rotation = (_gcfg.get("rotations") or {}).get(str(sn)) or {}
            if _reg_entry.get("rotation_convention"):
                _rotation["rotation_source"] = "registered"
            elif str(sn) in _conv_e:
                _rotation["rotation_source"] = "earned"
            elif "base" in _glyph_rotation:
                _rotation["rotation_source"] = "glyph_registry"
            else:
                _rotation["rotation_source"] = "default_N_CCW"
        rows.append({
            "aux_idx": idx, "kind": "symbol",
            "sub_no": (1894 if _identity_ok and (sn == int(prof.b_symbol_raw)
                                or str(sn) in _arrow_var)
                       else (1281 if _identity_ok and str(sn) in _tick_var else sn)),
            "angle": _ang, "dip": None, "fault_id": fid, "seg_idx": _seg,
            # b 符号归一 1894（build 平面装配键；英吉沙 1851 正典化同构）；
            # 双短线变体注册码归一 1281（同构，2026-10-12 用户裁定）
            "sub_no_raw": sn,
            "glyph_class": _cls.get(str(sn), ""),
            "glyph_identity": _gid,
            "glyph_source": "SLIB/Subgraph.lib" if _cls.get(str(sn)) else "",
            "dist_m": round(dm, 1), "arc_s": round(s_, 0),
            "side": side, "dperp_m": round(dperp, 1),
            "method": _mth, "in_band": None,
            "n_chains_band": None,  # 带内链数（归属歧义，裁定 2026-09-29）
            "rotation_convention": _rotation["rotation_convention"],
            "rotation_base": _rotation["rotation_base"],
            "rotation_source": _rotation["rotation_source"],
            "slib_axis_status": _rotation.get("slib_axis_status", "not_evaluated"),
            "slib_initial_azimuths": ";".join(
                str(value) for value in _rotation.get("slib_initial_azimuths", [])),
            # 倾向方位（P-AUX-REMAP 裁定公式按幅：dip_az=(360−angle+offset)%360；
            # offset=剖面 b_dip_offset_deg——库尔干 0（⊥ 验证在案）、英吉沙 180）；
            # 箭头变体码按其注册/挣得约定换算（_conv_map，2026-10-12）
            "dip_az": _dip_az_of(str(sn), _ang, prof, _conv_map),
        })
    if not rows:
        # 空辅助点幅优雅退出（2026-10-08 新疆115 泛化：部分图幅无断层
        # 辅助点类别——无 points 可判别；写空工件（带表头）供下游消费，
        # 不崩溃不中断）
        print(f"辅助点实体链判别: 0 点（{prof.aux_filter} 类目空）——跳过")
        _cols = ["aux_idx", "kind", "sub_no", "angle", "dip", "dip_hi",
                 "dip_raw", "dip_kind", "fault_id",
                 "seg_idx", "sub_no_raw", "dist_m", "arc_s", "side",
                 "dperp_m", "method", "in_band", "n_chains_band", "dip_az",
                 "direction_n", "direction_fids", "direction_metrics",
                 "direction_status", "tick_fault_angle_deg", "tick_angle_status",
                 "reattrib_basis"]
        pd.DataFrame(columns=_cols).to_csv(
            outdir / f"fault_aux_{sh.key}.csv", index=False,
            encoding="utf-8-sig")
        pd.DataFrame(columns=["fault_id", "src", "a1281", "a1894",
                              "sides_1281", "side_1894", "span_m",
                              "verdict", "form", "gzeeb_check", "segs"]).to_csv(
            outdir / f"_fault_triplets_{sh.key}.csv", index=False,
            encoding="utf-8-sig")
        return {"n_aux": 0, "n_triplets": 0, "n_pairs": 0}
    assoc = ensure_association_schema(pd.DataFrame(rows).sort_values("aux_idx"))
    _gid_counts = assoc[assoc["glyph_identity"] != "not_applicable"][
        "glyph_identity"].value_counts().to_dict()
    if _gid_counts:
        print(f"   正典点字形→归属身份状态: {_gid_counts}")


    band, _med_of = {}, {}
    for sn in ("1894", "1281"):
        ds = [float(x) for x in assoc[assoc["sub_no"] == int(sn)]["dist_m"]]
        if not ds:
            continue
        med = sorted(ds)[len(ds) // 2]
        band[sn] = _band_limits(sn, med)
        _med_of[sn] = med
        print(f"距离带 {sn}: 中位 {med:.1f}m 带 [{band[sn][0]:.0f},{band[sn][1]:.0f}]")
    # 汇聚带带籍恢复（2026-10-13 用户裁定规则）：点对最近段带外、但对同
    # 实体其它段带内 → 判为该段所属（K46C002002-a1710 案规则化：seg137
    # 26.8m 带外 / seg153 139.7m 带内）。守卫：仅 a/b 类（带籍定义域）；
    # 仅同实体段（实体归属不变——实体基础原则不动，只正段级计量）；
    # 唯一带内段才恢复（多候选存疑登记不恢复）；seg_lock 用户册点优先
    _n_rec = _n_rec_amb = 0
    for _idx in assoc[assoc["kind"] == "symbol"].index:
        _sn = str(int(assoc.at[_idx, "sub_no"]))
        if _sn not in band or str(assoc.at[_idx, "method"]) == "seg_lock":
            continue
        _lo, _hi = band[_sn]
        _d0 = assoc.at[_idx, "dist_m"]
        if _d0 is None or str(_d0).strip() in ("", "nan"):
            continue
        _d0 = float(_d0)
        if _lo <= _d0 <= _hi:
            continue
        _fid = str(assoc.at[_idx, "fault_id"])
        _aid = int(assoc.at[_idx, "aux_idx"])
        _pt = wt.iloc[_aid].geometry
        _pt_m = _pm(_pt)
        _cands = []
        for _sg in [int(x) for x in ent[ent["fault_id"] == _fid]["seg_idx"]]:
            if _sg == int(assoc.at[_idx, "seg_idx"]):
                continue
            _m = _seg_measure(_sg, _pt, _pt_m)
            if _m is not None and _lo <= _m[0] <= _hi:
                _cands.append((_sg,) + _m)
        if len(_cands) == 1:
            _old_seg = int(assoc.at[_idx, "seg_idx"])
            _sg, _dm, _fid2, _s2, _sd, _dp = _cands[0]
            assoc.at[_idx, "dist_m"] = round(_dm, 1)
            assoc.at[_idx, "arc_s"] = round(_s2, 0)
            assoc.at[_idx, "side"] = _sd
            assoc.at[_idx, "dperp_m"] = round(_dp, 1)
            assoc.at[_idx, "seg_idx"] = _sg
            assoc.at[_idx, "method"] = "seg_recover"
            review.append({"aux_idx": _aid, "sub_no": int(_sn),
                           "note": f"汇聚带带籍恢复（2026-10-13 规则）：对 "
                                   f"seg{_old_seg} 带外 {_d0:.1f}m，对 seg{_sg} "
                                   f"带内 {_dm:.1f}m——判为该段所属"})
            _n_rec += 1
        elif len(_cands) > 1:
            _n_rec_amb += 1
            review.append({"aux_idx": _aid, "sub_no": int(_sn),
                           "note": f"带籍恢复存疑：同实体多段带内候选 "
                                   f"{[c[0] for c in _cands]}——不恢复，保留疑问"})
    if _n_rec or _n_rec_amb:
        print(f"汇聚带带籍恢复: {_n_rec} 点（规则化）"
              f"{' / 多候选存疑 ' + str(_n_rec_amb) + ' 点' if _n_rec_amb else ''}")
    assoc["dist_band_ok"] = [
        "" if (str(sn) not in band or (r_.dist_m is not None and
                                       band[str(sn)][0] <= float(r_.dist_m) <= band[str(sn)][1]))
        else "out"
        for sn, r_ in zip(assoc["sub_no"], assoc.itertuples(index=False))]
    n_out = int((assoc["dist_band_ok"] == "out").sum())
    print(f"带外点: {n_out}（审查登记）")
    if _point_excl_deferred:
        assoc = assoc[~assoc["aux_idx"].astype(str).isin(set(_point_excl))].copy()
        aux_cat = aux_cat[~aux_cat["_src_id"].astype(str).isin(set(_point_excl))].copy()
        print(f"   点级排除出池：{sorted(_point_excl)}（{len(_point_ledger)} 点；"
              "距离带中位数及既有成员带籍保持基线，原生不删改）")
    # 孤儿闸（2026-09-29 严格化补）：距链超 2×中位=太远排除（异常册，
    # 不归属不参与三联体）——与逐段基线 orphan 闸同口径
    assoc["status_note"] = ""
    _n_orphan = 0
    for _idx in assoc[assoc["kind"] == "symbol"].index:
        _sn = str(int(assoc.at[_idx, "sub_no"]))
        _d = assoc.at[_idx, "dist_m"]
        if _sn not in band or _d is None or str(_d).strip() in ("", "nan"):
            continue
        if int(assoc.at[_idx, "aux_idx"]) in _pair_member_ids:
            continue  # 显式组合成员的距离由用户裁定，不由自动孤儿闸撤销
        if float(_d) > 2 * _med_of[_sn]:
            assoc.at[_idx, "status_note"] = "orphan"
            _n_orphan += 1
    if _n_orphan:
        print(f"孤儿闸排除（>2×中位）: {_n_orphan} 点")
    # 归属歧义（2026-09-29 用户裁定）：a 点距离≥2 条断层均在带内→归属置信度降低
    _n_ambig = _n_ambig_b = 0
    assoc["direction_n"] = 0
    assoc["direction_fids"] = ""
    assoc["direction_metrics"] = ""
    assoc["direction_status"] = "not_evaluated"
    _direction_metric_map = {}
    for _idx in assoc[assoc["sub_no"].isin([1281, 1894])].index:
        _sn = str(int(assoc.at[_idx, "sub_no"]))
        _pt = wt.iloc[int(assoc.at[_idx, "aux_idx"])].geometry
        if _sn not in band:
            continue
        _lo, _hi = band[_sn]
        _pt_m = _pm(_pt)
        _da = pd.to_numeric(pd.Series([assoc.at[_idx, "dip_az"]]),
                            errors="coerce").iloc[0]
        _n = 0
        _strong = []
        _mmap = {}
        for _fid, _ch in chains_m.items():
            _d = _ch.distance(_pt_m)
            if not _lo <= _d <= _hi:
                continue
            _n += 1
            _measure, _ok = directional_chain_metric(_sn, _da, _pt_m, _ch)
            _mmap[_fid] = _measure
            if _ok:
                _strong.append(_fid)
        assoc.at[_idx, "n_chains_band"] = _n
        assoc.at[_idx, "direction_n"] = len(_strong)
        assoc.at[_idx, "direction_fids"] = "|".join(_strong)
        assoc.at[_idx, "direction_metrics"] = "|".join(
            f"{fid}:{measure:.3f}" for fid, measure in _mmap.items()
            if measure is not None)
        _direction_metric_map[int(assoc.at[_idx, "aux_idx"])] = _mmap
        assoc.at[_idx, "direction_status"] = direction_status_from_candidates(
            _n, _strong, str(assoc.at[_idx, "fault_id"]))
        if _n >= 2:
            if _sn == "1281":
                _n_ambig += 1
            else:
                _n_ambig_b += 1
    print(f"a 归属歧义（≥2 链带内）: {_n_ambig} 点 / b: {_n_ambig_b} 点（置信度降低）")

    # 中位数最近优先（2026-10-02 用户裁定「接受中位数最近≠纯最近规则」）：
    # 带内多链归属时，取距离最接近类中位数的链（ID201 冻结原则「候选竞争
    # 接近平均距离优先，非单纯最近段」恢复）；纯最近链仅当中位数最近时保持。
    # 改属者 method=median_pref + 审查册留痕；后续判别/重归属基于新归属。
    # 交互裁定（2026-10-02 用户「a1690 不能回 F089，维持现状」）：本规则为
    # 归属倾向（先执行）；重归属组寻为后置覆盖（组优先）——a1690 型
    # 「组寻覆盖归属倾向」合法，维持现状时序。
    _n_med = 0
    for _idx in assoc[assoc["kind"] == "symbol"].index:
        if str(assoc.at[_idx, "method"] or "") == "seg_lock":
            continue  # 人工段锁定优先于后续中位数改属，禁止回写旧归属
        _sn = str(int(assoc.at[_idx, "sub_no"]))
        if _sn not in band:
            continue
        _pt = wt.iloc[int(assoc.at[_idx, "aux_idx"])].geometry
        _pt_m = _pm(_pt)
        _lo, _hi = band[_sn]
        _med = _med_of[_sn]
        _cands = []
        for _fid in chains_m:
            _d = chains_m[_fid].distance(_pt_m)
            if _lo <= _d <= _hi:
                _cands.append((abs(_d - _med), _d, _fid))
        if len(_cands) < 2:
            continue
        _cands.sort()
        if _cands[0][2] == assoc.at[_idx, "fault_id"]:
            continue  # 纯最近=中位数最近者保持
        _old_fid = assoc.at[_idx, "fault_id"]
        _fid = _cands[0][2]
        _dm = _cands[0][1]
        _s_, _side_, _dp = _arc_side(chains[_fid], _pt, LON_M, LAT_M)
        assoc.at[_idx, "fault_id"] = _fid
        assoc.at[_idx, "dist_m"] = round(_dm, 1)
        assoc.at[_idx, "arc_s"] = round(_s_, 0)
        assoc.at[_idx, "side"] = int(_side_) if _side_ is not None else None
        assoc.at[_idx, "dist_band_ok"] = ""
        assoc.at[_idx, "method"] = "median_pref"
        # 段索引必须落在新归属实体内（2026-10-02 b1718 案：中位数改属
        # 跨断层——b1718 全局最近段 23 属 F052 而归属 F071，build 按段
        # 键接把平面挂到 F052，GML 与判别矛盾）；取新实体段集中最近者。
        # 初始 chain_nearest 无此问题（最近段必属最近链，数学保证）。
        assoc.at[_idx, "seg_idx"] = min(
            (int(_sg) for _sg in ent[ent["fault_id"] == _fid]["seg_idx"]),
            key=lambda _sg: fl_m.iloc[_sg].distance(_pt_m))
        review.append({"aux_idx": int(assoc.at[_idx, "aux_idx"]), "sub_no": int(_sn),
                       "note": f"中位数最近优先：{_old_fid}@{float(assoc.at[_idx, 'dist_m']) - _dm + _dm:.0f}m"
                               f" 改属 {_fid}（距中位 {abs(_dm - _med):.0f}m 更近）"})
        _n_med += 1
    if _n_med:
        print(f"中位数最近优先: {_n_med} 点改属（带内多链取距中位数最近者）")

    # 倾向侧约定校验（2026-10-03 用户裁定「该断层倾向指示点应归属 F171」
    # + 全幅实证 97% 的 b 箭头位于倾向侧）：**仅作用 1894（b）箭头**——
    # 1281（a）双短线的侧别由三联体判别管辖（dip_az 公式不同）、0 号为
    # 文本注记，均不适用本约定。b 箭头应位于归属断层的倾向一侧——射线
    # （线→点）方位与 dip_az 差 >90° 即违反约定；违反者在带内/邻近链中
    # 按「射线≈倾向（≤45°）」重寻宿主，唯一候选自动改属
    # （method=dip_side）、多候选/无候选维持原归属——全部入审查册待裁定。
    def _ray_bearing(chain, pt):
        _foot = chain.interpolate(chain.project(pt))
        return (math.degrees(math.atan2(pt.x - _foot.x, pt.y - _foot.y)) % 360.0)

    def _angdiff(a, b):
        return min(abs(a - b), 360.0 - abs(a - b))

    _n_dip = _n_dip_hold = _n_dip_multi = _n_dip_none = 0
    for _idx in assoc.index:
        if str(assoc.at[_idx, "kind"]) != "symbol":
            continue
        if str(int(assoc.at[_idx, "sub_no"])) != "1894":
            continue  # 约定仅适用 b 箭头
        try:
            _da = float(assoc.at[_idx, "dip_az"])
        except (TypeError, ValueError):
            continue
        if _da != _da:  # NaN
            continue
        _pt = wt.iloc[int(assoc.at[_idx, "aux_idx"])].geometry
        _fid0 = str(assoc.at[_idx, "fault_id"])
        _ch0 = chains.get(_fid0)
        if _ch0 is None:
            continue
        _rb0 = _ray_bearing(_ch0, _pt)
        if _angdiff(_rb0, _da) <= 90.0:
            continue  # 倾向侧 ✓
        # 违反约定：按带限与邻近段重寻宿主
        _sn = str(int(assoc.at[_idx, "sub_no"]))
        _lo, _hi = band.get(_sn, (0.0, 500.0))
        _pt_m = _pm(_pt)
        _cands = []
        for _fid in chains_m:
            _d = chains_m[_fid].distance(_pt_m)
            if _d > max(_hi, 1000.0):
                # 搜索带 1km（aux64 案：真宿主 525m 恰超 500m 硬截断；
                # 唯一候选才自动改属，放宽带不外溢）
                continue
            _rb = _ray_bearing(chains[_fid], _pt)
            if _angdiff(_rb, _da) <= 45.0:
                _cands.append((_d, _rb, _fid))
        if len(_cands) == 1 and _cands[0][2] != _fid0:
            _d, _rb, _fid = _cands[0]
            _s_, _side_, _dp = _arc_side(chains[_fid], _pt, LON_M, LAT_M)
            assoc.at[_idx, "fault_id"] = _fid
            assoc.at[_idx, "dist_m"] = round(_d, 1)
            assoc.at[_idx, "arc_s"] = round(_s_, 0)
            assoc.at[_idx, "side"] = int(_side_) if _side_ is not None else None
            assoc.at[_idx, "dist_band_ok"] = ""
            assoc.at[_idx, "method"] = "dip_side"
            assoc.at[_idx, "seg_idx"] = min(
                (int(_sg) for _sg in ent[ent["fault_id"] == _fid]["seg_idx"]),
                key=lambda _sg: fl_m.iloc[_sg].distance(_pt_m))
            review.append({"aux_idx": int(assoc.at[_idx, "aux_idx"]),
                           "sub_no": int(_sn),
                           "note": (f"倾向侧约定：{_fid0} 侧射线 {_rb0:.0f}° "
                                    f"vs 倾向 {_da:.0f}°（反侧），改属 {_fid}"
                                    f"（射线 {_rb:.0f}° 差 "
                                    f"{_angdiff(_rb, _da):.0f}°）")})
            _n_dip += 1
        elif len(_cands) > 1:
            review.append({"aux_idx": int(assoc.at[_idx, "aux_idx"]),
                           "sub_no": int(_sn),
                           "note": (f"倾向侧约定违反（{_fid0} 反侧 "
                                    f"{_angdiff(_rb0, _da):.0f}°）但符合约定"
                                    f"候选 {len(_cands)} 个（"
                                    f"{'/'.join(c[2] for c in _cands[:4])}）"
                                    f"——维持原归属待裁定")})
            _n_dip_multi += 1
        else:
            review.append({"aux_idx": int(assoc.at[_idx, "aux_idx"]),
                           "sub_no": int(_sn),
                           "note": (f"倾向侧约定违反（{_fid0} 反侧 "
                                    f"{_angdiff(_rb0, _da):.0f}°）且无符合约定"
                                    f"宿主——维持原归属待裁定")})
            _n_dip_none += 1
        _n_dip_hold += 1
    if _n_dip or _n_dip_multi or _n_dip_none:
        print(f"倾向侧约定: 改属 {_n_dip} 点 / 多候选维持 {_n_dip_multi} / "
              f"无候选维持 {_n_dip_none}")

    # 倾角注释类别闭合（2026-12-06 用户定版）：普通地层产状注记与断层倾角
    # 注记不得混淆竞争。只有断层类、辅助点类或图幅显式配置的注记可进入
    # 断层配对；普通产状仅进入普通产状链，空间邻近不构成跨类证据。
    _aux_text = aux_cat[(aux_cat["symbol_no"].astype(int) == 0)
                        & (aux_cat.apply(native_annotation_text, axis=1).str.strip() != "")]
    # 断层类注记类目泛化（2026-10-13 K46C001003 案：「断层倾角」vs「断层注释」
    # 类目词幅际变体——类目词字面主义与码值字面主义同戒）：凡含「断层」且
    # 含 注释/倾角/注记 的类目皆入断层注记池（symbol_no=0 且 CHFCED 非空）
    _fault_cls_mask = (wt["CHFCEC"].astype(str).str.contains("断层")
                       & wt["CHFCEC"].astype(str).str.contains("注释|倾角|注记"))
    _fault_txt = wt[_fault_cls_mask
                    & (wt["symbol_no"].astype(int) == 0)
                    & (wt.apply(native_annotation_text, axis=1).str.strip() != "")]
    # 2026-11-25 I44 用户确认：原生“花纹”符号的50/60/70注记位于
    # “说明注释”。仅经图幅级 profile 显式登记并通过同色同层闸才加入；
    # 不改变其他图幅对通用注记类别的解释。
    _configured_txt = configured_dip_annotation_pool(wt, aux_cat, prof)
    _has_configured_pool = bool(
        getattr(prof, "aux_dip_annotation_categories", None) or [])
    if len(_aux_text) or len(_fault_txt) or _has_configured_pool:
        num_cat = pd.concat([_fault_txt, _aux_text, _configured_txt])
        num_cat = num_cat.drop_duplicates(subset=["_src_id"], keep="first")
        print(f"倾角注释池: 断层类 {len(_fault_txt)} + 辅助点类 {len(_aux_text)}"
              f" + 图幅登记类 {len(_configured_txt)}"
              f"（普通产状注记不进入断层倾角池，类别闭合、无跨类空间竞争）")
    else:
        # 普通产状注释的历史回退通道废止；无断层类／配置注记时倾角留空。
        num_cat = wt.iloc[0:0]
    num_cat = num_cat.copy()
    num_cat["pair_rule"] = ("primary_fault_or_configured_category"
                            if len(_aux_text) or len(_fault_txt) or _has_configured_pool
                            else "")
    _general_path = sh.root / "geojson/L0/LDZOFBA016.WT.geojson"
    _general_att = gpd.read_file(_general_path) if _general_path.exists() else None
    from .dip_adjudications import (build_dip_annotation_class_audit,
                                    load_dip_annotation_adjudications)
    _dip_adjudications = load_dip_annotation_adjudications(
        sh.root, sheet_key, wt, _general_att)
    if _dip_adjudications:
        num_cat = num_cat[~num_cat._src_id.astype(int).isin(_dip_adjudications)]
    _class_audit = build_dip_annotation_class_audit(
        wt, set(num_cat._src_id.astype(int)), _dip_adjudications)
    if len(_class_audit):
        _class_audit.to_csv(outdir / f"_fault_dip_annotation_class_audit_{sheet_key}.csv",
                            index=False, encoding="utf-8-sig")
    print(f"倾角注记类别闭合审计：{len(_class_audit)} 条；"
          f"断层池 {int(_class_audit.fault_dip_eligible.sum()) if len(_class_audit) else 0}；"
          f"人工普通产状归属 {len(_dip_adjudications)}")
    pairs_rows, anomalies = [], []
    # 编图噪声距离闸（2026-10-11 用户裁定「加入距离约束，排除此类编图噪声，
    # 归入编图错误项，记入置信度文件」——L45C003004-1630 案机制化）：
    # 辅助点距归属断层链超绝对上限 500m（钩线带顶=国标样式最大合法测量距
    # 离）者无测量角色→编图错误项：整排出判别/配对/钩池（距离确定性闸，
    # 无自引用振荡风险）+异常册登记 status=editing_noise（非 confirmed_error，
    # 不触发次轮自排除——闸本身每轮确定性生效）；与孤儿闸（2×中位相对闸）
    # 互补：孤儿闸管带内码，本闸管绝对脱线
    AUX_NOISE_DIST_M = 500.0
    _dn = pd.to_numeric(assoc["dist_m"], errors="coerce")
    _noise_idx = [i for i in assoc.index
                  if _dn.loc[i] is not None and not pd.isna(_dn.loc[i])
                  and float(_dn.loc[i]) > AUX_NOISE_DIST_M
                  and int(assoc.at[i, "aux_idx"]) not in _pair_member_ids]
    if _noise_idx:
        # 两级分类（2026-10-11 用户裁定细化）：允许极少数孤立点作为**编图
        # 噪声**存在；分布过于离散偏离断层的点群=**系统性编图偏差**——
        # 判据：某符号码的脱线点占其总点数 ≥50%（该码用法规整性偏离）
        _tot_code = assoc["sub_no"].astype(str).value_counts().to_dict()
        _det_code = {}
        for _i in _noise_idx:
            _det_code.setdefault(str(assoc.at[_i, "sub_no"]), []).append(_i)
        _cls_of = {}
        for _sn, _rows in _det_code.items():
            _cls_of[_sn] = ("systematic_deviation"
                            if len(_rows) / max(1, _tot_code.get(_sn, 1)) >= 0.5
                            else "editing_noise")
        _noise_aux = []
        _n_sys = 0
        for _i in _noise_idx:
            _ai = int(assoc.at[_i, "aux_idx"])
            _sn = str(assoc.at[_i, "sub_no"])
            _noise_cls = _cls_of[_sn]
            _n_sys += (_noise_cls == "systematic_deviation")
            _noise_aux.append(_ai)
            anomalies.append({
                "aux_idx": _ai, "kind": str(assoc.at[_i, "kind"]),
                "reason": (f"系统性编图偏差：{_sn} 码点群主体脱线"
                           if _noise_cls == "systematic_deviation" else
                           f"编图噪声：孤立脱线点") +
                          f"（距归属断层 {float(assoc.at[_i, 'dist_m']):.0f}m "
                          f"超 {AUX_NOISE_DIST_M:.0f}m 绝对测量带上限，"
                          f"不属断层辅助点/性质点——距离约束规则）",
                "status": _noise_cls})
        assoc = assoc.drop(index=_noise_idx)
        aux_cat = aux_cat[~aux_cat.index.isin(_noise_aux)]
        print(f"编图噪声距离闸：{len(_noise_idx)} 点超 {AUX_NOISE_DIST_M:.0f}m → "
              f"编图噪声 {len(_noise_idx) - _n_sys} / 系统性编图偏差 {_n_sys}"
              f"（出池+异常册+置信度文件）")
    # 普通产状数字不参与断层倾角候选或反证竞争。逐注记类别审计已在上方
    # 写出；人工归属裁定只确认真实普通产状宿主，不触发空间配对。
    if len(num_cat):
        b_pts = {}
        for _, r in assoc[assoc["sub_no"] == 1894].iterrows():
            pt = wt.iloc[int(r["aux_idx"])].geometry
            # sg=归属段 _src_id（文档契约 {aux_idx:(x,y,seg_idx)}——
            # 值匹配佐证按段级 GZECE 比对；原实体 int 致值匹配空转）
            _sg = int(float(r["seg_idx"])) if str(r["seg_idx"]).strip()                 not in ("", "nan", "None") else None
            b_pts[int(r["aux_idx"])] = (pt.x, pt.y, _sg)
        nums = []
        for _, r in num_cat.iterrows():
            annotation_text = native_annotation_text(r)
            measurement = parse_fault_dip_annotation(annotation_text)
            if measurement is None:
                # 噪声收紧（2026-09-29）：仅登记 b 点 2km 内的不可解析注释——
                # 英吉沙产状注释类含大量非断层倾角注记，远场者非配对候选
                if any(math.hypot((r.geometry.x - bx) * LON_M,
                                  (r.geometry.y - by) * LAT_M) <= PAIR_MAX_M
                       for bx, by, _fid_i in b_pts.values()):
                    anomalies.append({"aux_idx": int(r["_src_id"]), "kind": "number",
                                      "reason": f"倾角文本不可解析: {annotation_text!r}"})
                continue
            nums.append({"aux_idx": int(r["_src_id"]), "x": r.geometry.x,
                         "y": r.geometry.y, "dip": measurement.lower,
                         "dip_hi": measurement.upper, "dip_raw": measurement.raw,
                         "dip_kind": measurement.kind,
                         "annotation_category": str(r.get("CHFCEC") or ""),
                         "pair_rule": str(r.get("pair_rule") or "")})
        # 值匹配佐证（2026-09-26 用户定规则落地：|dip−GZECE|≤2° 为留配
        # 佐证——449「70」≡GZECE=70 型精确命中优先于纯距离）
        _gzece_of_seg = {}
        for _si, _row in fl.iterrows():
            try:
                _dv = float(_row.get("GZECE") or 0)
            except (TypeError, ValueError):
                _dv = 0.0
            if _dv > 0:
                _gzece_of_seg[int(_row.get("_src_id", _si))] = _dv
        _pair_limit = min(PAIR_MAX_M, float(getattr(
            prof, "aux_dip_annotation_max_pair_m", PAIR_MAX_M)))
        out = pair_dip_annotations(nums, b_pts, LON_M, LAT_M,
                                   max_pair_m=_pair_limit,
                                   gzece_of_seg=_gzece_of_seg)
        for _column in ("dip_annotation_id", "dip_pair_rule"):
            if _column not in assoc:
                assoc[_column] = ""
        for p in out:
            if p.get("anomaly"):
                anomalies.append({"aux_idx": p["aux_idx"], "kind": "number",
                                  "reason": f"配对异常: {p.get('anomaly')}"})
                continue
            bidx = int(p["paired_b"])
            pairs_rows.append({
                "num_idx": p["aux_idx"], "dip": p.get("dip"),
                "dip_hi": p.get("dip_hi"), "dip_raw": p.get("dip_raw", ""),
                "dip_kind": p.get("dip_kind", ""),
                "annotation_category": p.get("annotation_category", ""),
                "pair_rule": p.get("pair_rule", ""),
                "seg_num": "", "idx1894": bidx, "seg_1894": "",
                "dist_m": p["dist_m"], "same_seg": "",
            })
            assoc.loc[assoc["aux_idx"] == bidx, "dip"] = p.get("dip")
            assoc.loc[assoc["aux_idx"] == bidx, "dip_annotation_id"] = str(p["aux_idx"])
            assoc.loc[assoc["aux_idx"] == bidx, "dip_pair_rule"] = p.get("pair_rule", "")
            assoc.loc[assoc["aux_idx"] == bidx, "dip_hi"] = p.get("dip_hi")
            assoc.loc[assoc["aux_idx"] == bidx, "dip_raw"] = p.get("dip_raw", "")
            assoc.loc[assoc["aux_idx"] == bidx, "dip_kind"] = p.get("dip_kind", "")
    if pairs_rows:
        _pdf = pd.DataFrame(pairs_rows).sort_values("num_idx")
        # 最优 1:1 指派（2026-09-29 b110/b109 案）：本幅有效距离闸内
        # 所有 b×注释建簇后求最小总距配对——原库贪婪序依赖致次优
        # （18°→b109 922m 而 22° 仅 633m；交换后总距 1502→1267m）。
        # 簇≤8 节点穷举全局最优；更大簇保留库配对（贪婪）。
        from itertools import permutations as _perm
        _b_rows = assoc[assoc["sub_no"] == 1894]
        _b_pos = {int(r_.aux_idx): wt.iloc[int(r_.aux_idx)].geometry
                  for r_ in _b_rows.itertuples(index=False)}
        _n_all = pd.DataFrame(nums)
        _n_pos = {int(r_.aux_idx): wt.iloc[int(r_.aux_idx)].geometry
                  for r_ in _n_all.itertuples(index=False)}
        # 有效距离闸内候选边 → 连通簇；图幅配置只能收紧全局2km上限。
        _par = {}
        def _fnd(x):
            while _par[x] != x:
                _par[x] = _par[_par[x]]
                x = _par[x]
            return x
        for _b_, _bg in _b_pos.items():
            _par[("b", _b_)] = ("b", _b_)
        for _n_, _ng in _n_pos.items():
            _par[("n", _n_)] = ("n", _n_)
        for _b_, _bg in _b_pos.items():
            for _n_, _ng in _n_pos.items():
                _d = math.hypot((_bg.x - _ng.x) * LON_M, (_bg.y - _ng.y) * LAT_M)
                if _d <= _pair_limit:
                    _par[_fnd(("b", _b_))] = _fnd(("n", _n_))
        _clusters = {}
        for _k in _par:
            _clusters.setdefault(_fnd(_k), []).append(_k)
        _newpairs, _nswap = {}, 0
        _pairs_orig = {int(r_.idx1894): (int(r_.num_idx), float(r_.dist_m))
                       for r_ in pd.DataFrame(pairs_rows).itertuples(index=False)}
        for _comp in _clusters.values():
            _bs = sorted(k[1] for k in _comp if k[0] == "b")
            _ns = sorted(k[1] for k in _comp if k[0] == "n")
            if not _bs or not _ns:
                continue
            if len(_bs) + len(_ns) > 8:
                for _b_ in _bs:  # 大簇保留库配对
                    if _b_ in _pairs_orig:
                        _newpairs[_b_] = _pairs_orig[_b_]
                continue
            _nmap = {(_b_, _n_): math.hypot(
                (_b_pos[_b_].x - _n_pos[_n_].x) * LON_M,
                (_b_pos[_b_].y - _n_pos[_n_].y) * LAT_M)
                for _b_ in _bs for _n_ in _ns
                if math.hypot((_b_pos[_b_].x - _n_pos[_n_].x) * LON_M,
                              (_b_pos[_b_].y - _n_pos[_n_].y) * LAT_M) <= _pair_limit}
            # 审计捕获（n421 2262m 案）：候选矩阵必须 ≤本幅有效距离闸过滤——
            # 簇经闸内边连通，但簇内点对可能超闸（传递连通）；
            # 原实现簇内无过滤，超闸配对混入指派
            # b 子集 × 注释排列全局最小总距（2026-10-02 b1778/b1699 案）：
            # 原实现 b 固定取排序前 _m 个——簇内 b 多于注释时（2b:1n），
            # 较近候选（b1778←1754 368m）从未进入搜索空间，客观选中下标
            # 较小者（b1699←1754 699m）；子集选择必须入优化变量
            from itertools import combinations as _comb
            _best = None
            _m = min(len(_bs), len(_ns))
            for _bsub in _comb(_bs, _m):
                for _p in _perm(_ns, _m):
                    if any((_bsub[i], _p[i]) not in _nmap for i in range(_m)):
                        continue  # 超闸边不可用
                    _c = sum(_nmap[(_bsub[i], _p[i])] for i in range(_m))
                    if _best is None or _c < _best[0]:
                        _best = (_c, _bsub, _p)
            if _best is not None:
                _, _bsub, _p = _best
                for _i, _b_ in enumerate(_bsub):
                    _newpairs[_b_] = (_p[_i], round(_nmap[(_b_, _p[_i])], 1))
        for _b_, (_n_new, _d_new) in _newpairs.items():
            _n_old, _d_old = _pairs_orig.get(_b_, (None, None))
            if _n_old is not None and _n_old != _n_new:
                _nswap += 1
                anomalies.append({"aux_idx": _n_old, "kind": "number",
                                  "reason": f"最优指派交换: b{_b_} 注释 {_n_old}→{_n_new}"
                                            f"（{_d_old:.0f}m→{_d_new:.0f}m）"})
        if _nswap:
            print(f"最优 1:1 指派: {_nswap} 处交换（最小总距）")
        _pdf = pd.DataFrame([
            {"num_idx": _n_, "dip": None, "seg_num": "", "idx1894": _b_,
             "seg_1894": "", "dist_m": _d_, "same_seg": ""}
            for _b_, (_n_, _d_) in sorted(_newpairs.items())])
        _measurement_by_num = {int(_n_["aux_idx"]): _n_ for _n_ in nums}
        for _column, _default in (("dip", None), ("dip_hi", None),
                                  ("dip_raw", ""), ("dip_kind", ""),
                                  ("annotation_category", ""), ("pair_rule", "")):
            _pdf[_column] = [
                _measurement_by_num.get(int(x), {}).get(_column, _default)
                for x in _pdf["num_idx"]]
        # 1:1 硬约束后置强制（2026-09-29）：共享 b 保留最近注释、其余隔离
        # 登记（库尔干先例：共享 b 隔离交裁定；此处远者剔除+注记）
        _dupb = _pdf[_pdf.duplicated("idx1894", keep=False)]
        if len(_dupb):
            _keep = _pdf.groupby("idx1894", sort=False)["dist_m"].apply(
                lambda x: x.astype(float).idxmin()).values
            _drop = _dupb[~_dupb.index.isin(_keep)]
            for _, _dr in _drop.iterrows():
                anomalies.append({"aux_idx": int(_dr["num_idx"]),
                                  "kind": "number",
                                  "reason": f"共享 b{_dr['idx1894']} 隔离："
                                            f"距 {_dr['dist_m']}m 较远剔除"})
            _pdf = _pdf[~_pdf.index.isin(_drop.index)]
            print(f"1:1 后置强制: 共享 b {_dupb['idx1894'].nunique()} 例"
                  f"（剔除 {len(_drop)} 条远注释）")
        # 丢对审计（2026-10-02 b1778/b1699 案）：库配对有对而最终指派无的
        # b——原实现只审计交换（遍历 _newpairs），丢对分支无声漏记
        _pdf_b = set(_pdf["idx1894"].astype(int))
        _n_drop = 0
        for _b_, (_n_old, _d_old) in _pairs_orig.items():
            if _b_ in _pdf_b:
                continue
            _n_new_b = next((int(r_.idx1894) for r_ in
                             _pdf[_pdf["num_idx"] == _n_old].itertuples(index=False)
                             if int(r_.idx1894) != _b_), None)
            _n_drop += 1
            anomalies.append({"aux_idx": _b_, "kind": "symbol",
                              "reason": f"最优指派移除配对: b{_b_} 原注释 {_n_old}"
                                        f"（{_d_old:.0f}m）"
                                        + (f"——注释改配 b{_n_new_b}" if _n_new_b else "")})
        if _n_drop:
            print(f"最优 1:1 指派: {_n_drop} 处移除（b 多于注释簇，注释改配较近 b）")
        # assoc.dip 统一写回（2026-10-02 b1778/b1699 案）：1:1 以最终指派
        # （_pdf）为唯一权威——原实现库配对写 assoc、最优指派只写 pairs 表，
        # build 双通道读出同一注释倾角（b1699 经 pairs、b1778 经 assoc 残留）
        for _r_ in _pdf.itertuples(index=False):
            assoc.loc[assoc["aux_idx"] == int(_r_.idx1894), "dip"] = (
                float(_r_.dip) if _r_.dip is not None else None)
            assoc.loc[assoc["aux_idx"] == int(_r_.idx1894), "dip_hi"] = (
                float(_r_.dip_hi) if pd.notna(_r_.dip_hi) else None)
            assoc.loc[assoc["aux_idx"] == int(_r_.idx1894), "dip_raw"] = str(_r_.dip_raw or "")
            assoc.loc[assoc["aux_idx"] == int(_r_.idx1894), "dip_kind"] = str(_r_.dip_kind or "")
            assoc.loc[assoc["aux_idx"] == int(_r_.idx1894), "dip_annotation_id"] = str(int(_r_.num_idx))
            assoc.loc[assoc["aux_idx"] == int(_r_.idx1894), "dip_pair_rule"] = str(_r_.pair_rule or "")
        for _b_ in set(_pairs_orig) - _pdf_b:
            assoc.loc[assoc["aux_idx"] == _b_, "dip"] = None
            assoc.loc[assoc["aux_idx"] == _b_, "dip_hi"] = None
            assoc.loc[assoc["aux_idx"] == _b_, "dip_raw"] = ""
            assoc.loc[assoc["aux_idx"] == _b_, "dip_kind"] = ""
            assoc.loc[assoc["aux_idx"] == _b_, "dip_annotation_id"] = ""
            assoc.loc[assoc["aux_idx"] == _b_, "dip_pair_rule"] = ""
        _pdf.to_csv(outdir / f"fault_aux_number_{prof.b_symbol_raw}_pairs.csv",
                    index=False, encoding="utf-8-sig")
    print(f"配对: {len(pairs_rows)} 注释 / b 覆盖 "
          f"{assoc['dip'].notna().sum()}/{int((assoc['sub_no'] == 1894).sum())}")

    bsub = assoc[(assoc["sub_no"] == 1894)
                 & (assoc["status_note"].astype(str) != "orphan")]
    asub = assoc[(assoc["sub_no"] == 1281)
                 & (assoc["status_note"].astype(str) != "orphan")]
    # 角色歧义闸（2026-10-11 用户裁定「冗余类似语义辅助点共存→判定无法解析、
    # 保留疑问、不冒进解析」）：池内存在与 a 码（1281）尺寸同族（高宽差 ≤30%）
    # 的其它符号码时——a 角色归属歧义（如 1283/1281 并存案），本幅产状测量
    # 点语义**判定无法解析**：全部三联体降级存疑「角色歧义（无法解析）」、
    # 登记审查册；冗余码经图例/裁定排除后歧义消除照常解析（L45C003004 经
    # 1283=编图系统错误排除后即此态）
    _ROLE_AMBIG = ""
    _a_hw = [wt.iloc[int(r["aux_idx"])] for _, r in asub.iterrows()]
    if _a_hw:
        _ah = sorted(g.height for g in _a_hw)[len(_a_hw) // 2]
        _aw = sorted(g.width for g in _a_hw)[len(_a_hw) // 2]
        _redundant = []
        # 仅符号点参与（sub_no=0 文本注记非 tick 候选，不入同族检测）；
        # 已裁定注册码（no_parse/not_hook/fault_breccia_marker 等非 a 角色）
        # 语义已定、非 a 竞争者——豁免同族扫描（2026-10-13 K46C001003-1827
        # 断层角砾岩案：裁定落地即歧义解除，与 1283 排除案同构）
        # 几何身份先于尺寸：168三角闭合标记等明确非a字形不得仅因高宽相近
        # 阻断全幅产状；double_tick、complex或未知字形仍进入尺寸歧义闸。
        for _sn in sorted({int(x) for x in assoc["sub_no"] if int(x) not in (0, 1281, 1894)}
                          - _adjud):
            if not a_role_competition_allowed(_cls.get(str(_sn), "")):
                continue
            _rows = [wt.iloc[int(r["aux_idx"])] for _, r in
                     assoc[assoc["sub_no"] == _sn].iterrows()]
            if not _rows:
                continue
            _h = sorted(g.height for g in _rows)[len(_rows) // 2]
            _w = sorted(g.width for g in _rows)[len(_rows) // 2]
            if _ah and _aw and abs(_h - _ah) / _ah <= 0.3 \
                    and abs(_w - _aw) / _aw <= 0.3:
                _redundant.append(_sn)
        if _redundant:
            _ROLE_AMBIG = (f"角色歧义（无法解析）：{_redundant} 与 1281 同族冗余"
                           f"——保留疑问不冒进解析（2026-10-11 用户裁定）")
            review.append({"aux_idx": 0, "sub_no": 0, "note": _ROLE_AMBIG})
            print(f"   ⚠ {_ROLE_AMBIG}")
    seg_gzeeb = {i: str(fl.iloc[i].get("GZEEB") or "").zfill(2) for i in range(len(fl))}
    trip_rows = []  # review 已提前初始化（中位数优先块）
    _trace_root = os.environ.get("G4C_AUX_TRACE_DIR", "").strip()

    def _trace_triplets(stage: str):
        """Optional stage snapshots for rule forensics; zero effect by default."""
        if not _trace_root:
            return
        target = Path(_trace_root)
        target.mkdir(parents=True, exist_ok=True)
        frame = pd.DataFrame(trip_rows)
        frame.to_csv(target / f"{stage}.csv", index=False, encoding="utf-8-sig")
        counts = Counter((str(r.get("form", "")), str(r.get("verdict", "")))
                         for r in trip_rows)
        print(f"AUX_TRACE {stage}: {dict(counts)}")

    for fid, grp in bsub.groupby("fault_id"):
        agrp = asub[asub["fault_id"] == fid]
        if not len(agrp):
            continue
        for _, b in grp.iterrows():
            b_id = int(b["aux_idx"])
            up = [a for a in agrp.itertuples(index=False)
                  if a.arc_s < b["arc_s"] and b["arc_s"] - a.arc_s <= ARM_MAX_M]
            dn = [a for a in agrp.itertuples(index=False)
                  if a.arc_s > b["arc_s"] and a.arc_s - b["arc_s"] <= ARM_MAX_M]
            arms = []
            if up:
                arms.append(min(up, key=lambda a: b["arc_s"] - a.arc_s))
            if dn:
                arms.append(min(dn, key=lambda a: a.arc_s - b["arc_s"]))
            if not arms:
                review.append({"aux_idx": b_id, "sub_no": int(prof.b_symbol_raw),
                               "note": f"{fid} 臂长内无 1281（独立箭头）"})
                continue

            def _band_ok(row):
                sn = str(int(row.sub_no))
                return sn not in band or (band[sn][0] <= float(row.dist_m) <= band[sn][1])
            # a-b-a 合法硬约束（2026-09-29 用户终版）：两 a 必同侧——异侧两 a
            # 为**非法模式，禁止成组**（不构成有效地质语义）；只登记审查册，
            # b 落无运动模式。此闸先于一切判别序（带外短路也不放行）。
            _sl = [a.side for a in arms]
            if (len(arms) == 2 and _sl[0] is not None and _sl[1] is not None
                    and _sl[0] != _sl[1]):
                review.append({"aux_idx": b_id, "sub_no": int(prof.b_symbol_raw),
                               "note": f"{fid} 非法 a-b-a（两 a 异侧 "
                                       f"{_sl[0]}/{_sl[1]}）已禁止——不构成地质语义"})
                continue
            if not _band_ok(b):
                # b 带外：整组禁止（2026-09-29 严格化）——不发射、只登记审查
                # （带外归属者可经重归属移至带内合法链；无合法去处者留审查）
                _bad = [b_id] + [int(a_.aux_idx) for a_ in arms
                                 if not _band_ok(a_)]
                review.append({"aux_idx": b_id, "sub_no": int(prof.b_symbol_raw),
                               "note": f"{fid} 带外成员 {_bad}（距离偏离"
                                       f"中位数距离带）禁止成组"})
                continue
            _out_a = [a_ for a_ in arms if not _band_ok(a_)]
            if _out_a:
                # 主路 a-b 降级（2026-09-30 用户裁定，b1847 案）：a-b-a 候选含
                # 带外 a→剔除带外成员、降级 a-b——原生带内 b 就近认领伙伴
                # （a-b 模式空间紧邻原则），免于流入重归属阶段被远端低置信
                # b 抢占（b1962–a1850 3754m 跨距抢占 vs b1847–a1850 858m 紧邻）
                _keep = [a_ for a_ in arms if _band_ok(a_)]
                if not _keep:
                    review.append({"aux_idx": b_id, "sub_no": int(prof.b_symbol_raw),
                                   "note": f"{fid} 带外成员 {[int(a_.aux_idx) for a_ in arms]}"
                                           f"（距离偏离中位数距离带）禁止成组"})
                    continue
                review.append({"aux_idx": b_id, "sub_no": int(prof.b_symbol_raw),
                               "note": f"{fid} 带外 a {[int(x.aux_idx) for x in _out_a]}"
                                       f" 剔除→降级 a-b 成组（空间紧邻原则）"})
                arms = _keep
            gpt = wt.iloc[b_id].geometry
            dab = min(math.hypot((wt.iloc[int(a.aux_idx)].geometry.x - gpt.x) * LON_M,
                                 (wt.iloc[int(a.aux_idx)].geometry.y - gpt.y) * LAT_M)
                      for a in arms)
            if _ROLE_AMBIG:
                v = "存疑（角色歧义：无法解析）"
            elif dab < MIN_AB_M:
                v = "存疑（a-b 间距过近，几何退化）"
            elif b["side"] is None or any(a.side is None for a in arms):
                v = "存疑（点近线，侧别不可判）"
            else:
                sa = {a.side for a in arms}
                if b["side"] in sa:
                    v = "正断层产状点"
                else:
                    v = "逆断层产状点"
            _ambig = [int(a_.aux_idx) for a_ in arms
                      if (len(assoc[assoc["aux_idx"] == int(a_.aux_idx)])
                          and int(assoc[assoc["aux_idx"] == int(a_.aux_idx)]
                                  ["n_chains_band"].iloc[0]) >= 2)]
            _bambig = (len(assoc[assoc["aux_idx"] == b_id])
                       and int(assoc[assoc["aux_idx"] == b_id]
                               ["n_chains_band"].iloc[0]) >= 2)
            seg_of_b = int(b["seg_idx"])
            gtype = seg_gzeeb[seg_of_b]
            chk = ""
            if not v.startswith("存疑"):
                exp = "逆断层产状点" if gtype in EXPECT_REVERSE[sh.key] else ""
                if exp:
                    chk = "互证" if v == exp else "冲突"
                    if chk == "冲突":
                        review.append({"aux_idx": b_id, "sub_no": int(prof.b_symbol_raw),
                                       "note": f"GZEEB={gtype} 互验冲突（判别={v}）"})
            trip_rows.append({
                "fault_id": fid, "src": "chain_extracted",
                "a1281": "/".join(str(int(a.aux_idx)) for a in arms),
                "a1894": b_id,
                "sides_1281": "/".join(str(a.side) for a in arms),
                "side_1894": b["side"],
                "span_m": round(max([a.arc_s for a in arms] + [b["arc_s"]])
                                - min([a.arc_s for a in arms] + [b["arc_s"]])),
                "verdict": v,
                "form": "a-b-a" if len(arms) == 2 else "a-b",
                "gzeeb_check": chk + ("；a 归属歧义降信" if _ambig else "")
                + ("；b 归属歧义降信" if _bambig else "")
                + ("；带外成员剔除降级" if _out_a else ""),
            })
    _trace_triplets("01_main")
    # 二次判别（2026-09-30 用户裁定，b1714 案）：孤立的 b——本链带外
    # （超上限）、非孤儿、臂内有首判带内 a——允许上调距离上限至
    # (1+B_SECOND_HI_FRAC)×中位二次判别；判别序与主路一致（a-b-a 同侧
    # 合法闸/a-b≥200m/侧别噪声/同侧正异侧逆/GZEEB 互验）；发射组
    # src=second_pass 挂「二次判别带宽」注记；下限与孤儿闸不动
    _sp_hi = {sn: m * (1 + B_SECOND_HI_FRAC) for sn, m in _med_of.items()}
    _n_sp = 0
    _n_sp_long = 0
    _second_long_ablate = bool({"outband", "b_long_arm"} & {
        x.strip() for x in os.environ.get("G4C_ABLATE", "").split(",") if x.strip()})
    _used_a_second = {int(x) for _t in trip_rows
                      for x in str(_t["a1281"]).split("/") if str(x).strip()}
    _used_b_second = {int(_t["a1894"]) for _t in trip_rows
                      if str(_t.get("a1894") or "").strip()}
    for fid, grp in bsub.groupby("fault_id"):
        agrp = asub[asub["fault_id"] == fid]
        if not len(agrp) or "1894" not in band:
            continue
        for _, b in grp.iterrows():
            b_id = int(b["aux_idx"])
            if str(b["dist_band_ok"]) != "out":
                continue  # 仅首判带外 b
            _dm = float(b["dist_m"])
            if not (band["1894"][0] <= _dm <= _sp_hi["1894"]):
                continue  # 太近（下限不动）或超二次上限/孤儿——不救
            up = [a_ for a_ in agrp.itertuples(index=False)
                  if a_.arc_s < b["arc_s"] and b["arc_s"] - a_.arc_s <= ARM_MAX_M
                  and str(a_.dist_band_ok) != "out"]
            dn = [a_ for a_ in agrp.itertuples(index=False)
                  if a_.arc_s > b["arc_s"] and a_.arc_s - b["arc_s"] <= ARM_MAX_M
                  and str(a_.dist_band_ok) != "out"]
            arms = []
            if up:
                arms.append(min(up, key=lambda a_: b["arc_s"] - a_.arc_s))
            if dn:
                arms.append(min(dn, key=lambda a_: a_.arc_s - b["arc_s"]))
            _long_second = False
            _long_second_note = ""
            if not arms and not _second_long_ablate and b_id not in _used_b_second:
                # 增量长臂机会：原4km规则完全无伙伴时才启用；不替换已有a-b。
                # 双a均须带内且未占用，上下弧侧各自最近且唯一，三点方向强支持。
                _fault_len = chains_m[fid].length if fid in chains_m else 0.0
                _cap = outband_long_arm_cap_m(_fault_len)
                _up_long = [a_ for a_ in agrp.itertuples(index=False)
                            if a_.arc_s < b["arc_s"] and b["arc_s"] - a_.arc_s <= _cap
                            and str(a_.dist_band_ok) != "out"
                            and int(a_.aux_idx) not in _used_a_second]
                _dn_long = [a_ for a_ in agrp.itertuples(index=False)
                            if a_.arc_s > b["arc_s"] and a_.arc_s - b["arc_s"] <= _cap
                            and str(a_.dist_band_ok) != "out"
                            and int(a_.aux_idx) not in _used_a_second]
                _up_long.sort(key=lambda a_: b["arc_s"] - a_.arc_s)
                _dn_long.sort(key=lambda a_: a_.arc_s - b["arc_s"])
                if (_up_long and _dn_long
                        and not (len(_up_long) > 1 and math.isclose(
                            b["arc_s"] - _up_long[0].arc_s,
                            b["arc_s"] - _up_long[1].arc_s, abs_tol=1e-9))
                        and not (len(_dn_long) > 1 and math.isclose(
                            _dn_long[0].arc_s - b["arc_s"],
                            _dn_long[1].arc_s - b["arc_s"], abs_tol=1e-9))):
                    _long_arms = [_up_long[0], _dn_long[0]]
                    _pbm = _pm(wt.iloc[b_id].geometry)
                    _sheet_arms = [_pm(wt.iloc[int(a_.aux_idx)].geometry).distance(_pbm)
                                   for a_ in _long_arms]
                    _a_measures = [directional_chain_metric(
                        1281, a_.dip_az, _pm(wt.iloc[int(a_.aux_idx)].geometry),
                        chains_m.get(fid))[0] for a_ in _long_arms]
                    _b_measure = directional_chain_metric(
                        1894, b["dip_az"], _pbm, chains_m.get(fid))[0]
                    _long_verdict = second_pass_long_arm_verdict(
                        [a_.side for a_ in _long_arms], b["side"],
                        [_long_arms[0].arc_s, b["arc_s"], _long_arms[1].arc_s],
                        _sheet_arms, _fault_len, _a_measures, _b_measure)
                    if _long_verdict:
                        arms = _long_arms
                        _long_second = True
                        _long_second_note = (
                            f"带外b长臂二次判别：图面臂{_sheet_arms[0]:.0f}/"
                            f"{_sheet_arms[1]:.0f}m，弧臂"
                            f"{abs(_long_arms[0].arc_s-b['arc_s']):.0f}/"
                            f"{abs(_long_arms[1].arc_s-b['arc_s']):.0f}m，"
                            f"上限{_cap:.0f}m；双a带内未占用、同侧异弧位且候选唯一，"
                            f"三点方向强支持，weak=1")
            if not arms:
                continue  # 无带内 a 伙伴——独立箭头（审查册已在主路登记）
            _sl = [a_.side for a_ in arms]
            if (len(arms) == 2 and _sl[0] is not None and _sl[1] is not None
                    and _sl[0] != _sl[1]):
                review.append({"aux_idx": b_id, "sub_no": int(prof.b_symbol_raw),
                               "note": f"{fid} 非法 a-b-a（两 a 异侧 "
                                       f"{_sl[0]}/{_sl[1]}）二次判别同禁——不构成地质语义"})
                continue
            gpt = wt.iloc[b_id].geometry
            dab = min(math.hypot((wt.iloc[int(a_.aux_idx)].geometry.x - gpt.x) * LON_M,
                                 (wt.iloc[int(a_.aux_idx)].geometry.y - gpt.y) * LAT_M)
                      for a_ in arms)
            if _ROLE_AMBIG:
                v = "存疑（角色歧义：无法解析）"
            elif dab < MIN_AB_M:
                v = "存疑（a-b 间距过近，几何退化）"
            elif b["side"] is None or any(a_.side is None for a_ in arms):
                v = "存疑（点近线，侧别不可判）"
            else:
                sa = {a_.side for a_ in arms}
                v = "正断层产状点" if b["side"] in sa else "逆断层产状点"
            if _long_second and v != _long_verdict:
                continue
            _ambig = [int(a_.aux_idx) for a_ in arms
                      if (len(assoc[assoc["aux_idx"] == int(a_.aux_idx)])
                          and int(assoc[assoc["aux_idx"] == int(a_.aux_idx)]
                                  ["n_chains_band"].iloc[0]) >= 2)]
            _bambig = (len(assoc[assoc["aux_idx"] == b_id])
                       and int(assoc[assoc["aux_idx"] == b_id]
                               ["n_chains_band"].iloc[0]) >= 2)
            seg_of_b = int(b["seg_idx"])
            gtype = seg_gzeeb[seg_of_b]
            chk = ""
            if not v.startswith("存疑"):
                exp = "逆断层产状点" if gtype in EXPECT_REVERSE[sh.key] else ""
                if exp:
                    chk = "互证" if v == exp else "冲突"
                    if chk == "冲突":
                        review.append({"aux_idx": b_id, "sub_no": int(prof.b_symbol_raw),
                                       "note": f"GZEEB={gtype} 互验冲突（判别={v}）"})
            trip_rows.append({
                "fault_id": fid, "src": "second_pass_long_arm" if _long_second else "second_pass",
                "a1281": "/".join(str(int(a_.aux_idx)) for a_ in arms),
                "a1894": b_id,
                "sides_1281": "/".join(str(a_.side) for a_ in arms),
                "side_1894": b["side"],
                "span_m": round(max([a_.arc_s for a_ in arms] + [b["arc_s"]])
                                - min([a_.arc_s for a_ in arms] + [b["arc_s"]])),
                "verdict": v,
                "form": "a-b-a" if len(arms) == 2 else "a-b",
                "gzeeb_check": (chk + ("；a 归属歧义降信" if _ambig else "")
                                + ("；b 归属歧义降信" if _bambig else "")
                                + "；二次判别带宽"
                               + ("；带外b同实体长臂a-b-a弱组合降信"
                                  if _long_second else "")).lstrip("；"),
            })
            review.append({"aux_idx": b_id, "sub_no": int(prof.b_symbol_raw),
                           "note": f"{fid} b{b_id} 二次判别成组（b 上限放宽至 "
                                   f"+{int(B_SECOND_HI_FRAC*100)}%×中位，{_dm:.0f}m 入带）"
                                   + ("；" + _long_second_note if _long_second else "")})
            _n_sp += 1
            _n_sp_long += int(_long_second)
    if _n_sp:
        print(f"二次判别: {_n_sp} 组成组（b 上限 +{int(B_SECOND_HI_FRAC*100)}%×中位）")
    if _n_sp_long:
        print(f"   带外b同实体长臂二次判别: {_n_sp_long} 组（双a带内，weak=1）")
    _trace_triplets("02_second_pass")
    # 孤立 a 重归属（2026-09-29 用户裁定收窄）：**仅低置信度**（归属歧义，
    # n_chains_band≥2）的孤立 a 允许在周边带内链上寻求 a-b-a/a-b 模式——
    # 命中则重归属并成组（method=reattributed）；明确归属的孤立 a 不调整
    _members = set()
    for _t in trip_rows:
        _members.add(int(_t["a1894"]))
        for _x in str(_t["a1281"]).split("/"):
            _members.add(int(_x))

    def _candidate_direction_stats(fid, bid, aids):
        """Shared hard direction gate and strong-support count per candidate."""
        members = [(int(bid), 1894)] + [(int(a), 1281) for a in aids]
        measures = [(mid, sn, _direction_metric_map.get(mid, {}).get(fid))
                    for mid, sn in members]
        if any(direction_member_violation(sn, measure)
               for _, sn, measure in measures):
            return None
        return sum(direction_member_supported(sn, measure)
                   for _, sn, measure in measures)

    _iso_a = asub[~asub["aux_idx"].astype(int).isin(_members)]
    # 带外归属 a 豁免孤立闸（存疑组不验证归属，b109 案对偶）
    _outband_a_ids = set(asub[asub["dist_band_ok"].astype(str) == "out"]
                         ["aux_idx"].astype(int))
    _reatt = 0
    for _, _ar in ([] if _ROLE_AMBIG else
                   asub[asub["aux_idx"].astype(int)
                        .isin(set(_iso_a["aux_idx"].astype(int)) | _outband_a_ids)].iterrows()):
        _aid = int(_ar["aux_idx"])
        # 重归属资格（2026-09-29 用户裁定+分析补充）：低置信度孤立 a——
        # n_chains_band≥2（归属歧义降信）或当前归属带外（归属本不合法，
        # b109 案：最近链带外 69m、邻链带内带 a98）才有资格；
        # 带内且唯一归属的孤立 a 不调整
        _outband_a = str(_ar["dist_band_ok"]) == "out"
        if (int(_ar["n_chains_band"] or 0) < 2 and not _outband_a):
            continue
        _apt = wt.iloc[_aid].geometry
        _old_fid = _ar["fault_id"]
        if "1281" not in band:
            continue
        _lo, _hi = band["1281"]
        _apt_m = _pm(_apt)
        _options = []
        for _fid, _ch in chains.items():
            if _fid == _old_fid:
                continue
            _dm = chains_m[_fid].distance(_apt_m)
            if not (_lo <= _dm <= _hi):
                continue  # 带内约束（合法范围）
            _s_a, _side_a, _dp = _arc_side(_ch, _apt, LON_M, LAT_M)
            if _side_a is None:
                continue
            # 伙伴带内硬闸（2026-09-30 裁定）：重归属组全员带内——候选 b 与
            # 伙伴 a 均须带内（带外禁止成组对重归属组同样适用，a1690/a1688 案）
            _cand = [x for x in bsub[bsub["fault_id"] == _fid].itertuples(index=False)
                     if abs(x.arc_s - _s_a) <= ARM_MAX_M
                     and str(x.dist_band_ok) != "out"]
            if not _cand:
                continue
            _b = min(_cand, key=lambda x: abs(x.arc_s - _s_a))
            _brow = bsub[bsub["aux_idx"] == int(_b.aux_idx)].iloc[0]
            # 双 a 只能取 b 另一弧侧的最近一个；不得把同弧侧多个 a
            # 错标为 a-b-a，也不得以遍历顺序任意扩充成员。
            _other_pool = [x for x in asub[(asub["fault_id"] == _fid)
                                          & (asub["aux_idx"].astype(int) != _aid)].itertuples(index=False)
                           if abs(x.arc_s - _b.arc_s) <= ARM_MAX_M
                           and (x.arc_s < _b.arc_s) != (_s_a < _b.arc_s)
                           and str(x.dist_band_ok) != "out"]
            _other = ([] if not _other_pool else
                      [min(_other_pool, key=lambda x: abs(x.arc_s - _b.arc_s))])
            _all_a = [_aid] + [int(x.aux_idx) for x in _other]
            if any(x.side is None or pd.isna(x.side) for x in _other):
                continue
            _all_sides = [int(_side_a)] + [int(x.side) for x in _other]
            if _brow["side"] is None or pd.isna(_brow["side"]):
                continue
            _s94 = int(_brow["side"])
            if all(s_ == _s94 for s_ in _all_sides):
                _v = "正断层产状点"
            elif all(s_ != _s94 for s_ in _all_sides):
                _v = "逆断层产状点"
            else:
                continue  # 混侧不成组
            _arcs = [_s_a, float(_b.arc_s)] + [float(x.arc_s) for x in _other]
            _span = max(_arcs) - min(_arcs)
            _bpt_m = _pm(wt.iloc[int(_b.aux_idx)].geometry)
            _dab = min(_pm(wt.iloc[x].geometry).distance(_bpt_m) for x in _all_a)
            if _dab < MIN_AB_M:
                continue  # 重归属也不得绕过几何退化闸
            _direction_n = _candidate_direction_stats(_fid, int(_b.aux_idx), _all_a)
            if _direction_n is None:
                continue  # 反侧箭头/近平行双短线硬冲突
            _form = "a-b-a" if _other else "a-b"
            _options.append({
                "fault_id": _fid, "b": _b, "brow": _brow, "other": _other,
                "a_ids": _all_a, "s_a": _s_a, "side_a": int(_side_a),
                "distance_m": _dm, "span_m": _span, "form": _form,
                "verdict": _v, "direction_support_n": _direction_n,
            })
        _chosen, _tied = select_structural_candidate(_options)
        if _tied:
            review.append({"aux_idx": _aid, "sub_no": 1281,
                           "note": f"a{_aid} 结构引导重归属的最高级候选并列："
                                   f"{[x['fault_id'] for x in _tied]}；不自动改属"})
            continue
        if _chosen is None:
            continue
        _fid = _chosen["fault_id"]
        _b, _brow, _other = _chosen["b"], _chosen["brow"], _chosen["other"]
        _s_a, _arm_side = _chosen["s_a"], _chosen["side_a"]
        _dm, _span, _v = _chosen["distance_m"], _chosen["span_m"], _chosen["verdict"]
        # 接受重归属；旧存疑行移除。选择由结构/方向/紧凑性决定，与实体
        # ID 和 chains 遍历顺序无关；完全并列则已在上方保留歧义。
        trip_rows[:] = [x for x in trip_rows
                        if str(_aid) not in str(x["a1281"]).split("/")
                        or not x["verdict"].startswith("存疑")]
        assoc.loc[assoc["aux_idx"] == _aid, "fault_id"] = _fid
        # seg_idx 随重归属刷新（2026-10-02 修复：build 按 seg 键接——
        # 不刷新则测量符号/平面挂旧断层，b1711 案：标定 F089 而产品 F006）
        _new_seg = min((int(_sg) for _sg in
                        ent[ent["fault_id"] == _fid]["seg_idx"]),
                       key=lambda _s: fl.geometry[_s].distance(_apt))
        assoc.loc[assoc["aux_idx"] == _aid, "seg_idx"] = _new_seg
        assoc.loc[assoc["aux_idx"] == _aid, "arc_s"] = round(_s_a, 0)
        assoc.loc[assoc["aux_idx"] == _aid, "side"] = int(_arm_side)
        assoc.loc[assoc["aux_idx"] == _aid, "dist_m"] = round(_dm, 1)
        _alo, _ahi = band["1281"]
        assoc.loc[assoc["aux_idx"] == _aid, "dist_band_ok"] = (
            "" if _alo <= _dm <= _ahi else "out")
        assoc.loc[assoc["aux_idx"] == _aid, "method"] = "reattributed"
        assoc.loc[assoc["aux_idx"] == _aid, "reattrib_basis"] = (
            "outband" if _outband_a else "ambig")
        _g_a = [int(_aid)] + [int(x.aux_idx) for x in _other]
        _a_amb = any(int(assoc[assoc["aux_idx"] == x]["n_chains_band"]
                         .iloc[0] or 0) >= 2 for x in _g_a)
        _b_amb = int(assoc[assoc["aux_idx"] == int(_b.aux_idx)]
                     ["n_chains_band"].iloc[0] or 0) >= 2
        trip_rows.append({
            "fault_id": _fid, "src": "structure_guided_reattributed",
            "a1281": "/".join(str(x) for x in _g_a),
            "a1894": int(_b.aux_idx),
            "sides_1281": "/".join([str(int(_arm_side))]
                                   + [str(int(x.side)) for x in _other]),
            "side_1894": int(_brow["side"]),
            "span_m": round(_span),
            "verdict": _v,
            "form": _chosen["form"],
            "gzeeb_check": f"结构引导重归属组；合法候选{len(_options)}；"
                           f"方向支持{_chosen['direction_support_n']}/{len(_g_a) + 1}"
            + ("；a 归属歧义降信" if _a_amb else "")
            + ("；b 归属歧义降信" if _b_amb else ""),
        })
        review.append({
            "aux_idx": _aid, "sub_no": 1281,
            "note": f"结构引导 a 重归属：{_old_fid}→{_fid}；"
                    f"合法候选 {len(_options)}；{_chosen['form']}；"
                    f"方向支持 {_chosen['direction_support_n']}/{len(_g_a) + 1}；"
                    f"span={_span:.0f}m；按结构/方向/紧凑性唯一胜出"})
        _members.add(_aid)
        _reatt += 1
    print(f"孤立 a 重归属: {_reatt} 点")
    _trace_triplets("03_a_reattributed")
    # b 重归属（2026-09-29 用户裁定）：低置信度（n_chains_band≥2）且孤立
    # （无组）的 b，周边（带内候选链）有孤立 a 时允许调整归属寻 a-b-a/a-b
    _iso_a_ids = {int(x.aux_idx) for x in asub.itertuples(index=False)
                  if int(x.aux_idx) not in _members}
    _reatt_b = 0
    for _, _br in ([] if _ROLE_AMBIG else bsub.iterrows()):  # 歧义闸：孤立 b 重归属关闭
        _bid = int(_br["aux_idx"])
        _outband_b = str(_br["dist_band_ok"]) == "out"
        if _bid in _members:
            continue  # 已有组（含二次判别组）——不动
        if (int(_br["n_chains_band"] or 0) < 2
                and str(_br["dist_band_ok"]) != "out"):
            continue  # 非低置信度且带内归属不调整
        _bpt = wt.iloc[_bid].geometry
        if "1894" not in band:
            continue
        _blo, _bhi = band["1894"]
        _bpt_m = _pm(_bpt)
        _options = []
        for _fid, _ch in chains.items():
            if _fid == _br["fault_id"]:
                continue
            _dm = chains_m[_fid].distance(_bpt_m)
            if not (_blo <= _dm <= _bhi):
                continue
            _s_b, _side_b, _dp = _arc_side(_ch, _bpt, LON_M, LAT_M)
            if _side_b is None:
                continue
            _cand = [int(x.aux_idx) for x in asub[(asub["fault_id"] == _fid)
                                                  & (asub["aux_idx"].astype(int)
                                                     .isin(_iso_a_ids))]
                     .itertuples(index=False)
                     if str(x.dist_band_ok) != "out"]  # 伙伴 a 带内硬闸（2026-09-30）
            if not _cand:
                continue
            _arm_pool = []
            for _ca in _cand:
                _cg = wt.iloc[_ca].geometry
                _cs, _cside, _cdp = _arc_side(_ch, _cg, LON_M, LAT_M)
                if abs(_cs - _s_b) <= ARM_MAX_M and _cside is not None \
                        and not pd.isna(_cside):
                    _arm_pool.append((_ca, _cs, _cside))
            # 每侧弧段只取最近 a，双 a 必须分列 b 的两侧；杜绝同弧侧
            # a-a-b 被误标 a-b-a，以及候选过多时按列表顺序取点。
            _up = [x for x in _arm_pool if x[1] < _s_b]
            _dn = [x for x in _arm_pool if x[1] > _s_b]
            _arms = []
            if _up:
                _arms.append(min(_up, key=lambda x: _s_b - x[1]))
            if _dn:
                _arms.append(min(_dn, key=lambda x: x[1] - _s_b))
            if not _arms:
                continue
            _sides = [int(x[2]) for x in _arms]
            _s94 = int(_side_b)
            if all(x_ == _s94 for x_ in _sides):
                _v = "正断层产状点"
            elif all(x_ != _s94 for x_ in _sides):
                _v = "逆断层产状点"
            else:
                continue  # 混侧不成组
            _g_a = [int(x[0]) for x in _arms]
            _dab = min(_pm(wt.iloc[x].geometry).distance(_bpt_m) for x in _g_a)
            if _dab < MIN_AB_M:
                continue
            _direction_n = _candidate_direction_stats(_fid, _bid, _g_a)
            if _direction_n is None:
                continue
            _arcs = [_s_b] + [float(x[1]) for x in _arms]
            _span = max(_arcs) - min(_arcs)
            _form = "a-b-a" if len(_arms) == 2 else "a-b"
            _options.append({
                "fault_id": _fid, "arms": _arms, "a_ids": _g_a,
                "s_b": _s_b, "side_b": int(_side_b), "distance_m": _dm,
                "span_m": _span, "form": _form, "verdict": _v,
                "direction_support_n": _direction_n,
            })
        _chosen, _tied = select_structural_candidate(_options)
        if _tied:
            review.append({"aux_idx": _bid, "sub_no": 1894,
                           "note": f"b{_bid} 结构引导重归属的最高级候选并列："
                                   f"{[x['fault_id'] for x in _tied]}；不自动改属"})
            continue
        if _chosen is None:
            continue
        _fid = _chosen["fault_id"]
        _arms = _chosen["arms"]
        _s_b, _side_b = _chosen["s_b"], _chosen["side_b"]
        _dm, _span, _v = _chosen["distance_m"], _chosen["span_m"], _chosen["verdict"]
        # 接受 b 重归属；旧存疑行移除（存疑组不验证归属）。候选按结构、
        # 方向和紧凑性排序；不再由 chains 遍历顺序取第一条。
        trip_rows[:] = [x for x in trip_rows
                        if int(x["a1894"]) != _bid or not x["verdict"].startswith("存疑")]
        assoc.loc[assoc["aux_idx"] == _bid, "fault_id"] = _fid
        _new_seg = min((int(_sg) for _sg in
                        ent[ent["fault_id"] == _fid]["seg_idx"]),
                       key=lambda _s: fl.geometry[_s].distance(_bpt))
        assoc.loc[assoc["aux_idx"] == _bid, "seg_idx"] = _new_seg
        assoc.loc[assoc["aux_idx"] == _bid, "arc_s"] = round(_s_b, 0)
        assoc.loc[assoc["aux_idx"] == _bid, "side"] = _side_b
        assoc.loc[assoc["aux_idx"] == _bid, "dist_m"] = round(_dm, 1)
        _blo, _bhi = band["1894"]
        assoc.loc[assoc["aux_idx"] == _bid, "dist_band_ok"] = (
            "" if _blo <= _dm <= _bhi else "out")
        assoc.loc[assoc["aux_idx"] == _bid, "method"] = "reattributed"
        assoc.loc[assoc["aux_idx"] == _bid, "reattrib_basis"] = (
            "outband" if _outband_b else "ambig")
        # 伴侣 a 不动（本就归属该链——「只允许低置信度 a 或 b 调整归属」；
        # 非低置信度伴侣 a 的归属零变化）
        _g_a = [int(x[0]) for x in _arms]
        _a_amb = any(int(assoc[assoc["aux_idx"] == x]["n_chains_band"]
                         .iloc[0] or 0) >= 2 for x in _g_a)
        _b_amb = int(assoc[assoc["aux_idx"] == _bid]
                     ["n_chains_band"].iloc[0] or 0) >= 2
        trip_rows.append({
            "fault_id": _fid, "src": "structure_guided_reattributed_b",
            "a1281": "/".join(str(x[0]) for x in _arms),
            "a1894": _bid,
            "sides_1281": "/".join(str(x[2]) for x in _arms),
            "side_1894": _side_b,
            "span_m": round(_span),
            "verdict": _v,
            "form": _chosen["form"],
            "gzeeb_check": f"结构引导 b 重归属组；合法候选{len(_options)}；"
                           f"方向支持{_chosen['direction_support_n']}/{len(_arms) + 1}"
            + ("；a 归属歧义降信" if _a_amb else "")
            + ("；b 归属歧义降信" if _b_amb else ""),
        })
        review.append({
            "aux_idx": _bid, "sub_no": 1894,
            "note": f"结构引导 b 重归属：{_br['fault_id']}→{_fid}；"
                    f"合法候选 {len(_options)}；{_chosen['form']}；"
                    f"方向支持 {_chosen['direction_support_n']}/{len(_arms) + 1}；"
                    f"span={_span:.0f}m；按结构/方向/紧凑性唯一胜出"})
        for _ca, _cs, _cside in _arms:
            _members.add(_ca)
            _iso_a_ids.discard(_ca)
        _members.add(_bid)
        _reatt_b += 1
    print(f"孤立 b 重归属: {_reatt_b} 点")


    _trace_triplets("04_b_reattributed")
    # a 唯一依附（2026-10-01 用户裁定 verbatim）：「a 只能依附于 1 个 b，
    # 不能被 b 共享；若共享时，a-b-a 模式优先，孤立 a-b 模式的 b」——
    # 共享消解：a-b-a 模式优先（层级高者留），同级保跨距小者；被挤的
    # a-b 模式 b 孤立（行撤销，落独立箭头+审查登记）；被挤行若余 a 则
    # 降 a-b（侧别判别重算）。a1742 案：归 b1743 的 a-b-a 互证组，b1718
    # 可疑正判组撤销（同弧段判别互斥同步消解）
    from collections import defaultdict as _dd2
    _n_uniq = 0
    _amap = _dd2(list)
    for _ri, _t in enumerate(trip_rows):
        for _x in str(_t["a1281"]).split("/"):
            _amap[int(_x)].append(_ri)
    for _aid, _ris in sorted(_amap.items()):
        if len(_ris) < 2:
            continue

        def _score(_ri):
            _t = trip_rows[_ri]
            return (2 if _t["form"] == "a-b-a" else 1, -float(_t["span_m"]))

        _win = max(_ris, key=_score)
        for _ri in _ris:
            if _ri == _win:
                continue
            _t = trip_rows[_ri]
            _ids = [int(x) for x in str(_t["a1281"]).split("/")]
            _ids.remove(_aid)
            review.append({"aux_idx": _aid, "sub_no": 1281,
                           "note": f"a 唯一依附：归 b{trip_rows[_win]['a1894']}"
                                   f"（层级/紧凑优先），自 b{_t['a1894']} 组解除共享"})
            if not _ids:
                _t["_drop"] = True
                review.append({"aux_idx": _t["a1894"],
                               "sub_no": int(prof.b_symbol_raw),
                               "note": f"{_t['fault_id']} b{_t['a1894']} 失唯一 a，"
                                       f"组撤销（独立箭头，倾向-倾角落类）"})
            else:
                _t["a1281"] = "/".join(str(x) for x in _ids)
                _t["sides_1281"] = "/".join(
                    str(int(assoc[assoc["aux_idx"] == x]["side"].iloc[0]))
                    for x in _ids)
                _t["form"] = "a-b"
                _sb = int(_t["side_1894"])
                _sa = {int(assoc[assoc["aux_idx"] == x]["side"].iloc[0])
                       for x in _ids}
                if _ROLE_AMBIG:
                    _t["verdict"] = "存疑（角色歧义：无法解析）"  # 歧义闸覆盖改写
                else:
                    _t["verdict"] = ("正断层产状点" if _sb in _sa else "逆断层产状点")
                _arcs = [float(assoc[assoc["aux_idx"] == x]["arc_s"].iloc[0])
                         for x in _ids]
                _arcs.append(float(assoc[assoc["aux_idx"] == int(_t["a1894"])]
                                   ["arc_s"].iloc[0]))
                _t["span_m"] = round(max(_arcs) - min(_arcs))
            _n_uniq += 1
    if _n_uniq:
        trip_rows[:] = [t_ for t_ in trip_rows if not t_.pop("_drop", False)]
        print(f"a 唯一依附: 共享消解 {_n_uniq} 处（a 只依附 1 个 b）")

    _trace_triplets("05_unique_a")
    # a-a 对兜底（2026-10-01 用户裁定，唯一性强制之后执行——重复裁定明确
    # 时序：被唯一性释放的孤立低置信 b 由此获得被 a-a 对认领的通道，
    # b1718→F071 案）：判别结束后，孤立的 a-a 对
    # （同链、同侧合法、无 b 依附）若周边存在可配对的低置信度 b——
    # **优先把 b 归属调整与之配对组建设 a-b-a 模式**。资格与 b 重归属
    # 同口径：低置信度（歧义 n≥2 ∨ 现归属带外）且孤立（未参组）、
    # 落点在本链 1894 带内、弧位在两 a 之间且双臂 ≤4km；b 注释随迁；
    # src=reattributed_b_aa 挂「a-a 配对兜底」注记；一个 b 一次移动
    _members = set()
    for _t in trip_rows:
        _members.add(int(_t["a1894"]))
        for _x in str(_t["a1281"]).split("/"):
            _members.add(int(_x))
    _n_aa = 0
    for _fid, _agrp in ([] if _ROLE_AMBIG else asub.groupby("fault_id")):  # 歧义闸：a-a 兜底关闭
        _free_a = [x for x in _agrp.itertuples(index=False)
                   if int(x.aux_idx) not in _members
                   and str(x.dist_band_ok) != "out" and x.side is not None]
        if len(_free_a) < 2 or "1894" not in band:
            continue
        _free_a.sort(key=lambda x: x.arc_s)
        # 相邻同侧 a 对（弧距 ≤2×臂长，容 b 居中）
        for _i in range(len(_free_a) - 1):
            _a1, _a2 = _free_a[_i], _free_a[_i + 1]
            if _a1.side != _a2.side:
                continue  # a-b-a 合法硬约束：两 a 必同侧
            if _a2.arc_s - _a1.arc_s > 2 * ARM_MAX_M:
                continue
            # 寻低置信度孤立 b：落点本链带内、弧位居中、双臂合法
            _cand_b = []
            for _, _br in bsub.iterrows():
                _bid = int(_br["aux_idx"])
                if _bid in _members:
                    continue  # 已有组不动
                if (int(_br["n_chains_band"] or 0) < 2
                        and str(_br["dist_band_ok"]) != "out"):
                    continue  # 非低置信度不调整（同 b 重归属资格）
                _bpt = wt.iloc[_bid].geometry
                _dm = chains_m[_fid].distance(_pm(_bpt))
                if not (band["1894"][0] <= _dm <= band["1894"][1]):
                    continue  # 落点须本链带内
                _s_b, _side_b, _dp = _arc_side(chains[_fid], _bpt, LON_M, LAT_M)
                if _side_b is None:
                    continue
                if not (_a1.arc_s < _s_b < _a2.arc_s):
                    continue  # 弧位居两 a 之间（a-b-a 构型）
                if min(_s_b - _a1.arc_s, _a2.arc_s - _s_b) > ARM_MAX_M:
                    continue
                _span = _a2.arc_s - _a1.arc_s
                _cand_b.append((_span, _bid, _bpt, _dm, _s_b, _side_b, _br))
            if not _cand_b:
                continue
            _cand_b.sort(key=lambda x: x[0])  # 空间最紧凑优先
            _span, _bid, _bpt, _dm, _s_b, _side_b, _br = _cand_b[0]
            # a-b 间距闸
            _dab = min(
                math.hypot((wt.iloc[int(_a1.aux_idx)].geometry.x - _bpt.x) * LON_M,
                           (wt.iloc[int(_a1.aux_idx)].geometry.y - _bpt.y) * LAT_M),
                math.hypot((wt.iloc[int(_a2.aux_idx)].geometry.x - _bpt.x) * LON_M,
                           (wt.iloc[int(_a2.aux_idx)].geometry.y - _bpt.y) * LAT_M))
            if _dab < MIN_AB_M:
                v = "存疑（a-b 间距过近，几何退化）"
            else:
                v = ("正断层产状点" if int(_side_b) == int(_a1.side)
                     else "逆断层产状点")
            _outband_b = str(_br["dist_band_ok"]) == "out"
            assoc.loc[assoc["aux_idx"] == _bid, "fault_id"] = _fid
            _new_seg = min((int(_sg) for _sg in
                            ent[ent["fault_id"] == _fid]["seg_idx"]),
                           key=lambda _s: fl.geometry[_s].distance(_bpt))
            assoc.loc[assoc["aux_idx"] == _bid, "seg_idx"] = _new_seg
            assoc.loc[assoc["aux_idx"] == _bid, "arc_s"] = round(_s_b, 0)
            assoc.loc[assoc["aux_idx"] == _bid, "side"] = int(_side_b)
            assoc.loc[assoc["aux_idx"] == _bid, "dist_m"] = round(_dm, 1)
            assoc.loc[assoc["aux_idx"] == _bid, "dist_band_ok"] = (
                "" if band["1894"][0] <= _dm <= band["1894"][1] else "out")
            assoc.loc[assoc["aux_idx"] == _bid, "method"] = "reattributed"
            assoc.loc[assoc["aux_idx"] == _bid, "reattrib_basis"] = (
                "outband" if _outband_b else "ambig")
            _b_amb = int(_br["n_chains_band"] or 0) >= 2
            _a_amb = any(int(x.n_chains_band or 0) >= 2 for x in (_a1, _a2))
            trip_rows.append({
                "fault_id": _fid, "src": "reattributed_b_aa",
                "a1281": f"{int(_a1.aux_idx)}/{int(_a2.aux_idx)}",
                "a1894": _bid,
                "sides_1281": f"{int(_a1.side)}/{int(_a2.side)}",
                "side_1894": int(_side_b),
                "span_m": round(_span),
                "verdict": v,
                "form": "a-b-a",
                "gzeeb_check": "a-a 配对兜底"
                + ("；a 归属歧义降信" if _a_amb else "")
                + ("；b 归属歧义降信" if _b_amb else ""),
            })
            review.append({"aux_idx": _bid, "sub_no": int(prof.b_symbol_raw),
                           "note": f"{_fid} a-a 对 [{int(_a1.aux_idx)},"
                                   f"{int(_a2.aux_idx)}] 兜底：b{_bid} 自 "
                                   f"{_br['fault_id']} 调整归属补位（{_dm:.0f}m 带内）"})
            for _x in (_a1, _a2):
                _members.add(int(_x.aux_idx))
            _members.add(_bid)
            _n_aa += 1
            break  # 每条链的 a 对逐个处理（本次一链一对）
    if _n_aa:
        print(f"a-a 对兜底: {_n_aa} 组（b 调整归属补位 a-b-a）")

    _trace_triplets("06_aa_fallback")
    # a-b 臂隙兜底（2026-10-01 用户裁定 verbatim）：「当断层辅助点解析
    # 完成后，我们允许 a-b 模式增加臂隙至 5km，沿断层寻找孤立的 a，以
    # 达到可能 a-b-a 模式，只限于寻找孤立状态的 a」——候选硬约束：未参组
    # （孤立）、带内、侧别有效、与既有 a 同侧（a-b-a 合法硬约束）、位于
    # b 的另一弧侧、a-b≥200m；跨距/形式/注记更新，审查留痕
    ARM_EXT_M = 5000.0  # a-b 臂隙兜底上限（用户裁定 5km）
    _members = set()
    for _t in trip_rows:
        _members.add(int(_t["a1894"]))
        for _x in str(_t["a1281"]).split("/"):
            _members.add(int(_x))
    _n_ext = 0
    _n_lower = 0
    for _t in trip_rows:
        if _t["form"] != "a-b" or str(_t["verdict"]).startswith("存疑"):
            continue
        _fid = _t["fault_id"]
        _b_id = int(_t["a1894"])
        _a_id = int(_t["a1281"])
        _brow = assoc[assoc["aux_idx"] == _b_id].iloc[0]
        _arow = assoc[assoc["aux_idx"] == _a_id].iloc[0]
        # NaN 守卫（2026-10-22 J43C002002 案）：side 列 NaN 非 None，
        # 原 `is None` 判空漏网致 int(NaN) 崩——NaN=侧别无效，跳过该 a
        if pd.isna(_arow["side"]):
            continue
        _a_side = int(_arow["side"])
        _b_arc, _a_arc = float(_brow["arc_s"]), float(_arow["arc_s"])
        _cands = []
        for _x in asub[asub["fault_id"] == _fid].itertuples(index=False):
            _xa = int(_x.aux_idx)
            if _xa in _members or _xa == _a_id:
                continue  # 只限孤立状态的 a
            if str(_x.dist_band_ok) == "out" or pd.isna(_x.side):
                continue
            if int(_x.side) != _a_side:
                continue  # 两 a 必同侧（合法硬约束）
            if (float(_x.arc_s) < _b_arc) == (_a_arc < _b_arc):
                continue  # 须位于 b 的另一弧侧
            _gap = abs(float(_x.arc_s) - _b_arc)
            if _gap > ARM_EXT_M:
                continue
            _cands.append((_gap, _x))
        # 距离下限结构补位：仅在常规带内/臂隙候选为空时，检查被下限排除的
        # 1281。必须唯一、同盘侧、位于 b 的另一弧侧、与断层高角度且仍在
        # 原4km臂长内；只豁免下限，不豁免身份、孤儿、侧别和方向硬闸。
        _lower_completion = False
        _completion_angle = None
        if not _cands and "1281" in band:
            _lower_cands = []
            _lower = float(band["1281"][0])
            for _x in asub[asub["fault_id"] == _fid].itertuples(index=False):
                _xa = int(_x.aux_idx)
                if _xa in _members or _xa == _a_id:
                    continue
                if str(_x.dist_band_ok) != "out" \
                        or str(_x.status_note) not in ("", "None", "nan") \
                        or str(getattr(_x, "glyph_identity", "")) != "consistent":
                    continue
                _gap = abs(float(_x.arc_s) - _b_arc)
                if _gap > ARM_MAX_M:
                    continue
                _measure, _ = directional_chain_metric(
                    1281, _x.dip_az, _pm(wt.iloc[_xa].geometry),
                    chains_m.get(_fid))
                if not lower_band_completion_ok(
                        existing_side=_a_side, candidate_side=_x.side,
                        existing_arc=_a_arc, candidate_arc=float(_x.arc_s),
                        b_arc=_b_arc, distance_m=float(_x.dist_m),
                        lower_bound_m=_lower, tick_fault_angle_deg=_measure):
                    continue
                _lower_cands.append((_gap, _x, _measure))
            if len(_lower_cands) == 1:
                _gap, _x, _completion_angle = _lower_cands[0]
                _cands = [(_gap, _x)]
                _lower_completion = True
            elif len(_lower_cands) > 1:
                review.append({
                    "aux_idx": _b_id, "sub_no": 1894,
                    "note": f"{_fid} 距离下限结构补位候选不唯一："
                            f"{[int(x[1].aux_idx) for x in _lower_cands]}；"
                            "不自动补位，交人工裁定"})
        if not _cands:
            continue
        _cands.sort(key=lambda c: c[0])
        _gap, _x = _cands[0]
        _bpt = wt.iloc[_b_id].geometry
        _xpt = wt.iloc[int(_x.aux_idx)].geometry
        if math.hypot((_xpt.x - _bpt.x) * LON_M, (_xpt.y - _bpt.y) * LAT_M) < MIN_AB_M:
            continue  # 几何退化不升级（保守）
        _t["a1281"] = f"{_a_id}/{int(_x.aux_idx)}"
        _t["sides_1281"] = f"{_a_side}/{int(_x.side)}"
        _t["form"] = "a-b-a"
        _arcs = [_a_arc, _b_arc, float(_x.arc_s)]
        _t["span_m"] = round(max(_arcs) - min(_arcs))
        if _lower_completion:
            _t["src"] = "lower_band_structural_completion"
            _t["gzeeb_check"] = str(_t["gzeeb_check"] or "").replace(
                "；带外成员剔除降级", "")
            _t["gzeeb_check"] = (
                _t["gzeeb_check"]
                + f"；距离下限结构补位（唯一/同侧/异弧侧/{_completion_angle:.1f}°）"
            ).lstrip("；")
            promote_lower_band_structural_member(
                assoc, int(_x.aux_idx), _fid, _completion_angle)
            _direction_metric_map.setdefault(int(_x.aux_idx), {})[_fid] = _completion_angle
            review.append({
                "aux_idx": int(_x.aux_idx), "sub_no": 1281,
                "note": f"{_fid} 距离下限结构补位：a{int(_x.aux_idx)} "
                        f"距断层 {float(_x.dist_m):.1f}m，低于经验下限 "
                        f"{float(band['1281'][0]):.1f}m；但为唯一补位候选，"
                        f"与既有 a 同侧、位于 b 另一弧侧、夹角 "
                        f"{_completion_angle:.1f}°，补入 b{_b_id} 升级 a-b-a；"
                        "原始 out 保存在 pre_structural_dist_band，"
                        "最终归属资格与方向证据由结构规则接管"})
            _n_lower += 1
        else:
            _t["gzeeb_check"] = (str(_t["gzeeb_check"] or "") + "；臂隙5km兜底").lstrip("；")
            review.append({"aux_idx": int(_x.aux_idx), "sub_no": 1281,
                           "note": f"{_fid} 臂隙5km兜底：a{int(_x.aux_idx)} 补入 "
                                   f"b{_b_id} 组升级 a-b-a（弧隙 {_gap:.0f}m）"})
        _members.add(int(_x.aux_idx))
        _n_ext += 1
    if _n_ext:
        print(f"a-b 臂隙/结构补位: {_n_ext} 组升级 a-b-a"
              f"（其中距离下限结构补位 {_n_lower} 组）")

    _trace_triplets("07_arm_structural_completion")
    # a 复用登记（2026-09-29 分析发现）：同一 a 被 ≥2 个 b 共享=a-b-b-a
    # 形态（一对双短线被两个箭头复用）——地质语义可疑（测量站位重复或
    # 制图重复），登记审查交人工；规则层每 b 独立取臂允许复用（不改判）。
    from collections import defaultdict as _dd
    _ag = _dd(set)
    for _t in trip_rows:
        for _x in str(_t["a1281"]).split("/"):
            _ag[_x].add(_t["a1894"])
    _reuse = {_x: _bs for _x, _bs in _ag.items() if len(_bs) >= 2}
    for _x, _bs in sorted(_reuse.items()):
        review.append({"aux_idx": int(_x), "sub_no": 1281,
                       "note": f"a 复用（a-b-b-a 形态）：被 b {sorted(_bs)} 共享"})
    if _reuse:
        print(f"a 复用登记: {len(_reuse)} 个 a（a-b-b-a 形态，交人工）")

    # 双短线—断层夹角核验（2026-11-19 用户裁定）：双短线指向应与所属
    # 断层垂直或呈高角度。只作归属核验，不单独生成运动语义或改属。
    # 使用当前最终归属、双短线长线轴 dip_az 和局部断层切向；无向夹角归一
    # 到[0,90]°。70°以下交复核，45°以下为近平行冲突候选。
    assoc["tick_fault_angle_deg"] = None
    assoc["tick_angle_status"] = ""
    # 归属/重归属完成后刷新方向支持状态，但保留原始距离歧义数供审计。
    for _idx in assoc[assoc["sub_no"].isin([1281, 1894])].index:
        _strong = [x for x in str(assoc.at[_idx, "direction_fids"]).split("|") if x]
        if str(assoc.at[_idx, "reattrib_basis"]) == "lower_band_structure" \
                and _strong == [str(assoc.at[_idx, "fault_id"])]:
            # 原始 n_chains_band=0 只表示经验带内无候选；结构补位后该链
            # 已被实际评价，不得再把最终方向状态重置为 not_evaluated。
            assoc.at[_idx, "direction_status"] = "unique_support"
        else:
            assoc.at[_idx, "direction_status"] = direction_status_from_candidates(
                int(assoc.at[_idx, "n_chains_band"] or 0), _strong,
                str(assoc.at[_idx, "fault_id"]))
    _tick_angles = []
    for _idx in assoc.index:
        if str(assoc.at[_idx, "kind"]) != "symbol" \
                or str(assoc.at[_idx, "sub_no"]) != "1281":
            continue
        _fid0 = str(assoc.at[_idx, "fault_id"])
        if _fid0 not in chains_m:
            continue
        _da0 = pd.to_numeric(pd.Series([assoc.at[_idx, "dip_az"]]),
                             errors="coerce").iloc[0]
        if not np.isfinite(_da0):
            continue
        _pt0 = wt.iloc[int(assoc.at[_idx, "aux_idx"])].geometry
        _ptm0 = _pm(_pt0)
        _ch0m = chains_m[_fid0]
        _d0 = _ch0m.project(_ptm0)
        _pA = _ch0m.interpolate(max(0.0, _d0 - 10.0))
        _pB = _ch0m.interpolate(min(_ch0m.length, _d0 + 10.0))
        _fault_az = math.degrees(math.atan2(_pB.x - _pA.x,
                                            _pB.y - _pA.y)) % 360.0
        _angle0 = unoriented_angle_diff(float(_da0), _fault_az)
        _status0 = tick_angle_status(_angle0)
        assoc.at[_idx, "tick_fault_angle_deg"] = round(_angle0, 3)
        assoc.at[_idx, "tick_angle_status"] = _status0
        _tick_angles.append(_angle0)
        if _status0 in ("near_parallel_conflict", "high_angle_review"):
            review.append({
                "aux_idx": int(assoc.at[_idx, "aux_idx"]), "sub_no": 1281,
                "note": f"双短线—所属断层夹角 {_angle0:.1f}°"
                        f"（{_status0}）——归属待复核，不自动改属"})
    if _tick_angles:
        print(f"双短线—断层夹角: {len(_tick_angles)} 点 / "
              f"min={min(_tick_angles):.1f}° / 中位={np.median(_tick_angles):.1f}° / "
              f"max={max(_tick_angles):.1f}°；"
              f"70°以下复核 {sum(a < 70.0 for a in _tick_angles)} 点")

    # 所有组合生产路径共用的方向末端闸：主路、二次判别和重归属均不得
    # 发射反侧 b 或近平行 a。方向未知不伪造冲突，既有带外/孤儿闸仍优先。
    # 空间追索和人工组合在此之后才生成，因此最终出站前还会统一重跑同一闸。
    _direction_status_by_aux = dict(zip(assoc["aux_idx"].astype(int),
                                        assoc["direction_status"].astype(str)))
    trip_rows = apply_triplet_direction_gate(
        trip_rows, _direction_metric_map, _direction_status_by_aux, review)
    _trace_triplets("08_direction_gate")

    # 走滑钩对空间识别（2026-10-01 用户裁定「标定算法根据空间知识识别
    # 走滑断层辅助点」）：候选池=辅助点类别中未被 a/b/注释角色消费的点
    # （符号无关）；按空间签名配对（异侧+距带 [50,500]m+垂足纵向 ≤2km），
    # strike_slip_sense 直算旋向；产出 _fault_hooks_<key>.csv（含符号佐证
    # 列 sym1/sym2——符号码降级为确认通道），gzeeb 走滑互验消费之
    # consumed=已被 a(1281)/b(1894)/倾角注释角色消费者（其余符号入候选池；
    # 符号 0=注释角色恒排除——英吉沙 F105/F162 注释对假阳性案）
    _consumed = set(assoc[assoc["sub_no"].isin([1894, 1281])]
                    ["aux_idx"].astype(int))
    _consumed |= set(assoc[assoc["kind"] == "number"]["aux_idx"].astype(int))
    _pool = [(int(r_["_src_id"]), r_.geometry.x, r_.geometry.y)
             for _, r_ in aux_cat.iterrows()
             if int(r_["_src_id"]) not in _consumed
             and int(r_["symbol_no"]) != 0]
    _sym_of = dict(zip(aux_cat["_src_id"].astype(int),
                       aux_cat["symbol_no"].astype(int)))
    # 点级最近链归属（防跨断层假对——奥 515/516 双断层带内重复配案）：
    # 每点先归最近链（归属窗 600m=带顶 500m+裕量），同链子集内配对
    _assign = {}
    for _pid, _px, _py in _pool:
        _d, _fid = min((ch.distance(Point(_px, _py)) * LON_M, fid)
                       for fid, ch in chains.items())
        if _d <= 600.0:
            _assign.setdefault(_fid, []).append((_pid, _px, _py))
    # 段弧位范围（端点投影）——钩对语义=垂足区间内区段的运动学性质
    # （2026-10-01 用户想法：钩对表征所属断层的**某段**而非整个实体）
    _seg_arc = {}
    for _fid, _grp in ent.groupby("fault_id"):
        _ch = chains.get(_fid)
        if _ch is None:
            continue
        for _sg in _grp["seg_idx"].astype(int):
            _g = fl.geometry[_sg]
            _c0, _c1 = _g.coords[0], _g.coords[-1]
            _a0, _ = chain_arc_position(_ch, _c0[0], _c0[1], LON_M, LAT_M)
            _a1, _ = chain_arc_position(_ch, _c1[0], _c1[1], LON_M, LAT_M)
            _seg_arc[(_fid, _sg)] = (min(_a0, _a1), max(_a0, _a1))
    # 图形×旋转主通道（2026-11-21 用户明确：走滑钩标识走滑运动性质，
    # 钩头指向所在盘的运动方向）：_gcfg["rotations"]={符号码:{conv,base}}；
    # 世界方向wd投影宿主切向，并结合钩所在盘σ，由hook_head_movement_sense
    # 统一求左行/右行；无沿线分量=显式非结果。z仅作钩对几何佐证。
    _rot_cfg = {}
    if isinstance(_gcfg.get("rotations"), dict):
        _rot_cfg = {str(c): v for c, v in _gcfg["rotations"].items()}
    from shapely.geometry import Point as shapely_Point
    _ang_of = dict(zip(aux_cat["_src_id"].astype(int),
                       pd.to_numeric(aux_cat["angle"], errors="coerce")))
    _xy_of = {int(r_["_src_id"]): (r_.geometry.x, r_.geometry.y)
              for _, r_ in aux_cat.iterrows()}
    _hook_conf = []
    # 钩语义必须读取Subgraph。无库或任一成员解码失败不再退化为纯空间识别。
    # 已知非钩类全部拦截；开放线层098仍由lineaux消费实际折线几何。
    _cls_of = {}
    _shape_library_available = _glp.is_file()
    if _shape_library_available:
        try:
            from pymapgis.slib import (SubgraphLib as _SLib2,
                                       symbol_geometries as _sg2)
            from .glyphcls import glyph_features as _gf,                 classify_glyph as _cg
            _lib2 = _SLib2(str(_glp))
            for _s0 in sorted(set(str(v) for v in _sym_of.values())):
                try:
                    _cls_of[_s0] = _cg(_gf(_sg2(_lib2, int(_s0))))
                except Exception:
                    pass
        except Exception:
            pass
    def _glyph_sense_of(_fid0, _id0, _sym0):
        """单点 glyph×旋转旋向（H2 主通道；无约定/无角值→''）。"""
        _rc = _rot_cfg.get(str(_sym0))
        if not _rc or _id0 not in _ang_of or _id0 not in _xy_of:
            return ""
        _ang0 = _ang_of[_id0]
        if not (_ang0 == _ang0):
            return ""
        _base = float(_rc.get("base", 0.0))
        # 2026-10-17 用户裁定对齐：逆时针=减角（同 _rot_of 既定 CCW
        # 语义；用户实证：东起逆时针 206.4° → 西南南=wd 243.6°）
        _wd = (_base - _ang0) % 360.0 if             str(_rc.get("conv", "CCW")) == "CCW" else             (_base + _ang0) % 360.0
        _ch0m = chains_m[_fid0]
        _x0, _y0 = _xy_of[_id0]
        _ftm = _ch0m.project(shapely_Point(_x0 * LON_M, _y0 * LAT_M))
        _pA = _ch0m.interpolate(max(0.0, _ftm - 10.0))
        _pB = _ch0m.interpolate(min(_ch0m.length, _ftm + 10.0))
        _S0 = math.degrees(math.atan2(
            _pB.x - _pA.x, _pB.y - _pA.y)) % 360
        _svx = math.sin(math.radians(_S0))
        _svy = math.cos(math.radians(_S0))
        _s0 = 1 if (_svx * (_y0 * LAT_M - _pA.y)
                    - _svy * (_x0 * LON_M - _pA.x)) > 0 else -1
        return hook_head_movement_sense(_wd, _S0, _s0)

    _hook_rows = []
    for _fid, _sub in _assign.items():
        _prs = identify_strike_slip_hooks(chains[_fid], _sub, LON_M, LAT_M)
        for _pr in _prs:
            _i1, _i2 = _pr["ids"]
            _lo, _hi = _pr["foot_arc_m"]
            _segs = [int(_sg) for (_f, _sg), (_s0, _s1) in _seg_arc.items()
                     if _f == _fid and _s1 > _lo and _s0 < _hi]
            _gsense = ""
            for _id0, _sym0 in ((_i1, _sym_of.get(_i1, "")),
                                (_i2, _sym_of.get(_i2, ""))):
                _gsense = _glyph_sense_of(_fid, _id0, _sym0)
                if _gsense:
                    break
            # 判定优先级（2026-10-17 用户裁定：实际指向为准——背离默认
            # 仅是绘制约定的默认假设；相向指向的对即背离失效态）：
            # glyph×旋转（实际指向）权威覆盖 z；z 值留档为相向形态证据
            _sense_eff = _gsense or _pr["sense"]  # glyph 权威，无 glyph→z 兜底
            _hook_rows.append({
                "fault_id": _fid, "id1": _i1, "id2": _i2,
                "sym1": _sym_of.get(_i1, ""), "sym2": _sym_of.get(_i2, ""),
                "z": round(_pr["z"], 0), "sense": _sense_eff,
                "glyph_sense": _gsense,
                "dist1_m": _pr["dist_m"][0], "dist2_m": _pr["dist_m"][1],
                "foot_sep_m": _pr["foot_sep_m"],
                "foot_arc1_m": _lo, "foot_arc2_m": _hi,
                "segs": ",".join(map(str, _segs)),
            })
            if _gsense and _gsense != _pr["sense"]:
                _hook_conf.append({
                    "fault_id": _fid, "id1": _i1, "id2": _i2,
                    "sym1": _sym_of.get(_i1, ""), "sym2": _sym_of.get(_i2, ""),
                    "z_sense": _pr["sense"], "glyph_sense": _gsense,
                    "note": "相向指向形态——背离默认失效（z 符号翻转）；"
                            "glyph×旋转（实际指向）权威覆盖 z，"
                            "z 值留档为相向绘制证据（10-17 裁定）",
                })
    # 单独走滑钩（2026-10-17 用户裁定：允许单独存在不成对）——钩类符号
    # （rotations 注册族）未被 a/b 角色消费且未入对者，逐点经 glyph×旋转
    # 规则出旋向，以 kind=single 行入 _fault_hooks（id2 空、z 空、
    # sense=glyph_sense）——下游 gzeeb 消费同权（+3 票）
    _paired_ids = {int(_r["id1"]) for _r in _hook_rows}
    _paired_ids |= {int(_r["id2"]) for _r in _hook_rows
                    if str(_r.get("id2") or "")}
    _fid_of = {}
    for _f0, _subs in _assign.items():
        for _pid0, _px0, _py0 in _subs:
            _fid_of[_pid0] = _f0

    def _segs_of(_pid0):
        _f0 = _fid_of.get(_pid0)
        if _f0 is None or _f0 not in chains:
            return []
        _xy0 = _xy_of.get(_pid0)
        if _xy0 is None:
            return []
        _a, _ = chain_arc_position(chains[_f0], _xy0[0], _xy0[1],
                                   LON_M, LAT_M)
        return [int(_sg) for (_f, _sg), (_s0, _s1) in _seg_arc.items()
                if _f == _f0 and _s0 <= _a <= _s1]
    _n_single = 0
    for _, _r_ in aux_cat.iterrows():
        _sid0 = int(_r_["_src_id"])
        if _sid0 in _consumed or _sid0 in _paired_ids:
            continue
        _sym0 = str(int(_r_["symbol_no"]))
        if _sym0 not in _rot_cfg:
            continue
        _f0 = _fid_of.get(_sid0)
        _gs0 = _glyph_sense_of(_f0, _sid0, _sym0) if _f0 else ""
        if not _gs0:
            continue
        _hook_rows.append({
            "fault_id": _fid_of.get(_sid0, "?"), "id1": _sid0, "id2": "",
            "sym1": _sym0, "sym2": "",
            "z": "", "sense": _gs0, "glyph_sense": _gs0,
            "dist1_m": "", "dist2_m": "", "foot_sep_m": "",
            "foot_arc1_m": "", "foot_arc2_m": "",
            "segs": ",".join(str(_sg) for _sg in _segs_of(_sid0)),
            "kind": "single",
        })
        _n_single += 1
    if _n_single:
        print(f"   单独走滑钩（不成对）: {_n_single} 枚 → kind=single")

    _kept, _excluded = [], []
    for _row in _hook_rows:
        _s1 = str(_row["sym1"])
        _s2 = str(_row["sym2"])
        _c1 = _cls_of.get(_s1)
        _c2 = _cls_of.get(_s2)
        _admit, _shape_status = hook_shape_gate(
            [_c1, _c2], library_available=_shape_library_available)
        if _admit:
            _kept.append(_row)
        else:
            _excluded.append({**_row, "glyph1": _c1 or "unavailable",
                              "glyph2": _c2 or "unavailable",
                              "shape_status": _shape_status})
    if _excluded:
        pd.DataFrame(_excluded).to_csv(
            outdir / f"_fault_hooks_shape_excluded_{sh.key}.csv",
            index=False, encoding="utf-8-sig")
        print(f"   符号形态闸拦截: {len(_excluded)} 条非钩/缺库记录"
              f"（登记 _fault_hooks_shape_excluded_{sh.key}.csv）"
              f"——闭合三角形、复杂形、缺库或解码失败均不进入钩语义")
    _hdf = pd.DataFrame(_kept)
    _hp = outdir / f"_fault_hooks_{sh.key}.csv"
    if not len(_hdf):
        # 空表写表头（防下游 read_csv 空文件错误）
        _hdf = pd.DataFrame(columns=["fault_id", "id1", "id2", "sym1", "sym2",
                                     "z", "sense", "dist1_m", "dist2_m",
                                     "foot_sep_m", "foot_arc1_m", "foot_arc2_m",
                                     "segs"])
    _hdf.to_csv(_hp, index=False, encoding="utf-8-sig")
    if _hook_conf:
        pd.DataFrame(_hook_conf).to_csv(
            outdir / f"_fault_hooks_conflicts_{sh.key}.csv",
            index=False, encoding="utf-8-sig")
        print(f"钩对图形×旋转冲突: {len(_hook_conf)} 对 → "
              f"_fault_hooks_conflicts_{sh.key}.csv（待裁定）")
    print(f"走滑钩空间识别: {len(_hdf)} 对 → {_hp.name}"
          f"（候选池 {len(_pool)} 点，符号佐证 {sorted({str(v) for v in set(_hdf['sym1']) | set(_hdf['sym2'])}) if len(_hdf) else '无'}）")

    # 五类合法集核验（2026-10-11 用户裁定）：断层辅助点/性质点合法类仅五——
    # 上盘运动方向（a=1281 双短线）/倾向指示（b=1894 箭头）/走滑钩·左行/
    # 走滑钩·右行/倾角注记（纯数字°）；判别出五类之外的辅助点 → 未遵循国标、
    # 超出解析能力——登记 `_fault_aux_nonstandard_<key>.csv` 交裁定（核验只
    # 登记不剔除；剔除走符号码排除册/距离闸通道，各行其裁定）
    _hook_pos = set()
    if len(_hdf):
        _srcid2pos = {int(v): i for i, v in enumerate(wt["_src_id"])}
        for _c in ("id1", "id2"):
            for _v in _hdf[_c]:
                # 空 id 守卫（2026-10-17 测试集 20 幅案：J43C003003 等钩对
                # CSV 空 id 单元格 → int('') 崩）——空 id 无法映射位置，
                # 跳过不加入钩点集（钩对登记不受影响）
                if not str(_v or "").strip():
                    continue
                _p = _srcid2pos.get(int(_v))
                if _p is not None:
                    _hook_pos.add(_p)
    _unres = []
    for _, _r in assoc.iterrows():
        _sn = int(_r["sub_no"])
        if _sn in (1281, 1894) or _sn == 0:
            continue  # 上盘运动方向 / 倾向指示 / 倾角注记（五类内）
        if int(_r["aux_idx"]) in _hook_pos:
            continue  # 走滑钩·左/右行（空间识别成员）
        if _sn in _adjud:
            continue  # 已裁定注册码（不解析/角砾岩标记/非钩等）——语义已定
        if str(_sn) in _no_parse:
            continue  # 已裁定不解析（2026-10-13）——语义置空留池不报警
        _unres.append({"aux_idx": int(_r["aux_idx"]), "sub_no": _sn,
                       "reason": "判别角色超出五类合法集（非上盘运动方向/倾向指示"
                                 "/走滑钩·左行/走滑钩·右行/倾角注记）——未遵循国标、"
                                 "超出解析能力（2026-10-11 用户裁定）"})
    _nzp = outdir / f"_fault_aux_nonstandard_{sh.key}.csv"
    if _unres:
        pd.DataFrame(_unres).to_csv(_nzp, index=False, encoding="utf-8-sig")
        print(f"⚠ 五类合法集核验：{len(_unres)} 点超出（未遵循国标，超出解析能力）"
              f"→ {_nzp.name} 登记交裁定")
    elif _nzp.exists():
        _nzp.unlink()  # 清零防陈旧误读

    # —— 组合侧别统一判别（2026-10-13 用户裁定：虚拟 seg 主算法+b 股互验）——
    # 侧别是相对量（参照线×切向约定）：折返/双股实体上 a、b 各贴各股时
    # assoc 侧别符号会说谎（折返链在两股行进方向相反，K46C002002 a1714/b1715
    # 假同侧案）。同股：b 股锚定直判；异股：虚拟 seg 法——Fa（a 垂足）→J
    # （两段局部最近接近点，间距≤500m=结构相连）→Fb（b 垂足）构成虚拟段，
    # 分别对 a、b 求侧别（腿切向×离岸向量，约定同 _arc_side）；互验：b 股
    # 锚定法。两法关系一致才出判定；不一致/夹角退化（<20° 或 >160°）/
    # 无连接/跨实体 → (None,None,原因) 存疑——准确性优先
    _VSEG_GAP_MAX_M = 500.0
    _VSEG_DEGEN_DEG = 20.0

    def _row_of(aid):
        _q = assoc[assoc["aux_idx"] == aid]
        return _q.iloc[0] if len(_q) else None

    def _side_on_strand(aid, seg_idx, fid):
        """点相对指定股（段）的侧别：段垂足投回链取链切向（_arc_side 同约定）。"""
        _segm = fl_m.iloc[int(seg_idx)]
        _pt = wt.iloc[int(aid)].geometry
        _ptm = _pm(_pt)
        if _segm.geom_type == "MultiLineString":
            _segm = min(_segm.geoms, key=lambda g: g.distance(_ptm))
        _fp = _segm.interpolate(_segm.project(_ptm))
        _fpd = Point(_fp.x / LON_M, _fp.y / LAT_M)
        _ch = chains[fid]
        _d0 = _ch.project(_fpd)
        _e = 1e-9
        _p1 = _ch.interpolate(min(_ch.length, _d0 + _e))
        _p2 = _ch.interpolate(max(0.0, _d0 - _e))
        _tx = (_p1.x - _p2.x) * LON_M
        _ty = (_p1.y - _p2.y) * LAT_M
        _px = (_pt.x - _fpd.x) * LON_M
        _py = (_pt.y - _fpd.y) * LAT_M
        if math.hypot(_px, _py) < SIDE_NOISE_M:
            return None
        return 1 if _tx * _py - _ty * _px > 0 else -1

    def _pair_sides(aid, bid):
        """组合侧别统一判别：返回 (sa, sb, 方法注记)；存疑 (None,None,原因)。"""
        _ra, _rb = _row_of(aid), _row_of(bid)
        if str(_ra["fault_id"]) != str(_rb["fault_id"]):
            return None, None, "跨实体组合（追索规则限同实体）"
        _fid = str(_rb["fault_id"])
        try:
            _sb = int(float(_rb["side"]))
        except (TypeError, ValueError):
            _sb = None
        _sa_seg, _sb_seg = int(_ra["seg_idx"]), int(_rb["seg_idx"])
        if _sa_seg == _sb_seg:
            _sa = _side_on_strand(aid, _sb_seg, _fid)
            return _sa, _sb, "同股锚定"
        _pa = wt.iloc[int(aid)].geometry
        _pb = wt.iloc[int(bid)].geometry
        _pam, _pbm = _pm(_pa), _pm(_pb)
        _ga, _gb = fl_m.iloc[_sa_seg], fl_m.iloc[_sb_seg]
        if _ga.geom_type == "MultiLineString":
            _ga = min(_ga.geoms, key=lambda g: g.distance(_pam))
        if _gb.geom_type == "MultiLineString":
            _gb = min(_gb.geoms, key=lambda g: g.distance(_pbm))
        _Fa = _ga.interpolate(_ga.project(_pam))
        _Fb = _gb.interpolate(_gb.project(_pbm))
        _dab = _pam.distance(_pbm)
        _w = 1.5 * _dab + 500.0

        def _crop(g, fp):
            _s = g.project(fp)
            return _substring(g, max(0.0, _s - _w), min(g.length, _s + _w))

        _pj, _qj = _np_pts(_crop(_ga, _Fa), _crop(_gb, _Fb))
        _gap = _pj.distance(_qj)
        if _gap > _VSEG_GAP_MAX_M:
            return None, None, f"两段局部无连接（间距 {_gap:.0f}m>500m）"
        _J = ((_pj.x + _qj.x) / 2, (_pj.y + _qj.y) / 2)
        _t1 = (_J[0] - _Fa.x, _J[1] - _Fa.y)
        _t2 = (_Fb.x - _J[0], _Fb.y - _J[1])
        _va = (_pam.x - _Fa.x, _pam.y - _Fa.y)
        _vb = (_pbm.x - _Fb.x, _pbm.y - _Fb.y)
        if math.hypot(*_t1) < 1.0 or math.hypot(*_t2) < 1.0:
            return None, None, "虚拟 seg 腿退化（<1m）"

        def _ang360(u, v):
            _d = abs(math.degrees(math.atan2(u[0], u[1])
                                  - math.atan2(v[0], v[1]))) % 360.0
            return min(_d, 360.0 - _d)

        _ga1, _gb1 = _ang360(_t1, _va), _ang360(_t2, _vb)
        if (_ga1 < _VSEG_DEGEN_DEG or _ga1 > 180.0 - _VSEG_DEGEN_DEG
                or _gb1 < _VSEG_DEGEN_DEG or _gb1 > 180.0 - _VSEG_DEGEN_DEG):
            return None, None, (f"腿×离岸向量近平行（叉积退化 "
                                f"{_ga1:.0f}°/{_gb1:.0f}°）")
        _sa_v = 1 if _t1[0] * _va[1] - _t1[1] * _va[0] > 0 else -1
        _sb_v = 1 if _t2[0] * _vb[1] - _t2[1] * _vb[0] > 0 else -1
        _sa_b = _side_on_strand(aid, _sb_seg, _fid)
        if _sb is None or _sa_b is None:
            return None, None, "互验侧别缺省"
        if (_sa_v == _sb_v) != (_sa_b == _sb):
            return None, None, ("两法冲突：虚拟seg="
                                f"{'同' if _sa_v == _sb_v else '异'}侧 / b股="
                                f"{'同' if _sa_b == _sb else '异'}侧")
        return _sa_v, _sb_v, f"虚拟seg+b股互验一致（段间距 {_gap:.0f}m）"

    # 裁定组合锁定（2026-10-12 K46C002002 a1714+b1715 案）：实体折返致链弧
    # 臂距失真时，用户可直接锁定 a-b；2026-11-25 扩展为显式 a-b-a。
    # 侧别仍按 b 所在股链重导：两 a 必须同侧，b 与 a 同侧=正、异侧=逆；
    # 与裁定期望不符或成员已被规则占用时只登记存疑，不强行入表。
    for _pk, _pe in _pair_ovr.items():
        _aids = pair_override_aux_ids(_pe)
        _bid = int(_pe["b"])
        _missing = [x for x in _aids if not len(assoc[assoc["aux_idx"] == x])]
        if not len(assoc[assoc["aux_idx"] == _bid]):
            _missing.append(_bid)
        if _missing:
            review.append({"aux_idx": _aids[0], "sub_no": 0,
                           "note": f"裁定组合 {_pk}：成员 {_missing} 缺席（出池/过滤）——未入表"})
            continue
        _occupied = next((True for _t in trip_rows
                          if any(str(x) in str(_t["a1281"]).split("/") for x in _aids)
                          or _bid == int(_t["a1894"])), False)
        if _occupied:
            review.append({"aux_idx": _aids[0], "sub_no": 0,
                           "note": f"裁定组合 {_pk}：成员已被规则成组占用——冲突登记"})
            continue
        _rb = assoc[assoc["aux_idx"] == _bid].iloc[0]
        _fid_b = str(_rb["fault_id"])
        _sides, _hows = [], []
        for _aid in _aids:
            _sa_i, _sb_i, _how_i = _pair_sides(_aid, _bid)
            if _sa_i is None or _sb_i is None:
                review.append({"aux_idx": _aid, "sub_no": 0,
                               "note": f"裁定组合 {_pk}：侧别判别存疑（{_how_i}）——不入表"})
                _sides = []
                break
            _sides.append((_sa_i, _sb_i))
            _hows.append(_how_i)
        if not _sides:
            continue
        _a_side_values = {x[0] for x in _sides}
        _b_side_values = {x[1] for x in _sides}
        if len(_a_side_values) != 1 or len(_b_side_values) != 1:
            review.append({"aux_idx": _aids[0], "sub_no": 0,
                           "note": f"裁定组合 {_pk}：两 a 异侧或 b 侧别不一致——非法 a-b-a，不入表"})
            continue
        _sa = _a_side_values.pop()
        _sb = _b_side_values.pop()
        _v = "正断层产状点" if _sa == _sb else "逆断层产状点"
        _exp = str(_pe.get("verdict", "")).strip()
        _how = "；".join(_hows)
        if _exp and _v != _exp:
            review.append({"aux_idx": _aids[0], "sub_no": 0,
                           "note": f"裁定组合 {_pk}：判别重导「{_v}」≠ 注册期望"
                                   f"「{_exp}」（{_how}）——冲突存疑，不入表"})
            continue
        _points = [_pm(wt.iloc[x].geometry) for x in [*_aids, _bid]]
        # Explicit adjudicated pairs use the same metric coordinate transform as
        # spatial fallback.  Raw longitude/latitude degrees made large spans
        # round to zero (e.g. K44C002004 F018 a242/a247+b245).
        _span = max_pair_span_m(_points)
        _form = "a-b-a" if len(_aids) == 2 else "a-b"
        trip_rows.append({"fault_id": _fid_b, "src": "adjudicated_pair",
                          "a1281": "/".join(str(x) for x in _aids), "a1894": _bid,
                          "sides_1281": "/".join(str(x[0]) for x in _sides),
                          "side_1894": _sb, "span_m": round(_span, 0),
                          "verdict": _v, "form": _form, "gzeeb_check": None})
        review.append({"aux_idx": _aids[0], "sub_no": 0,
                       "note": f"裁定组合 {_pk}：a{'/a'.join(str(x) for x in _aids)}+b{_bid} "
                               f"锁定成组（{_form}，{_v}，空间跨距 {_span:.0f}m，{_how}）"
                               + ("；角色歧义闸在场，组合经用户裁定直锁"
                                  if _ROLE_AMBIG else "")})
        print(f"   裁定组合 {_pk}: a{'/a'.join(str(x) for x in _aids)}+b{_bid} "
              f"→ {_form}（{_v}，空间 {_span:.0f}m）")

    # 孤立 a 空间追索兜底（2026-10-12 用户裁定）：规则判别后仍孤立的带内 a，
    # 允许在同断层实体内按空间直线距离追索最近孤立 b 成组（a-b / 双 a 时
    # a-b-a）——实体折返/汇聚拓扑下链弧臂距失真（F002 案 68.7km 弧距 vs
    # 1992m 空间）的补位通道。约束：同实体硬条件、空间上限沿用臂长量级 4km、
    # 侧别统一按 b 所在股链切向重导（与 _arc_side 同源）、同侧=正/异侧=逆
    # 照旧、双 a 互异侧→存疑不入表；src=spatial_nearest 可溯源
    _SPATIAL_FB_MAX_M = 4000.0
    # 扩大臂长档（2026-10-13 用户裁定）：存在孤立 a 时允许扩大臂长至 8km
    # （2×基准）谋求合法 a-b-a/a-b 组合——K46C002002-F009 案（40.6km 大断裂
    # 长臂测量：两臂 4466/4002m 贴 4km 界外 466m/2m，全部判别闸口通过）。
    # 扩档组 src=spatial_nearest_ext + 审查册标注，与基准档分级可辨
    _SPATIAL_FB_EXT_M = 8000.0

    _in_trip_a, _in_trip_b = set(), set()
    for _t in trip_rows:
        for _x in str(_t["a1281"]).split("/"):
            if _x.strip().lstrip("-").isdigit():
                _in_trip_a.add(int(_x))
        try:
            _in_trip_b.add(int(_t["a1894"]))
        except (TypeError, ValueError):
            pass
    _iso_a = [int(_i) for _i in assoc[
        # 第一阶段只处理带内a，先完整保留原有强组合；带外a在第二阶段
        # 仅向尚未被占用的b追加弱组合，禁止替换或稀释既有有效组合。
        (assoc["sub_no"] == 1281) & (assoc["dist_band_ok"] != "out")
        & (assoc["status_note"] != "orphan")]["aux_idx"]
        if int(_i) not in _in_trip_a]
    _iso_b = [int(_i) for _i in assoc[
        (assoc["sub_no"] == 1894) & (assoc["dist_band_ok"] != "out")
        & (assoc["status_note"] != "orphan")]["aux_idx"]
        if int(_i) not in _in_trip_b]
    _fb_groups = {}
    for _aid in _iso_a:
        _ra = _row_of(_aid)
        _pa = _pm(wt.iloc[_aid].geometry)
        _best = None
        for _bid in _iso_b:
            _rb = _row_of(_bid)
            if _rb is None or str(_rb["fault_id"]) != str(_ra["fault_id"]):
                continue
            _d = _pa.distance(_pm(wt.iloc[_bid].geometry))
            _key = (str(_ra["dist_band_ok"]) == "out", _d)
            if _d <= _SPATIAL_FB_EXT_M and (_best is None or _key < _best[0]):
                _best = (_key, _bid, _d)
        if _best is not None:
            _fb_groups.setdefault(_best[1], []).append((_aid, _best[2]))
    if _ROLE_AMBIG and _fb_groups:
        # 角色歧义在场：a 角色身份受争议——空间追索为机器推导通道，关闭
        #（与重归属关闭同构，2026-10-13 K46C001003-1827 案堵漏）
        review.append({"aux_idx": 0, "sub_no": 0,
                       "note": f"角色歧义在场：空间追索兜底关闭，"
                               f"{len(_fb_groups)} 候选组未入表（歧义解除后恢复）"})
        print(f"   ⚠ 角色歧义在场：空间追索兜底关闭（{len(_fb_groups)} 候选组未入表）")
        _fb_groups = {}
    _n_fb = 0
    for _bid, _als in sorted(_fb_groups.items()):
        _rb = _row_of(_bid)
        _fid = str(_rb["fault_id"])
        _als = sorted(_als, key=lambda x: (
            str(_row_of(x[0])["dist_band_ok"]) == "out", x[1]))[:2]
        _sas = []
        _sb = None
        _hows = []
        for _aid, _d in _als:
            _sa2, _sb2, _hw = _pair_sides(_aid, _bid)
            _sas.append((_aid, _sa2, _d))
            _sb = _sb2
            _hows.append(_hw)
        if _sb is None or any(s is None for _, s, _ in _sas):
            review.append({"aux_idx": _als[0][0], "sub_no": 1281,
                           "note": f"空间追索 {_fid}: 侧别判别存疑"
                                   f"（{'；'.join(_hows)}）——不入表"})
            continue
        if len(_sas) == 2 and _sas[0][1] != _sas[1][1]:
            review.append({"aux_idx": _sas[0][0], "sub_no": 1281,
                           "note": f"空间追索 {_fid}: 双 a 互异侧——存疑不入表"})
            continue
        _v = "正断层产状点" if _sas[0][1] == _sb else "逆断层产状点"
        _form = "a-b" if len(_sas) == 1 else "a-b-a"
        _span = max(d for _, _, d in _sas)
        _ext = _span > _SPATIAL_FB_MAX_M   # 扩大臂长档标记（2026-10-13 裁定）
        _out_members = any(str(_row_of(_aid)["dist_band_ok"]) == "out"
                           for _aid, _, _ in _sas)
        _src = (("spatial_nearest_outband_ext" if _ext else "spatial_nearest_outband")
                if _out_members else ("spatial_nearest_ext" if _ext else "spatial_nearest"))
        trip_rows.append({
            "fault_id": _fid,
            "src": _src,
            "a1281": "/".join(str(a) for a, _, _ in _sas), "a1894": _bid,
            "sides_1281": "/".join(str(s) for _, s, _ in _sas),
            "side_1894": _sb, "span_m": round(_span, 0), "verdict": _v,
            "form": _form,
            "gzeeb_check": "带外a弱组合降信" if _out_members else None})
        _n_fb += 1
        review.append({"aux_idx": _sas[0][0], "sub_no": 1281,
                       "note": f"孤立 a 空间追索{'（扩大臂长档）' if _ext else ''}成组："
                               f"{'/'.join(str(a) for a, _, _ in _sas)}"
                               f"→b{_bid}（{_v}，空间距 {'/'.join(f'{d:.0f}' for _, _, d in _sas)}m，"
                               f"{'；'.join(_hows)}）"
                               + ("；带外成员仅作弱组合，票权降信"
                                  if _out_members else "")})
        print(f"   孤立 a 空间追索{'[扩档]' if _ext else ''}: {_fid} "
              f"a{'/'.join(str(a) for a, _, _ in _sas)}+b{_bid} → {_v}"
              f"（{_form}，空间 {_span:.0f}m）")
    # 第二阶段：带外a只向尚未被占用的b追加弱组合。第一阶段的带内
    # 组合已经全部冻结，因此带外成员不得替换、冲掉或稀释既有组合。
    _used_a2, _used_b2 = set(), set()
    for _t in trip_rows:
        for _x in str(_t["a1281"]).split("/"):
            if _x.strip().lstrip("-").isdigit():
                _used_a2.add(int(_x))
        try:
            _used_b2.add(int(_t["a1894"]))
        except (TypeError, ValueError):
            pass
    _outband_ablate = "outband" in {
        x.strip() for x in os.environ.get("G4C_ABLATE", "").split(",") if x.strip()}
    if _outband_ablate:
        print("   带外空间追索: G4C_ABLATE=outband 消融（第二阶段跳过）")
    _out_a2 = [] if _outband_ablate else [int(_i) for _i in assoc[
        (assoc["sub_no"] == 1281) & (assoc["status_note"] != "orphan")]["aux_idx"]
        if int(_i) not in _used_a2]
    _out_b2 = [] if _outband_ablate else [int(_i) for _i in assoc[
        (assoc["sub_no"] == 1894) & (assoc["dist_band_ok"] != "out")
        & (assoc["status_note"] != "orphan")]["aux_idx"]
        if int(_i) not in _used_b2]
    _out_fb_groups = {}
    _long_fb_groups = {}
    for _aid in _out_a2:
        _ra = _row_of(_aid)
        _pa = _pm(wt.iloc[_aid].geometry)
        _best = None
        for _bid in _out_b2:
            _rb = _row_of(_bid)
            if _rb is None or str(_rb["fault_id"]) != str(_ra["fault_id"]):
                continue
            _d = _pa.distance(_pm(wt.iloc[_bid].geometry))
            if _d <= SPATIAL_FB_LONG_ARM_MAX_M and (_best is None or _d < _best[0]):
                _best = (_d, _bid)
        if _best is not None and str(_ra["dist_band_ok"]) != "out" \
                and _best[0] <= _SPATIAL_FB_EXT_M:
            continue  # 带内短臂已由第一阶段处理；第二阶段只补带外组或长臂组
        if _best is not None:
            _target = (_long_fb_groups if _best[0] > _SPATIAL_FB_EXT_M
                       else _out_fb_groups)
            _target.setdefault(_best[1], []).append((_aid, _best[0]))
    for _bid, _als in sorted(_out_fb_groups.items()):
        _rb = _row_of(_bid)
        _fid = str(_rb["fault_id"])
        _als = sorted(_als, key=lambda x: x[1])[:2]
        _sas = []
        _sb = None
        _hows = []
        for _aid, _d in _als:
            _sa2, _sb2, _hw = _pair_sides(_aid, _bid)
            _sas.append((_aid, _sa2, _d))
            _sb = _sb2
            _hows.append(_hw)
        if _sb is None or any(s is None for _, s, _ in _sas):
            review.append({"aux_idx": _als[0][0], "sub_no": 1281,
                           "note": f"带外空间追索 {_fid}: 侧别判别存疑"
                                   f"（{'；'.join(_hows)}）——不入表"})
            continue
        if len(_sas) == 2 and _sas[0][1] != _sas[1][1]:
            review.append({"aux_idx": _sas[0][0], "sub_no": 1281,
                           "note": f"带外空间追索 {_fid}: 双a互异侧——存疑不入表"})
            continue
        _v = "正断层产状点" if _sas[0][1] == _sb else "逆断层产状点"
        _form = "a-b" if len(_sas) == 1 else "a-b-a"
        _span = max(d for _, _, d in _sas)
        _ext = _span > _SPATIAL_FB_MAX_M
        _long = _span > _SPATIAL_FB_EXT_M
        _src = "spatial_nearest_outband_ext" if _ext else "spatial_nearest_outband"
        _check = "带外a弱组合降信"
        if _long:
            _arcs = [float(_row_of(_sas[0][0])["arc_s"]), float(_rb["arc_s"]),
                     float(_row_of(_sas[-1][0])["arc_s"])]
            _segs = [int(_row_of(_sas[0][0])["seg_idx"]), int(_rb["seg_idx"]),
                     int(_row_of(_sas[-1][0])["seg_idx"])]
            _fault_len = chains_m[_fid].length if _fid in chains_m else 0.0
            _pair_points = ([_pm(wt.iloc[_aid].geometry) for _aid, _, _ in _sas]
                            + [_pm(wt.iloc[_bid].geometry)])
            _long_span = max_pair_span_m(_pair_points) if len(_sas) == 2 else _span
            if not is_long_arm_ab_a_candidate(_span, _arcs, _segs, _fault_len):
                review.append({"aux_idx": _als[0][0], "sub_no": 1281,
                               "note": f"带外长臂 {_fid}: 仅允许同实体a-b-a、b位于双a之间，"
                                       f"且各臂长≤自适应上限{outband_long_arm_cap_m(_fault_len):.0f}m——不入表"})
                continue
            _src = "spatial_nearest_outband_long_arm"
            _check = "长臂带外a-b-a弱组合降信"
        trip_rows.append({
            "fault_id": _fid,
            "src": _src,
            "a1281": "/".join(str(a) for a, _, _ in _sas), "a1894": _bid,
            "sides_1281": "/".join(str(s) for _, s, _ in _sas),
            "side_1894": _sb, "span_m": round(_span, 0), "verdict": _v,
            "form": _form, "gzeeb_check": _check})
        _n_fb += 1
        _note = (f"带外a空间追索{'（扩大臂长档）' if _ext else ''}成组："
                 f"{'/'.join(str(a) for a, _, _ in _sas)}"
                 f"→b{_bid}（{_v}，空间距 {'/'.join(f'{d:.0f}' for _, _, d in _sas)}m，"
                 f"{'；'.join(_hows)}）；带外成员仅作弱组合，票权降信")
        if _long:
            _note += f"；全点间跨距{_long_span:.0f}m"
        review.append({"aux_idx": _sas[0][0], "sub_no": 1281, "note": _note})

    # 第三阶段：长臂按b的a位空缺处理。未组合b可新建a-b-a；已有a-b的b
    # 仍有一个空缺位，但只接受与原a同侧、位于b另一弧侧的孤立长臂a；
    # 已有a-b-a则封闭。弱组只增补为弱a-b-a，不得替换或提升既有成员。
    _augment_ablate = "augment_inband" in {
        x.strip() for x in os.environ.get("G4C_ABLATE", "").split(",") if x.strip()}
    _used_b_long = set()
    _used_a_long = set()
    _existing_by_b_long = {}
    for _t in trip_rows:
        try:
            _bid0 = int(_t["a1894"])
            _used_b_long.add(_bid0)
            _existing_by_b_long[_bid0] = _t
            _used_a_long.update(int(x) for x in str(_t["a1281"]).split("/") if x)
        except (TypeError, ValueError):
            pass
    _long_candidate_counts = Counter(
        int(_als0[0]) for _values in _long_fb_groups.values() for _als0 in _values)
    _n_weak_long = 0
    for _bid, _als in sorted(_long_fb_groups.items()):
        _als = sorted(_als, key=lambda x: x[1])[:2]
        if _bid in _used_b_long:
            _t = _existing_by_b_long[_bid]
            if (_augment_ablate or str(_t.get("form")) != "a-b"
                    or str(_t.get("src")) not in {
                        "spatial_nearest_outband", "spatial_nearest_outband_ext"}
                    or "降信" not in str(_t.get("gzeeb_check") or "")):
                continue
            if len(_als) != 1:
                review.append({"aux_idx": _als[0][0], "sub_no": 1281,
                               "note": "弱组长臂补位候选在空缺位内不唯一——不改组"})
                continue
            _aid, _candidate_arm = _als[0]
            _existing_aid = int(str(_t["a1281"]))
            _ra, _rc, _rb = _row_of(_existing_aid), _row_of(_aid), _row_of(_bid)
            if _ra is None or _rc is None or _rb is None:
                continue
            if (_aid in _used_a_long or _long_candidate_counts[_aid] != 1
                    or str(_ra["dist_band_ok"] or "") != "out"
                    or (str(_rc["dist_band_ok"] or "") == ""
                        and str(_rc["direction_status"] or "") != "unique_support")
                    or str(_rb["dist_band_ok"] or "") != ""
                    or str(_rb["direction_status"] or "") != "unique_support"
                    or any(str(_r["status_note"] or "") not in ("", "None", "nan")
                           or str(_r["glyph_identity"] or "") != "consistent"
                           for _r in (_ra, _rc, _rb))):
                continue
            _fid = str(_rb["fault_id"])
            _existing_measure, _ = directional_chain_metric(
                1281, _ra["dip_az"], _pm(wt.iloc[_existing_aid].geometry), chains_m.get(_fid))
            _measure, _ = directional_chain_metric(
                1281, _rc["dip_az"], _pm(wt.iloc[_aid].geometry), chains_m.get(_fid))
            if _existing_measure is None or _existing_measure < 70.0:
                continue
            _pbm = _pm(wt.iloc[_bid].geometry)
            _existing_arm = _pm(wt.iloc[_existing_aid].geometry).distance(_pbm)
            _existing_arc_arm = abs(float(_ra["arc_s"]) - float(_rb["arc_s"]))
            _candidate_arc_arm = abs(float(_rc["arc_s"]) - float(_rb["arc_s"]))
            _fault_len = chains_m[_fid].length if _fid in chains_m else 0.0
            _v = weak_long_arm_augmentation_verdict(
                _ra["side"], _rc["side"], _rb["side"],
                _ra["arc_s"], _rc["arc_s"], _rb["arc_s"],
                _existing_arm, _candidate_arm, _existing_arc_arm, _candidate_arc_arm,
                _fault_len, _measure, _SPATIAL_FB_EXT_M)
            if not _v or _v != str(_t["verdict"]):
                continue
            _aids = sorted([_existing_aid, _aid])
            _t.update({
                "src": "weak_long_arm_augmentation",
                "a1281": "/".join(str(x) for x in _aids),
                "sides_1281": "/".join(str(int(float(_row_of(x)["side"]))) for x in _aids),
                "span_m": round(max(_existing_arm, _candidate_arm), 0),
                "form": "a-b-a",
                "gzeeb_check": str(_t.get("gzeeb_check") or "")
                               + "；孤立长臂a填补空缺位形成弱a-b-a"})
            _direction_metric_map.setdefault(_aid, {})[_fid] = _measure
            _used_a_long.add(_aid)
            _n_weak_long += 1
            review.append({
                "aux_idx": _aid, "sub_no": 1281,
                "note": f"孤立长臂a {_aid} 填补 {_fid}/b{_bid} 的空缺a位："
                        f"与原a{_existing_aid}同侧且位于b另一弧侧，图面臂{_existing_arm:.0f}/"
                        f"{_candidate_arm:.0f}m，弧臂{_existing_arc_arm:.0f}/{_candidate_arc_arm:.0f}m，"
                        f"上限{outband_long_arm_cap_m(_fault_len):.0f}m，夹角{_measure:.1f}°；"
                        f"候选唯一，原{_v}不变；原a的out/歧义与weak=1保留，"
                        f"补位a带籍={_rc['dist_band_ok'] or 'in'}，不虚构新成员out"})
            continue
        _rb = _row_of(_bid)
        _fid = str(_rb["fault_id"])
        _pair_results = []
        _hows = []
        for _aid, _d in _als:
            _sa2, _sb2, _hw = _pair_sides(_aid, _bid)
            _pair_results.append((_sa2, _sb2, _hw))
            _hows.append(_hw)
        if len(_als) != 2:
            review.append({"aux_idx": _als[0][0], "sub_no": 1281,
                           "note": f"长臂空间追索 {_fid}: 长臂仅允许a-b-a——不入表"})
            continue
        # 同一断层实体的跨段图面间隔不等于实体断裂。只有实际因局部间隔
        # 失判的那一条臂可回退到原生侧别；其他臂的独立判别结果不得被覆盖。
        _resolved = resolve_long_arm_sides(
            _pair_results, [_row_of(_aid)["side"] for _aid, _ in _als], _rb["side"])
        if _resolved is None:
            review.append({"aux_idx": _als[0][0], "sub_no": 1281,
                           "note": f"长臂空间追索 {_fid}: 侧别判别存疑"
                                   f"（{'；'.join(_hows)}）——不入表"})
            continue
        _a_sides, _sb, _gap_fallback = _resolved
        _sas = [(_aid, _a_sides[_i], _d) for _i, (_aid, _d) in enumerate(_als)]
        if _gap_fallback:
            _hows.append("同实体跨段采用既有侧别；局部间距>500m仅作弱组合")
        if _sas[0][1] != _sas[1][1]:
            review.append({"aux_idx": _sas[0][0], "sub_no": 1281,
                           "note": f"长臂空间追索 {_fid}: 双a互异侧——存疑不入表"})
            continue
        _v = "正断层产状点" if _sas[0][1] == _sb else "逆断层产状点"
        _span = max(d for _, _, d in _sas)
        _ext = _span > _SPATIAL_FB_MAX_M
        _arcs = [float(_row_of(_sas[0][0])["arc_s"]), float(_rb["arc_s"]),
                 float(_row_of(_sas[-1][0])["arc_s"])]
        _segs = [int(_row_of(_sas[0][0])["seg_idx"]), int(_rb["seg_idx"]),
                 int(_row_of(_sas[-1][0])["seg_idx"])]
        _fault_len = chains_m[_fid].length if _fid in chains_m else 0.0
        _pair_points = ([_pm(wt.iloc[_aid].geometry) for _aid, _, _ in _sas]
                        + [_pm(wt.iloc[_bid].geometry)])
        _long_span = max_pair_span_m(_pair_points)
        if not is_long_arm_ab_a_candidate(_span, _arcs, _segs, _fault_len):
            review.append({"aux_idx": _als[0][0], "sub_no": 1281,
                           "note": f"带外长臂 {_fid}: 仅允许同实体a-b-a、b位于双a之间，"
                                   f"且各臂长≤自适应上限{outband_long_arm_cap_m(_fault_len):.0f}m——不入表"})
            continue
        _check = "长臂带外a-b-a弱组合降信"
        if _gap_fallback:
            _check += "；局部间距>500m仍按同实体弱组合"
        trip_rows.append({
            "fault_id": _fid, "src": "spatial_nearest_outband_long_arm",
            "a1281": "/".join(str(a) for a, _, _ in _sas), "a1894": _bid,
            "sides_1281": "/".join(str(s) for _, s, _ in _sas),
            "side_1894": _sb, "span_m": round(_span, 0), "verdict": _v,
            "form": "a-b-a", "gzeeb_check": _check})
        _n_fb += 1
        review.append({"aux_idx": _sas[0][0], "sub_no": 1281,
                       "note": f"长臂a-b-a空间追索{'（扩大臂长档）' if _ext else ''}成组："
                               f"{'/'.join(str(a) for a, _, _ in _sas)}"
                               f"→b{_bid}（{_v}，空间距 {'/'.join(f'{d:.0f}' for _, _, d in _sas)}m，"
                               f"{'；'.join(_hows)}）；带外成员仅作弱组合，票权降信；"
                               f"全点间跨距{_long_span:.0f}m"})

    if _n_weak_long:
        print(f"   弱组长臂空缺位增补: {_n_weak_long} 组（同侧异弧位，weak=1与原判定不变）")

    if _fb_groups and not _n_fb:
        print("   孤立 a 空间追索: 候选组均存疑未入表（审查册登记）")

    # 第四阶段：带内孤立a可增补既有强a-b为a-b-a。只允许同实体、三点均在
    # 距离带内且方向支持唯一、双a同侧、b严格居中、两臂均≤8000m的候选；
    # 原判定与强票权不得改变。该阶段不处理带外/弱组合，也不允许多a竞争。
    _used_a_augment = {int(x) for _t in trip_rows
                       for x in str(_t["a1281"]).split("/") if str(x).strip()}
    _n_augment = 0
    if not _augment_ablate:
        for _t in trip_rows:
            if (str(_t.get("form")) != "a-b"
                    or str(_t.get("src")) != "chain_extracted"
                    or str(_t.get("gzeeb_check") or "")):
                continue
            try:
                _existing_aid = int(str(_t["a1281"]))
                _bid = int(_t["a1894"])
            except (TypeError, ValueError):
                continue
            _ra, _rb = _row_of(_existing_aid), _row_of(_bid)
            if _ra is None or _rb is None:
                continue
            if any(str(_r["dist_band_ok"] or "") != ""
                   or str(_r["direction_status"] or "") != "unique_support"
                   for _r in (_ra, _rb)):
                continue
            _fid = str(_rb["fault_id"])
            _pbm = _pm(wt.iloc[_bid].geometry)
            _existing_arm = _pm(wt.iloc[_existing_aid].geometry).distance(_pbm)
            _candidates = []
            for _, _rc in assoc[(assoc["sub_no"] == 1281)
                                & (assoc["fault_id"].astype(str) == _fid)].iterrows():
                _aid = int(_rc["aux_idx"])
                if (_aid in _used_a_augment or str(_rc["status_note"] or "") == "orphan"
                        or str(_rc["dist_band_ok"] or "") != ""
                        or str(_rc["direction_status"] or "") != "unique_support"
                        or str(_rc["glyph_identity"] or "") != "consistent"):
                    continue
                _candidate_arm = _pm(wt.iloc[_aid].geometry).distance(_pbm)
                _v = inband_ab_augmentation_verdict(
                    _ra["side"], _rc["side"], _rb["side"],
                    _ra["arc_s"], _rc["arc_s"], _rb["arc_s"],
                    _existing_arm, _candidate_arm, _SPATIAL_FB_EXT_M)
                if not _v or _v != str(_t["verdict"]):
                    continue
                _candidates.append((_candidate_arm, _aid, _v))
            if not _candidates:
                continue
            _best_distance = min(x[0] for x in _candidates)
            _best = [x for x in _candidates if abs(x[0] - _best_distance) <= 1e-6]
            if len(_best) != 1:
                review.append({"aux_idx": _existing_aid, "sub_no": 1281,
                               "note": f"带内a-b增补 {_fid}: 多个等距合法a候选——存疑不改组"})
                continue
            _candidate_arm, _aid, _v = _best[0]
            _aids = sorted([_existing_aid, _aid])
            _t.update({
                "src": "chain_augmented_inband_a_b_a",
                "a1281": "/".join(str(x) for x in _aids),
                "sides_1281": "/".join(str(int(float(_row_of(x)["side"]))) for x in _aids),
                "span_m": round(max(_existing_arm, _candidate_arm), 0),
                "form": "a-b-a", "gzeeb_check": "带内孤立a增补既有强a-b为a-b-a"})
            _used_a_augment.add(_aid)
            _n_augment += 1
            review.append({
                "aux_idx": _aid, "sub_no": 1281,
                "note": f"带内孤立a {_aid} 增补 {_fid}/b{_bid}：与a{_existing_aid}同侧，"
                        f"b位于双a弧位之间，两臂{_existing_arm:.0f}/{_candidate_arm:.0f}m"
                        f"≤{_SPATIAL_FB_EXT_M:.0f}m；原{_v}与强票权不变，升级为a-b-a"})
    if _n_augment:
        print(f"   带内a-b增补: {_n_augment} 组（同侧居中，原判定与强票权不变）")

    # 第五阶段：距离下限孤立a的扩展臂结构增补。只豁免经验下限，同时继承
    # 高角度、身份、同侧、b居中、双口径臂长及原判定不变等全部硬约束。
    # 候选必须在该宿主及全部宿主之间均唯一，禁止叠加歧义或稀释既有强票。
    _n_lower_extended = 0
    if not _augment_ablate and "1281" in band:
        _lower_proposals = []
        for _t in trip_rows:
            if (str(_t.get("form")) != "a-b"
                    or str(_t.get("src")) not in {
                        "chain_extracted", "spatial_nearest", "spatial_nearest_ext"}
                    or str(_t.get("gzeeb_check") or "")):
                continue
            try:
                _existing_aid = int(str(_t["a1281"]))
                _bid = int(_t["a1894"])
            except (TypeError, ValueError):
                continue
            _ra, _rb = _row_of(_existing_aid), _row_of(_bid)
            if _ra is None or _rb is None:
                continue
            if any(str(_r["dist_band_ok"] or "") != ""
                   or str(_r["direction_status"] or "") != "unique_support"
                   or str(_r["status_note"] or "") not in ("", "None", "nan")
                   for _r in (_ra, _rb)):
                continue
            _fid = str(_rb["fault_id"])
            _pbm = _pm(wt.iloc[_bid].geometry)
            _existing_arm = _pm(wt.iloc[_existing_aid].geometry).distance(_pbm)
            _existing_arc_arm = abs(float(_ra["arc_s"]) - float(_rb["arc_s"]))
            for _, _rc in assoc[(assoc["sub_no"] == 1281)
                                & (assoc["fault_id"].astype(str) == _fid)].iterrows():
                _aid = int(_rc["aux_idx"])
                if (_aid in _used_a_augment
                        or str(_rc["dist_band_ok"] or "") != "out"
                        or str(_rc["status_note"] or "") not in ("", "None", "nan")
                        or str(_rc["glyph_identity"] or "") != "consistent"):
                    continue
                _candidate_arm = _pm(wt.iloc[_aid].geometry).distance(_pbm)
                _candidate_arc_arm = abs(float(_rc["arc_s"]) - float(_rb["arc_s"]))
                _measure, _ = directional_chain_metric(
                    1281, _rc["dip_az"], _pm(wt.iloc[_aid].geometry), chains_m.get(_fid))
                _v = lower_band_extended_augmentation_verdict(
                    _ra["side"], _rc["side"], _rb["side"],
                    _ra["arc_s"], _rc["arc_s"], _rb["arc_s"],
                    _existing_arm, _candidate_arm,
                    _existing_arc_arm, _candidate_arc_arm,
                    float(_rc["dist_m"]), float(band["1281"][0]), _measure,
                    _SPATIAL_FB_EXT_M)
                if not _v or _v != str(_t["verdict"]):
                    continue
                _lower_proposals.append({
                    "row": _t, "host": (_fid, _existing_aid, _bid), "candidate": _aid,
                    "existing_arm": _existing_arm, "candidate_arm": _candidate_arm,
                    "existing_arc_arm": _existing_arc_arm,
                    "candidate_arc_arm": _candidate_arc_arm,
                    "measure": _measure, "verdict": _v})
        _candidate_counts = Counter(p["candidate"] for p in _lower_proposals)
        _host_counts = Counter(p["host"] for p in _lower_proposals)
        _lower_reject_reported = set()
        for _p in sorted(_lower_proposals,
                         key=lambda p: (p["host"], p["candidate"])):
            if _candidate_counts[_p["candidate"]] != 1 or _host_counts[_p["host"]] != 1:
                if _p["candidate"] not in _lower_reject_reported:
                    review.append({"aux_idx": _p["candidate"], "sub_no": 1281,
                                   "note": "距离下限扩展臂增补候选跨宿主或宿主内不唯一——不改组"})
                    _lower_reject_reported.add(_p["candidate"])
                continue
            _t, _aid = _p["row"], _p["candidate"]
            _existing_aid, _bid = _p["host"][1], _p["host"][2]
            _aids = sorted([_existing_aid, _aid])
            _check = (f"距离下限孤立a扩展臂增补（唯一/同侧/异弧侧/"
                      f"{_p['measure']:.1f}°）")
            _t.update({
                "src": "lower_band_extended_augmentation",
                "a1281": "/".join(str(x) for x in _aids),
                "sides_1281": "/".join(str(int(float(_row_of(x)["side"]))) for x in _aids),
                "span_m": round(max(_p["existing_arm"], _p["candidate_arm"]), 0),
                "form": "a-b-a", "gzeeb_check": _check})
            promote_lower_band_structural_member(
                assoc, _aid, _p["host"][0], _p["measure"])
            _direction_metric_map.setdefault(_aid, {})[_p["host"][0]] = _p["measure"]
            _used_a_augment.add(_aid)
            _n_lower_extended += 1
            review.append({
                "aux_idx": _aid, "sub_no": 1281,
                "note": f"距离下限孤立a {_aid} 扩展臂增补 {_p['host'][0]}/b{_bid}："
                        f"原生out保留于pre_structural_dist_band；与a{_existing_aid}同侧、b居中，"
                        f"图面臂{_p['existing_arm']:.0f}/{_p['candidate_arm']:.0f}m，"
                        f"弧臂{_p['existing_arc_arm']:.0f}/{_p['candidate_arc_arm']:.0f}m，"
                        f"夹角{_p['measure']:.1f}°；候选全局唯一，原{_p['verdict']}及strong=2不变"})
    if _n_lower_extended:
        print(f"   距离下限孤立a扩展臂增补: {_n_lower_extended} 组（全局唯一，原判定与强票权不变）")

    _trace_triplets("09_final_pre_output")
    # Late adjudicated pairs and spatial fallback combinations must pass exactly
    # the same direction guard as the main path.  Rechecking earlier rows is
    # idempotent and prevents a handwritten ``direction_check`` from bypassing it.
    trip_rows = apply_triplet_direction_gate(
        trip_rows, _direction_metric_map, _direction_status_by_aux, review,
        stage="最终出站复核")
    # 运动学证据按成员垂足区间归段；不得把同实体其他段一并赋义。
    trip_rows = assign_triplet_segments(trip_rows, assoc, _seg_arc)
    _trace_triplets("10_final_direction_gate")
    tdf = pd.DataFrame(trip_rows)
    # 空表表头兜底（2026-10-05 x1 全新项目案——EmptyDataError 现场）：
    # 零三联体/零审查/零异常的裸项目写空文件，materialize 回读崩。
    # 与 hooks 同口径：空表写表头。
    _cols_tr = ["fault_id", "src", "a1281", "a1894", "sides_1281", "side_1894",
                "span_m", "verdict", "form", "gzeeb_check", "direction_check", "segs"]
    _cols_rev = ["aux_idx", "sub_no", "issue", "evidence", "status"]
    _cols_an = ["aux_idx", "kind", "issue", "evidence"]
    if not len(tdf):
        tdf = pd.DataFrame(columns=_cols_tr)
    _rev_df = pd.DataFrame(review)
    if not len(_rev_df):
        _rev_df = pd.DataFrame(columns=_cols_rev)
    _an_df = pd.DataFrame(anomalies)
    if not len(_an_df):
        _an_df = pd.DataFrame(columns=_cols_an)
    tdf.to_csv(outdir / f"_fault_triplets_{sh.key}.csv", index=False, encoding="utf-8-sig")
    assoc.to_csv(outdir / f"fault_aux_{sh.key}.csv", index=False, encoding="utf-8-sig")
    _rev_df.to_csv(outdir / f"_fault_aux_review_{sh.key}.csv",
                   index=False, encoding="utf-8-sig")
    _an_df.to_csv(outdir / f"_fault_aux_anomalies_{sh.key}.csv",
                  index=False, encoding="utf-8-sig")
    vc = tdf["verdict"].value_counts().to_dict() if len(tdf) else {}
    print(f"三联体: {len(tdf)} 组 {vc}")
    print(f"审查册: {len(review)} 条 / 异常册: {len(anomalies)} 条")
    return {"entities": len(chains), "assoc": len(assoc), "pairs": len(pairs_rows),
            "triplets": len(tdf), "verdicts": vc, "review": len(review)}


def main() -> int:
    ap = argparse.ArgumentParser(prog="g4c auxchain")
    ap.add_argument("--sheet", required=True)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    print(calibrate_auxchain(args.sheet, out_dir=args.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
