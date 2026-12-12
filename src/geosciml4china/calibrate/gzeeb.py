"""GZEEB 断层类别三维标定（geosciml4china.calibrate 第 3 域移植，2026-09-29）。

移植自 _audit_gzeeb.py（525 行，2026-09-25 三维分层模型建成，双幅通用）：
三维正交分层（用户定调「分层并行不冲突」）——
  · 证据级别层：复合覆盖（第四系松散沉积物剔半胶结+冰雪）≥90% 强推测/
    ≥50% 推测；LYGREBA001=解译；**水系不算覆盖（原则，2026-10-04 用户
    重申；机制裁定 2026-10-03 F098.1 案——水系线穿越不构成覆盖证据）**
  · 结构类型层（2026-12-02 最终证据契约）：阶段一仅由原生线形、属性性质声明、
      合法正/逆产状组合和性质辅助点形成段级结果，图幅registry、码级MLE和时代
      期望等地质先验不得补造或回填。阶段二由规则化专家语义解析器核验性质、
      标识矛盾并进入置信度评价。完整属性性质声明（尤其GZEAB全部
      名称分量）具有最高优先级，不是普通+2票；合法正/逆产状组合用于正/逆
      判别。推覆必须有实线+三角齿，复活必须有实线+垂直短线，活动另有专属
      线形硬闸，均不得被名称或码级分布绕过。虚线是推测的直接视觉依据；
      覆盖等独立证据形成推测确定性并分账。普通单实线不直接决定正逆。
      下列历史票池仅用于候选组装，不得覆盖最终门槛：注册先验、签名、覆盖、
      Q内强档与aux。2026-12-05起GZELD运动学与GZECE倾角仅作参考，不投票、
      不升级置信、不制造冲突。并列、相反证据和弱成员继续review，不强行赋义。
  · 活动性层：37=活动（与上两层正交）；**活动性强先验**（2026-09-28 用户定）：
    断层与第四系松散沉积物界线重合→活动（复活）倾向，实体多段重合加强，
    强候选登记交人工裁定（不自动改码）。
反演标定环路（2026-09-26 用户定）：aux 产状测量点解析成果反演标定所属断层
编码语义——①aux 正逆×结构期望（编图矛盾实证）③证据层×aux 交叉。
②注释值×GZECE 一致性（|Δ|>2° 登记编图错误候选）已撤销（2026-10-02
用户裁定「段上每个倾角注释与 GZECE 不再做比对」）。
覆盖库 fault_type_overrides[_<sheet>].json：adjudicated 居最高级（expect 防漂移）；
S×I×F 统一置信影子三列；冲突登记册合并（已裁定条目保留在前）。
产物：_gzeeb_calibration_<sheet>.csv（逐段 gzeeb_eff/三维/verdict/置信三列）
     + _gzeeb_conflicts_<sheet>.csv（冲突登记册，永不自动改码）。
库尔干影子逐字节复现为准入闸。

CLI: python -m geosciml4china.calibrate.gzeeb --sheet <key> [--out DIR]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

import geopandas as gpd
import pandas as pd
from shapely.geometry import Point
from shapely.strtree import STRtree


def _optional_mapping_rows(path: Path):
    """Read an optional user-edit map; legal zero-row outputs have no entries."""
    if not path.exists() or path.stat().st_size == 0:
        return []
    try:
        frame = pd.read_csv(path, dtype=str)
    except pd.errors.EmptyDataError:
        return []
    return list(frame.iterrows())


# pymapgis 完整地质栈导入守卫（2026-10-04 CI 泛化：PyPI mapgis2shp 仅含
# 极简读取器——semantics/rendering 子包未发布；缺席时绑定 None 使模块
# import 安全，执行路径首用自然报错；完整栈在场行为不变）
try:
    from geosciml4china.semantics.profile import get_profile
    from geosciml4china.semantics import load_source_layer
    from geosciml4china.render.pdf_writer import _unit_age_rank
except ModuleNotFoundError:  # PyPI-minimal 环境
    get_profile = load_source_layer = _unit_age_rank = None

from ..data import data_path
from .. import temporal as _temporal
from ..sheets import get_sheet
from .priors import load_priors
from .graphics import (GraphicSemanticResolver, effective_aux,
                       format_status_summary, graphic_columns, graphic_vote,
                       is_nappe_semantic, load_graphic_config, nappe_line_support,
                       native_int, registry_entry, status_summary)
from .registry import (activity_codes, direction_policy, load_gzeeb_semantics,
                        load_gzeld_global_priors, reverse_codes)
from .aux_segments import association_by_aux, triplet_segment_ids


def norm_sem(s):
    return re.sub(r"[（(].*?[)）]", "", str(s)).strip()


# 断层名性质关键词（2026-11-24 用户裁定：名称完整性质语义绝对优先）。
# 所有分量都必须提取：右旋/左旋与正/逆/推覆共现时形成复合断层，不得只
# 取第一个关键词。单分量名称沿用既有受控词；名称—其他证据张力入册，不改原码。
_NAME_SEM = [
    ("逆冲推覆", "推覆体边界"),
    ("逆冲", "逆断层"),
    ("逆掩", "逆断层"),
    ("逆断裂", "逆断层"),
    ("逆断层", "逆断层"),
    ("正断裂", "正断层"),
    ("正断层", "正断层"),
    ("左型走滑", "左型走滑断层"),
    ("右型走滑", "右型走滑断层"),
    ("左旋", "左型走滑断层"),
    ("右旋", "右型走滑断层"),
    ("左行", "左型走滑断层"),
    ("右行", "右型走滑断层"),
    ("走滑", "走滑断层"),
    ("平移", "走滑断层"),
    ("复活", "复活断层"),
    ("活动", "活动断层"),
]
_NAME_DIP_COMPONENT = {"逆断层": "逆", "正断层": "正", "推覆体边界": "推覆"}
_NAME_SLIP_COMPONENT = {
    "左型走滑断层": "左行", "右型走滑断层": "右行", "走滑断层": "走滑"}


def _fault_semantic_components(semantic: str) -> frozenset[str]:
    """Return comparable dip/strike components for single or composite labels."""
    raw = str(semantic or "").strip()
    base = re.sub(r"[（(].*?[)）]", "", raw).strip()
    if base == "复合断层":
        match = re.search(r"[（(]([^)）]*)[)）]", raw)
        return frozenset(
            part.strip() for part in re.split(r"[-—–]", match.group(1))
            if part.strip()) if match else frozenset()
    if base in _NAME_DIP_COMPONENT:
        return frozenset((_NAME_DIP_COMPONENT[base],))
    if base in _NAME_SLIP_COMPONENT:
        return frozenset((_NAME_SLIP_COMPONENT[base],))
    return frozenset()


def name_sem(fault_name: str) -> str:
    """Extract the complete structural declaration carried by a fault name.

    Dip-slip and strike-slip components may coexist (右旋逆冲、左旋正断层等).
    The first matching dip component retains the established 推覆 > 逆 > 正
    precedence; overlapping keywords therefore do not duplicate a declaration.
    """
    nm = str(fault_name or "")
    parts = list(dict.fromkeys(sem for kw, sem in _NAME_SEM if kw in nm))
    if not parts:
        return ""
    dip = next((_NAME_DIP_COMPONENT[p] for p in parts if p in _NAME_DIP_COMPONENT), "")
    slip = next((_NAME_SLIP_COMPONENT[p] for p in parts
                 if p in _NAME_SLIP_COMPONENT), "")
    if dip and slip:
        return f"复合断层（{dip}-{slip}）"
    return parts[0]


def fault_name_semantic_relation(fault_name: str, structural_semantic: str) -> str:
    """Validate all name components against another structural semantic.

    A single component already present in a composite declaration is compatible,
    not a contradiction; an opposing dip or slip component remains distinct.
    """
    named = name_sem(fault_name)
    if not named:
        return ""
    final = str(structural_semantic or "").strip()
    if named == final:
        return "equivalent"
    generic = semantic_relation(named, final, domain="fault")
    if generic == "compatible_refinement":
        return generic
    named_parts = _fault_semantic_components(named)
    final_parts = _fault_semantic_components(final)
    if named_parts and final_parts and (
            named_parts <= final_parts or final_parts <= named_parts):
        return "compatible_refinement"
    if named == "走滑断层" and ("走滑" in final or final.startswith("复合断层（")):
        return "compatible_refinement"
    return generic


EXPECT = {
    "逆断层": dict(gzeld_kin="压性", dip=(25, 85), dip_reference_only=True, aux="逆断层产状点"),
    "正断层": dict(gzeld_kin="张性", dip=(50, 90), dip_reference_only=True, aux="正断层产状点"),
    "推覆体边界": dict(gzeld_kin="压性", dip=(0, 35), dip_reference_only=True),
    "右型走滑断层": dict(gzeld_kin="右行"),
    "左型走滑断层": dict(gzeld_kin="左行"),
    "走滑断层": dict(),
    "断层泛称": dict(),
    "断层（泛称）": dict(),
    # 2026-10-02 用户裁定：推测断层可出现在第四系松散沉积物（强证据，
    # Q 内强档 +3 票）也可出现在地层——出露地层**不是否定条件**，不再设
    # cover_min 违反闸（原 2026-09-25 cover_min=50 判据废止）
    "推测断层": dict(),
    "活动断层": dict(activity=True),
    # 复合断层（2026-10-01 用户建议新增）：分析型结构语义——码面走滑类
    # （16/18/走滑）× aux 倾滑判别（正/逆）双通道同段命中升格；分量随段标注
    # （复合断层（逆-右行）等）；GeoSciML 映射预注 CGI oblique_slip_fault
    "复合断层": dict(),
}


def dip_expectation_violation(structural_type: str, dip: float | None) -> str:
    """Dip is an observation/reference only and never creates an A23 conflict.

    2026-12-05 user ruling: GZECE cannot serve as fault-property evidence for
    normal, reverse, thrust or other structural types.  The existing API remains
    to preserve replay compatibility, but every expectation is reference-only.
    """
    if dip is None or dip <= 0:
        return ""
    base = re.sub(r"[（(].*?[)）]", "", str(structural_type or "")).strip()
    expected = EXPECT.get(base) or {}
    if not expected.get("dip") or expected.get("dip_reference_only"):
        return ""
    lo, hi = expected["dip"]
    return "" if lo <= dip <= hi else f"dip={dip:.0f}° 超期望 [{lo},{hi}]°"


# 应力体制映射（2026-10-03 用户裁定）：逆断层/推覆体界线→压性；
# 正断层→张性；走滑断层→剪切（左型→左行、右型→右行——
# 左/右行为剪切体制的旋向细分；复合断层含走滑分量归剪切）
_STRUCT_TO_KIN = {"逆断层": "压性", "推覆体边界": "压性",
                  "正断层": "张性",
                  "左型走滑断层": "左行", "右型走滑断层": "右行",
                  "走滑断层": "剪切", "复合断层": "剪切"}

# ---- 一致性抽象约束（2026-10-05 用户裁定「一致与不一致作为抽象约束，
# 更有利于泛化」）：结构语义×运动学语义的声明式相容关系——语义层而非
# 码层（码值差异由注册表/全局先验承载，约束本身跨幅不变）。规则：
# ① 中性元素恒一致（断层泛称兼容一切[2026-10-04 裁定]/推测断层/
# 活动断层[GZELD 轴正交]/GZELD 未记录[109 或未注册码]）；
# ② 复合断层任一分量相容即一致；③ 违反→冲突册 pending（矛盾保持）。
_KIN_CONSISTENT = {
    "逆断层": ("压性",), "推覆体边界": ("压性",), "正断层": ("张性",),
    "左型走滑断层": ("左行",), "右型走滑断层": ("右行",),
    "走滑断层": ("左行", "右行"),  # 泛称走滑兼容双向
}
# 广义类别×运动学细化相容关系与视觉融合共用同一轻量声明，避免一个
# 子系统把“边界断裂×逆断层”豁免、另一个子系统又按字符串不等报冲突。
from .relations import _BROAD_KIN_OK, broad_kin_compatible, semantic_relation

_CONFIRMED_CONFLICT = "confirmed_cartographic_contradiction"


def apply_fault_conflict_adjudications(conflicts, entries, seg_to_fault=None):
    """Apply final human conflict verdicts without deleting contrary evidence.

    A confirmed cartographic contradiction remains an active product banner.
    An ``adjudicated`` resolution closes only its matching pending row and keeps
    the original issue and contrary evidence as archive history. If the human
    feature override has already prevented a new active row, an adjudicated
    entry must carry the frozen prior issue/evidence, DecisionRecord hash and
    adjudication reference; it is then appended as archive-only history. A
    resolved ruling without those bindings fails closed, preventing stale
    segment identifiers from silently manufacturing closure. Confirmed
    contradictions are still appended when absent so they cannot be dropped.
    ``seg_to_fault`` rebinds older rulings to current entity ids after regrouping.
    """
    out = [dict(row) for row in conflicts]
    for entry in entries or []:
        verdict = entry.get("status")
        if verdict not in (_CONFIRMED_CONFLICT, "adjudicated"):
            continue
        seg = int(entry["seg"])
        current_fid = (seg_to_fault or {}).get(seg, str(entry.get("fault_id") or ""))
        key = (current_fid, str(seg))
        matches = [i for i, row in enumerate(out)
                   if str(row.get("segs") or "") == str(seg)]
        evidence = str(entry.get("evidence") or "")
        if not matches and verdict == "adjudicated":
            required = ("baseline_decision_hash", "prior_issue", "prior_evidence", "adjudication_ref")
            missing = [field for field in required if not entry.get(field)]
            if missing:
                raise ValueError(
                    f"Resolved fault conflict has no active row or baseline binding: "
                    f"seg={seg}, fault={current_fid}, missing={missing}")
            archived = {
                "fault_id": current_fid, "segs": str(seg),
                "issue": str(entry.get("issue") or "人工裁定关闭历史冲突"),
                "prior_issue": str(entry["prior_issue"]),
                "evidence": "；".join(x for x in (str(entry["prior_evidence"]), evidence) if x),
                "status": "adjudicated",
            }
            for field in ("CHFCAC", "native_code", "adjudicator", "date",
                          "baseline_decision_hash", "adjudication_ref", "resolution"):
                if entry.get(field) not in (None, ""):
                    archived[field] = entry[field]
            out.append(archived)
            continue
        if matches:
            first = matches[0]
            row = out[first]
            prior_evidence = str(row.get("evidence") or "")
            if evidence and evidence not in prior_evidence:
                row["evidence"] = "；".join(x for x in (prior_evidence, evidence) if x)
            prior_issue = str(row.get("issue") or "")
            row["issue"] = str(entry.get("issue") or prior_issue or "")
            if prior_issue and prior_issue != row["issue"]:
                row["prior_issue"] = prior_issue
            row["status"] = verdict
            row["fault_id"] = current_fid
            row["segs"] = str(seg)
            for field in ("CHFCAC", "native_code", "adjudicator", "date",
                          "baseline_decision_hash", "adjudication_ref", "resolution"):
                if entry.get(field) not in (None, ""):
                    row[field] = entry[field]
            for i in reversed(matches[1:]):
                out.pop(i)
        else:
            out.append({"fault_id": key[0], "segs": key[1],
                        "issue": str(entry.get("issue") or "已核实编图矛盾"),
                        "evidence": evidence, "status": _CONFIRMED_CONFLICT})
    return out

def code_direction_optional(gsem: dict, code) -> bool:
    """Whether an explicit sheet code ruling makes unknown direction legal.

    A generic strike-slip label alone does not activate this exemption. The
    registry must explicitly declare no code-level direction and preservation
    of segment refinements, avoiding a global relaxation of the older gap check.
    """
    entry = gsem.get(str(code)) or gsem.get(str(code).strip())
    if not isinstance(entry, dict):
        return False
    return direction_policy(entry) == "parent_only"


_KIN_KEYWORDS = ("压性", "张性", "左行", "右行")
_COMP_KIN = {"逆": ("压性",), "正": ("张性",),
             "左行": ("左行",), "右行": ("右行",),
             "走滑": ("左行", "右行")}


def gzeld_semantic_for_review(code, registered, user, global_prior, derived) -> str:
    """Resolve a kinematic label for consistency review, never from 109 inference.

    Native GZELD=109 means unspecified/general and cannot become a contradiction
    merely because a code-level statistical proposal assigned it a pressure
    label.  The proposal table remains available for adjudication, but it is not
    independent counterevidence.  Other codes retain the established precedence.
    """
    raw = str(code or "").strip()
    explicit = registered.get(raw) or user.get(raw) or global_prior.get(raw)
    if explicit:
        return str(explicit)
    if raw == "109":
        return ""
    return str(derived.get(raw) or raw)


def _kin_consistent(structural: str, kin_sem: str):
    """结构语义×运动学语义一致性核对。True=一致 / False=不一致 /
    None=中性（不核对：GZELD 未记录、语义未标定、或结构语义无约束）。"""
    ks = str(kin_sem or "")
    ks_norm = next((k for k in _KIN_KEYWORDS if ks.startswith(k)), "")
    if not ks_norm:
        return None  # 109/一般/不明/未注册码值——运动学未记录，中性
    raw = str(structural or "").strip()
    base = re.sub(r"[（(].*?[)）]", "", raw).strip()
    if not base or base in ("断层泛称", "断层（泛称）", "推测断层",
                            "活动断层", "断层"):
        return None  # 泛称兼容一切；推测/活动不属结构轴约束
    if base == "复合断层":
        # 复合断层（逆-右行）：任一分量相容即一致
        m = re.search(r"[（(]([^)）]*)[)）]", raw)
        comps = [c.strip() for c in re.split(r"[-—–]", m.group(1))
                 if c.strip()] if m else []
        if not comps:
            return None
        for comp in comps:
            exp = _COMP_KIN.get(comp, _COMP_KIN.get(comp[:1]))
            if exp and ks_norm in exp:
                return True
        return False
    exp = _KIN_CONSISTENT.get(base)
    if exp is None:
        return None  # 未声明约束的结构语义（区域性大断裂/复活断层等）——中性
    return ks_norm in exp


# 超参数环境钩子（2026-10-08 论文 E3）：默认=生产裁定值，环境变量
# 覆盖用于灵敏度分析；确定性重放保持（零变化时行为逐字节一致）
_TH_DOM = float(os.environ.get("G4C_TH_DOM", "0.25"))
_TH_REACT = float(os.environ.get("G4C_TH_REACT", "0.5"))
_TH_REACT_N = int(os.environ.get("G4C_TH_REACT_N", "3"))
_TH_MINV = float(os.environ.get("G4C_TH_MINV", "2"))


def _entity_hook_dir(seg2fid: dict, hook_by_seg: dict) -> dict:
    """实体旋向表（2026-10-16 岩脉切断合并裁定通道，全幅通用）。

    同实体**全部**钩段（点层钩对/线层走滑指示线，段级索引）的旋向**一致**
    （unanimous）→ 实体获该旋向；混合旋向或非「左行/右行」取值→不出表
    （保守边界——不冒进延展）。返回 {fault_id: 左行|右行}。

    消费方（gzeeb 域）：
    ① 本段无钩而实体有向 → 实体向票（与段级钩票同权 +3，checks 注记）；
    ② 「走滑族缺旋向判别依据」登记豁免（实体延展覆盖）。
    裁定案源：K46C001003 F101+F147+F151 被中性岩脉切断合并为一实体，
    无钩段 #149 经姊妹段 unanimous 钩向右型延展消解缺向登记。
    """
    from collections import defaultdict as _dd
    _tmp = _dd(set)
    for _sg, _hrs in hook_by_seg.items():
        _f = seg2fid.get(int(_sg))
        if not _f:
            continue
        for _h in _hrs:
            _s = str(_h.get("sense") or "")
            if _s in ("左行", "右行"):
                _tmp[_f].add(_s)
    return {_f: next(iter(_s)) for _f, _s in _tmp.items() if len(_s) == 1}


def graphic_vote_weight(evidence, tier: str) -> int:
    """Graphic evidence tier → MLE weight, with mismatch/empty = zero."""
    if not tier:
        return 0
    if tier == "decoded" and evidence is not None and evidence.decisive:
        return 3 if str(getattr(evidence, "guard", "") or "") else 2
    return 2 if tier in ("decoded", "legacy", "legacy_fallback") else 0


def cover_boundary_metrics(g, cover_u, lon_m: float, lat_m: float) -> dict:
    """Separate a genuine boundary relationship from a zero-length point touch."""
    result = {"distance_m": None, "shared_boundary_m": 0.0,
              "contact_type": "", "point_contact": False}
    if g is None or g.is_empty or cover_u is None:
        return result
    boundary = cover_u.boundary
    result["distance_m"] = float(g.distance(boundary) * lon_m)
    intersection = g.intersection(boundary)
    if intersection is None or intersection.is_empty:
        return result
    result["contact_type"] = str(intersection.geom_type)
    result["shared_boundary_m"] = float(intersection.length * lat_m)
    result["point_contact"] = result["shared_boundary_m"] <= 1e-6
    return result


def burial_cover_weight(*, signature_hit: bool, boundary_hit: bool,
                        q_fraction: float, cover_fraction: float,
                        q_min: float, near_edge: bool = False,
                        point_contact: bool = False) -> int:
    """Cover vote after evidence-atom deduplication.

    A burial signature already contains the cover geometry and therefore
    suppresses a second cover vote.  Q–strata boundary coincidence belongs to
    the activity channel and likewise does not add a burial vote.
    """
    if signature_hit or boundary_hit:
        return 0
    if q_fraction >= q_min:
        return 3
    if point_contact:
        return 0  # 端点/零长度点接触不是“沿覆盖区边缘”
    # 近边缘只是环境佐证，不能独立形成“推测断层”的可达标证据（阈值2）。
    return 2 if cover_fraction >= 0.5 else (1 if near_edge else 0)


def is_loose_quaternary_unit(code: Any, *, quaternary_rank_min: float = 1300.0,
                             quaternary_exclude=("Qp1X",)) -> bool:
    """Whether a unit is loose Quaternary cover rather than strict stratigraphy.

    Normalization and the semi-consolidated exceptions reuse the sheet priors.
    Unknown ages return False here, but are also excluded from strict age-order
    comparisons by :func:`is_strict_stratigraphic_unit`.
    """
    rank = _unit_age_rank(str(code or "")) if _unit_age_rank is not None else None
    if rank is None or float(rank) < float(quaternary_rank_min):
        return False
    normalized = re.sub(r"[→↓↑]", "", str(code or ""))
    return not any(str(item) in normalized for item in quaternary_exclude if str(item))


def is_strict_stratigraphic_unit(code: Any, *, quaternary_rank_min: float = 1300.0,
                                 quaternary_exclude=("Qp1X",)) -> bool:
    """Admit only known-age bedrock to nappe old-over-young/young-over-old tests.

    Loose Quaternary cover is not a strict stratigraphic unit.  Excluding it
    prevents a cover/bedrock boundary from being mislabeled as 新盖老 or 老盖新.
    """
    normalized = re.sub(r"[→↓↑]", "", str(code or ""))
    if any(str(item) in normalized for item in quaternary_exclude if str(item)):
        return True  # 登记的半固结基岩例外；无数值时代时仍不会形成新老比较
    rank = _unit_age_rank(str(code or "")) if _unit_age_rank is not None else None
    return rank is not None and not is_loose_quaternary_unit(
        code, quaternary_rank_min=quaternary_rank_min,
        quaternary_exclude=quaternary_exclude)


def verified_nappe_attitude_refinement(graphic_semantic: str, aux_verdict: str, *,
                                       human_verified: bool = False) -> str:
    """Return a human-confirmed nappe + normal-attitude refinement, never auto-infer it.

    Triangular-tooth line support remains mandatory.  The ordinary 推覆×正
    tension is not silently reclassified as compatible; this label is used only
    when an expert explicitly confirms that both native components exist.
    """
    if (human_verified and str(graphic_semantic or "") == "推覆体边界"
            and str(aux_verdict or "") == "正断层产状点"):
        return "推覆体边界（正断层产状）"
    return ""


def structural_self_support_branch(structural_type: str) -> str:
    """Exclusive post-calibration evidence branch; specific types stay reachable."""
    value = re.sub(r"[（(].*?[)）]", "", str(structural_type or "")).strip()
    if value == "推覆体边界":
        return "nappe_verification"
    if value == "复活断层":
        return "reactivated_verification"
    if value == "活动断层":
        return "active_verification"
    if value not in ("逆断层", "推覆体边界", "正断层",
                     "左型走滑断层", "右型走滑断层", "走滑断层", "复合断层"):
        return "nappe_discovery"
    return "none"


def triplet_aux_vote_weights(rows) -> dict[str, float]:
    """Entity aux weight: strong triplet=2, all weak triplets=1.

    A single strong, independent assembly is enough to restore full weight;
    textual '降信' without changing the vote is no longer allowed.
    """
    weights: dict[str, float] = {}
    for row in rows or []:
        fid = str(row.get("fault_id") or "")
        if not fid:
            continue
        weight = 1.0 if "降信" in str(row.get("gzeeb_check") or "") else 2.0
        weights[fid] = max(weights.get(fid, 0.0), weight)
    return weights


def triplet_aux_vote_weights_by_segment(rows, assoc=None) -> dict[int, float]:
    """Segment-local aux weight: a combination votes only within its ``segs`` scope."""
    weights: dict[int, float] = {}
    for row in rows or []:
        weight = 1.0 if "降信" in str(row.get("gzeeb_check") or "") else 2.0
        for seg in triplet_segment_ids(row, assoc):
            weights[seg] = max(weights.get(seg, 0.0), weight)
    return weights


def add_aux_semantic_vote(verdict: str, weight: float, votes, aux_votes,
                          *, ablated: bool = False) -> None:
    """Add one normal/reverse aux vote unless the whole channel is ablated."""
    if ablated:
        return
    semantic = {"逆断层产状点": "逆断层", "正断层产状点": "正断层"}.get(
        str(verdict or ""))
    if semantic:
        votes[semantic] += float(weight)
        aux_votes[semantic] += float(weight)


def segment_evidence_argmax(votes, min_votes: float = 2.0, *,
                            name_semantic: str = "") -> str:
    """Resolve one segment, with the complete fault-name declaration first.

    Explicit feature adjudication is handled upstream.  A non-empty name semantic
    is an absolute declaration, not another vote; other channels remain evidence
    for validation/conflict ledgers.  Without a name, codebook frequencies stay
    excluded, ties/deficits remain unknown, and ``推测断层`` yields to one
    structural winner in a tie.
    """
    if str(name_semantic or "").strip():
        return str(name_semantic).strip()
    clean = {str(k): float(v) for k, v in dict(votes or {}).items()
             if str(k) and float(v) > 0}
    if not clean:
        return ""
    maximum = max(clean.values())
    if maximum < float(min_votes):
        return ""
    winners = [k for k, v in clean.items() if v == maximum]
    if len(winners) == 1:
        return winners[0]
    structural = [k for k in winners if k != "推测断层"]
    return structural[0] if len(structural) == 1 else ""


def segment_hook_sense(hooks) -> tuple[str, bool]:
    """Return (sense, mixed); mixed left/right segment hooks never vote."""
    senses = sorted({str(h.get("sense") or "") for h in hooks
                     if str(h.get("sense") or "") in ("左行", "右行")})
    if len(senses) > 1:
        return "", True
    return (senses[0] if senses else ""), False


def close_activity_axes(row: dict) -> dict:
    """Close activity/structure axes without overwriting specific structures."""
    if str(row.get("structural_type") or "") == "活动断层":
        row["activity"] = "活动"
    elif str(row.get("activity") or "") == "活动" and \
            str(row.get("structural_type") or "") in ("断层泛称", "推测断层", ""):
        row["structural_type"] = "活动断层"
    return row


def should_register_inheritance_conflict(row: dict, inherited: str) -> bool:
    """Whether a differing current semantic is still admissible counter-evidence.

    A rejected activity candidate is a gate outcome, not an independent semantic
    conflict.  Other distinct candidates continue to register normally.
    """
    current = str(row.get("structural_type") or "")
    if current == "活动断层" and not activity_linestyle_supported(row):
        return False
    return bool(inherited != "断层泛称" and current not in ("断层泛称", "", None)
                and current != inherited)


def activity_linestyle_supported(row: dict) -> bool:
    """Return only explicit, decoded activity-fault cartographic support."""
    if str(row.get("graphic_semantic") or "") == "活动断层" \
            and str(row.get("graphic_status") or "") == "resolved" \
            and bool(str(row.get("graphic_guard") or "").strip()):
        return True
    return (str(row.get("graphic_visual_status") or "") == "resolved"
            and "活动断层" in str(row.get("graphic_visual_semantic") or ""))


def enforce_activity_linestyle_gate(row: dict) -> dict:
    """Reject activity semantics without explicit activity-linestyle support.

    Quaternary cutting and shared-boundary evidence remain in the audit trail,
    but generic, unrelated or unregistered line styles cannot supply activity.
    This is a semantic gate, not permission to erase native codes or evidence.
    """
    if str(row.get("structural_type") or "") != "活动断层" \
            or activity_linestyle_supported(row):
        return row
    row["activity_linestyle_gate"] = True
    row["activity"] = "未评"
    row["structural_type"] = "断层泛称"
    if str(row.get("own_structural_type") or "") == "活动断层":
        row["own_structural_type"] = "断层泛称"
    row["evidence_semantic"] = ""
    row["evidence_status"] = "unresolved"
    # evidence_votes and checks deliberately retain the rejected spatial claim.
    row["verdict"] = "兜底（活动断层缺专用线形支持）"
    family = str(row.get("graphic_visual_family") or "") or "未登记线形"
    row["checks"] = (str(row.get("checks") or "")
                     + f"；{family}未提供活动断层专用线形支持，活动候选保留但不赋义").strip("；")
    return row


def calibrate_faults(sheet_key: str, out_dir=None) -> dict:
    """执行 GZEEB 断层三维标定。out_dir 缺省=图幅 root。"""
    sh = get_sheet(sheet_key)
    prof = get_profile(sh.key)
    sheet = prof.sheet
    prof_get = lambda k, d=None: getattr(prof, k, d)
    from pathlib import Path as _P
    _outdir = _P(out_dir) if out_dir is not None else sh.root
    _outdir.mkdir(parents=True, exist_ok=True)

    def _out(name):
        return str(_outdir / name)
    fl = load_source_layer(str(sh.root), "LDZOFBA003.WL", graphic=False)
    ent_p = str(sh.root / prof_get("entities_csv", "fault_entities.csv"))
    ent = pd.read_csv(ent_p, dtype=str)
    seg2fid = dict(zip(ent["seg_idx"].astype(int), ent["fault_id"].astype(str)))
    seg2v = dict(zip(ent["seg_idx"].astype(int),
                     ent["aux_verdict"].astype(str))) \
        if "aux_verdict" in ent.columns else {}
    # 命名断层实体信息（fault_id 级）
    ent_first = ent.groupby("fault_id").first() if "fault_id" in ent.columns else None

    # 「注释×GZECE 一致性」反演通道已撤销（2026-10-02 用户裁定「段上每个
    # 倾角注释与 GZECE 不再做比对」）——注释值只参与产状测量点配对与
    # 出站，不再反演标定/互验断层编码倾角
    # aux 证据强度（组合组数：n_triplets 多组互证 > 单组）
    seg2ntr = dict(zip(ent["seg_idx"].astype(int),
                       ent["n_triplets"].astype(str))) \
        if "n_triplets" in ent.columns else {}
    _aux_vote_by_seg = {}
    _aux_trip_path = sh.root / f"_fault_triplets_{sheet}.csv"
    _aux_assoc_by_id = {}
    _aux_assoc_path = sh.root / prof_get("assoc_csv", f"fault_aux_{sheet}.csv")
    if _aux_assoc_path.exists():
        _aux_assoc_by_id = association_by_aux(
            pd.read_csv(_aux_assoc_path, dtype=str).fillna(""))
    if _aux_trip_path.exists():
        _aux_trip_frame = pd.read_csv(_aux_trip_path, dtype=str).fillna("")
        _aux_vote_by_seg = triplet_aux_vote_weights_by_segment(
            _aux_trip_frame.to_dict("records"), _aux_assoc_by_id)
        _n_weak_aux = sum(v < 2 for v in _aux_vote_by_seg.values())
        if _n_weak_aux:
            print(f"   aux组合降信: {_n_weak_aux} 个段级组合仅1票（其余强组合2票）")

    # 语义注册表（各幅码义）
    # 语义注册表（码义随幅）：图幅侧优先，包数据兜底
    _sem_cands = [sh.root / f"fault_semantics_{sheet}.json",
                  sh.root / "data" / "gzeeb_codes.json"]
    gsem, gzeld_sem = load_gzeeb_semantics(sh.root, sh.key)
    # GZELD 全局先验层（2026-10-04 用户裁定：101=压性/102=张性/
    # 103=右行走滑/104=左行走滑——全局默认；优先级：图幅注册表 >
    # 全局先验 > 统计推导 > 不明）
    _gzeld_prior = load_gzeld_global_priors()
    _act_codes = activity_codes(gsem, norm_sem)
    # 编码-地质语义映射表用户修改装载（2026-10-04 用户裁定：映射表允许
    # 用户修改、支持修改后再转化）——上一轮映射表的 user_semantic/
    # user_note 列在此装载并跨轮保留；消费优先级：JSON 注册表 >
    # CSV user_semantic > 签名 > MLE（注册表码与 user_semantic 并存时
    # 注册表优先并告警——建议将定稿修改迁入注册表固化）
    _user_sem, _user_kin = {}, {}
    _map_note, _kin_note = {}, {}
    _map_p = sh.root / f"code_semantics_map_{sheet}.csv"
    for _, _mr in _optional_mapping_rows(_map_p):
            _c0 = str(_mr.get("GZEEB") or "").strip()
            _u0 = str(_mr.get("user_semantic") or "").strip()
            if _c0 and _u0 and _u0 not in ("nan", "None"):
                _user_sem[_c0] = norm_sem(_u0)
            _n0 = str(_mr.get("user_note") or "").strip()
            if _c0 and _n0 and _n0 not in ("nan", "None"):
                _map_note[_c0] = _n0
    _kin_map_p = sh.root / f"gzeld_semantics_map_{sheet}.csv"
    # 2026-10-04 修复：映射表**写出**路径尊重 out_dir（影子运行不得触碰
    # 正典——17:09 影子 gzeeb 覆盖正典映射表案）；**读取**仍从 sh.root
    # （用户编辑 user_semantic 的跨轮保留通道）
    _map_out_p = _outdir / f"code_semantics_map_{sheet}.csv"
    _kin_map_out_p = _outdir / f"gzeld_semantics_map_{sheet}.csv"
    for _, _kr in _optional_mapping_rows(_kin_map_p):
            _c0 = str(_kr.get("GZELD") or "").strip()
            _u0 = str(_kr.get("user_semantic") or "").strip()
            if _c0 and _u0 and _u0 not in ("nan", "None"):
                _user_kin[_c0] = _u0
            _n0 = str(_kr.get("user_note") or "").strip()
            if _c0 and _n0 and _n0 not in ("nan", "None"):
                _kin_note[_c0] = _n0
    if _user_sem or _user_kin:
        print(f"   映射表用户修改载入: GZEEB {len(_user_sem)} 码 / "
              f"GZELD {len(_user_kin)} 码")
        _clash = sorted(set(_user_sem) & set(gsem))
        if _clash:
            print(f"   ⚠ user_semantic 与注册表并存（注册表优先）: "
                  f"{_clash}——建议迁入注册表固化或清空 user_semantic")

    # 覆盖库（三维分载，adjudicated+expect 防漂移）
    ov = {}
    for cand in (sh.root / f"fault_type_overrides_{sheet}.json",
                 sh.root / "fault_type_overrides.json",
                 sh.root / "data" / "fault_type_overrides.json"):
        if cand.exists():
            ov = json.loads(cand.read_text(encoding="utf-8")).get("overrides", {})
            break
    _conflict_adjudications = []
    for cand in (sh.root / "data" / f"fault_conflict_adjudications_{sheet}.json",
                 sh.root / f"fault_conflict_adjudications_{sheet}.json"):
        if cand.exists():
            _doc = json.loads(cand.read_text(encoding="utf-8"))
            _conflict_adjudications = _doc.get("entries", [])
            break
    if _conflict_adjudications:
        print(f"   已核实编图矛盾裁定: {len(_conflict_adjudications)} 条")

    # 覆盖联合（证据级别层）
    LAT0 = prof.center_lat_hint
    LON_M = 111320.0 * math.cos(math.radians(LAT0))
    ice = (load_source_layer(str(sh.root), "LDLYAAE002.WP", graphic=False) if (sh.root / "LDLYAAE002.WP").exists() or (sh.root / "geojson" / "L0" / "LDLYAAE002.WP.geojson").exists() else gpd.GeoDataFrame())
    ice_u = ice.geometry.union_all() if len(ice) else None
    from shapely.ops import unary_union
    # 半胶结第四纪沉积物剔除（2026-09-27 用户定：西域群/乌恰群等不属于
    # 第四系松散沉积物范畴——西域组 Qp1X 剔除在案；清单走 priors
    # quaternary_exclude 参数化，它幅半胶结单元码入列即生效）
    _priors = load_priors(sheet)
    _q_excl = set(_priors.get("quaternary_exclude", ["Qp1X"]))
    _q_rank = float(_priors.get("quaternary_rank_min", 1300.0))
    # Q 内强证据档（2026-10-02 用户裁定「位于第四系松散沉积物内是推测断层
    # 强证据」）：段线在 Q 并集内的比例 ≥本值 → 推测断层 +3 票（与注册
    # 先验同级权重，并列时注册先验仍胜——不翻已裁定码义）
    _q_interior_frac = float(_priors.get("q_interior_frac", 0.9))
    # 活动断层审计（2026-10-02）：Q 面元宇宙=四 WP 全层（原仅 001 层——
    # 它幅 Q 单元若分布于 002-004 则 Q 并集缺漏，面元拓扑通道漏检）
    q_geoms = []
    for _qfn in ("LDZOFBB001.WP", "LDZOFBB002.WP", "LDZOFBB003.WP",
                 "LDZOFBB004.WP"):
        try:
            _qgp = load_source_layer(str(sh.root), _qfn, graphic=False)
        except Exception:
            continue
        for g, c in zip(_qgp.geometry.values,
                        _qgp["QDUECC"].astype(str).values):
            # 箭头归一后做排除检查（2026-10-02 F038 案：西域组原码
            # 「中Qp↓1→X」带 ↓/→ 箭头，子串 "Qp1X" 永不命中——
            # quaternary_exclude 被击穿致半固结西域组混入 Q 并集，
            # 活动标志与覆盖证据双双虚增；与 _younger_side 探针同口径）
            _cn = re.sub(r"[→↓↑]", "", c)
            if (g is not None and not g.is_empty
                    and (_unit_age_rank(c) or 0) >= _q_rank
                    and not any(x in _cn for x in _q_excl)):
                q_geoms.append(g)
    quat_u = unary_union(q_geoms) if q_geoms else None
    # 2026-10-03 用户裁定：取消水体线缓冲（LDLYAAE001.WL buffer）机制——
    # 水系线穿越不构成覆盖证据（F098.1 案：覆盖 19% 全为水体线缓冲，
    # 断层实为地层内断层；水体面 LDLYAAE002.WP 保留在联合内）
    cover_u = unary_union([u for u in (ice_u, quat_u) if u is not None])

    # ---- 三类自支持补强通道数据（2026-09-26 用户定：复活断层/推覆体边界/
    # 活动断层判别依据不足补强）----
    from shapely.affinity import scale as _scale
    from shapely.geometry import LineString, Point
    from shapely.strtree import STRtree
    _pgeoms, _pcodes, _pages = [], [], []
    for _fn in ("LDZOFBB001.WP", "LDZOFBB002.WP", "LDZOFBB003.WP",
                "LDZOFBB004.WP"):
        try:
            _gp = load_source_layer(str(sh.root), _fn, graphic=False)
        except Exception:
            continue
        for _g, _c in zip(_gp.geometry.values, _gp["QDUECC"].astype(str).values):
            if _g is None or _g.is_empty:
                continue
            _pgeoms.append(_scale(_g, xfact=LON_M, yfact=111320.0,
                                  origin=(0, 0)))
            _pcodes.append(_c)
            _pages.append(_unit_age_rank(_c))
    _ptree = STRtree(_pgeoms)
    quat_m = _scale(quat_u, xfact=LON_M, yfact=111320.0, origin=(0, 0)) \
        if quat_u is not None else None

    # ---- 活动性强先验线（2026-09-28 用户定）：断层与「第四系松散沉积物和地层
    # （2026-10-02 泛化审计处置：原 sem_label 过滤构建的 q2_union 已死代码
    # 删除——活动标志源寄生在 gzbd 标定标签上是断裂接触同类泛化病；新通道
    # 已改为面元拓扑纯几何，此处不再依赖标定语义）
    # 段级倾向（aux b 标定真值 dip_az 优先）
    # 段级倾向（aux b 标定真值 dip_az 优先）
    seg_dipaz = {}
    asc_p = str(sh.root / prof_get("assoc_csv", "fault_aux_point_association.csv"))
    if os.path.exists(asc_p):
        asc = pd.read_csv(asc_p, dtype=str)
        # b 族归一 1894（auxchain 正典化同构——英吉沙 1851 也归一）
        for _, ar in asc[asc["sub_no"].isin(["1894"])].iterrows():
            try:
                sg_i, da_f = int(float(ar.get("seg_idx"))), float(ar.get("dip_az"))
            except (TypeError, ValueError):
                continue
            if da_f == da_f:
                seg_dipaz.setdefault(sg_i, da_f)

    def _sides_units(fm, probe=300.0):
        """米制线两侧单元 {code: (显示秩, 命中数)}；并列和区间包含均不可判。"""
        import numpy as _np
        total = fm.length
        if total < 1e-9:
            return {}, {}
        coords = _np.array(fm.coords)
        sl = _np.sqrt(((_np.diff(coords, axis=0)) ** 2).sum(axis=1))
        cum = _np.concatenate([[0], _np.cumsum(sl)])
        left, right = {}, {}
        for k in range(7):
            d = total * (k + 0.5) / 7
            j = max(0, min(int(_np.searchsorted(cum, d)) - 1, len(coords) - 2))
            if sl[j] < 1e-10:
                continue
            t = (d - cum[j]) / sl[j]
            p = coords[j] * (1 - t) + coords[j + 1] * t
            tg = coords[j + 1] - coords[j]
            nm = _np.array([-tg[1], tg[0]])
            # 法向归一化（同 _hw_fw_ranks 修复——偏移恒=probe）
            _nml = float(_np.hypot(nm[0], nm[1]))
            if _nml < 1e-12:
                continue
            nm = nm / _nml
            for sgn, acc in ((1, left), (-1, right)):
                q = Point(p[0] + sgn * nm[0] * probe,
                          p[1] + sgn * nm[1] * probe)
                ii = _ptree.query(q, predicate="intersects")
                if len(ii):
                    _c0 = _pcodes[ii[0]]
                    _r0 = _pages[ii[0]]
                    if not is_strict_stratigraphic_unit(
                            _c0, quaternary_rank_min=_q_rank,
                            quaternary_exclude=_q_excl):
                        continue  # 松散第四系/未知时代不参与严格地层新老判定
                    _prev = acc.get(_c0, (_r0, 0))
                    acc[_c0] = (_r0, _prev[1] + 1)
        return left, right

    def _hw_fw_age_evidence(fm, da, probe=100.0):
        """倾向方位 → (上盘主导 rank, 下盘主导 rank)——沿线局部法向探针
        （2026-10-02 F012 案：弦向法向出图外致侧别失判——弧形/图缘断层
        按逐点局部法向与倾向方位点积定盘侧）。"""
        import numpy as _np
        total = fm.length
        if total < 1e-9:
            return None, None
        coords = _np.array(fm.coords)
        sl = _np.sqrt(((_np.diff(coords, axis=0)) ** 2).sum(axis=1))
        cum = _np.concatenate([[0], _np.cumsum(sl)])
        dx, dy = math.sin(math.radians(da)), math.cos(math.radians(da))
        hw, fw = {}, {}
        for k in range(7):
            d = total * (k + 0.5) / 7
            j = max(0, min(int(_np.searchsorted(cum, d)) - 1, len(coords) - 2))
            if sl[j] < 1e-10:
                continue
            t = (d - cum[j]) / sl[j]
            p = coords[j] * (1 - t) + coords[j + 1] * t
            tg = coords[j + 1] - coords[j]
            nm = _np.array([-tg[1], tg[0]])
            # 法向归一化（2026-10-03 F090.1 幻影老盖新案修复：原未归一
            # 致探针偏移=段长×probe（58–621m 段→5.8–62km 幻影偏移，
            # 探针落数公里外面元产幻影老盖新）；归一后偏移恒=probe
            _nml = float(_np.hypot(nm[0], nm[1]))
            if _nml < 1e-12:
                continue
            nm = nm / _nml
            sgn_hw = 1 if (dx * nm[0] + dy * nm[1]) > 0 else -1
            for sgn, acc in ((sgn_hw, hw), (-sgn_hw, fw)):
                q = Point(p[0] + sgn * nm[0] * probe,
                          p[1] + sgn * nm[1] * probe)
                ii = _ptree.query(q, predicate="intersects")
                if len(ii):
                    _c0 = _pcodes[ii[0]]
                    _r0 = _pages[ii[0]]
                    if not is_strict_stratigraphic_unit(
                            _c0, quaternary_rank_min=_q_rank,
                            quaternary_exclude=_q_excl):
                        continue  # 松散第四系/未知时代不参与严格地层新老判定
                    _prev = acc.get(_c0, (_r0, 0))
                    acc[_c0] = (_r0, _prev[1] + 1)
        return (_dominant_age_relation(hw, fw),
                _dominant_rank(hw), _dominant_rank(fw))

    def _dominant_code(d) -> str | None:
        """Unique hit-count winner; ties are unresolved, never oldest-by-default."""
        if not d:
            return None
        counts = {code: int(value[1]) for code, value in d.items()}
        maximum = max(counts.values())
        winners = [code for code, count in counts.items() if count == maximum]
        return winners[0] if len(winners) == 1 else None

    def _dominant_rank(d) -> float | None:
        code = _dominant_code(d)
        return None if code is None else d[code][0]

    def _dominant_age_relation(left, right):
        left_code, right_code = _dominant_code(left), _dominant_code(right)
        if left_code is None or right_code is None:
            return _temporal.IntervalOrder.UNKNOWN
        return _temporal.compare_interval_sets(
            [_temporal.age_span_from_code(left_code)],
            [_temporal.age_span_from_code(right_code)])

    def _reverse_age_relation(relation):
        if relation == _temporal.IntervalOrder.LEFT_YOUNGER:
            return _temporal.IntervalOrder.RIGHT_YOUNGER
        if relation == _temporal.IntervalOrder.RIGHT_YOUNGER:
            return _temporal.IntervalOrder.LEFT_YOUNGER
        return relation

    # 走滑钩（2026-11-21 用户裁定：钩标识走滑运动性质，钩头指向所在盘
    # 运动方向）：auxchain产出_fault_hooks_<key>.csv；glyph×旋转+所在盘
    # 为主证据，z为钩对几何佐证，符号码仅作身份佐证。
    # 走滑钩对按**段号**索引（2026-10-01 用户想法：钩对语义=垂足投影点之间
    # 区段的运动学性质——表征所属断层的某段，而非整个断层实体）
    hook_by_seg = defaultdict(list)
    _hp = sh.root / f"_fault_hooks_{sh.key}.csv"
    if _hp.exists():
        _hdf = pd.read_csv(_hp, dtype=str)
        _n_pairs = 0
        for _, _hr in _hdf.iterrows():
            for _sg in str(_hr.get("segs") or "").split(","):
                if _sg.strip():
                    hook_by_seg[int(_sg)].append(_hr)
            _n_pairs += 1
        if _n_pairs:
            print(f"   走滑钩对（空间识别）: {_n_pairs} 对"
                  f" / 区间段 {len(hook_by_seg)} 段")
    # 线层走滑钩接线（2026-10-15 F126/F120 own 掉泛称案）：LDZOFBB098 走滑
    # 指示线判定 _line_aux_slip_<key>.csv——与 build movementSense 接线同构
    # （点层已载段优先、缺段补入；钩群=旋向强置信度权威 10-15 裁定）。
    # 点层钩对缺席幅（本幅 0 对）的走滑实体由此获得旋向票
    _lslip_p = sh.root / f"_line_aux_slip_{sh.key}.csv"
    if _lslip_p.exists():
        _lsdf = pd.read_csv(_lslip_p, dtype=str)
        _n_ls = 0
        for _, _lr in _lsdf.iterrows():
            try:
                _sg2 = int(_lr["seg"])
            except (TypeError, ValueError):
                continue
            if _sg2 not in hook_by_seg:
                hook_by_seg[_sg2].append(
                    {"sense": str(_lr["sense"]), "src": "line_aux"})
                _n_ls += 1
        if _n_ls:
            print(f"   线层走滑钩接线: {_n_ls} 段补入（_line_aux_slip）")
    # 断层线型库证据通道：统一 graphic_semantics 配置、aux_flag 双字段契约、
    # 有效变体指纹与显式非结果。无注册表时通道休眠；无可用库时才允许
    # 经 graphic_vote 使用带标签的裸参数号注册票。
    _ABLATE = frozenset(x.strip() for x in
                        os.environ.get("G4C_ABLATE", "").split(",")
                        if x.strip())
    _gcfg = load_graphic_config(sh)
    _flt_map = dict(_gcfg.fault_linetype_semantics)
    _lt_by_src = {}
    _aux_by_src = {}
    _graphic_by_src = {}
    _graphics = GraphicSemanticResolver.from_config(_gcfg)

    if (_flt_map or _gcfg.visual_semantics) and "style" not in _ABLATE:
        try:
            _fg2 = load_source_layer(str(sh.root), "LDZOFBA003.WL",
                                     graphic=True)
            if "linetype" in _fg2.columns:
                _parity = len(_fg2) == len(fl)
                if _parity and "FEATUREID" in _fg2.columns and "FEATUREID" in fl.columns:
                    _parity = all(str(a) == str(b) for a, b in
                                  zip(_fg2["FEATUREID"], fl["FEATUREID"]))
                if not _parity:
                    print(f"   ⚠ 断层图形帧奇偶不符（graphic={len(_fg2)} / "
                          f"标定={len(fl)} 或 FEATUREID 漂移）——解码通道跳过")
                else:
                    for i in range(len(_fg2)):
                        row = _fg2.iloc[i]
                        lt = native_int(row["linetype"])
                        _flag = row.get("aux_flag")
                        _lt_by_src[i] = lt
                        _aux_by_src[i] = effective_aux(row.get("aux_linetype"), _flag)
                        if _graphics.linesty_configured:
                            _graphic_by_src[i] = _graphics.fault(
                                lt, row.get("aux_linetype"), _flt_map,
                                aux_flag=_flag, host_code=row.get("GZEEB"),
                                width=row.get("width"))
                    print(f"   断层线型图形通道: 注册 {len(_flt_map)} 型 / "
                          f"视觉语义={'启用' if _gcfg.visual_semantics else '关闭'} / "
                          f"幅内 {len(_lt_by_src)} 段带型 / "
                          f"{format_status_summary(status_summary(_graphic_by_src))}")
        except Exception as _e:
            print(f"   ⚠ 断层线型装载失败（{_e}）——线型票通道跳过")
    elif "style" in _ABLATE:
        print("   断层线型图形通道: G4C_ABLATE=style 消融（零票，证据列 not_evaluated）")
    else:
        print("   断层线型图形通道: 注册表为空——休眠（零行为）")
    if (_flt_map and "style" not in _ABLATE
            and _graphics.linesty_configured and not _graphics.linesty_available):
        print("   ⚠ LINESTY.lib 配置在场但装载失败——断层线型通道降级为"
              "裸参数号注册票（legacy_fallback）")

    def _fault_line_semantic(idx):
        """Return (semantic, tier) through the shared graphic-vote contract."""
        evidence = _graphic_by_src.get(idx)
        if evidence is None and idx not in _lt_by_src:
            return "", ""
        if evidence is not None:
            bare = evidence.semantic
        else:
            _e0, _ = registry_entry(_flt_map, _lt_by_src.get(idx, 0),
                                    _aux_by_src.get(idx, 0))
            bare = str(_e0.get("semantic") or "") if isinstance(_e0, dict) \
                else str(_e0 or "")
        return graphic_vote(evidence, bare)

    # 实体旋向表（2026-10-16 岩脉切断合并裁定配套通道，模块级助手
    # _entity_hook_dir 实现）：同实体全部钩段旋向**一致**（unanimous）→
    # 实体获旋向；非一致实体不出表（保守边界）。消费：①本段无钩而实体
    # 有向 → 实体向票（与段级钩票同权 +3）；②「族语义缺旋向判别依据」
    # 登记的豁免（实体延展覆盖）。全幅通用——段号索引+实体表，零图幅分支。
    _hook_dir_fid = _entity_hook_dir(seg2fid, hook_by_seg)
    if _hook_dir_fid:
        print(f"   实体旋向表: {len(_hook_dir_fid)} 实体（ unanimous 钩向）")

    # 未注册码签名预计算（2026-10-01 用户指令「优化判别逻辑」）：码级聚合——
    # 全段无实测倾角（GZECE=0）+ **真覆盖段（fc≥50%）≥2** → 推测断层签名
    # （与英吉沙 02「seg82 冰雪 100%/seg251 第四系 100% 强证据」裁定同构；
    # 库尔干 04「全无实测倾角」同款签名）。仅考察注册表未命中码；0% 覆盖
    # 远离边缘段的 cover_min 张力照常标违反交裁定（不自动豁免）。
    _code_dip, _code_buried, _code_n = set(), defaultdict(int), defaultdict(int)
    for _idx0, _row0 in fl.iterrows():
        _eff0 = str(_row0.get("GZEEB") or "")
        if not _eff0 or _eff0 in gsem:
            continue  # 注册表已裁定码义者不参与签名
        _code_n[_eff0] += 1
        try:
            _d0 = float(_row0.get("GZECE") or 0)
        except (TypeError, ValueError):
            _d0 = 0.0
        if _d0 > 0:
            _code_dip.add(_eff0)
        _g0 = _row0.geometry
        if cover_u is not None and _g0 is not None and not _g0.is_empty:
            _fc0 = (_g0.intersection(cover_u).length / _g0.length
                    if _g0.length else 0.0)
            if _fc0 >= 0.5:
                _code_buried[_eff0] += 1
    _sig_infer = {c for c in _code_n
                  if c not in _code_dip and _code_buried[c] >= 2}
    if _sig_infer:
        print(f"   推测断层签名判定: {sorted(_sig_infer)}"
              f"（全段无实测倾角+真覆盖段≥2）")

    rows, conflicts = [], []
    # （_kin_defer 队列 2026-10-05 退役——一致性核对全段执行，见后处理）
    _n_ev0 = {}  # 投票时刻证据数（kin 后置重评基准——不计后置注记）
    _newold = {}  # idx→(严格时代区间关系, 倾向盘显示秩, 下盘显示秩)
    _unreg = {}  # 码义未注册聚合（2026-10-01 泛化缺口修复）：eff 码 → [段]
    _fallback_rows = []  # 一般断层兜底档案（2026-10-02 用户裁定）
    _mle_raw = defaultdict(lambda: defaultdict(int))  # 归位前 MLE 语义分布
    _prior_raw = defaultdict(lambda: defaultdict(float))  # 先验知识类票（回归构成）
    _data_raw = defaultdict(lambda: defaultdict(float))   # 数据模式类票（回归构成）
    _aux_raw = defaultdict(lambda: defaultdict(float))    # aux 判别票（a-b-a/a-b 正逆编码标识）
    _act_raw = defaultdict(lambda: defaultdict(float))    # 活动证据票（Q2 拓扑，回归第三通道）
    _mixed_hook_segs = set()  # 段级多钩旋向混合：不投票，后置冲突登记
    # ---- 界线重合预计算（2026-10-03 用户裁定：位于 Q-地层界线的断层
    # 无推测断层逻辑——埋藏通道（签名/Q 内/覆盖/边缘）不适用，界线证据
    # 直投活动断层；面元拓扑重合先于回归计算，供 MLE 投票与活动层共用）
    from collections import defaultdict as _dd
    Q2_TOL_M = float(_priors.get("q2_tol_m", 3.0))
    Q2_MIN_OV = float(_priors.get("q2_min_ov", 150.0))   # 重合有效长度下限（m）
    Q2_STRONG_M = float(_priors.get("q2_strong_m", 1000.0))  # 单段强型下限（且 ≥50% 段长）
    Q2_LONG_M = float(_priors.get("q2_long_m", 10000.0))  # 长距离强证据下限
    coinc = _dd(list)        # fault_id → [(seg_idx, overlap_m, pct)]
    _coinc_own, _coinc_tier, _long_fids = {}, {}, set()
    _q_bound = None
    if quat_m is not None:
        _q_bound = quat_m.boundary
        # 2026-10-09 新疆115 D 类（L46C004001 北山煤窑）：第四系面元 union
        # 退化为 GeometryCollection 时 shapely .boundary 返回 None，原直取
        # .distance 崩 AttributeError。降级：Q2 界线重合通道整段跳过并如实
        # 登记（面元拓扑不静默修复，走缺陷修复闭环交裁定）
        if _q_bound is None or _q_bound.is_empty:
            _q_bound = None
            pd.DataFrame([{
                "sheet": sh.key,
                "reason": "quat_union_boundary_none_or_empty",
                "quat_geom_type": getattr(quat_m, "geom_type", "?"),
            }]).to_csv(_out(f"_gzeeb_q2_degraded_{sh.key}.csv"),
                       index=False, encoding="utf-8-sig")
            print(f"   ⚠ 第四系 union 退化（boundary=None/empty）——Q2 重合"
                  f"通道降级跳过，已登记 _gzeeb_q2_degraded_{sh.key}.csv")
    if _q_bound is not None:
        _nq_geoms = [g for g, c in zip(_pgeoms, _pcodes)
                     if (_unit_age_rank(c) or 0) < _q_rank]  # 非 Q 侧与 Q 侧同参数（活动断层审计 2026-10-02）
        _nq_tree = STRtree(_nq_geoms) if _nq_geoms else None
        for _idx0, _row0 in fl.iterrows():
            if (ov.get(str(_idx0)) or {}).get("status") == "cartographic_error":
                continue
            _g0 = _row0.geometry
            if _g0 is None or _g0.is_empty or _g0.geom_type != "LineString":
                continue
            _fm0 = LineString([(c[0] * LON_M, c[1] * 111320.0)
                               for c in _g0.coords])
            # 在线采样：点距 Q 边界 ≤3m 且距非 Q 面元 ≤3m → 公共边界重合
            _n_pts = max(21, int(_fm0.length // 500))
            _hit = 0
            for _k in range(_n_pts):
                _pt = _fm0.interpolate(_fm0.length * (_k + 0.5) / _n_pts)
                if _q_bound.distance(_pt) > Q2_TOL_M:
                    continue
                if _nq_tree is None:
                    continue
                if len(_nq_tree.query(_pt.buffer(Q2_TOL_M),
                                      predicate="intersects")):
                    _hit += 1
            _ovm = _fm0.length * _hit / _n_pts
            if _ovm >= max(Q2_MIN_OV, 0.1 * _fm0.length):
                _si0 = int(_row0.get("_src_id", _idx0))
                _fid0 = seg2fid.get(_si0)
                if _fid0:
                    coinc[_fid0].append(
                        (_si0, round(_ovm), round(_ovm / _fm0.length * 100)))
        _long_fids = {fid for fid, hits in coinc.items()
                      if any(m >= Q2_LONG_M and p_ >= 50 for _, m, p_ in hits)}
        for _fid0, _hits0 in coinc.items():
            _n0 = len(_hits0)
            for _si0, _m0, _p0 in _hits0:
                _coinc_own[_si0] = (_m0, _p0)
                if _fid0 in _long_fids:
                    _coinc_tier[_si0] = "长距离"
                elif _n0 >= 2:
                    _coinc_tier[_si0] = "多段"
                elif _m0 >= Q2_STRONG_M and _p0 >= 50:
                    _coinc_tier[_si0] = "单段强型"
                else:
                    _coinc_tier[_si0] = "弱重合"

    for idx, row in fl.iterrows():
        g = row.geometry
        if g is None or g.is_empty:
            continue
        gz = str(row.get("GZEEB") or "")
        fid = seg2fid.get(int(row.get("_src_id", idx)))
        ent_info = {}
        if ent_first is not None and fid in ent_first.index:
            e = ent_first.loc[fid]
            ent_info = {"fault_name": e.get("name", ""), "level": e.get("level", ""),
                        "aux_verdict": e.get("aux_verdict", "")}
        # 覆盖库（三维分载）
        ov_e = ov.get(str(idx))
        eff = gz
        evidence_class = structural_type = activity = None
        adjudicated = False
        if ov_e and ov_e.get("status") == "adjudicated" \
                and str(ov_e.get("original")) == gz:
            eff = str(ov_e.get("effective", gz))
            evidence_class = ov_e.get("evidence_class")
            structural_type = ov_e.get("structural_type")
            activity = ov_e.get("activity")
            adjudicated = True
        _carto = bool(ov_e and ov_e.get("status") == "cartographic_error")

        # 覆盖库/码义注册表提供码级先验；断层名完整性质语义绝对优先，
        # 不是普通+2票。派生MLE、图形与其他证据只作互证/冲突登记，不改原码。
        sem_entry = gsem.get(eff, {})
        sem_name = norm_sem(sem_entry.get("semantic", sem_entry.get("meaning", "")))
        _sem_from_reg = bool(sem_name)
        if not sem_name and adjudicated and ov_e.get("effective_semantic"):
            sem_name = norm_sem(ov_e["effective_semantic"])
            _sem_from_reg = True  # 覆盖库裁定语义=最高级先验
        # 名称完整语义始终提取；显式逐要素人工裁定和 name 消融仍走既有专用通道。
        _name_sem = name_sem(ent_info.get("fault_name", ""))
        _name_priority = _name_sem if _name_sem and not adjudicated \
            and "name" not in _ABLATE else ""
        _ns_hit = str(ent_info.get("fault_name", "")) if _name_sem else ""
        if not sem_name and _name_sem:
            sem_name = _name_sem
        _sig_hit = False
        if not sem_name and eff in _sig_infer:
            sem_name = "推测断层"
            _sig_hit = True
        if not sem_entry and not sem_name and eff:
            _unreg.setdefault(eff, []).append(int(row.get("_src_id", idx)))

        # 证据解析（MLE 投票输入；供互验复用）
        gzeld = str(row.get("GZELD") or "")
        gzeld_sem_now = (gzeld_sem.get(gzeld)
                         or _user_kin.get(gzeld)
                         or _gzeld_prior.get(gzeld)
                         or gzeld)  # 优先级（2026-10-05 契约审计修复 P1-7）：
        # 注册表 > 用户映射表编辑（进投票链） > 全局先验 > 码值
        try:
            dip = float(row.get("GZECE") or 0)
        except (TypeError, ValueError):
            dip = None
        auxv_raw = seg2v.get(int(row.get("_src_id", idx)), "")
        ent_info["aux_verdict"] = auxv_raw  # 仅本段组合；禁止实体级广播
        auxv = str(auxv_raw).strip()
        if auxv in ("nan", "None", ""):
            auxv = ""
        # 覆盖分数（MLE 投票输入；证据层复用）
        fc = g.intersection(cover_u).length / g.length if cover_u is not None else 0.0
        # 界线重合闸（2026-10-03 用户裁定：Q-地层界线断层无推测断层逻辑——
        # 埋藏通道不投推测票，界线证据直投活动断层；弱重合 +2/强档 +3）
        _own_c = _coinc_own.get(int(row.get("_src_id", idx)))
        _tier_c = _coinc_tier.get(int(row.get("_src_id", idx)), "弱重合")

        # ---- MLE 语义标定（2026-10-01 用户裁定）----
        # 证据投票：注册/覆盖库语义先验 +3 / 断层名 +2 / 推测签名 +2 /
        # GZELD 运动学 +2 / GZECE 倾角域 +1 / aux 判别 +2 / 界线重合 +2~3；
        # argmax 即标定；覆盖库 adjudicated 结构裁定=绝对；并列取注册先验、
        # 无先验并列落泛称；最高票 <2 落泛称（证据不足不硬标）
        # 消融钩子（2026-10-08 论文 E2）：环境变量 G4C_ABLATE=通道名,..
        # 关停对应投票通道；默认空=零行为变化（在图形证据初始化前统一读取）
        votes = defaultdict(float)
        _v_prior = defaultdict(float)   # 先验知识类票
        _v_data = defaultdict(float)    # 数据模式类票
        _v_aux = defaultdict(float)     # aux 判别票（a-b-a/a-b 产状测量点）
        _code_prior_vote = 0.0
        if _sem_from_reg and "prior" not in _ABLATE:
            votes[sem_name] += 3
            _v_prior[sem_name] += 3
            _code_prior_vote = 3.0
        if _name_sem and "name" not in _ABLATE:
            votes[_name_sem] += 2
            _v_prior[_name_sem] += 2
        if _sig_hit and _own_c is None and "sig" not in _ABLATE:
            votes["推测断层"] += 2
            _v_data["推测断层"] += 2
        # 2026-12-05用户定版：GZELD仅作原生运动学/力学参考，不得投票或
        # 决定正、逆、推覆、走滑及其旋向。原生码值与解码文本保留在checks；
        # 无GZEAB名称、合法产状/性质点或其他直接证据时保持断层泛称。
        # 2026-12-05用户定版：GZECE倾角只作观测/参考，不投正、逆、推覆或其他
        # 性质票，也不产生“经验区间重叠=歧义/矛盾”。原生倾角在checks保留；
        # 无属性性质语义、无合法产状/性质点时，产品保持断层泛称。
        _aux_vote_weight = _aux_vote_by_seg.get(int(row.get("_src_id", idx)), 2.0)
        add_aux_semantic_vote(auxv, _aux_vote_weight, votes, _v_aux,
                              ablated="aux" in _ABLATE)
        # 图形票权由证据等级决定：decoded 且有 sha256/form 守卫=+3；
        # 解码但未设守卫的统计注册表、legacy 与 legacy_fallback=+2；
        # signature/form/recipe mismatch 由 graphic_vote 恒返零票。
        if "style" not in _ABLATE:
            _sem0, _style_tier = _fault_line_semantic(int(row.get("_src_id", idx)))
            if _sem0:
                _ge_style = _graphic_by_src.get(int(row.get("_src_id", idx)))
                _style_weight = graphic_vote_weight(_ge_style, _style_tier)
                votes[_sem0] += _style_weight
                _v_data[_sem0] += _style_weight
        # 覆盖证据权重提升（2026-10-01 用户裁定）：第四系松散沉积物/冰雪区
        # 中展布的断层（fc≥50%）或沿覆盖边缘段（≤1km）——编码值大概率
        # 为推测断层 +2（注册码先验 +3 仍优先，不翻已裁定码义）
        # （水系不算覆盖——原则 2026-10-04；水体线缓冲已撤，见 cover_u 注记）
        # 2026-10-02 用户裁定强档：位于第四系松散沉积物内（Q 内比例
        # ≥q_interior_frac）为推测断层强证据 +3
        _qfrac = (g.intersection(quat_u).length / g.length
                  if (quat_u is not None and g is not None
                      and not g.is_empty and g.length > 0) else 0.0)
        _cover_kind = "code_signature" if _sig_hit and _own_c is None else ""
        _cover_edge_distance_m = None
        _boundary_metrics = cover_boundary_metrics(g, cover_u, LON_M, 111320.0)
        _cover_shared_m = _boundary_metrics["shared_boundary_m"]
        _cover_contact_type = _boundary_metrics["contact_type"]
        _point_contact = _boundary_metrics["point_contact"]
        if _point_contact and not _cover_kind:
            _cover_kind = "point_contact"
        if (_boundary_metrics["distance_m"] is not None
                and _boundary_metrics["distance_m"] <= 1000.0):
            _cover_edge_distance_m = round(_boundary_metrics["distance_m"], 3)
        if "cover" not in _ABLATE:
            _near_edge = False
            if (_own_c is None and not _sig_hit
                    and _qfrac < _q_interior_frac and fc < 0.5
                    and cover_u is not None):
                try:
                    _dedge0 = g.distance(cover_u.boundary) * LON_M
                    _near_edge = _dedge0 <= 1000.0
                    if _near_edge:
                        _cover_edge_distance_m = round(_dedge0, 3)
                except Exception:
                    _near_edge = False
            _cover_weight = burial_cover_weight(
                signature_hit=_sig_hit, boundary_hit=_own_c is not None,
                q_fraction=_qfrac, cover_fraction=fc,
                q_min=_q_interior_frac, near_edge=_near_edge,
                point_contact=_point_contact)
            if _cover_weight:
                if not _cover_kind:
                    _cover_kind = ("q_interior" if _qfrac >= _q_interior_frac else
                                   "covered" if fc >= 0.5 else
                                   "near_edge" if _near_edge else "")
                votes["推测断层"] += _cover_weight
                _v_data["推测断层"] += _cover_weight
        if "coinc" not in _ABLATE and _own_c is not None and _tier_c == "弱重合":
            # 弱重合只提供结构候选票；强档重合由活动轴专用通道承担，
            # 不再同时进入 MLE、活动升格和提案票仓重复增压。
            votes["活动断层"] += 2
            _v_data["活动断层"] += 2
        # 老盖新判据进回归（2026-10-03 用户裁定：35 码各段性质——老盖新
        # 为其最大似然语义推覆体界线的决定性证据，直投推覆体边界票；
        # 段级倾向 aux b 标定真值优先，GZECD 属性兜底（F051 案：无 aux
        # 点同构形态漏判）；已有正/逆产状点或注册逆码义者不参与）
        if auxv not in ("逆断层产状点", "正断层产状点") \
                and auxv != "混合判别（交检核）" \
                and not (_sem_from_reg
                         and sem_name in ("逆断层", "推覆体边界")):
            _da2v = seg_dipaz.get(int(row.get("_src_id", idx)))
            _da2_from_aux = _da2v is not None
            if _da2v is None:
                try:
                    _gzd = float(row.get("GZECD") or 0)
                except (TypeError, ValueError):
                    _gzd = 0.0
                _da2v = _gzd if 0 < _gzd < 360 else None
            # 倾角闸仅约束 GZECD 兜底路径（属性倾向未经产状点验证）——
            # aux 标定路径维持 2026-10-02 判据原貌（F012 案 aux 44/46° 在案）
            if (_da2v is not None
                    and (_da2_from_aux or dip is None or dip <= 35)
                    and g is not None
                    and not g.is_empty and g.geom_type == "LineString"):
                _fmv = LineString([(c[0] * LON_M, c[1] * 111320.0)
                                   for c in g.coords])
                _age_rel_v, _ahv, _afv = _hw_fw_age_evidence(_fmv, _da2v)
                if _age_rel_v == _temporal.IntervalOrder.RIGHT_YOUNGER:
                    if "nappe" not in _ABLATE:
                        votes["推覆体边界"] += 3
                        _v_data["推覆体边界"] += 3
        # 走滑钩对进回归（2026-10-03 用户：解析出走滑断层码——钩旋向
        # z 算法判定的左行/右行证据直投走滑票；16 码×GZELD=103×左行钩）
        _hps0 = hook_by_seg.get(int(row.get("_src_id", idx)), [])
        if _hps0:
            _sense0, _mixed0 = segment_hook_sense(_hps0)
            if _mixed0:
                _mixed_hook_segs.add(int(row.get("_src_id", idx)))
            elif _sense0:
                if "hook" not in _ABLATE and _sense0 == "左行":
                    votes["左型走滑断层"] += 3
                    _v_data["左型走滑断层"] += 3
                elif "hook" not in _ABLATE and _sense0 == "右行":
                    votes["右型走滑断层"] += 3
                    _v_data["右型走滑断层"] += 3
        elif "hook" not in _ABLATE:
            # 实体旋向延展票（2026-10-16 裁定配套）：本段无钩而实体 unanimous
            # 有向 → 实体向票（+3 同权）；checks 注记保证证据可审计
            _ef0 = seg2fid.get(int(row.get("_src_id", idx)))
            _es0 = _hook_dir_fid.get(_ef0)
            if _es0 == "左行":
                votes["左型走滑断层"] += 3
                _v_data["左型走滑断层"] += 3
            elif _es0 == "右行":
                votes["右型走滑断层"] += 3
                _v_data["右型走滑断层"] += 3
            # 证据注记在走滑钩对互验段追加（checks 在投票段之后才初始化）
        # 推覆体边界线形硬门槛（2026-11-25 用户裁定）：单实线上的低倾角、
        # 压性、老盖新、码级先验或名称只能留作证据，不能生成推覆产品语义。
        # 先清理票仓再 argmax/MLE，防止无三角齿段进入码级拟合形成循环自证。
        _src_nappe = int(row.get("_src_id", idx))
        _nappe_line_ok = nappe_line_support(_graphic_by_src.get(_src_nappe))
        _nappe_rejected_votes = (0.0 if _nappe_line_ok
                                 else float(votes.get("推覆体边界", 0.0)))
        _nappe_name_blocked = (_name_priority == "推覆体边界"
                               and not _nappe_line_ok)
        _nappe_adjudicated_blocked = (bool(adjudicated and is_nappe_semantic(structural_type))
                                      and not _nappe_line_ok)
        if not _nappe_line_ok:
            votes.pop("推覆体边界", None)
            _v_prior.pop("推覆体边界", None)
            _v_data.pop("推覆体边界", None)
            if is_nappe_semantic(structural_type):
                structural_type = None
        # 逐段独立证据轴：扣除码义注册先验，仅保留线形、名称、合法产状/aux、
        # 覆盖、老盖新、合格钩和活动拓扑等段级证据。GZELD/GZECE仅参考，不在
        # 此证据轴投票。无唯一高票或票力不足时保持空语义，随后不得进入MLE。
        _evidence_votes = defaultdict(float)
        for _vk, _vv in votes.items():
            _remaining = _vv - (_code_prior_vote if _vk == sem_name else 0.0)
            if _remaining > 0:
                _evidence_votes[_vk] = _remaining
        _evidence_sem = segment_evidence_argmax(
            _evidence_votes, _TH_MINV,
            name_semantic=("" if _nappe_name_blocked else _name_priority))
        _mle_sem = "断层泛称"
        if votes:
            _mx = max(votes.values())
            if _mx >= _TH_MINV:
                _win = [k for k, v in votes.items() if v == _mx]
                if len(_win) == 1:
                    _mle_sem = _win[0]
                elif sem_name in _win and _sem_from_reg:
                    _mle_sem = sem_name  # 并列取注册先验
                elif "推测断层" in _win:
                    # 推测属证据层（归位原则）——并列时让位结构性信号
                    _mle_sem = [k for k in _win if k != "推测断层"][0]
                else:
                    _mle_sem = "断层泛称"  # 无先验并列→不硬标
        if adjudicated and structural_type:
            _mle_sem = structural_type  # 覆盖库结构裁定=绝对
            _evidence_sem = structural_type  # 同步冻结到DecisionStore，禁止只改CSV终态
        elif _name_priority and not _nappe_name_blocked:
            _mle_sem = _name_sem  # 名称完整性质语义绝对优先，其他证据仅核验
        if not adjudicated and not _name_priority and votes and _mx >= _TH_MINV \
                and len(_win) > 1 \
                and not (_sem_from_reg and sem_name in _win) \
                and len([k for k in _win if k != "推测断层"]) > 1:
            conflicts.append({
                "fault_id": fid, "segs": str(idx),
                "issue": f"GZEEB={gz} MLE 并列未决",
                "evidence": "；".join(f"{k}={votes[k]:g}" for k in _win),
                "status": "pending_review"})
        if not adjudicated and _sem_from_reg and _mle_sem != sem_name \
                and _v_data.get(_mle_sem, 0.0) > votes.get(sem_name, 0.0):
            conflicts.append({
                "fault_id": fid, "segs": str(idx),
                "issue": f"GZEEB={gz} 数据票反超注册先验",
                "evidence": (f"数据证据 {_mle_sem}={_v_data[_mle_sem]:g} > "
                             f"注册语义 {sem_name} 总票={votes.get(sem_name, 0.0):g}"),
                "status": "pending_review"})
        _mle_raw[gz][_mle_sem] += 1
        # 逐键累加（2026-10-03 修复：dict.update 覆盖同键仅留末段票面，
        # 提案表 prior/aux/data 列聚合失真——37 案 data=推测×2 实为
        # F064.1 末段票面；mle/activity 两列本为 += 不受影响）
        for _k0, _v0 in _v_prior.items():
            _prior_raw[gz][_k0] += _v0
        for _k0, _v0 in _v_data.items():
            _data_raw[gz][_k0] += _v0
        for _k0, _v0 in _v_aux.items():
            _aux_raw[gz][_k0] += _v0
        # 一般断层兜底（2026-10-02 用户裁定）：码义无法标定——注册表未命中、
        # 断层名不蕴含地质语义、无辅助点呈现的地质语义（签名/MLE 均空）——
        # 统一归入一般断层，保障管线运转；详情入 _gzeeb_fallback_<key>.csv
        _fallback = (not sem_entry and not _ns_hit and not _sig_hit
                     and not adjudicated and _mle_sem == "断层泛称")

        # 2026-09-26 三维分层归位：推测断层属**证据级别层**而非结构类型层
        # ——结构层落「断层泛称」，证据层标「推测」；exp 按 MLE 标定语义取
        exp_name = _mle_sem
        if _mle_sem == "推测断层" and structural_type is None:
            if (_sem_from_reg or _qfrac >= _q_interior_frac or fc >= 0.5):
                # 2026-10-03 用户裁定：推测断层的标定有强证据即可标定，
                # 不需要依赖人工裁定——强证据=码义注册继承 / Q 内强档 /
                # 覆盖强证据（fc≥50%）；其余（仅签名等弱证据）落泛称
                structural_type = "推测断层"
            else:
                structural_type = "断层泛称"
            if evidence_class is None:
                evidence_class = "推测"
        structural_type = structural_type or _mle_sem or "断层泛称"
        # 证据级别层
        if evidence_class is None:
            evidence_class = ("推测" if fc >= 0.5 else
                              "实测" if fc < 0.1 else "部分覆盖")
        # 活动性层（注册表驱动，2026-10-01 泛化：活动码集=语义=活动断层的码）
        if activity is None:
            activity = "活动" if eff in _act_codes else ("未评")

        # ---- 结构类型层多通道互证 ----
        exp = EXPECT.get(exp_name, {})
        checks, viol = [], []
        if (_nappe_rejected_votes or _nappe_name_blocked
                or _nappe_adjudicated_blocked):
            _ng = _graphic_by_src.get(_src_nappe)
            _nf = (_ng.visual_family if _ng is not None else "") or "无推覆支持线形"
            checks.append(f"推覆体边界线形硬门槛不满足（{_nf}；需实线+三角齿）；"
                          f"相关票/名称/裁定只留证据，不产出推覆语义")
        if int(row.get("_src_id", idx)) in _mixed_hook_segs:
            viol.append("段级多钩旋向混合（左行/右行）——不投方向票，交裁定")
            checks.append("段级钩旋向混合（左行×右行；方向票=0）")
        if "style" not in _ABLATE:
            _src0 = int(row.get("_src_id", idx))
            _sem_style, _style_tier_check = _fault_line_semantic(_src0)
            if _sem_style:
                _ge0 = _graphic_by_src.get(_src0)
                if _ge0 is not None and _ge0.decisive:
                    _w0 = graphic_vote_weight(_ge0, _style_tier_check)
                    checks.append(f"断层线型库 {_ge0.ref}→{_sem_style}"
                                  f"（{_ge0.form}；几何指纹 {_ge0.fingerprint[:12]}；"
                                  f"guard={_ge0.guard or '无'}；票+{_w0}）")
                else:
                    _lt0 = _lt_by_src.get(_src0)
                    checks.append(f"断层线型{_lt0}→{_sem_style}"
                                  f"（{_style_tier_check}，原生参数注册票+2）")
        if _qfrac >= _q_interior_frac:
            checks.append(f"位于第四系松散沉积物内 {_qfrac * 100:.0f}%"
                          f"——推测断层强证据")
        if _ns_hit:
            _name_rule_note = "，完整性质语义绝对优先" if _name_priority else ""
            checks.append(f"断层名性质语义（{_ns_hit}→{_name_sem}{_name_rule_note}）")
        if _sig_hit:
            checks.append("推测断层签名（未注册码：全段无实测倾角+覆盖支撑≥2段；"
                          "同一掩埋几何的 cover 票已去重）")
        if exp.get("gzeld_kin"):
            # 运动学一致性核对后置（2026-10-05 抽象约束升格：声明式相容
            # 关系 _kin_consistent 对**全段**统一执行——L1 时刻的期望入队
            # 机制（_kin_defer）退役；见后处理 GZELD 推导段）
            pass
        if exp.get("dip") and dip is not None and dip > 0:
            if exp.get("dip_reference_only"):
                checks.append(f"dip={dip:.0f}°（仅参考，不作冲突判据）")
            else:
                lo, hi = exp["dip"]
                checks.append(f"dip={dip:.0f}°")
            # 违反登记后置（2026-10-04 用户裁定：类别编码值拥有最高优先级
            # ——期望核对对**继承后终态语义**统一执行；一般断层（断层泛称）
            # 兼容所有矛盾信息，循环内只录证据不登记违反，见继承后
            # 「期望核对后置」段）
        elif exp.get("dip") and structural_type == "推测断层":
            pass
        # aux 三元组正逆
        if exp.get("aux") and auxv:
            checks.append(f"aux={auxv}")
        # aux 证据强度注记（组合组数：多组互证强于单组；反演标定分级）
        _ntr = seg2ntr.get(int(row.get("_src_id", idx)), "")
        if auxv and _ntr and _ntr not in ("nan", "None", "0"):
            checks.append(f"aux 组数×{_ntr}；aux组合票+{_aux_vote_weight:g}"
                          + ("（实体全部组合降信）" if _aux_vote_weight < 2 else ""))
        elif auxv in ("逆断层产状点", "正断层产状点") and _aux_vote_weight < 2:
            checks.append("aux组合票+1（实体全部组合降信）")
        # 「注释×GZECE 一致性」反演通道撤销（2026-10-02 用户裁定）——原
        # |注释−GZECE|>2° 即 viol 登记；现注释值只参与产状点出站
        # 走滑钩对互验（2026-10-01 空间识别通道落地）：钩对随实体消费——
        # 走滑语义段：旋向×运动学期望互证；非走滑语义段携带钩对：张力如实
        # 登记（奥 F002 推覆码×左行钩案——保守边界不自动升格复合）
        _hps = hook_by_seg.get(int(row.get("_src_id", idx)), [])
        for _hr in _hps:
            _sense = str(_hr["sense"])
            if _hr.get("src") == "line_aux":
                # 线层走滑指示线注入（{"sense","src"} 两键，无 z/符号列——
                # 与 build movementSense 同构消费，只注旋向与来源）
                checks.append(f"线层走滑指示线钩旋向（{_sense}）")
                continue
            _id2v = str(_hr.get("id2") or "")
            if not _id2v or _id2v == "nan":
                checks.append(f"单独走滑钩（glyph×旋转，{_sense}，"
                              f"符号 {_hr.get('sym1', '')}）")
                continue
            _z = float(_hr["z"])
            checks.append(f"钩旋向 z={_z:.0f}（{_sense}，符号 "
                          f"{_hr['sym1']}/{_hr['sym2']}）")
            if exp.get("gzeld_kin") in ("左行", "右行"):
                pass  # 钩旋向×运动学期望违反——后置核对（终态语义）
            elif "走滑" not in structural_type:
                pass  # 非走滑语义携带钩对——后置核对（终态语义）
        if not _hps:
            # 实体旋向延展证据注记（投票段 checks 未初始化，此处补记——
            # 2026-10-16 岩脉切断合并裁定配套，与投票段 +3 实体向票对应）
            _ef9 = seg2fid.get(int(row.get("_src_id", idx)))
            _es9 = _hook_dir_fid.get(_ef9)
            if _es9 in ("左行", "右行"):
                checks.append(f"实体旋向延展（{_es9}——姊妹段钩证据一致，"
                              f"2026-10-16 裁定）")
        # ---- 三类自支持补强（2026-09-26 用户定：复活/推覆/活动判别依据不足补强） ----
        _fm = LineString([(c[0] * LON_M, c[1] * 111320.0) for c in g.coords])
        _support_branch = structural_self_support_branch(structural_type)
        if _support_branch == "nappe_verification":
            if any(is_loose_quaternary_unit(
                    _unit0, quaternary_rank_min=_q_rank, quaternary_exclude=_q_excl)
                   for _unit0 in re.split(r"[,，;；]", str(row.get("GZEHG") or "")) if _unit0):
                checks.append("松散第四系侧不参与严格地层新老判定（覆盖/基岩分账）")
            _L, _R = _sides_units(_fm)
            if _L and _R:
                _rep = set(_L) & set(_R)
                if _rep:
                    checks.append(f"地层重复({'/'.join(sorted(_rep))}，推覆重复)")
                _da = seg_dipaz.get(int(row.get("_src_id", idx)))
                _aL = _dominant_rank(_L)
                _aR = _dominant_rank(_R)
                _relLR = _dominant_age_relation(_L, _R)
                if _da is not None:
                    _c0 = _fm.coords
                    _tx, _ty = _c0[-1][0] - _c0[0][0], _c0[-1][1] - _c0[0][1]
                    _tn = math.hypot(_tx, _ty) or 1.0
                    _nx, _ny = -_ty / _tn, _tx / _tn
                    _dx, _dy = math.sin(math.radians(_da)), math.cos(math.radians(_da))
                    _hw_is_left = (_dx * _nx + _dy * _ny) > 0
                    _ah = _aL if _hw_is_left else _aR
                    _af = _aR if _hw_is_left else _aL
                    _relHW = _relLR if _hw_is_left else _reverse_age_relation(_relLR)
                    if _relHW in (_temporal.IntervalOrder.LEFT_YOUNGER,
                                  _temporal.IntervalOrder.RIGHT_YOUNGER):
                        _newold[int(row.get("_src_id", idx))] = (_relHW, _ah, _af)
                        if _relHW == _temporal.IntervalOrder.RIGHT_YOUNGER:
                            checks.append(f"老盖新（倾向盘 {_ah} 老于下盘 {_af}）")
                        # 反向关系由后置核对登记；重叠/包含不进入该账。
                elif (_relLR in (_temporal.IntervalOrder.LEFT_YOUNGER,
                                 _temporal.IntervalOrder.RIGHT_YOUNGER)
                      and _aL is not None and _aR is not None
                      and abs(_aL - _aR) >= 200):
                    checks.append(f"新老差显著（{_aL}|{_aR}，倾向未定）")
        elif _support_branch == "nappe_discovery":
            # 2026-10-02 用户裁定：判定正/逆编码值后，上盘老下盘新的、
            # 与逆断层编码值不同的断层可能为推覆体界线——老盖新判据
            # （2026-10-03 泛化：GZECD 属性倾角兜底，倾角闸仅约束兜底
            # 路径——aux 标定路径维持判据原貌，与回归票通道同口径）
            _da2 = seg_dipaz.get(int(row.get("_src_id", idx)))
            _da2_from_aux = _da2 is not None
            if _da2 is None:
                try:
                    _gzd2 = float(row.get("GZECD") or 0)
                except (TypeError, ValueError):
                    _gzd2 = 0.0
                _da2 = _gzd2 if 0 < _gzd2 < 360 else None
            if _da2 is not None and (_da2_from_aux or dip is None or dip <= 35):
                _age_rel2, _ah2, _af2 = _hw_fw_age_evidence(_fm, _da2)
                if _age_rel2 == _temporal.IntervalOrder.RIGHT_YOUNGER:
                    if _nappe_line_ok:
                        structural_type = "推覆体边界"
                        _evidence_sem = "推覆体边界"
                        checks.append(f"老盖新（倾向盘 {_ah2:.0f} 老于下盘 "
                                      f"{_af2:.0f}，三角齿线形支持——推覆体界线判据）")
                    else:
                        checks.append(f"老盖新（倾向盘 {_ah2:.0f} 老于下盘 {_af2:.0f}）"
                                      f"仅保留为佐证：缺实线+三角齿，禁止升格推覆体边界")
        elif _support_branch == "reactivated_verification":
            if auxv == "正断层产状点":
                checks.append("aux 正断层产状点（复活期伸展活动）")
            elif auxv == "逆断层产状点":
                checks.append("aux 逆断层产状点（早期活动）")
            if quat_m is not None:
                _qcut = _fm.intersection(quat_m).length
                if _qcut > 0:
                    checks.append(f"切割第四系 {_qcut:.0f}m")
                elif _fm.distance(quat_m.boundary) <= 100.0:
                    checks.append("控制第四系边界")
        elif _support_branch == "active_verification":
            if quat_m is not None:
                _qcut = _fm.intersection(quat_m).length
                if _qcut > 0:
                    checks.append(f"切割第四系 {_qcut:.0f}m")
                elif _fm.distance(quat_m.boundary) <= 100.0:
                    checks.append("控制第四系边界")
            if ice_u is not None and g.length:
                _fi = g.intersection(ice_u).length / g.length
                if _fi > 0:
                    checks.append(f"入冰雪区 {_fi * 100:.0f}%（冰川山前带旁证）")

        # 推测覆盖证据（2026-09-25 用户定复合判据）：覆盖≥50% 或沿覆盖边缘
        # ≤1km（库尔干 04「沿覆盖区边缘」判据兼容——边缘段同样靠推测成图）
        if exp.get("cover_min") and fc * 100 < exp["cover_min"]:
            _d_edge = None
            if cover_u is not None:
                try:
                    _d_edge = g.distance(cover_u.boundary) * LON_M
                except Exception:
                    _d_edge = None
            if _d_edge is None or _d_edge > 1000.0:
                viol.append(f"cover={fc * 100:.0f}% < {exp['cover_min']}% "
                            f"且距覆盖边缘 {_d_edge if _d_edge is not None else float('nan'):.0f}m >1km")
            else:
                checks.append(f"cover={fc * 100:.0f}% 沿覆盖边缘 "
                              f"{_d_edge:.0f}m")

        # 复合断层升格（2026-10-01 用户建议新增，F021 案驱动）：码面走滑类
        # × aux 倾滑判别（正/逆断层产状点）同段命中 → 结构类型升格
        # 复合断层（{正|逆}-{右行|左行}）——双分量语义如实合载；原码 EXPECT
        # 互验（GZELD 运动学/钩旋向）照常执行于上，零改码。
        # 边界（保守）：逆/正码+走滑运动学（如 05 码配 103 右行）不自动升格，
        # 仍走冲突登记（码义张力求裁定）
        if (structural_type in ("右型走滑断层", "左型走滑断层", "走滑断层")
                and auxv in ("逆断层产状点", "正断层产状点")):
            _comp = "逆" if "逆" in auxv else "正"
            _sense = ("右行" if "右型" in structural_type
                      else ("左行" if "左型" in structural_type else "走滑"))
            structural_type = f"复合断层（{_comp}-{_sense}）"
            if _evidence_sem in ("右型走滑断层", "左型走滑断层", "走滑断层"):
                _evidence_sem = structural_type
            checks.append(f"复合断层（码面走滑×aux {_comp}，双分量）")

        # 判定与置信度（2026-10-01 用户裁定：MLE 标定+矛盾保留）
        n_ev = 0  # 行初始化（防跨行残留——非 else 分支行继承上一行
        # n_ev 致 verified 重评虚增，2026-10-03 修复）
        if _carto:
            # 制图误差（2026-10-02 用户裁定通道，seg217 案）：整体在宿主面元
            # 内部、图面切过覆盖系制图错误——剔除，不参与活动通道
            verdict, conf = "制图误差（剔除）", 0.0
        elif adjudicated and not _nappe_adjudicated_blocked:
            verdict, conf = "裁定（覆盖库）", 1.0
        elif _nappe_adjudicated_blocked:
            verdict, conf = "标定（矛盾保留）", 0.3
            conflicts.append({
                "fault_id": fid, "segs": str(idx),
                "issue": "推覆体边界人工/覆盖库语义缺少必需线形",
                "evidence": "原生线形非实线+三角齿；裁定文字保留，但不得输出推覆体边界",
                "status": "pending_review"})
        elif _fallback and structural_type == "断层泛称":
            verdict, conf = "兜底（一般断层）", 0.3
            checks.append("一般断层兜底（码义无法标定：名无语义+无辅助点语义）")
        elif _fallback:
            # 兜底判定后结构层经后置判据升级（老盖新/复合等）——
            # verdict 随最终结构层联动，不残留「兜底+非泛称」脱节
            verdict, conf = "consistent", 0.6
        elif viol:
            # 语义已由 MLE 标定（不阻塞管线），矛盾证据全部保留在冲突册
            verdict, conf = "标定（矛盾保留）", 0.3
            conflicts.append({
                "fault_id": fid, "segs": str(idx),
                "issue": f"GZEEB={gz}({structural_type}) 证据冲突",
                "evidence": "；".join(viol), "status": "pending_review"})
        else:
            n_ev = len(checks)
            verdict = "verified" if n_ev >= 2 else "consistent"
            conf = 0.9 if n_ev >= 2 else (0.75 if n_ev == 1 else 0.6)
        _n_ev0[idx] = n_ev
        rows.append(dict(
            idx=idx, fault_id=fid, GZEEB=gz, gzeeb_eff=eff,
            structural_type=structural_type, evidence_class=evidence_class,
            evidence_semantic=_evidence_sem,
            evidence_status="resolved" if _evidence_sem else "unresolved",
            evidence_votes="；".join(f"{k}={v:g}" for k, v in sorted(
                _evidence_votes.items(), key=lambda kv: (-kv[1], kv[0]))),
            code_signature_hit=bool(_sig_hit and _own_c is None),
            cover_evidence_kind=_cover_kind,
            cover_edge_distance_m=_cover_edge_distance_m,
            cover_shared_boundary_m=round(_cover_shared_m, 3),
            cover_contact_type=_cover_contact_type,
            activity=activity, GZELD=gzeld, gzeld_sem=gzeld_sem_now,
            GZEEE=str(row.get("GZEEE") or ""),
            GZECE=dip if dip is not None else None, cover_pct=round(fc * 100),
            checks="；".join(checks), verdict=verdict, confidence=conf,
            **graphic_columns(None if "style" in _ABLATE else
                              _graphic_by_src.get(int(row.get("_src_id", idx)))),
            name_semantic=_name_sem, name_semantic_relation="",
            **ent_info))
        if _fallback and structural_type == "断层泛称":
            _fallback_rows.append(dict(
                idx=idx, fault_id=fid, GZEEB=gz, fault_name=ent_info.get(
                    "fault_name", ""), gzeld=gzeld, gzece=(dip if dip else ""),
                cover_pct=round(fc * 100),
                evidence_class=evidence_class, structural_type=structural_type,
                checks="；".join(checks)))

    # ---- 活动性强先验（2026-10-02 优化定版）：识别标志=断层与第四系松散
    # 沉积物和地层的接触界线重合——**活动断层的典型识别标志（2026-10-02
    # 用户确认：「F072 是第四系松散沉积物与地层的边界一致，是活动断层的
    # 典型识别标志」）**。判据为**面元拓扑**（断裂落于 Q 面元与非 Q 面元
    # 公共边界；在线采样×3m 容差），免疫 gzbd 路由语义转移（GZBD=10 不再
    # 遮蔽标志；seg248 案根因修复）。实体级聚合（多段加强）+ 单段强型
    # （≥50% 段长且 ≥1km）+ 长距离档 + 制图误差跳过。
    # 2026-10-03 用户裁定：重合采样与阈值已前置到回归前预计算——界线证据
    # 同时进入 MLE 投票（活动断层票）与本活动层标注；此处只做活动层落笔。
    if quat_m is not None:
        for r in rows:
            hits = coinc.get(r["fault_id"], [])
            if not hits:
                continue
            own = next((m for s, m, p_ in hits if s == int(r["idx"])), 0.0)
            if own:
                r["checks"] += f"；Q-地层边界重合 {own:.0f}m"
            if len(hits) >= 2:
                r["checks"] += f"；实体 Q-地层边界重合×{len(hits)}段"
        n_strong = 0

        def _mark_activity(r, own, tag):
            """活动层强证据自动标定（2026-10-02/03 用户裁定）：长距离/
            多段/单段强型接触界线重合 → activity=活动 + 结构层=活动断层
            （仅当原结构语义为泛称/推测——推覆体边界、正/逆/走滑等更强
            结构语义与覆盖库裁定不被覆盖；证据层保留推测/泛称原貌）。"""
            r["activity"] = "活动"
            if not r.get("graphic_semantic") and not r.get("evidence_semantic"):
                r["evidence_semantic"] = "活动断层"
                r["evidence_status"] = "resolved"
                r["evidence_votes"] = ((str(r.get("evidence_votes") or "") + "；")
                                       + f"活动断层=3（Q-地层边界重合，{tag}）").lstrip("；")
            if not any(k in str(r.get("verdict")) for k in ("矛盾", "违反", "裁定")):
                r["verdict"] = "标定（活动先验）"
                try:
                    _old_conf = float(r.get("confidence") or 0.0)
                except (TypeError, ValueError):
                    _old_conf = 0.0
                r["confidence"] = max(_old_conf, 0.9)
            if r.get("structural_type") in ("断层泛称", "推测断层"):
                r["structural_type"] = "活动断层"
            r["checks"] += (f"；活动性佐证（Q-地层边界重合 {own[0]:.0f}m/"
                            f"{own[1]:.0f}%段长，{tag}）")

        for r in rows:
            fid = r["fault_id"]
            hits = coinc.get(fid, [])
            n = len(hits)
            own = next(((m, p_) for s, m, p_ in hits
                        if s == int(r["idx"])), (0.0, 0))
            if str(r["activity"]) == "活动":
                # 佐证只落自身重合行（行级证据语义；防他段证据抬升本行 I 档）
                if own[0] and "活动性佐证" not in r["checks"]:
                    tag = f"×{n}段" if n >= 2 else ""
                    r["checks"] += f"；活动性佐证（Q-地层边界重合{tag}）"
            elif fid in _long_fids and own[0]:
                # 长距离强证据（2026-10-02 用户裁定）：单段长距离重合——
                # 直接标活动，不落候选待裁定
                _mark_activity(r, own, "长距离强证据")
                n_strong += 1
            elif n >= 2 and own[0]:
                # 多段接触界线强证据（2026-10-02 用户裁定：F048 案——多段
                # 作为第四系松散沉积物与地层的接触界线=活动断层强证据）：
                # 直接标活动，不落候选待裁定
                _mark_activity(r, own, "多段接触界线强证据")
                n_strong += 1
            elif own[0] >= Q2_STRONG_M and own[1] >= 50:
                # 单段强型（2026-10-03 用户裁定：第四系松散沉积物与地层/
                # 侵入岩的界线=活动断层强证据——单段重合 ≥1km 且 ≥50%
                # 段长亦直接标活动，不落候选待裁定）
                _mark_activity(r, own, "单段强型")
                n_strong += 1
        print(f"   活动性先验：重合实体 {len(coinc)} 个"
              f"（强候选 {n_strong} 段）")
        # 活动证据按码聚合（回归数据通道）：多段实体=+3（强证据档）、
        # 单段强型=+2——供码义提案裁决参考（37 案：拓扑说边界、覆盖说隐伏，
        # 两通道张力如实呈现在提案里）
        for _fid0, _hits0 in coinc.items():
            _multi0 = len(_hits0) >= 2
            for _si0, _m0, _p0 in _hits0:
                _gz0 = str(fl.iloc[_si0].get("GZEEB", ""))
                if _multi0:
                    _act_raw[_gz0]["活动断层"] += 3
                elif _m0 >= Q2_STRONG_M and _p0 >= 50:
                    _act_raw[_gz0]["活动断层"] += 2
    # 轴闭合：结构语义为活动断层时 activity 不得仍为未评；活动强证据
    # 只把泛称/推测结构提升为活动断层，不覆盖正/逆/走滑等具体结构。
    for r in rows:
        close_activity_axes(r)
    # 码级语义逻辑判断（2026-10-03 用户）：码义 MLE 结论=各段**最终标定
    # 结构语义**（含活动通道升格）的众数——逻辑推导，非人工裁定
    # （37 案：活动断层×19 主导 → 码义=活动断层）
    _final_raw = defaultdict(lambda: defaultdict(int))
    for r in rows:
        _final_raw[str(r.get("GZEEB") or "")][
            str(r.get("structural_type") or "断层泛称")] += 1
    # 逆断层唯一码规则（2026-10-04 用户裁定——逻辑而非裁定）：逆断层
    # 语义一幅一码——按最大似然原则由逆断层段数最多的码归属（05 案）；
    # 其余码剔除逆断层候选后重估族义：正逆共存签名（压张交替=复活
    # 样式，逆×≥3 且 正×≥3）→ 活动断层（31 案）；否则按主导性门槛
    # 从剩余候选重取。
    # 主张宇宙（2026-10-04 用户裁定修复——03/35 案）：全部非注册、非
    # 签名码（按段级终态 _final_raw 聚合）。原实现复用 _unreg（仅
    # 「无注册且无名称语义」的段所在码）——名称全覆盖的码（03 双伍山
    # 正断层F7 11/11、35 刀峰山逆冲推覆断层F8 4/4）被系统性漏主张，
    # 映射表伪落「无族义（泛称）」与段级终态自相矛盾。_unreg 保留给
    # 「码义未注册」冲突册登记（其原本用途）。
    _claim_codes = [c for c in _final_raw
                    if c not in gsem and c not in _sig_infer]
    _rev_claim = max(
        (c for c in _claim_codes
         if sum(_final_raw.get(c, {}).values())
         and _final_raw[c].get("逆断层", 0)
         / sum(_final_raw[c].values()) >= _TH_DOM),
        key=lambda c: _final_raw[c].get("逆断层", 0), default=None)
    _mle_sem_by_code = {}
    _gzeld_derived = {}  # GZELD 推导语义（_unreg 块内填充；映射表出站兜底引用）
    for _code in _claim_codes:
        _evid = {k: v for k, v in _final_raw.get(_code, {}).items()
                 if k != "断层泛称"}
        _mle_sem_by_code[_code] = "断层泛称"
        if not _evid:
            continue
        if _code == _rev_claim:
            _mle_sem_by_code[_code] = "逆断层"
            continue
        # 剔除逆断层候选（唯一码已占）
        _n_rev0 = _evid.pop("逆断层", 0)
        _n_nor0 = _evid.get("正断层", 0)
        # 正逆共存=压张交替=复活样式 → 活动断层（可比性门槛：双向
        # 计数均 ≥3 且比值 ≥0.5——31 案 9:6=0.67 成立；01 案 34:3
        # =0.09 属逆断层主导+零星反例，不构成复活签名）
        if (_n_rev0 >= _TH_REACT_N and _n_nor0 >= _TH_REACT_N
                and min(_n_rev0, _n_nor0) / max(_n_rev0, _n_nor0) >= _TH_REACT):
            _mle_sem_by_code[_code] = "活动断层"
            continue
        if _evid:
            _sem0, _n0 = max(_evid.items(), key=lambda kv: kv[1])
            # 决定性证据覆盖门槛（2026-10-03 用户裁定：01 码仅 11/131 段
            # 老盖新（8%）不足以判族义推覆体边界——族义结论要求决定性
            # 语义覆盖族内 ≥25% 段；01 落无族义，段级证据语义如实保留）
            if _n0 / sum(_final_raw.get(_code, {}).values()) >= _TH_DOM:
                _mle_sem_by_code[_code] = _sem0
    if _rev_claim:
        print(f"   逆断层唯一码: GZEEB={_rev_claim}"
              f"（逆断层段数 {_final_raw[_rev_claim].get('逆断层', 0)} 居首）")
    # 签名通道码义接入全继承（2026-10-04 用户裁定「所有同编码要素继承」）：
    # 推测断层签名码（如 jwsss 04）不经 MLE 提案（_unreg 外），其码义
    # 同源最高优先级——弱证据段继承推测断层（泛称让位不登记）
    for _sc in _sig_infer:
        if _sc not in gsem and _sc not in _mle_sem_by_code:
            _mle_sem_by_code[_sc] = "推测断层"
    # 码义逻辑判断继承（2026-10-03 用户裁定：逻辑判断码义扩展同码全段
    # 继承是既定逻辑——mle_semantic 结论回填该码全部泛称段；决定性证据
    # 段（正/逆/走滑/推覆/活动/推测）保持证据语义，不被覆盖）
    # 码义全继承（2026-10-04 用户裁定：继承机制适用所有地质语义——
    # 一旦完成编码值的地质语义标定，同编码值**全部要素**继承相同
    # 地质语义，适用所有编码；段级语义让位码义，段级证据如实入
    # 冲突册待裁定（矛盾保持，证据不因码义消失）；覆盖库裁定段不动）
    # 未命名段的类别码义继承（2026-10-04 用户裁定）：继承无条件生效；
    # 2026-11-24 起，有名称段先由完整名称性质语义绝对优先，派生码义不得反向覆盖。
    # **含码义=断层泛称（一般断层）的码**（取代同日「无族义即段级自立」
    # 结论）：一般断层兼容所有矛盾信息，泛称继承段让位**不登记**冲突
    # （证据留 checks 备查）；具体语义继承段让位仍登记「码义全继承」
    # ——广义类别（泛称/断层/边界断裂/复活断层，_BROAD_KIN_OK 表）承载运动学细化
    # =属性补充非矛盾，豁免登记（2026-11-18 用户裁定，见继承循环分支）
    # 段级自证留档（2026-10-04 三层逻辑定版：L1 段级标定结果在继承前
    # 固化入列——校准 CSV 上 L1（own_structural_type）与 L2/L3
    # （structural_type=码义继承终态）分层可读）
    for r in rows:
        r["own_structural_type"] = r["structural_type"]
    _n_inh = 0
    for r in rows:
        # 全继承适用所有编码（2026-10-04 用户裁定）：逻辑判断码义
        # （mle_semantic）与注册裁定码义（gsem）同源继承——注册码的
        # 段级分歧段同样让位（31 案：F029/F011 老盖新证据曾登记；2026-11-20
        # 用户裁定复活断层不指示运动学几何性质，细化相容后不再入册）
        _gz0 = str(r.get("GZEEB") or "")
        # 消费优先级（2026-10-04 裁定）：JSON 注册表 > CSV user_semantic >
        # MLE 逻辑判断/签名（_mle_sem_by_code 已并入签名通道码义）
        _ms0 = None
        if _gz0 in gsem:
            _e0 = gsem[_gz0]
            _ms0 = norm_sem(_e0.get("semantic", _e0.get("meaning", "")))                 if isinstance(_e0, dict) else norm_sem(_e0)
        if not _ms0:
            _ms0 = _user_sem.get(_gz0)
        if not _ms0:
            _ms0 = _mle_sem_by_code.get(_gz0)
        if not _ms0:
            continue
        if str(r.get("verdict")) == "裁定（覆盖库）":
            continue  # 覆盖库绝对（推覆无支持线形者已在前面降级，不进此分支）
        _name0 = str(r.get("name_semantic") or "")
        if (_name0 == "推覆体边界" and "name" not in _ABLATE
                and not nappe_line_support(r)):
            _ev = (f"断层名 {r.get('fault_name')}→推覆体边界保留，"
                   f"但原生线形 {r.get('graphic_visual_family') or '未判定'} "
                   f"缺实线+三角齿，禁止产出推覆语义")
            r["checks"] = (str(r.get("checks") or "") + "；" + _ev).lstrip("；")
            _existing = next((c for c in reversed(conflicts)
                              if str(c.get("segs") or "") == str(r["idx"])), None)
            if _existing is not None:
                _existing["evidence"] = str(_existing.get("evidence") or "") + "；" + _ev
            else:
                conflicts.append({"fault_id": r["fault_id"], "segs": str(r["idx"]),
                                  "issue": "断层名推覆语义缺少必需线形",
                                  "evidence": _ev, "status": "pending_review"})
            r["verdict"] = "标定（矛盾保留）"
            r["confidence"] = 0.3
            continue
        if _name0 and "name" not in _ABLATE:
            # 派生 MLE 来自段级结果，不能再作为独立反证与名称循环冲突；
            # 只有显式注册/用户码义才与名称进行独立核验。
            _independent_code = _gz0 in gsem or bool(_user_sem.get(_gz0))
            _name_code_rel = (fault_name_semantic_relation(
                str(r.get("fault_name") or ""), _ms0) if _independent_code else "")
            r["structural_type"] = _name0
            _note = (f"断层名完整性质语义绝对优先（{_name0}；"
                     + (f"码级语义 {_ms0} 仅核验，relation={_name_code_rel}）"
                        if _independent_code else
                        f"派生码义 {_ms0} 不反向覆盖，避免循环自证）"))
            r["checks"] = (str(r.get("checks") or "") + "；" + _note).lstrip("；")
            if _independent_code and _name_code_rel == "distinct":
                _ev = (f"断层名 {r.get('fault_name')}→{_name0} 绝对优先；"
                       f"显式码义 {_ms0} 为独立反证，保留待裁定")
                _existing = next((c for c in reversed(conflicts)
                                  if str(c.get("segs") or "") == str(r["idx"])), None)
                if _existing is not None:
                    _existing["evidence"] = str(_existing.get("evidence") or "") + "；" + _ev
                else:
                    conflicts.append({
                        "fault_id": r["fault_id"], "segs": str(r["idx"]),
                        "issue": f"GZEEB={_gz0} 断层名性质语义与显式码义相异",
                        "evidence": _ev, "status": "pending_review"})
                r["verdict"] = "标定（矛盾保留）"
                r["confidence"] = 0.3
            continue
        if is_nappe_semantic(_ms0) and not nappe_line_support(r):
            _cur = r.get("structural_type")
            if is_nappe_semantic(_cur):
                _cur = "断层泛称"
                r["structural_type"] = _cur
                r["evidence_semantic"] = ""
                r["evidence_status"] = "unresolved"
            _ev = (f"码级推覆体边界未继承：原生线形 "
                   f"{r.get('graphic_visual_family') or '未判定'} 缺实线+三角齿；"
                   f"段级语义 {_cur or '未决'} 保留")
            r["checks"] = (str(r.get("checks") or "") + "；" + _ev).lstrip("；")
            if _cur not in ("断层泛称", "", None):
                _existing = next((c for c in reversed(conflicts)
                                  if str(c.get("segs") or "") == str(r["idx"])), None)
                if _existing is not None:
                    _existing["evidence"] = str(_existing.get("evidence") or "") + "；" + _ev
                else:
                    conflicts.append({"fault_id": r["fault_id"], "segs": str(r["idx"]),
                                      "issue": "推覆码义缺少必需线形",
                                      "evidence": _ev, "status": "pending_review"})
            continue
        _cur = r.get("structural_type")
        if _cur == _ms0:
            continue
        if _ms0 == "走滑断层" and _cur in ("左型走滑断层", "右型走滑断层"):
            # 2026-10-16 用户裁定：走滑族 × 旋向细化型=**兼容**不构成矛盾
            # （族义继承+方向由 own/movementSense 承载）——静默继承不登记，
            # 与「族×无向=缺口登记」裁定为一体两面（见后置段）
            r["structural_type"] = _ms0
            _note = ("码义继承（走滑断层——走滑族×旋向细化兼容，"
                     "2026-10-16 用户裁定）")
            if r.get("checks"):
                r["checks"] += f"；{_note}"
            else:
                r["checks"] = _note
            if str(r.get("verdict")) in ("兜底（一般断层）", "标定（矛盾保留）"):
                r["verdict"] = "consistent"
                r["confidence"] = 0.6
            _n_inh += 1
            continue
        if broad_kin_compatible(_ms0, _cur):
            # 广义类别×运动学细化=属性补充非矛盾（2026-11-18 用户裁定
            # 「边界断裂与逆断层并不冲突」；复活断层不指示运动学几何性质
            # （2026-11-20）；一般断层兼容一切 2026-10-04；
            # 模式同走滑族×旋向细化）——静默继承不登记冲突册，段级
            # 细化证据留 checks 备查
            r["structural_type"] = _ms0
            _note = (f"码义继承（{_ms0}——广义类别×{_cur}细化相容，"
                     f"属性补充非矛盾）")
            if r.get("checks"):
                r["checks"] += f"；{_note}"
            else:
                r["checks"] = _note
            if str(r.get("verdict")) in ("兜底（一般断层）",
                                         "标定（矛盾保留）"):
                r["verdict"] = "consistent"
                r["confidence"] = 0.6
            _n_inh += 1
            continue
        if should_register_inheritance_conflict(r, _ms0):
            # 同一段的「数据票反超」与「码义全继承」是同一冲突链，合并到
            # 最新既有条目，不生成两行重复 pending_review。
            _inherit_ev = (f"段级标定 {_cur} 让位码级语义（全继承）——"
                           f"段级证据（{str(r.get('checks'))[:80]}）如实保留待裁定")
            _existing = next((c for c in reversed(conflicts)
                              if str(c.get("segs") or "") == str(r["idx"])), None)
            if _existing is not None:
                _existing["evidence"] = str(_existing.get("evidence") or "") + "；" + _inherit_ev
                if "码义全继承" not in str(_existing.get("issue") or ""):
                    _existing["issue"] = str(_existing.get("issue") or "") + "＋码义全继承"
            else:
                conflicts.append({
                    "fault_id": r["fault_id"], "segs": str(r["idx"]),
                    "issue": f"GZEEB={r['GZEEB']}（{_ms0}）码义全继承",
                    "evidence": _inherit_ev,
                    "status": "pending_review"})
        if str(r.get("graphic_status") or "") == "resolved" \
                and str(r.get("graphic_semantic") or "") \
                and str(r.get("graphic_semantic")) != str(_ms0):
            _gev = (f"码义继承（图形证据让位）：{r.get('graphic_ref')} "
                    f"{r.get('graphic_semantic')}→{_ms0}；"
                    f"sha256={str(r.get('graphic_fingerprint') or '')[:12]}")
            _ck = next((c for c in reversed(conflicts)
                        if str(c.get("segs") or "") == str(r["idx"])), None)
            if _ck is not None:
                _ck["evidence"] = str(_ck.get("evidence") or "") + "；" + _gev
            else:
                conflicts.append({
                    "fault_id": r["fault_id"], "segs": str(r["idx"]),
                    "issue": f"GZEEB={r['GZEEB']} 码义继承（图形证据让位）",
                    "evidence": _gev, "status": "pending_review"})
        r["structural_type"] = _ms0
        if _ms0 == "断层泛称":
            _note = "码义继承（断层泛称——一般断层兼容段级证据，2026-10-04 用户裁定）"
        else:
            _note = f"码义逻辑判断继承（{_ms0}，mle_semantic 全段继承）"
        if r.get("checks"):
            r["checks"] += f"；{_note}"
        else:
            r["checks"] = _note
        if str(r.get("verdict")) in ("兜底（一般断层）", "标定（矛盾保留）"):
            if str(r.get("verdict")) == "兜底（一般断层）" and r.get("checks"):
                # 兜底注记随翻牌剥离（2026-10-04 兜底审计 F151 案：码义
                # 继承翻牌后「码义无法标定」注记不再成立——注记与 verdict
                # 联动，不残留「非兜底行携带兜底注记」脱节）
                _fb_note = "一般断层兜底（码义无法标定：名无语义+无辅助点语义）"
                _parts = [p for p in str(r["checks"]).split("；")
                          if p and p != _fb_note]
                r["checks"] = "；".join(_parts)
            r["verdict"] = "consistent"
            r["confidence"] = 0.6
        _n_inh += 1
    if _n_inh:
        print(f"   码义逻辑判断继承: {_n_inh} 段")
    # 名称完整性质语义高于码义继承和图形结果；上述继承/冲突记录不删除，
    # 但最终段级结构恢复名称声明。显式逐要素人工裁定仍由专用通道管辖。
    _n_name_priority = 0
    for r in rows:
        _name0 = str(r.get("name_semantic") or "")
        if not _name0 or "name" in _ABLATE \
                or str(r.get("verdict")) == "裁定（覆盖库）":
            continue
        if str(r.get("structural_type") or "") == _name0:
            continue
        _before_name = str(r.get("structural_type") or "")
        r["structural_type"] = _name0
        r["checks"] = (str(r.get("checks") or "") +
                       f"；断层名完整性质语义绝对优先（{_before_name}→{_name0}；"
                       "其他证据仅互证/冲突登记）").lstrip("；")
        _n_name_priority += 1
    if _n_name_priority:
        print(f"   断层名完整性质语义绝对优先: {_n_name_priority} 段")
    # 继承可把终态结构改为活动断层，必须再次闭合活动轴（而非只在
    # 继承前的活动先验阶段闭合一次）。
    for r in rows:
        close_activity_axes(r)
    # 走滑族缺旋向判别依据登记（2026-10-16 用户裁定，与上文「族×旋向=
    # 兼容」为一体两面）：终态语义=走滑断层（族级）而本段无走滑旋向证据
    # （点层钩对/线层走滑指示线均无）→ 矛盾项登记；有向段不登记。
    _n_nodir = 0
    for r in rows:
        if str(r.get("structural_type") or "") != "走滑断层":
            continue
        if str(r.get("verdict")) in ("裁定（覆盖库）", "制图误差（剔除）"):
            continue
        if code_direction_optional(gsem, r.get("GZEEB")):
            # 2026-12-06：显式码级裁定“不带方向含义”时，unknown direction
            # 是合法终态而非矛盾；段级已有左右行仍在DecisionRecord中细化保留。
            continue
        if hook_by_seg.get(int(r["idx"])):
            continue  # 有旋向判别依据（钩票承载）
        if seg2fid.get(int(r["idx"])) in _hook_dir_fid:
            continue  # 实体旋向延展覆盖（姊妹段 unanimous 钩向，10-16 裁定）
        _ev = ("终态语义=走滑断层（族级）而本段无走滑钩对/走滑指示线"
               "旋向判别依据——旋向缺口登记（2026-10-16 用户裁定）")
        _ck = next((c for c in reversed(conflicts)
                    if str(c.get("segs") or "") == str(r["idx"])), None)
        if _ck is not None:
            if "旋向缺口登记" not in str(_ck.get("evidence")):
                _ck["evidence"] += f"；{_ev}"
        else:
            conflicts.append({
                "fault_id": r["fault_id"], "segs": str(r["idx"]),
                "issue": f"GZEEB={r['GZEEB']}（走滑断层）族语义缺旋向判别依据",
                "evidence": _ev, "status": "pending_review"})
        _n_nodir += 1
    if _n_nodir:
        print(f"   走滑族缺旋向判别依据: {_n_nodir} 段 → 冲突册 pending")
    # ---- 期望核对后置（2026-10-04 用户裁定：类别编码值拥有最高优先级——
    # 倾角域/aux 期望/钩旋向/新盖老等违反核对对**继承后终态语义**统一
    # 执行；一般断层（断层泛称）兼容所有矛盾信息：EXPECT[断层泛称]=∅，
    # 泛称继承段零违反登记，段级证据留 checks 备查；具体语义继承段的
    # 违反与「码义全继承」登记合并去重——一段一条）。
    # 2026-11-26：_newold探针已剔除松散第四系和未知时代；覆盖/基岩接触不得
    # 冒充严格地层的“新盖老/老盖新”，仅已知时代基岩组合进入后置核对。----
    # 纯虚线确定性与合法钩旋向是独立证据轴。唯一左／右行钩证据可把
    # “推测断层”细化为“推测左／右型走滑断层”，不是非走滑语义携带钩对。
    for r in rows:
        if str(r.get("structural_type") or "") != "推测断层":
            continue
        _sense_c, _mixed_c = segment_hook_sense(hook_by_seg.get(int(r["idx"]), []))
        if not _mixed_c and _sense_c in ("左行", "右行"):
            r["structural_type"] = f"推测{_sense_c[0]}型走滑断层"
            r["checks"] = (str(r.get("checks") or "")
                           + f"；纯虚线确定性与合法钩旋向（{_sense_c}）分轴合并")
    _gate_conf = 0
    _conf_by_seg = {c["segs"]: c for c in conflicts
                    if str(c.get("segs") or "").isdigit()}
    for r in rows:
        if str(r.get("verdict")) in ("裁定（覆盖库）", "制图误差（剔除）"):
            continue
        _fin = str(r.get("structural_type") or "断层泛称")
        if _fin == "断层泛称":
            continue  # 一般断层兼容一切（2026-10-04 用户裁定）
        _exp2 = EXPECT.get(_fin) or EXPECT.get(
            re.sub(r"[（(].*?[)）]", "", _fin), {})
        _v2 = []
        try:
            _dip2 = float(r.get("GZECE"))
            if _dip2 <= 0:
                _dip2 = None
        except (TypeError, ValueError):
            _dip2 = None
        _dip_violation = dip_expectation_violation(_fin, _dip2)
        if _dip_violation:
            _v2.append(_dip_violation)
        _av2 = str(r.get("aux_verdict") or "").strip()
        if _av2 in ("nan", "None"):
            _av2 = ""
        if _exp2.get("aux") and _av2:
            if _av2 == "混合判别（交检核）":
                _v2.append("aux=混合判别（交检核）")
            elif _av2 != _exp2["aux"]:
                _v2.append(f"aux={_av2} 不符期望 {_exp2['aux']}")
        for _hr2 in hook_by_seg.get(int(r["idx"]), []):
            _s2 = str(_hr2["sense"])
            if _exp2.get("gzeld_kin") in ("左行", "右行"):
                if _s2 != _exp2["gzeld_kin"]:
                    _v2.append(f"钩旋向={_s2} 不符期望 {_exp2['gzeld_kin']}")
            elif "走滑" not in _fin and "复合" not in _fin:
                _v2.append(f"非走滑语义（{_fin}）携带走滑钩对"
                           f"（{_s2}）——张力登记")
        if _fin == "推覆体边界" and int(r["idx"]) in _newold:
            _age_rel3, _ah2, _af2 = _newold[int(r["idx"])]
            if _age_rel3 == _temporal.IntervalOrder.LEFT_YOUNGER:
                _v2.append(f"新盖老（倾向盘 {_ah2} 新于下盘 {_af2}），"
                           f"不符推覆期望（或 dip_az 反置待核）")
        if not _v2:
            continue
        _ev2 = "；".join(_v2)
        _ck = _conf_by_seg.get(str(r["idx"]))
        if _ck is not None:
            # 与「码义全继承」登记合并（一段一条，2026-10-04 去重裁定）
            _ck["evidence"] += f"；{_ev2}"
        else:
            conflicts.append({
                "fault_id": r["fault_id"], "segs": str(r["idx"]),
                "issue": f"GZEEB={r['GZEEB']}({_fin}) 证据冲突",
                "evidence": _ev2, "status": "pending_review"})
            _conf_by_seg[str(r["idx"])] = conflicts[-1]
        if str(r.get("verdict")) not in ("兜底（一般断层）", "标定（活动先验）",
                                         "裁定（覆盖库）", "制图误差（剔除）"):
            r["verdict"] = "标定（矛盾保留）"
            r["confidence"] = 0.3
        _gate_conf += 1
    if _gate_conf:
        print(f"   期望核对后置（终态语义）: {_gate_conf} 条")
    # 无族义码全段归一般断层（2026-10-03 用户裁定：F106.1 案——「一旦完成
    # 标定相同编码值的要素继承该地质语义」，无族义码（mle_semantic=断层
    # 泛称）的段级证据一律让位码级语义：全部段=断层泛称；段级证据如实
    # 入冲突册待裁定（证据不因码义消失）；覆盖库裁定段不动）——
    # 2026-10-04 用户裁定升级：该通道已由「类别编码值拥有最高优先级」
    # 全继承取代（泛称继承不登记冲突——一般断层兼容所有矛盾信息；段级
    # 证据语义不再自立）

    # 继承后重算最终分布（提案表 final_distribution 反映继承结果）
    _final_raw = defaultdict(lambda: defaultdict(int))
    for r in rows:
        _final_raw[str(r.get("GZEEB") or "")][
            str(r.get("structural_type") or "断层泛称")] += 1
    # 一般断层兜底档案（2026-10-02 用户裁定）：详情记录——逐段码/名/运动学/
    # 倾角/覆盖/证据级/标定结构，供人工裁定与审计回溯；继承段剔除
    _fb_keep = {r["idx"] for r in rows
                if str(r.get("verdict")) == "兜底（一般断层）"}
    _fallback_rows = [x for x in _fallback_rows if x["idx"] in _fb_keep]
    if _fallback_rows:
        _fb_p = _outdir / f"_gzeeb_fallback_{sh.key}.csv"
        pd.DataFrame(_fallback_rows).to_csv(_fb_p, index=False,
                                            encoding="utf-8-sig")
        print(f"   一般断层兜底: {len(_fallback_rows)} 段 → {_fb_p.name}")
    else:
        # 继承清零后清理陈旧件（2026-10-03：原仅 if 写入——兜底归零时
        # 旧 CSV 残留 47 行被缺口报告误读）
        _fb_p = _outdir / f"_gzeeb_fallback_{sh.key}.csv"
        if _fb_p.exists():
            _fb_p.unlink()
        print("   一般断层兜底: 0 段（陈旧件已清理）")
    # ---- GZELD 码义统计推导（GZELD 域逻辑，独立于 GZEEB 注册状态——
    # 2026-10-05 抽象约束升格移出 if _unreg 门控；2026-10-03 用户裁定：
    # GZEEB 与 GZELD 具有成因联系——GZEEB 结构语义标定后，GZELD 由
    # GZEEB×GZELD 统计关系推导标定；注册表/全局先验裁定 > 推导（不翻
    # 已裁定码义）；混合族如实声明「运动性质不明」（核对中性））----
    _gzeld_raw = defaultdict(lambda: defaultdict(int))
    for r in rows:
        _gzeld_raw[str(r.get("GZELD") or "")][
            str(r.get("structural_type") or "")] += 1
    _gzeld_derived = {}
    for _g0, _dist0 in _gzeld_raw.items():
        if not _g0 or str(gzeld_sem.get(_g0, "")) \
                or str(_gzeld_prior.get(_g0, "")):
            continue  # 注册表/全局先验已裁定码义者不参与推导（不翻已裁定）
        _kins = defaultdict(int)
        for _st0, _n0 in _dist0.items():
            _k0 = _STRUCT_TO_KIN.get(_st0)
            if _k0:
                _kins[_k0] += _n0
        if not _kins:
            continue
        _kdom, _ndom = max(_kins.items(), key=lambda kv: kv[1])
        # 主导性门槛（与 GZEEB 族义同构 ≥25%）：达标→推导码义；
        # 未达标→运动性质不明（混合族如实声明）
        _gzeld_derived[_g0] = (_kdom if _ndom / sum(_dist0.values()) >= 0.25
                               else "运动性质不明")
    if _gzeld_derived:
        _drv_rows = []
        for _g0 in sorted(_gzeld_derived):
            _dist0 = _gzeld_raw[_g0]
            _drv_rows.append({
                "GZELD": _g0, "segs": sum(_dist0.values()),
                "structural_distribution": "；".join(
                    f"{k}×{v}" for k, v in sorted(_dist0.items(),
                                                 key=lambda x: -x[1])),
                "derived_semantic": _gzeld_derived[_g0],
                "registered": str(gzeld_sem.get(_g0, ""))})
        pd.DataFrame(_drv_rows).to_csv(
            _outdir / f"_gzeld_code_semantics_proposal_{sheet}.csv",
            index=False, encoding="utf-8-sig")
        print(f"   GZELD 码义推导: "
              f"{ {k: v for k, v in sorted(_gzeld_derived.items())} }")
    # 运动学一致性核对（2026-10-05 用户裁定升格为抽象约束——声明式相容
    # 关系 _kin_consistent，全段执行；2026-10-04 裁定：核对对继承后终态
    # 语义统一执行）：一致→互证注记+证据数重评；不一致→冲突册 pending
    # （一段一条）；中性→不注记（GZELD 未记录/结构语义无约束不刷 checks）
    # 2026-12-05：GZELD仅作参考。不得据此升级verified、增加证据数、生成
    # 冲突或改变结构性质。纯函数_kin_consistent保留作关系参考/兼容测试。
    for r in rows:
        _g0 = str(r.get("GZELD") or "")
        if not _g0:
            continue
        _ref_sem = (gzeld_sem.get(_g0) or _user_kin.get(_g0)
                    or _gzeld_prior.get(_g0) or _g0)
        r["checks"] += (f"；GZELD={_g0}({_ref_sem})（仅参考，不作性质判别、"
                        f"证据数升级或冲突依据）")

    # 名称各分量与辅助点/钩旋向分别核验。名称绝对优先不等于删除反证：
    # 逆-右行×逆产状相容，逆-右行×正产状或左行钩则保留 pending。
    _name_aux_conf = 0
    _name_counter_segments = set()
    for r in rows:
        _name0 = str(r.get("name_semantic") or "")
        if not _name0:
            continue
        _other = []
        _aux0 = str(r.get("aux_verdict") or "")
        if _aux0 in ("逆断层产状点", "正断层产状点"):
            _other.append(("辅助点", "逆断层" if "逆" in _aux0 else "正断层"))
        _senses = sorted({str(h.get("sense") or "")
                          for h in hook_by_seg.get(int(r["idx"]), [])})
        for _sense0 in _senses:
            if _sense0 in ("左行", "右行"):
                _other.append(("钩旋向", "左型走滑断层" if _sense0 == "左行"
                               else "右型走滑断层"))
        for _kind0, _sem0 in _other:
            _rel0 = fault_name_semantic_relation(
                str(r.get("fault_name") or ""), _sem0)
            if _rel0 != "distinct":
                continue
            _ev = (f"断层名 {r.get('fault_name')}→{_name0} 绝对优先；"
                   f"{_kind0}反证 {_sem0} 保留待裁定")
            _ck = _conf_by_seg.get(str(r["idx"]))
            if _ck is not None:
                if _ev not in str(_ck.get("evidence") or ""):
                    _ck["evidence"] += "；" + _ev
            else:
                conflicts.append({
                    "fault_id": r["fault_id"], "segs": str(r["idx"]),
                    "issue": f"GZEEB={r['GZEEB']} 断层名与{_kind0}证据相异",
                    "evidence": _ev, "status": "pending_review"})
                _conf_by_seg[str(r["idx"])] = conflicts[-1]
            if str(r["verdict"]) not in ("裁定（覆盖库）", "制图误差（剔除）"):
                r["verdict"] = "标定（矛盾保留）"
                r["confidence"] = 0.3
            _name_counter_segments.add(int(r["idx"]))
            _name_aux_conf += 1
    if _name_aux_conf:
        print(f"   断层名×辅助证据张力: {_name_aux_conf} 条（反证保留）")

    # 断层名称性质语义在码义继承后统一核验。名称不是缺码时才启用的回退；
    # 与最终结构相异时保留名称证据和冲突，不自动改写名称或GZEEB原码。
    _name_conf = 0
    for r in rows:
        _rel_name = fault_name_semantic_relation(
            str(r.get("fault_name") or ""), str(r.get("structural_type") or ""))
        # 最终结构可与名称相同，但辅助反证仍须冻结到 DecisionRecord 的关系列。
        r["name_semantic_relation"] = (
            "distinct" if int(r["idx"]) in _name_counter_segments else _rel_name)
        if not _rel_name or _rel_name == "unspecified":
            continue
        _name_note = (f"断层名 {r.get('fault_name')}→{r.get('name_semantic')}；"
                      f"最终结构={r.get('structural_type')}；relation={_rel_name}")
        if _rel_name in ("equivalent", "compatible_refinement"):
            r["checks"] += "；" + _name_note
            continue
        if _rel_name != "distinct":
            continue
        _ck_name = _conf_by_seg.get(str(r["idx"]))
        if _ck_name is not None:
            _ck_name["evidence"] += "；" + _name_note
        else:
            conflicts.append({
                "fault_id": r["fault_id"], "segs": str(r["idx"]),
                "issue": f"GZEEB={r['GZEEB']} 断层名性质语义与结构语义相异",
                "evidence": _name_note, "status": "pending_review"})
            _conf_by_seg[str(r["idx"])] = conflicts[-1]
        if str(r["verdict"]) not in ("裁定（覆盖库）", "制图误差（剔除）"):
            r["verdict"] = "标定（矛盾保留）"
            r["confidence"] = 0.3
        _name_conf += 1
    if _name_conf:
        print(f"   断层名性质语义张力: {_name_conf} 段 → 冲突册 pending")

    if _unreg:
        # 码义提案出站（2026-10-02 用户对齐裁定：图幅编码语义映射依赖自身
        # 数据空间结构模式）——未注册码的归位前 MLE 分布 + 段数 = 本幅数据
        # 模式的语义提案；码义未注册冲突登记（2026-10-01 MLE 修订）：段级
        # 语义已由 MLE 标定，码级语义已由逻辑判断并全段继承——注册表待裁定
        for _code, _segs in sorted(_unreg.items()):
            _tally = "；".join(f"{k}×{v}" for k, v in
                               sorted(_mle_raw.get(_code, {}).items(),
                                      key=lambda x: -x[1]))
            conflicts.append({
                "fault_id": "", "segs": str(_segs),
                "issue": f"GZEEB={_code} 码义未注册（{len(_segs)} 段）",
                "evidence": (f"段级 MLE 标定分布：{_tally}——码级语义已由"
                             f"逻辑判断（mle_semantic="
                             f"{_mle_sem_by_code.get(_code, '断层泛称')}）"
                             f"并全段继承；注册表待裁定"),
                "status": "pending_review"})
        print(f"   码义未注册: {len(_unreg)} 码 "
              f"{sum(len(v) for v in _unreg.values())} 段 → 冲突册 pending")
        _prop_rows = []
        for _code, _segs in sorted(_unreg.items()):
            _tally = "；".join(f"{k}×{v}" for k, v in
                               sorted(_mle_raw.get(_code, {}).items(),
                                      key=lambda x: -x[1]))
            _prior_tally = "；".join(f"{k}×{v:g}" for k, v in
                    sorted(_prior_raw.get(_code, {}).items(),
                           key=lambda x: -x[1])) if _prior_raw.get(_code) else ""
            _data_tally = "；".join(f"{k}×{v:g}" for k, v in
                    sorted(_data_raw.get(_code, {}).items(),
                           key=lambda x: -x[1])) if _data_raw.get(_code) else ""
            _act_tally = "；".join(f"{k}×{v:g}" for k, v in
                    sorted(_act_raw.get(_code, {}).items(),
                           key=lambda x: -x[1])) if _act_raw.get(_code) else ""
            _aux_tally = "；".join(f"{k}×{v:g}" for k, v in
                    sorted(_aux_raw.get(_code, {}).items(),
                           key=lambda x: -x[1])) if _aux_raw.get(_code) else ""
            _final_tally = "；".join(f"{k}×{v}" for k, v in
                    sorted(_final_raw.get(_code, {}).items(),
                           key=lambda x: -x[1]))
            # 码级 MLE 结论（2026-10-03 用户裁定）：决定性证据主导——最终
            # 标定语义中剔除无证据的泛称后取众数（35 案：老盖新×5 →
            # 推覆体边界；37 案：界线强档×19 → 活动断层）；结论已全段继承
            _prop_rows.append({"GZEEB": _code, "segs": len(_segs),
                               "mle_distribution": _tally,
                               "final_distribution": _final_tally,
                               "mle_semantic": _mle_sem_by_code.get(
                                   _code, "断层泛称"),
                               "prior_votes": _prior_tally,
                               "aux_votes": _aux_tally,
                               "data_votes": _data_tally,
                               "activity_votes": _act_tally})
        pd.DataFrame(_prop_rows).to_csv(
            _outdir / f"_gzeeb_code_semantics_proposal_{sheet}.csv",
            index=False, encoding="utf-8-sig")

    # 活动识别标志（2026-10-02 用户裁定定版）：断层与第四系松散沉积物和
    # 地层的接触界线重合——切割第四系不是识别标志（切割通道已撤销；
    # 结构检查的切割注记保留为中性证据）



    # 影子置信度（统一框架 S×I×F，2026-09-27 裁定参数；旧列 confidence 不动）
    from geosciml4china.semantics.confidence import (check_classes, emit_columns,
                                               evaluate)
    # F3 审计修正（2026-09-28）：dip= 直读 GZECE 码面与注释≈GZECE 回声
    # 同根（GZECE 值）——合并为 GZECE 类，防同类双计伪互证（双幅当前
    # 「仅含此二类」行数 0，纯防漂移）
    _GZCLASS = {"KIN": ("GZELD=", "aux", "钩"),  # 运动学同源合一（走滑案护栏）
                "GZECE": ("dip=", "注释",),
                "STRAT": ("地层重复", "老盖新", "新老差显著"),
                "QUAT": ("切割第四系", "控制第四系边界"),
                "ACONT": ("第四系界线重合", "活动性佐证", "Q-地层边界重合",
                          "实体 Q-地层边界重合"),  # 2026-09-28 活动性强先验；2026-10-02 活动断层审计补面元拓扑通道证据串
                "GLAC": ("入冰雪区",), "COVER": ("cover=",)}
    for r in rows:
        enforce_activity_linestyle_gate(r)
        v = str(r["verdict"])
        # 顺序敏感：「违反（待裁定）」含"裁定"子串——先判违反
        if "制图误差" in v:
            bd = evaluate("adjudicated", adjudicated=True,
                          reasons=("制图误差剔除（用户裁定）",))
        elif "违反" in v:
            bd = evaluate("multi", fit=0.0, reasons=("违反",))
        elif "矛盾保留" in v:
            bd = evaluate("multi", "single", 1.0, counterexample_open=True,
                          reasons=("MLE 标定·矛盾保留",))
        elif "兜底" in v:
            bd = evaluate("code_read", "single", evaluated=False,
                          reasons=("一般断层兜底（码义无法标定）",))
        elif "裁定" in v:
            bd = evaluate("adjudicated", adjudicated=True,
                          reasons=("覆盖库裁定",))
        else:
            ch = str(r.get("checks") or "")
            n_ev = len([c for c in ch.split("；") if c.strip()])
            if n_ev == 0:
                bd = evaluate("code_read", "single", evaluated=False,
                              reasons=("0 checks（无假设可评）",))
            else:
                n_cls = len(check_classes(ch, _GZCLASS))
                indep = ("multi_root" if n_cls >= 2
                         else "intra_class" if n_cls == 1 else "single")
                s = "multi" if n_ev >= 2 else "single"
                cex = any(k in str(r.get("aux_verdict", ""))
                          for k in ("混合", "存疑", "反置"))
                bd = evaluate(s, indep, 1.0, counterexample_open=cex,
                              reasons=(f"checks={n_ev}", f"根类={n_cls}"))
        emit_columns(r, bd, shadow=True)

    # 图形库身份/形态/指纹/配方异常进入断层冲突册； mismatch 零票且
    # 不以裸参数号回退掩盖。既有 adjudicated 行由下方合并器保留。
    for _gev in getattr(_graphics, "events", []):
        conflicts.append({
            "fault_id": "", "segs": str(_gev.get("ref") or ""),
            "issue": str(_gev.get("rule") or "图形库证据异常"),
            "evidence": (f"registry={_gev.get('registry_key', '')} "
                         f"status={_gev.get('status', '')} "
                         f"{_gev.get('detail', '')}").strip(),
            "status": "pending_review"})
    conflicts = apply_fault_conflict_adjudications(
        conflicts, _conflict_adjudications, seg_to_fault=seg2fid)
    out = pd.DataFrame(rows)
    out.to_csv(f"{_out(f'_gzeeb_calibration_{sheet}.csv')}", index=False,
               encoding="utf-8-sig")
    if conflicts:
        new_conf = pd.DataFrame(conflicts)
        reg_p = str(_out(f"_gzeeb_conflicts_{sheet}.csv"))
        if os.path.exists(reg_p):
            # 登记册合并：已裁定条目（adjudicated）保留在前，新计算冲突在后
            old = pd.read_csv(reg_p, dtype=str)
            keep = old[old["status"].isin(["adjudicated", _CONFIRMED_CONFLICT])]
            new_keys = set(zip(new_conf["fault_id"].astype(str),
                               new_conf["segs"].astype(str)))
            keep = keep[[(str(f), str(s)) not in new_keys
                         for f, s in zip(keep["fault_id"], keep["segs"])]]
            new_conf = pd.concat([keep, new_conf], ignore_index=True)
        new_conf.to_csv(reg_p, index=False, encoding="utf-8-sig")
    else:
        # 零冲突重跑须清除陈旧 pending_review；已裁定行仍原样保留。
        reg_p = str(_out(f"_gzeeb_conflicts_{sheet}.csv"))
        if os.path.exists(reg_p):
            old = pd.read_csv(reg_p, dtype=str)
            keep = old[old["status"].isin(["adjudicated", _CONFIRMED_CONFLICT])]
            if len(keep):
                keep.to_csv(reg_p, index=False, encoding="utf-8-sig")
            else:
                os.remove(reg_p)
    print(f"断层类别标定: {len(rows)} 段 → {_out(f'_gzeeb_calibration_{sheet}.csv')}；", end="")
    print(f"冲突登记 {len(conflicts)} 条 → {_out(f'_gzeeb_conflicts_{sheet}.csv')}")

    # ---- 编码-地质语义映射表出站（2026-10-04 用户裁定：给出清晰完整的
    # 编码-地质语义映射表，允许用户修改，支持修改后再转化）——全码一表：
    # semantic=当前生效码义（JSON 注册表>user_semantic>签名>MLE 同源
    # 继承口径）；user_semantic/user_note 为用户修改列（本轮装载值带回，
    # 编辑跨轮保留）。confidence=裁定分诊分级（2026-10-04 评估报告高
    # 优先级项：强证=≥20段且有效证据≥50%；中证=≥10段或有效≥25%；
    # 薄证=其余；有效=own 分布中剔除泛称/推测的决定性证据段）；
    # evidence_votes=纯证据票仓（aux/data/act 三通道——剔除注册先验票，
    # 消除先验回声/伪互证读表风险）。修改-再转化回路：编辑本表 → 重跑
    # calibrate-gzeeb（编辑生效）→ pipeline --skip-convert
    # --skip-calibrate-stages ----
    _own_dist = defaultdict(lambda: defaultdict(int))
    for r in rows:
        _own_dist[str(r.get("GZEEB") or "")][
            str(r.get("own_structural_type") or "断层泛称")] += 1

    def _conf_of(_c0, _src0, _n0):
        """裁定分诊分级：注册/用户/签名/无族义各标；MLE 逻辑判断按
        证据厚度分级（own 分布有效证据占比×段数）。"""
        if _src0 == "注册表":
            return "裁定固化"
        if _src0 == "用户修改":
            return "用户修改"
        if _src0 == "签名":
            return "签名码型"
        if _src0 == "MLE无族义(泛称)":
            return "无族义(兜底)"
        _dd = _own_dist.get(_c0, {})
        _dec = sum(v for k, v in _dd.items()
                   if k not in ("断层泛称", "推测断层"))
        _ratio = _dec / _n0 if _n0 else 0.0
        if _n0 >= 20 and _ratio >= 0.5:
            return f"强证({_n0}段·{_ratio * 100:.0f}%有效)"
        if _n0 >= 10 or (_n0 >= 5 and _ratio >= 0.25):
            return f"中证({_n0}段·{_ratio * 100:.0f}%有效)"
        return f"薄证({_n0}段·{_ratio * 100:.0f}%有效)"

    def _evotes(_c0):
        """纯证据票仓（剔除注册先验）：aux/data/act 三通道分组。"""
        _parts = []
        for _pre, _dd in (("aux", _aux_raw), ("data", _data_raw),
                          ("act", _act_raw)):
            _tt = "、".join(f"{k}×{v:g}" for k, v in sorted(
                _dd.get(_c0, {}).items(), key=lambda x: -x[1]))
            if _tt:
                _parts.append(f"{_pre}：{_tt}")
        return "；".join(_parts)

    _map_rows = []
    for _c0 in sorted({str(r.get("GZEEB") or "") for r in rows} - {""}):
        _n0 = sum(1 for r in rows if str(r.get("GZEEB") or "") == _c0)
        if _c0 in gsem:
            _e0 = gsem[_c0]
            _sem0 = norm_sem(_e0.get("semantic", _e0.get("meaning", ""))
                             if isinstance(_e0, dict) else _e0)
            _src0 = "注册表"
        elif _c0 in _user_sem:
            _sem0, _src0 = _user_sem[_c0], "用户修改"
        elif _c0 in _sig_infer:
            _sem0, _src0 = "推测断层", "签名"
        else:
            _sem0 = _mle_sem_by_code.get(_c0, "断层泛称")
            _src0 = ("MLE逻辑判断" if _sem0 != "断层泛称"
                     else "MLE无族义(泛称)")
        _map_rows.append({
            "GZEEB": _c0, "segs": _n0,
            "semantic": _sem0, "source": _src0,
            "confidence": _conf_of(_c0, _src0, _n0),
            "mle_distribution": "；".join(
                f"{k}×{v}" for k, v in sorted(
                    _mle_raw.get(_c0, {}).items(), key=lambda x: -x[1])),
            "final_distribution": "；".join(
                f"{k}×{v}" for k, v in sorted(
                    _final_raw.get(_c0, {}).items(), key=lambda x: -x[1])),
            "evidence_votes": _evotes(_c0),
            "user_semantic": _user_sem.get(_c0, ""),
            "user_note": _map_note.get(_c0, "")})
    pd.DataFrame(_map_rows).to_csv(_map_out_p, index=False, encoding="utf-8-sig")
    print(f"   编码-地质语义映射表: {len(_map_rows)} 码 → {_map_out_p.name}")
    _kin_rows = []
    for _g0 in sorted({str(r.get("GZELD") or "") for r in rows} - {""}):
        _dist0 = defaultdict(int)
        for r in rows:
            if str(r.get("GZELD") or "") == _g0:
                _dist0[str(r.get("structural_type") or "")] += 1
        if str(gzeld_sem.get(_g0, "")):
            _ksem0, _ksrc0 = str(gzeld_sem[_g0]), "注册表"
        elif _g0 in _user_kin:
            _ksem0, _ksrc0 = _user_kin[_g0], "用户修改"
        elif str(_gzeld_prior.get(_g0, "")):
            _ksem0, _ksrc0 = str(_gzeld_prior[_g0]), "全局先验"
        elif _gzeld_derived.get(_g0):
            _ksem0, _ksrc0 = _gzeld_derived[_g0], "统计推导"
        else:
            _ksem0, _ksrc0 = "运动性质不明", "未标定(默认不明)"
        _nt0 = sum(_dist0.values())
        if _ksrc0 == "统计推导":
            _share = sum(v for k, v in _dist0.items()
                       if _STRUCT_TO_KIN.get(k) == _ksem0) / _nt0
            _kconf = (f"强证({_nt0}段·{_share * 100:.0f}%)"
                      if _nt0 >= 20 and _share >= 0.5 else
                      f"中证({_nt0}段·{_share * 100:.0f}%)"
                      if _nt0 >= 10 or (_nt0 >= 5 and _share >= 0.25) else
                      f"薄证({_nt0}段·{_share * 100:.0f}%)")
        elif _ksrc0 == "注册表":
            _kconf = "裁定固化"
        elif _ksrc0 == "全局先验":
            _kconf = "全局先验（用户裁定）"
        elif _ksrc0 == "用户修改":
            _kconf = "用户修改"
        else:
            _kconf = "未标定"
        _kin_rows.append({
            "GZELD": _g0, "segs": _nt0,
            "semantic": _ksem0, "source": _ksrc0,
            "confidence": _kconf,
            "structural_distribution": "；".join(
                f"{k}×{v}" for k, v in sorted(
                    _dist0.items(), key=lambda x: -x[1])),
            "user_semantic": _user_kin.get(_g0, ""),
            "user_note": _kin_note.get(_g0, "")})
    pd.DataFrame(_kin_rows).to_csv(_kin_map_out_p, index=False,
                                   encoding="utf-8-sig")
    print(f"   GZELD 码义映射表: {len(_kin_rows)} 码 → {_kin_map_out_p.name}")
    print("三维分布:")
    print("  结构类型:", out["structural_type"].value_counts().to_dict())
    print("  证据级别:", out["evidence_class"].value_counts().to_dict())
    print("  活动性:", out["activity"].value_counts().to_dict())
    print("  verdict:", out["verdict"].value_counts().to_dict())



    return {
        "rows": len(rows),
        "conflicts": len(conflicts),
        "verdicts": out["verdict"].value_counts().to_dict(),
        "structural": out["structural_type"].value_counts().to_dict(),
        "evidence": out["evidence_class"].value_counts().to_dict(),
        "activity": out["activity"].value_counts().to_dict(),
        "out_dir": str(_outdir),
    }


def main() -> int:
    ap = argparse.ArgumentParser(prog="g4c calibrate-gzeeb")
    ap.add_argument("--sheet", required=True)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    stats = calibrate_faults(args.sheet, out_dir=args.out)
    print("标定完成:", stats)
    return 0


if __name__ == "__main__":
    sys.exit(main())
