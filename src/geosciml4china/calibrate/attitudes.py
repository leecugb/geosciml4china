# -*- coding: utf-8 -*-
"""产状类型自支持标定（geosciml4china.calibrate 第三域移植，2026-10-02）。

移植自 _audit_attitudes.py（275 行，2026-09-24 用户定约束，双幅通用）：
产状点 → 宿主面单元（含面元归属覆盖）→ 时代/岩性 → 类型约束校验：
- R1' 新生代/中生代地层宿主 → 必须 202001/202004；
- R2' 片理(202005) → 允许古生代/前寒武纪地层（Mz/Cz 宿主违反）；
- R3' 片麻理 → 仅前寒武纪地层（裁定宿主规则：HtA/Pt1K. → 片麻理产状，
  2026-09-24 用户裁定；原始 GZBBGA 不改写，有效类型入 sem_type）；
- R4' 面理(202011/202007) → 仅岩浆岩（侵入岩宿主一律派生面理产状）；
- 裁定宿主规则：HtA/Pt1K. → 片麻理产状（豁免通用约束）。

2026-09-24 优化（用户定）：
① 宿主判定双轨化——精确命中（contains）优先，无命中时贴线最近面兜底
  （≤NEAR_MAX°≈200m），宿主方法与距离入证据列（host_dist_m/probe_method）；
② 数据质量门——走向⊥倾向（|∠−90|>0.5°）与倾角域值（∉[0,90]）登记入册；
③ 单元内类型一致性审计——同宿主单元混标类型超出宿主族允许集时登记
  「单元混标审查」（Pz 沉积层理/片理二元合法不登记）；
④ 标定表证据列 host_code/host_layer/host_era/host_dist_m/probe_method/era_rank。
违反登记 _attitude_anomalies.csv（不改码）；全量 _attitude_calibration.csv。
库尔干影子逐字节复现为准入闸。

CLI: python -m geosciml4china.calibrate.attitudes --sheet <key> [--out DIR]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
from pathlib import Path

import geopandas as gpd
import pandas as pd
from shapely.strtree import STRtree

# pymapgis 完整地质栈导入守卫（2026-10-04 CI 泛化：PyPI mapgis2shp 仅含
# 极简读取器——rendering 子包未发布；缺席时绑定 None 使模块 import 安全，
# 执行路径首用自然报错；完整栈在场行为不变）
try:
    from geosciml4china.render.pdf_writer import (_unit_age_rank,
                                               corrected_polygon_code,
                                               load_polygon_overrides)
except ModuleNotFoundError:  # PyPI-minimal 环境
    _unit_age_rank = corrected_polygon_code = load_polygon_overrides = None

from ..sheets import get_sheet
from ..semantics.attitude_orientation import (
    is_linear_attitude_form, trend_from_ccw_angle)
from .codebook import _norm_code
from .graphics import GraphicEvidence, GraphicSemanticResolver
from .attitude_adjudications import (load_attitude_cartographic_errors,
                                     load_attitude_unit_mix_overrides,
                                     load_attitude_data_quality_adjudications)

STRATA = {"sediment", "volcanic", "metamorphic"}
MAGMA = {"intrusive", "volcanic"}
_STRATA_CLASS = {"LDZOFBB001.WP": "sediment", "LDZOFBB002.WP": "volcanic",
                 "LDZOFBB003.WP": "intrusive", "LDZOFBB004.WP": "metamorphic"}
ADJ_HOST = {"HtA": "片麻理产状", "Pt1K": "片麻理产状"}
NEAR_MAX = 0.0024          # 贴线最近面兜底阈值（≈200m）
_FAMILY_ALLOW = {"metamorphic": {"片理", "片麻理"},
                 "intrusive": {"面理"},
                 # 火山岩：地层产状合法（2026-09-24 用户裁定）+ 面理（R4' 岩浆岩合法宿主）
                 "volcanic": {"面理", "层理", "倒转层理"},
                 "Mz-Cz": {"层理", "倒转层理"}}
_CAT = {"202001": "层理", "202004": "倒转层理", "202005": "片理",
        "202011": "面理", "202007": "面理", "面理产状": "面理",
        "片麻理产状": "片麻理", "地层产状": "层理", "片理产状": "片理",
        "倒转层理": "倒转层理"}
# 码义 → 语义标签（同码继承原则 2026-10-03：码义已定，sem_type 继承语义）
_CODE_SEM = {"202001": "地层产状", "202004": "倒转层理",
             "202005": "片理产状", "202007": "面理产状",
             "202011": "面理产状"}

# 族映射（先验拟合张力检测用：层理族含 地层/倒转 两个标签——
# 族级比较避免 202004 倒转层理 被误报张力）
_FAMILY_OF = {"地层产状": "层理", "倒转层理": "层理", "片理产状": "片理",
              "面理产状": "面理", "片麻理产状": "片麻理"}

# 宿主签名 → 拟合候选语义（2026-10-07 用户裁定：GZBBGA 纳入先验拟合标定；
# 先验=宿主岩性族×时代组的地质学约束，与 R1'-R4'/Pt1 裁定同源）
_HOST_FIT = {
    ("intrusive", "*"): "面理产状",
    ("metamorphic", "Pc"): "片麻理产状",
    ("metamorphic", "Pz"): "片理产状",
    ("sediment", "*"): "地层产状",
    ("volcanic", "*"): "地层产状",
}

FIT_MIN_SEGS = 5        # 码级拟合最少段数
FIT_DOMINANCE = 0.6     # 码级拟合主导阈值


def _r1_r2_violation(host_era: str, host_layer: str, code: str) -> tuple[str, str] | None:
    """Return one R1'/R2' issue per point, retaining both rule explanations.

    A schistosity point in an Mz-Cz stratigraphic host violates both rules for
    the same reason.  R1' is the primary record; R2' remains in its explanation
    instead of becoming a second independent adjudication item.
    """
    if host_era == "Mz-Cz" and host_layer in STRATA and code not in ("202001", "202004"):
        reason = "Mz/Cz 地层产状必须为地层/倒转地层产状"
        if code == "202005":
            reason += "；片理产状仅允许于古生代/前寒武纪地层（R2'同源核验，不重复登记）"
        return "R1'", reason
    if code == "202005" and not (host_era in ("Pz", "Pc") and host_layer in STRATA):
        return "R2'", "片理产状允许于古生代/前寒武纪地层"
    return None


def _fit_candidate(grp: pd.DataFrame) -> str | None:
    """宿主签名投票 → 主导拟合候选（≥FIT_MIN_SEGS 且 ≥FIT_DOMINANCE）；
    无主导 → None。纯统计，不含注册表优先级。

    变质宿主按 Pt1 时代规则分流（2026-10-07 修复：原「Pc→片麻理」把
    全部前寒武误当 Pt1——ChSt./ChA.（长城系 Pt2）合法宿主是片理）：
    Pt1 → 片麻理；其余变质（Pt2/Pt3/Pz）→ 片理。
    """
    from collections import Counter
    votes = Counter()
    for _, r in grp.iterrows():
        hl = r.get("host_layer")
        he = r.get("host_era")
        hc = r.get("host_code")
        if hl is None:
            continue  # 无宿主点不投票
        if hl == "metamorphic":
            sem = "片麻理产状" if hc is not None and is_pt1_host(hc) \
                else "片理产状"
        else:
            sem = _HOST_FIT.get((hl, he)) or _HOST_FIT.get((hl, "*"))
        if sem:
            votes[sem] += 1
    if len(grp) < FIT_MIN_SEGS:
        return None
    top, n = votes.most_common(1)[0] if votes else ("", 0)
    return top if top and n / len(grp) >= FIT_DOMINANCE else None


def _fit_code_semantics(df: pd.DataFrame) -> dict:
    """码级先验拟合（纯函数，CI 可测）：{GZBBGA: (语义, 来源)}。

    注册表码 → (注册码义, registry)；未注册码 → 宿主签名统计拟合：
    主导候选存在 → (拟合语义, fitted)；否则 → (原码, pending)。
    """
    out = {}
    for code, grp in df.groupby("GZBBGA"):
        code = str(code)
        if code in _CODE_SEM:
            out[code] = (_CODE_SEM[code], "registry")
            continue
        cand = _fit_candidate(grp)
        out[code] = (cand, "fitted") if cand else (code, "pending")
    return out


def _pending_attitude_proposal(row) -> bool:
    """Whether a row is only a pending host/code proposal without resolved geometry."""
    verdict = str(row.get("verdict") or "")
    pending = "待裁定" in verdict or "未裁定" in verdict
    return pending and str(row.get("graphic_status") or "") != "resolved"


def _pending_attitude_confidence(row):
    """Keep unresolved graphic/host proposals unassessed, never adjudicated."""
    if not _pending_attitude_proposal(row):
        return None
    from geosciml4china.semantics.confidence import evaluate
    return evaluate(
        "code_read", "single", evaluated=False, counterexample_open=True,
        reasons=("产状拟合提案待裁定；未决 Subgraph 不得由宿主先验赋终态",
                 f"GRAPHIC({row.get('graphic_ref') or 'unresolved'}:unresolved)"))


def norm(c):
    return re.sub(r"[→↓↑.]", "", str(c)).strip()


def allowed_attitude_categories(host_layer, host_era, host_code, overrides=None) -> set[str]:
    """Resolve the sheet+unit adjudicated mixture before the generic host rule."""
    entry = (overrides or {}).get(norm(host_code))
    if entry is not None:
        return set(entry["allowed_categories"])
    return set(_FAMILY_ALLOW.get(host_layer) or _FAMILY_ALLOW.get(host_era) or set())


def era_of(r):
    if r is None:
        return None
    if r >= 800:
        return "Mz-Cz"
    if r >= 300:
        return "Pz"
    return "Pc"


def is_pt1_host(hc) -> bool:
    """Pt1 时代级裁定规则（2026-09-27 用户给定先验，裁定级）：
    Pt1（下元古界）单元宿主的地层产状=片麻理产状。
    判定：ADJ_HOST 注册集（HtA/Pt1K）∪ 码面 Pt1 前缀（norm 后 Pt1 开头）
    ——单元级裁定（09-24）的时代化升格，未来新 Pt1 单元自动生效。"""
    if hc is None:
        return False
    c = norm(hc)
    return c in ADJ_HOST or c.startswith("Pt1")


def calibrate_attitudes(sheet_key: str, out_dir=None, graphics=None) -> dict:
    """Calibrate attitudes from decoded glyph evidence, then host/code priors.

    ``graphics`` is an optional GraphicSemanticResolver injection point for
    tests and applications with already-opened libraries.  The default resolves
    the sheet's matching SLIB; absence degrades to the legacy host/code path.
    """
    sh = get_sheet(sheet_key)
    outdir = Path(out_dir) if out_dir else sh.root
    outdir.mkdir(parents=True, exist_ok=True)
    # 产状字段互换约定（2026-10-17 用户裁定，塔什库尔干案）：互换制幅
    # GZBBAB 实存倾角、GZBBAD 实存走向——质量门按旗标换列读取，
    # 无互换幅零影响
    _swap = False
    try:
        from geosciml4china.semantics.profile import read_profile
        _swap = bool(read_profile(sh.root).get("attitude_ba_swap", False))
    except Exception:
        pass

    # G4C_ABLATE=style 消融键（2026-11-16 补齐产状域——与 gzbd/gzeeb 同口径，
    # 消融时图形证据列置 not_evaluated，非图形列逐字节不变）
    _ABLATE = frozenset(x.strip() for x in
                        os.environ.get("G4C_ABLATE", "").split(",")
                        if x.strip())

    def _l0(name, graphic=False):
        # 泛化（2026-10-02）：geojson/L0 优先；缺失时 MapGIS 源兜底；
        # 仍无则返回空表（新幅缺层面层优雅跳过——奥/巴无 002 火山岩面层）。
        # graphic=True（2026-11-16 ATTSRC-3 修复）：MapGIS 源兜底必须保留
        # symbol_no/point_type 图形参数列，否则图形通道静默死亡。
        p = sh.root / "geojson" / "L0" / f"{name}.geojson"
        if p.exists():
            return gpd.read_file(p)
        src = sh.root / name
        if src.exists():
            from geosciml4china.semantics import load_source_layer
            return load_source_layer(str(sh.root), name, graphic=graphic)
        return gpd.GeoDataFrame({"geometry": [], "QDUECC": []},
                                crs="EPSG:4326")

    att = _l0("LDZOFBA016.WT", graphic=True)
    graphics = graphics or GraphicSemanticResolver.from_sheet(sh)
    _early_anom: list = []
    if "style" in _ABLATE:
        print("   产状图形库通道: G4C_ABLATE=style 消融（证据列置 not_evaluated）")
    elif graphics.subgraph_configured and graphics.subgraph_available:
        print("   产状图形库通道: Subgraph.lib 几何直判（歧义形态不硬判）")
    elif graphics.subgraph_configured:
        # 装载确认制（AVAIL-2）：配置在场≠装载成功——显性降级+异常登记
        _err = getattr(graphics, "_errors", {}).get("subgraph", "未知错误")
        print(f"   ⚠ Subgraph.lib 配置在场但装载失败（{_err}）——回退宿主/码义先验")
        _early_anom.append(dict(
            idx="—", gzbbga="—", host="—", host_layer="—", host_era="—",
            rule="图形库装载失败",
            reason=f"Subgraph.lib 装载失败：{_err}——产状图形通道整体降级"))
    else:
        print("   产状图形库通道: 未配置匹配 SLIB——回退宿主/码义先验")
    ov_path = None
    for _cand in (sh.root / "polygon_attribution_overrides.json",
                  sh.root / "data" / "polygon_attribution_overrides.json"):
        if _cand.exists():
            ov_path = _cand
            break
    ov = load_polygon_overrides(str(ov_path)) if ov_path is not None else \
        {"overrides": {}}
    geoms, codes, layers = [], [], []
    for fn, cls in _STRATA_CLASS.items():
        g = _l0(fn)
        if not len(g):
            print(f"  面层 {fn} 缺失——跳过（宿主判定不含该族）")
            continue
        for i in range(len(g)):
            raw = str(g["QDUECC"].iloc[i])
            code = corrected_polygon_code(fn, i, raw, ov)
            geoms.append(g.geometry.iloc[i])
            codes.append(code)
            layers.append(cls)
    tree = STRtree(geoms)

    rows, anom = [], list(_early_anom)
    _error_doc, _error_ids, _error_entries = load_attitude_cartographic_errors(sh.root)
    _unit_mix_doc, _unit_mix = load_attitude_unit_mix_overrides(sh.root)
    _dq_doc, _dq_adjudications = load_attitude_data_quality_adjudications(sh.root)
    for i, g in enumerate(att.geometry):
        # ① 宿主判定双轨化：精确命中优先，贴线最近面兜底（≤200m）
        hit, method, hdist = None, "无宿主", None
        for gi in tree.query(g):
            if geoms[gi].contains(g):
                hit = gi
                method, hdist = "contains", 0.0
                break
        if hit is None:
            cand = [(geoms[gi].distance(g), gi) for gi in tree.query(g.buffer(NEAR_MAX))]
            if cand:
                hdist, hit = min(cand)
                if hdist <= NEAR_MAX:
                    method = "nearest"
                else:
                    hit = None
        hc = codes[hit] if hit is not None else None
        hl = layers[hit] if hit is not None else None
        rk = _unit_age_rank(hc) if hit is not None else None
        he = era_of(rk) if hit is not None else None
        t = _norm_code(att["GZBBGA"].iloc[i])
        _location_error = i in _error_ids
        _error_entry = _error_entries.get(i) or {}
        # Native graphic decoding is the first information source.  It must be
        # available before planar host/quality rules so linear attitudes are
        # not forced through strike-dip or metamorphic-host assumptions.
        _symbol_no = att["symbol_no"].iloc[i] if "symbol_no" in att.columns else 0
        _pt = att["point_type"].iloc[i] if "point_type" in att.columns else None
        if "style" not in _ABLATE:
            graphic = graphics.attitude(_symbol_no, point_type=_pt)
        else:
            graphic = GraphicEvidence(domain="attitude", status="not_evaluated")
        linear_graphic = graphic.decisive and is_linear_attitude_form(graphic.form)
        # ② 数据质量门：走向⊥倾向 + 倾角域值
        dq_issue = False
        _dip_missing = False
        try:
            if linear_graphic:
                # Fold hinges use trend/plunge.  A planar strike⊥dip test is
                # not a valid quality gate for this measurement axis.
                b = float(att["GZBBAC"].iloc[i])
                if not math.isfinite(b):
                    raise ValueError("non-finite fold-hinge trend")
            else:
                if _swap:
                    _raw_sd = att["GZBBAD"].iloc[i]
                    _sd = ("" if _raw_sd is None or pd.isna(_raw_sd)
                           else str(_raw_sd).strip())
                    if _sd.lower() in ("", "nan", "none"):
                        # 互换制幅尾点（克克吐鲁克北 6 点，2026-10-17）：
                        # 走向在常规槽 GZBBAB、倾角缺失
                        a = float(att["GZBBAB"].iloc[i])
                        _dip_missing = True
                    else:
                        a = float(_sd)
                else:
                    a = float(att["GZBBAB"].iloc[i])
                b = float(att["GZBBAC"].iloc[i])
                if not all(math.isfinite(v) for v in (a, b)):
                    raise ValueError("non-finite attitude direction")
                d = abs(abs(a - b) - 90) % 180
                d = min(d, 180 - d)
                if d > 0.5:
                    dq_issue = True
                    anom.append(dict(idx=i, gzbbga=t, host=hc, host_layer=hl,
                                     host_era=he, rule="数据质量门",
                                     reason=f"走向⊥倾向偏差 {d:.2f}°（走向{a} 倾向{b}）"))
        except (TypeError, ValueError):
            dq_issue = True
            anom.append(dict(idx=i, gzbbga=t, host=hc, host_layer=hl,
                             host_era=he, rule="数据质量门",
                             reason="走向/倾向字段缺失"))
        if _dip_missing:
            dq_issue = True
            anom.append(dict(idx=i, gzbbga=t, host=hc, host_layer=hl,
                             host_era=he, rule="数据质量门",
                             reason="倾角字段缺失（互换制幅尾点）"))
        elif not _dip_missing:
            _dip_text = str(att["GZBBAB" if _swap else "GZBBAD"].iloc[i]).strip()
            _range = re.fullmatch(r"(\d+(?:\.\d+)?)\s*[-–]\s*(\d+(?:\.\d+)?)",
                                  _dip_text)
            try:
                _dips = ([float(_range.group(1)), float(_range.group(2))]
                         if _range else [float(_dip_text)])
                if not all(math.isfinite(v) for v in _dips):
                    raise ValueError("non-finite dip")
                if any(not (0.0 <= v <= 90.0) for v in _dips):
                    dq_issue = True
                    anom.append(dict(idx=i, gzbbga=t, host=hc, host_layer=hl,
                                     host_era=he, rule="数据质量门",
                                     reason=f"倾角 {_dip_text}° 超域值 [0,90]"))
                elif _range and _dips[1] < _dips[0]:
                    dq_issue = True
                    anom.append(dict(idx=i, gzbbga=t, host=hc, host_layer=hl,
                                     host_era=he, rule="数据质量门",
                                     reason=f"区间倾角下上限倒置：{_dip_text}°"))
            except (TypeError, ValueError):
                dq_issue = True
                anom.append(dict(idx=i, gzbbga=t, host=hc, host_layer=hl,
                                 host_era=he, rule="数据质量门",
                                 reason="倾角字段缺失或格式无效"))
        # Graphic evidence was decoded before the measurement quality gate.
        code_prior = _CODE_SEM.get(t, t)
        sem = code_prior
        semantic_source = "code_prior" if t in _CODE_SEM else "unresolved_code"
        verdict = "通过"
        adjudicated = False
        if _location_error:
            # 用户确认的是点位错误，不是据此判定原生片理码错误；不猜正确宿主。
            sem = code_prior
            semantic_source = "native_code_only_location_error"
            verdict = "制图误差（空间位置错误，剔除）"
            adjudicated = True
        # 宿主派生仍作为独立先验计算，以便与图形直判对账；已确认位置错误的
        # 点不使用错误宿主，也不进入Pt1/侵入岩等宿主规则。
        if not _location_error and hl == "intrusive":
            sem = "面理产状"
            semantic_source = "host_rule"
        if not _location_error and hc is not None and is_pt1_host(hc) and not linear_graphic:
            sem = "片麻理产状"
            semantic_source = "host_adjudication"
            verdict = "裁定（Pt1 时代规则）"
            adjudicated = True
        host_prior = sem
        graphic_tension = ""
        if graphic.decisive:
            tensions = []
            if code_prior != t and code_prior != graphic.semantic:
                tensions.append(f"码义 {code_prior}")
            if host_prior != graphic.semantic and not linear_graphic:
                tensions.append(f"宿主先验 {host_prior}")
            if tensions:
                graphic_tension = "图形库 × " + "、".join(tensions)
                anom.append(dict(
                    idx=i, gzbbga=t, host=hc, host_layer=hl, host_era=he,
                    rule="图形库语义张力",
                    reason=f"{graphic.ref} {graphic.form}→{graphic.semantic}；"
                           f"{graphic_tension}（证据保留，不改原码）"))
            if not adjudicated:
                sem = graphic.semantic
                semantic_source = graphic.source
                verdict = "标定（图形库直判）"
        # R1' / R2' / R4'（裁定宿主规则点由 R3' 语义管辖，不参与以下校验）
        if not adjudicated:
            _r12 = _r1_r2_violation(he, hl, t)
            if _r12 is not None:
                _rule, _reason = _r12
                anom.append(dict(idx=i, gzbbga=t, host=hc, host_layer=hl,
                                 host_era=he, rule=_rule, reason=_reason))
                verdict = f"违反 {_rule}（待裁定）"
            if t in ("202011", "202007") and hl not in MAGMA:
                # 202007=面理产状（2026-09-24 用户裁定），与 202011 同受 R4' 约束
                anom.append(dict(idx=i, gzbbga=t, host=hc, host_layer=hl,
                                 host_era=he, rule="R4'",
                                 reason="面理产状只能出现在岩浆岩中"))
                verdict = "违反 R4'（待裁定）"
        if _location_error:
            anom.append(dict(
                idx=i, gzbbga=t, host=hc, host_layer=hl, host_era=he,
                rule="空间位置错误", status="confirmed_cartographic_error",
                product_action="excluded_from_GML_Lite",
                reason=str(_error_entry.get("evidence") or
                           "用户确认产状点空间位置错误；原生点保留，产品剔除，不猜正确宿主")))
        if i in _dq_adjudications:
            _dq = _dq_adjudications[i]
            _matched = [a for a in anom
                        if str(a.get("idx")) == str(i) and a.get("rule") == "数据质量门"]
            if not _matched:
                raise RuntimeError(f"Attitude data-quality ruling has no native anomaly: idx={i}")
            for _a in _matched:
                _a["status"] = "confirmed_data_structure_defect"
                _a["defect_type"] = str(_dq["defect_type"])
                _a["product_action"] = str(_dq.get("product_action") or "retain_with_missing_dip")
                _a["reason"] = (str(_a.get("reason") or "") + "；"
                                + str(_dq.get("evidence") or "用户确认原生数据结构缺陷")).strip("；")
            verdict = (verdict + "；" if verdict else "") + "确认数据结构缺陷（原生缺测保留）"
        graphic_cols = graphic.columns()
        graphic_trend = (trend_from_ccw_angle(graphic.form, att["angle"].iloc[i])
                         if linear_graphic else None)
        graphic_trend_source = ("SLIB初始东向90°-MapGIS逆时针角"
                                if linear_graphic else "")
        native_attribute_trend = str(att["GZBBAC"].iloc[i]) if linear_graphic else ""
        native_angle = (float(att["angle"].iloc[i]) if linear_graphic else None)
        if graphic_tension:
            graphic_cols["graphic_detail"] = (
                str(graphic_cols.get("graphic_detail") or "") + "；" + graphic_tension
            ).strip("；")
        rows.append(dict(idx=i, GZBBGA=t, symbol_no=_symbol_no,
                         host_code=hc, host_layer=hl,
                         host_era=he, host_dist_m=hdist, probe_method=method,
                         era_rank=rk, sem_type=sem, semantic_source=semantic_source,
                         verdict=verdict, dq_issue=dq_issue,
                         graphic_trend=graphic_trend,
                         graphic_trend_source=graphic_trend_source,
                         native_attribute_trend=native_attribute_trend,
                         native_angle=native_angle,
                         graphic_tension=graphic_tension, **graphic_cols))

    # 置信度评分（2026-09-24 用户定，透明三级 + 降级）：
    # 基分 1.0；正式违反 → 0.3；类型超宿主族允许集（嫌疑未裁决）→ ≤0.5；
    # 宿主兜底 nearest 按距离降级（下限 0.4）；无宿主 → ≤0.4；
    # 数据质量门问题 → 0.3；裁定（宿主规则）维持 1.0
    def _conf(r):
        v = str(r["verdict"])
        if "违反" in v:
            c = 0.3
        else:
            c = 1.0
        if r["dq_issue"]:
            c = min(c, 0.3)
        if _pending_attitude_proposal(r):
            c = min(c, 0.3)
        cat = _CAT.get(str(r["sem_type"]), str(r["sem_type"]))
        fam_allow = (set() if is_linear_attitude_form(r.get("graphic_form")) else
                     allowed_attitude_categories(
                         r["host_layer"], r["host_era"], r["host_code"], _unit_mix))
        if bool(fam_allow) and cat not in fam_allow:
            c = min(c, 0.5)
        if r["probe_method"] == "nearest" and r["host_dist_m"] is not None:
            deg = float(r["host_dist_m"]) / NEAR_MAX * 0.4
            c = min(c, max(0.4, 1.0 - deg))
        elif r["probe_method"] == "无宿主" and r.get("graphic_status") != "resolved":
            c = min(c, 0.4)
        return round(c, 2)

    # ③ 单元内类型一致性审计（混标审查）：同宿主单元的类型超出宿主族允许集
    # 时登记（Pz 沉积层理/片理二元合法不登记）；登记不改码
    df0 = pd.DataFrame(rows)
    df0 = df0[~df0["idx"].astype(int).isin(_error_ids)].copy()
    # Linear fold-hinge measurements do not participate in planar-fabric host
    # mixture checks or planar code fitting.
    if "graphic_form" in df0.columns:
        df0 = df0[~df0["graphic_form"].map(is_linear_attitude_form)].copy()
    df0["cat"] = df0["sem_type"].map(lambda v: _CAT.get(str(v), str(v)))
    for code, grp in df0.dropna(subset=["host_code"]).groupby("host_code"):
        fam = grp.iloc[0]
        allow = allowed_attitude_categories(
            fam["host_layer"], fam["host_era"], code, _unit_mix)
        if not allow:
            continue  # 无单元规则或Pz沉积二元合法：不审查
        cats = set(grp["cat"])
        if not cats <= allow:
            anom.append(dict(idx="/".join(str(i) for i in grp["idx"]),
                             gzbbga="/".join(sorted(set(grp["GZBBGA"]))),
                             host=code, host_layer=fam["host_layer"],
                             host_era=fam["host_era"], rule="单元混标审查",
                             reason=f"宿主族允许 {sorted(allow)}，实有 "
                                    f"{sorted(cats)}"))

    # 码级先验拟合（2026-10-07 用户裁定：GZBBGA 纳入先验拟合标定范畴）——
    # 未注册码据宿主签名统计获语义（source=fitted）；已注册码族级张力检测
    # （拟合族≠注册族 → 登记 _attitude_anomalies，不改码义）。
    # codebook GZBBGA 用户编辑居最高通道（v1.1 收录闭环：编辑 codebook →
    # prepare 生效，与 GZEEB 修改-再转化同构）
    _dfc = pd.DataFrame(rows)
    _df_fit = _dfc[~_dfc["idx"].astype(int).isin(_error_ids)].copy()
    if "graphic_form" in _df_fit.columns:
        _df_fit = _df_fit[~_df_fit["graphic_form"].map(is_linear_attitude_form)].copy()
    _code_sem = _fit_code_semantics(_df_fit)
    from .codebook import load_codebook
    _cb = load_codebook(sh.root, sh.key)
    if _cb:
        for code, ent in (_cb.get("codes", {}).get("GZBBGA") or {}).items():
            u = str(ent.get("user_semantic") or "").strip()
            code = _norm_code(code)
            if u and u not in ("nan", "None") and code in _code_sem:
                _code_sem[code] = (u, "user")
    for i, r in enumerate(rows):
        t = _norm_code(r["GZBBGA"])
        _sem_c, _src_c = _code_sem.get(t, (t, "pending"))
        r["code_sem"] = _sem_c
        r["code_source"] = _src_c
        if int(r["idx"]) in _error_ids:
            continue  # 已确认位置错误：不参与拟合回填或宿主/终态语义派生
        if _src_c == "registry" and len(_df_fit[_df_fit["GZBBGA"] == t]) >= FIT_MIN_SEGS:
            _fitted = _fit_candidate(_df_fit[_df_fit["GZBBGA"] == t])
            if _fitted and _FAMILY_OF.get(_fitted) != _FAMILY_OF.get(_sem_c):
                anom.append(dict(idx="码级", gzbbga=t, host="—", host_layer="—",
                                 host_era="—", rule="码义拟合张力",
                                 reason=f"注册码义 {_sem_c} × 宿主拟合 {_fitted}"
                                        f"（登记不改码义）"))
        # 未注册码：拟合语义回填（无拟合则保持原码 + pending）；
        # source=user（codebook 编辑）的码全段回填（编辑→prepare 生效，
        # 违反/裁定行豁免——宿主裁定规则不因码级编辑失效）
        if _src_c == "fitted" and r["sem_type"] == t and \
                "违反" not in str(r["verdict"]) and \
                "裁定" not in str(r["verdict"]):
            r["sem_type"] = _sem_c
            r["semantic_source"] = "host_fit"
            r["verdict"] = "标定（拟合提案待裁定）"
        elif _src_c == "user" and \
                "违反" not in str(r["verdict"]) and \
                "裁定" not in str(r["verdict"]):
            r["sem_type"] = _sem_c
            r["semantic_source"] = "codebook_user"
            r["verdict"] = "标定（codebook 用户裁定）"
        elif _src_c == "pending" and r["sem_type"] == t and \
                "违反" not in str(r["verdict"]):
            r["verdict"] = "标定（未拟合·待裁定）"

        # 图形×终态语义对账：用户裁定始终居先，但相左必须留痕；歧义
        # 形态的终态语义超出 candidates 时，同样进入异常册而非静默细分。
        if _src_c == "user" and r.get("graphic_status") == "resolved" \
                and r.get("graphic_semantic") \
                and r.get("graphic_semantic") != r.get("sem_type"):
            _ut = (f"图形库 {r.get('graphic_ref')}→{r.get('graphic_semantic')} "
                   f"× 用户裁定 {r.get('sem_type')}")
            r["graphic_tension"] = _ut
            r["graphic_detail"] = (str(r.get("graphic_detail") or "") +
                                   "；" + _ut).strip("；")
            anom.append(dict(
                idx=r["idx"], gzbbga=t, host=r.get("host_code"),
                host_layer=r.get("host_layer"), host_era=r.get("host_era"),
                rule="图形库×用户裁定张力", reason=_ut + "（用户裁定居先）"))
        _candidates = [x for x in str(r.get("graphic_candidates") or "").split("|")
                       if x]
        if r.get("graphic_status") == "ambiguous" and _candidates \
                and r.get("sem_type") not in _candidates:
            anom.append(dict(
                idx=r["idx"], gzbbga=t, host=r.get("host_code"),
                host_layer=r.get("host_layer"), host_era=r.get("host_era"),
                rule="图形歧义×终态语义",
                reason=f"候选 {_candidates} × 终态 {r.get('sem_type')}（交裁定）"))

    # 影子置信度（统一框架 S×I×F，2026-09-27 裁定参数；旧列 confidence 不动）
    from geosciml4china.semantics.confidence import (emit_columns, evaluate,
                                               fit_from_residual)

    def _conf_shadow(r):
        v = str(r["verdict"])
        # 顺序敏感：确认剔除与违反/普通裁定分账。
        if "空间位置错误" in v:
            return evaluate("adjudicated", adjudicated=True,
                            reasons=("确认空间位置错误；原生保留，产品剔除",))
        if "违反" in v or r["dq_issue"]:
            return evaluate("verified", fit=0.0,  # 硬违反直落冲突册
                            reasons=("违反" if "违反" in v else "数据质量门",))
        if ("裁定" in v and "待裁定" not in v and "未裁定" not in v):
            return evaluate("adjudicated", adjudicated=True,
                            reasons=("裁定宿主规则",))
        if (r.get("graphic_status") == "resolved"
                and r.get("semantic_source") == "subgraph_geometry"):
            # 图形几何是独立根证据；有宿主时才构成跨根互证。形态与码义/
            # 宿主的张力保留为反例开放，不包装成无条件高置信。
            indep = "single" if r["probe_method"] == "无宿主" else "multi_root"
            return evaluate(
                "verified", indep, 1.0,
                counterexample_open=bool(r.get("graphic_tension")),
                reasons=(f"SUBGRAPH({r.get('graphic_ref')}:{r.get('graphic_form')})",
                         "图形几何直判" + ("×HOST(宿主数据)" if indep == "multi_root" else "")),
                fit_note=f"sha256={r.get('graphic_fingerprint') or ''}")
        pending_confidence = _pending_attitude_confidence(r)
        if pending_confidence is not None:
            return pending_confidence
        if r["probe_method"] == "无宿主":
            return evaluate("code_read", "single", evaluated=False,
                            reasons=("无宿主（无假设可评）",))
        cat = _CAT.get(str(r["sem_type"]), str(r["sem_type"]))
        fam_allow = (set() if is_linear_attitude_form(r.get("graphic_form")) else
                     allowed_attitude_categories(
                         r["host_layer"], r["host_era"], r["host_code"], _unit_mix))
        fam_suspect = bool(fam_allow) and cat not in fam_allow
        # 根假设类（F2 审计修正 2026-09-28）：仅计真证据源——
        # REGISTRY=码义注册表（用户裁定语义=核验先验，独立于图面）
        # HOST=宿主包含/nearest（图面面元数据）；防守性检查（数据质量门/
        # 族允许集）是约束门——通过≠互证，不计 I 类。
        if r["probe_method"] == "nearest" and r["host_dist_m"] is not None:
            f = fit_from_residual(float(r["host_dist_m"]), NEAR_MAX)
            fnote = f"res={r['host_dist_m']} tol={NEAR_MAX}（名米实度，同单位）"
        else:
            f, fnote = 1.0, ""
        return evaluate("verified", "multi_root", f,
                        counterexample_open=fam_suspect,
                        reasons=(f"probe={r['probe_method']}",
                                 "REGISTRY(码义注册)×HOST(宿主数据)"),
                        fit_note=fnote)

    for r in rows:
        r["confidence"] = _conf(r)
        emit_columns(r, _conf_shadow(r), shadow=True)

    # 图形通道沉寂闸（ATTSRC-3 哨兵）：库在线而全部点 not_symbol——
    # symbol_no/point_type 接线断裂的显性报警（原静默死亡）
    if ("style" not in _ABLATE and graphics.subgraph_available and rows
            and all(str(r.get("graphic_status")) == "not_symbol" for r in rows)):
        print("   ⚠ 图形通道沉寂：Subgraph.lib 在线但全部点 not_symbol——"
              "检查 symbol_no/point_type 接线")
        anom.append(dict(idx="—", gzbbga="—", host="—", host_layer="—",
                         host_era="—", rule="图形通道沉寂",
                         reason="Subgraph.lib 在线但全部点 not_symbol——"
                                "检查 symbol_no/point_type 接线"))
    # 解析器事件引流（ANOM-9）：身份不符/符号核验失败/注册语义张力 →
    # 异常册，不再只留 evidence 列
    for _ev in getattr(graphics, "events", []):
        anom.append(dict(
            idx="—", gzbbga="—", host="—", host_layer="—", host_era="—",
            rule=str(_ev.get("rule") or "图形库证据异常"),
            reason=f"{_ev.get('ref', '')} {_ev.get('detail', '')}".strip()))

    out_p = outdir / "_attitude_calibration.csv"
    pd.DataFrame(rows).to_csv(out_p, index=False, encoding="utf-8-sig")
    anom_p = None
    if anom:
        anom_p = outdir / "_attitude_anomalies.csv"
        pd.DataFrame(anom).to_csv(anom_p, index=False, encoding="utf-8-sig")
    print(f"产状标定: {len(rows)} 点 → {out_p.name}；"
          f"违反登记 {len(anom)} 条 → {anom_p.name if anom_p else '无'}")
    if anom:
        for a in anom:
            print(f"  FAIL 点{a['idx']} {a['gzbbga']} 宿主={a['host']}"
                  f"({a['host_layer']}/{a['host_era']}) {a['rule']}")
    from collections import Counter
    graphic_stats = dict(Counter(str(r.get("graphic_status")) for r in rows))
    print(f"   产状图形证据: {graphic_stats}")
    return {"rows": len(rows), "anomalies": len(anom), "out_dir": str(outdir),
            "graphic": graphic_stats}


def main() -> int:
    ap = argparse.ArgumentParser(prog="g4c calibrate-attitudes")
    ap.add_argument("--sheet", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--slib", default=None,
                    help="匹配本幅的 SLIB 目录；缺省读 G4C_SLIB/PYMAPGIS_SLIB 或图幅配置")
    args = ap.parse_args()
    graphics = GraphicSemanticResolver(args.slib) if args.slib else None
    calibrate_attitudes(args.sheet, args.out, graphics=graphics)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
