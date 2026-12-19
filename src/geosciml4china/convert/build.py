"""Build one sheet's GeoSciML outputs (GML + Lite views + pending list).

CLI: g4c build --sheet kurgan [--only gml|lite|pending] [--sample N]
（驱动移植自 build_geosciml.py，2026-09-28 入包）
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from ..sheets import list_sheets
from ..semantics.attitude_orientation import structure_kind_for_form
from . import config, ids, mapping, model, sources
from . import units as unit_mod
from .emit import document, features
from .model import (
    AttitudeRec,
    ContactRec,
    FaultAuxPlane,
    FaultRec,
    MappedFeatureRec,
)


def assemble_units() -> Dict[str, model.UnitRec]:
    return unit_mod.build_units()


_CONF_RANK = {"adjudicated": 6, "verified": 5, "memoir": 4, "memoir_multi": 4,
              "inferred": 3, "generic": 2, "generic_rules": 2}


def younger_by_disjoint_age(left: model.UnitRec, right: model.UnitRec) -> str:
    """Return left/right only for valid, completely disjoint age intervals."""
    intervals = []
    for unit in (left, right):
        event = unit.event
        pair = event.numeric_pair
        if pair is None and event.older_ma is not None and event.younger_ma is not None:
            pair = (event.older_ma, event.younger_ma)
        if pair is None:
            return ""
        older, younger = float(pair[0]), float(pair[1])
        if not math.isfinite(older) or not math.isfinite(younger) \
                or not older > younger >= 0:
            return ""
        intervals.append((older, younger))
    (left_old, left_young), (right_old, right_young) = intervals
    if left_old < right_young:
        return "left"
    if right_old < left_young:
        return "right"
    return ""  # overlapping age ranges cannot supply direction


def _product_metadata(cb, family: str, record) -> dict:
    if record is None or not cb:
        return {}
    return ((cb.get("decision_products") or {}).get(family) or {}).get(
        str(int(record.feature_id))) or {}


def _provenance_note(meta: dict) -> str:
    if not meta:
        return ""
    parts = [
        f"product_basis={meta.get('product_basis', '')}",
        f"evidence_status={meta.get('evidence_status', meta.get('status', ''))}",
        f"codebook_sample_n={int(meta.get('codebook_sample_n') or 0)}",
        f"inheritance_conflict={str(bool(meta.get('inheritance_conflict'))).lower()}",
        f"decision_hash={str(meta.get('decision_hash') or '')[:16]}",
    ]
    if meta.get("inheritance_conflict_reason"):
        parts.append(f"conflict_reason={meta['inheritance_conflict_reason']}")
    return "；".join(parts)


def _provenance_fields(meta: dict) -> dict:
    return {
        "product_basis": str(meta.get("product_basis") or ""),
        "evidence_status": str(meta.get("evidence_status") or meta.get("status") or ""),
        "codebook_sample_n": int(meta.get("codebook_sample_n") or 0),
        "inheritance_conflict": bool(meta.get("inheritance_conflict")),
        "inheritance_conflict_reason": str(meta.get("inheritance_conflict_reason") or ""),
        "decision_hash": str(meta.get("decision_hash") or ""),
    }


def assemble_unit_relations(units: Dict[str, model.UnitRec]) -> int:
    """Assemble directed unit relations, resolving mixed sides by real topology.

    young_side remains primary.  A mixed textual side is resolved only from
    exact polygon-shared sublines plus strict-interior probe agreement.  When
    young_side is absent, only completely disjoint age intervals may supply
    direction.  Decisive contact graphics use the shared codebook result;
    other segments fall back to L1 GZBD_eff rather than the original code.
    """
    import re

    r2n = unit_mod.raw_to_norm_map()
    boundary_gdf = sources.read_theme("boundaries")
    eff_by_idx = {}
    for _, row in boundary_gdf.iterrows():
        idx = int(row["_src_id"])
        eff_by_idx[idx] = (_clean_optional_str(row.get("GZBD_eff"))
                           or _clean_optional_str(row.get("GZBD")) or "")
    # A25 与 Contact 共享同一 DecisionStore 快照作证据/状态核验；实际产品
    # 语义统一从最终 codebook 的哈希链接投影取得。旧项目无决策库时才使用
    # 既有 sidecar 兼容路径，禁止在同一产品中混用两个语义纪元。
    from .decisions import load_store
    from . import codebook as _cb_mod
    _cb = _cb_mod.load()
    _decision_store = load_store(config.SHEET_ROOT, config.SHEET_KEY)
    product_semantic_by_idx = {}
    if _decision_store is not None:
        for _, row in boundary_gdf.iterrows():
            src_idx = int(row["_src_id"])
            record = _decision_store.require("GZBD", src_idx)
            semantic = _cb_mod.semantic_from_decision(_cb, record)
            if semantic is not None:
                product_semantic_by_idx[src_idx] = semantic
    else:
        _relation_graphics = _graphic_sidecar(
            [config.SHEET_ROOT / "_gzbd_semantic_interpretation.csv",
             config.SHEET_ROOT / f"calibration/gzbd/{config.SHEET_KEY}/_gzbd_semantic_interpretation.csv"],
            boundary_gdf, "GZBD", label="A25界线图形证据")
        for idx, row in boundary_gdf.iterrows():
            src_idx = int(row["_src_id"])
            graphic = _relation_graphics.get(src_idx)
            if graphic is None or not graphic.candidates:
                continue
            code = eff_by_idx.get(src_idx, "")
            code_sem = _cb_mod.sem_of(_cb, "GZBD", code) if _cb is not None else ""
            product_semantic_by_idx[src_idx] = _cb_mod.sem_with_graphic(
                _cb, "GZBD", code, graphic=graphic,
                fallback=_clean_optional_str(row.get("sem_label")) or "",
                feature_human_semantic=_contact_feature_human(row, code_sem))

    def norm_of(v: str) -> Optional[str]:
        code = re.sub(r"（.*?）|\(.*?\)", "", v or "").strip()
        return r2n.get(code)

    def units_in(v: str) -> set:
        return {norm for raw, norm in r2n.items() if raw and raw in str(v)}

    topology = None
    topology_evidence = []
    direction_evidence = []

    def resolve_side(idx: int, raw: str, side: str):
        """Return (semantic, detail), preserving unresolved mixed sides."""
        nonlocal topology
        candidates = units_in(raw)
        if not candidates:
            return None, f"seg{idx}/{side}：无候选单元"
        if topology is None:
            from .contact_topology import MetricUnitTopology
            topology = MetricUnitTopology(sources.read_theme("polygons"), r2n)
        result = topology.resolve(boundary_gdf.geometry.iloc[idx], side, candidates)
        evidence = {"idx": idx, "side": side, "semantic": result.semantic,
                    "status": result.status, "exact_length_m": result.exact_length_m,
                    "exact_coverage": result.exact_coverage,
                    "probe_support": result.probe_support,
                    "probe_total": result.probe_total, "match_type": result.match_type,
                    "max_gap_m": result.max_gap_m, "median_gap_m": result.median_gap_m,
                    "tolerance_m": result.tolerance_m, "detail": result.detail}
        topology_evidence.append(evidence)
        return (result.semantic or None), result.detail

    best: Dict[tuple, dict] = {}
    unresolved_topology = 0
    for row in sources.read_calibration_report():
        idx = int(row["idx"])
        ln, rn = norm_of(row["left"]), norm_of(row["right"])
        topology_segments = set()
        if not ln or not rn:
            if not ln:
                ln, detail = resolve_side(idx, row["left"], "left")
                if ln:
                    topology_segments.add(idx)
            if not rn:
                rn, detail = resolve_side(idx, row["right"], "right")
                if rn:
                    topology_segments.add(idx)
            if not ln or not rn:
                unresolved_topology += 1
        if not ln or not rn or ln == rn:
            continue
        direction_source = "young_side"
        if row["young_side"] == "left":
            yn, on = ln, rn
        elif row["young_side"] == "right":
            yn, on = rn, ln
        else:
            if not topology_segments:
                continue  # 年龄补缺只服务本轮已消歧的混合侧，不扩张到普通段
            if ln not in units or rn not in units:
                continue
            younger = younger_by_disjoint_age(units[ln], units[rn])
            if not younger:
                continue
            yn, on = (ln, rn) if younger == "left" else (rn, ln)
            direction_source = "numeric_age_disjoint"
            direction_evidence.append({
                "idx": idx, "left_unit": ln, "right_unit": rn,
                "resolved_young_side": younger,
                "source": direction_source,
                "left_age_Ma": str(units[ln].event.numeric_pair or
                                   (units[ln].event.older_ma, units[ln].event.younger_ma)),
                "right_age_Ma": str(units[rn].event.numeric_pair or
                                    (units[rn].event.older_ma, units[rn].event.younger_ma)),
                "review_required": True,
            })
        if yn not in units or on not in units:
            continue
        key = (yn, on)
        if idx in product_semantic_by_idx:
            semantic_for_note = product_semantic_by_idx[idx]
            term = mapping.contacttype_by_semantics(semantic_for_note)
        else:
            semantic_for_note = ""
            code = eff_by_idx.get(idx, row["gzbd"].strip())
            code = code[:-2] if code.endswith(".0") else code
            term = mapping.gzbd_row(code.zfill(2)).get("term")
        if not term:
            continue
        semantic_for_note = (semantic_for_note or str(row.get("sem_label") or
                             row.get("标定语义") or term))
        rank = (1 if row["verdict"] == "标定通过" else 0,
                _CONF_RANK.get(row["rule_conf"], 0))
        if key not in best:
            best[key] = {"term": term, "rank": rank, "n": 1,
                         "verdict": row["verdict"], "conf": row["rule_conf"],
                         "sems": {semantic_for_note},
                         "topology_segments": set(topology_segments),
                         "direction_sources": {direction_source}}
        else:
            b = best[key]
            b["n"] += 1
            b["sems"].add(semantic_for_note)
            b["topology_segments"].update(topology_segments)
            b["direction_sources"].add(direction_source)
            if rank > b["rank"]:
                b.update(term=term, rank=rank, verdict=row["verdict"],
                         conf=row["rule_conf"])
    if topology_evidence:
        evidence_path = config.SHEET_ROOT / f"_relation_topology_{config.SHEET_KEY}.csv"
        pd.DataFrame(topology_evidence).to_csv(
            evidence_path, index=False, encoding="utf-8-sig")
        print(f"   混合侧面元拓扑消歧证据: {len(topology_evidence)} 段次 → {evidence_path.name}")
    if direction_evidence:
        direction_path = config.SHEET_ROOT / f"_relation_direction_{config.SHEET_KEY}.csv"
        pd.DataFrame(direction_evidence).to_csv(
            direction_path, index=False, encoding="utf-8-sig")
        print(f"   不重叠年龄区间补方向: {len(direction_evidence)} 段次（待核）→ {direction_path.name}")
    if unresolved_topology:
        print(f"   混合侧仍存疑: {unresolved_topology} 段次（不发射，不猜单元）")
    n_rel = 0
    for (yn, on), b in sorted(best.items()):
        note = (f"{b['n']} 段佐证（{'、'.join(sorted(b['sems']))}），"
                f"verdict={b['verdict']}（conf={b['conf'] or '码面'}）；"
                f"source=年轻单元、target=较老单元（young_side 图面证据）")
        if b["topology_segments"]:
            note += "；混合侧由真实面元共享子线+严格内部探针消歧"
        if "numeric_age_disjoint" in b["direction_sources"]:
            note += "；部分方向由不重叠地层年龄区间补充（待核）"
        units[yn].relations.append({"target_norm": on, "term": b["term"],
                                    "note": note})
        n_rel += 1
    return n_rel


def assemble_polygon_mfs(
    units: Dict[str, model.UnitRec], sample: Optional[int] = None
) -> List[MappedFeatureRec]:
    gdf = sources.read_theme("polygons")
    raw2norm = unit_mod.raw_to_norm_map()
    dist = gdf["_src_file"].value_counts().to_dict()
    if config.EXPECTED_POLYGON_DIST is not None:  # None=首接基线免闸（实测后回填注册）
        assert dist == config.EXPECTED_POLYGON_DIST, f"polygons composition drift: {dist}"
    else:
        print(f"  面分布首接实测（未注册闸）: {dist}")
    out: List[MappedFeatureRec] = []
    _gc_defects: List[dict] = []
    # 语义 id（2026-10-02 裁定）：mf.{norm}.{ord}——图元 FEATUREID 不入产品
    poly_ids = ids.polygon_mf_ids(gdf, raw2norm)
    ids.assert_no_norm_collisions(raw2norm.values())
    for i, (_, row) in enumerate(gdf.iterrows()):
        if sample is not None and i >= sample:
            break
        raw = row["QDUECC_eff"]
        # 空码行剔除（2026-10-05 td 全新项目案：原始 WP 无代号面元
        # （row 42，微小残余面）——无单元可归，如实剔除不发射 MF；
        # 与 boundaries 的 excluded 同语义，登记备查不入 GML）
        if not str(raw or "").strip():
            continue
        norm = raw2norm.get(raw)
        if norm is None:
            raise KeyError(f"QDUECC_eff {raw!r} not in color units (row {row['_src_id']})")
        unit = units[norm]
        geom = row.geometry
        if geom is not None and geom.geom_type == "GeometryCollection":
            # 面元悬挂弧缺陷（2026-10-09 新疆115：K46C002004/K46C003003/
            # L46C003001/L46C004001 各 1 例，面+悬挂线粘连成 GeometryCollection）
            # ——取面元部分出站，非面元成员剔除登记（面元缺陷修复闭环：
            # 不改源数据，登记交裁定）
            _polys = [g for g in geom.geoms
                      if g.geom_type in ("Polygon", "MultiPolygon")]
            _dropped = [g.geom_type for g in geom.geoms
                        if g.geom_type not in ("Polygon", "MultiPolygon")]
            _gc_defects.append({
                "src_id": str(row["_src_id"]), "src_file": str(row["_src_file"]),
                "unit": str(raw), "dropped_members": "/".join(_dropped)})
            if not _polys:
                continue
            from shapely.ops import unary_union as _uu
            geom = _uu(_polys) if len(_polys) > 1 else _polys[0]
        out.append(
            MappedFeatureRec(
                feature_id=poly_ids[i],
                specification_uri=unit.uri,
                specification_title=unit.name,
                geometry=geom.__geo_interface__,
                map_code=str(raw),
                src_file=str(row["_src_file"]),
            )
        )
    if _gc_defects:
        pd.DataFrame(_gc_defects).to_csv(
            config.SHEET_ROOT / f"_polygon_geomcollection_defect_{config.SHEET_KEY}.csv",
            index=False, encoding="utf-8-sig")
        print(f"   面元 GeometryCollection 缺陷 {len(_gc_defects)} 例（取面元"
              f"部分，悬挂成员剔除登记）→ "
              f"_polygon_geomcollection_defect_{config.SHEET_KEY}.csv")
    return out


def _clean_optional_str(v):
    """NaN/空串 → None（B2 修复 2026-09-28：NaN 真值曾使回退链失效）。"""
    if v is None:
        return None
    try:
        if v != v:  # NaN
            return None
    except (TypeError, ValueError):
        pass
    s = str(v).strip()
    return s or None


def _graphic_sidecar(csv_paths, gdf, key_col: str, *, csv_key_col=None,
                     id_column: str = "idx", label: str = "图形证据"):
    """标定 CSV ↔ L1 主题的图形证据 sidecar 装载（连接完整性闸）。

    接线纪律（2026-11 图形集成审计 F3/F8 + verify M2 定版）：
      · CSV 全部缺席 → 通道静默关闭（标定未跑非缺陷，正典零行为保持）；
      · CSV 在场但缺 graphic_status 列（pre-integration 陈旧件）→ 打印
        显式降级横幅并整通道关闭，绝不静默返空（陈旧件与"无证据"可区分）；
      · 键列（归一化 GZBBGA/GZBD/GZEEB）同 idx 不符 → RuntimeError
        （标定 CSV 与 L1 接线漂移即炸，与 sources.py「表在而空」闸同口径）；
      · 覆盖不对称 → 打印横幅列出失配 idx 后按交集消费：CSV 含 L1 外
        idx（陈旧标定方向）丢弃不挂；L1 含 CSV 外 _src_id（合法剔除，
        如 gzbd==10 报告行缺席解释 CSV 之类）照常无证据通过——行数全等
        不作要求。
    """
    from ..calibrate.codebook import _norm_code
    from ..calibrate.graphics import read_graphic_evidence

    if isinstance(csv_paths, (str, Path)):
        csv_paths = [csv_paths]
    path = next((Path(p) for p in csv_paths
                 if p is not None and Path(p).exists()), None)
    if path is None:
        return {}
    df = pd.read_csv(path, dtype=str)
    if id_column not in df.columns or "graphic_status" not in df.columns:
        print(f"  ⚠ {label}通道降级：{path.name} 为 pre-integration 陈旧件"
              f"（缺 graphic_status 列）——图形证据通道关闭，"
              f"语义按 codebook/L1 出站（重跑 calibrate 恢复图形证据）")
        return {}
    evidence = read_graphic_evidence(path, id_column=id_column)
    if not evidence:
        return {}
    # ---- 键/行对账（_src_id=0 基行号契约的 build 侧闸） ----
    ck = csv_key_col or key_col
    key_src: Dict[int, str] = {}
    if ck in df.columns:
        for _, r in df.iterrows():
            try:
                key_src[int(float(r[id_column]))] = _norm_code(r.get(ck) or "")
            except (TypeError, ValueError):
                continue
    key_l1: Dict[int, str] = {}
    for _, r in gdf.iterrows():
        try:
            key_l1[int(r["_src_id"])] = _norm_code(r.get(key_col) or "")
        except (TypeError, ValueError):
            continue
    mismatched = sorted(
        i for i in evidence
        if key_src.get(i) and key_l1.get(i) and key_src[i] != key_l1[i])
    if mismatched:
        raise RuntimeError(
            f"{label}连接完整性闸：{path.name} 与 L1 键列 {key_col} 在 "
            f"idx={mismatched[:8]}{'…' if len(mismatched) > 8 else ''} 不符"
            f"（标定 CSV 与 L1 主题接线漂移——重跑标定+materialize 再 build）")
    extra = sorted(i for i in evidence if i not in key_l1)
    for i in extra:
        evidence.pop(i, None)
    missing = sorted(i for i in key_l1 if i not in evidence)
    if extra or missing:
        print(f"  ⚠ {label}覆盖不对称（{path.name}）：L1 外 CSV 行 "
              f"{len(extra)} 已丢弃、CSV 外 L1 行 {len(missing)} 无证据通过"
              f"（如合法剔除/行序差异——按交集消费，行数全等不作要求）")
    return evidence


# B1 修复登记（2026-09-28 用户裁定）：制图误差（剔除）行不发射
_EXCLUDED_CONTACTS: List[int] = []
# 冰雪区/水体界线是覆盖或非地质接触域；DecisionRecord 保留，Contact 不发射。
_NONGEOLOGIC_CONTACTS: List[int] = []
_CODEBOOK_EXCLUSIONS: List[dict] = []


def _contact_feature_human(row, code_sem: str) -> str:
    """Return an earlier feature-level contact ruling for validation only.

    The ruling never outranks decisive contact graphics.  A generic code label
    is not a specific contact semantics: the codebook's meaning of the earlier
    effective code supplies the self-support label while the original generic
    L1 label remains provenance.  Shared by conversion, A25 and C6 mirror.
    """
    verdict = _clean_optional_str(row.get("verdict")) or ""
    if verdict != "用户裁定改码":
        return ""
    raw = _clean_optional_str(row.get("sem_label")) or ""
    if raw == "实测地质界线" and code_sem:
        return str(code_sem)
    return raw


def _record_codebook_exclusion(cb, record, semantic: str, reason: str) -> None:
    meta = _product_metadata(cb, "GZBD", record)
    _CODEBOOK_EXCLUSIONS.append({
        "feature_id": int(record.feature_id),
        "native_code": record.native_code,
        "semantic": semantic,
        "reason": reason,
        "product_basis": meta.get("product_basis", ""),
        "evidence_status": meta.get("evidence_status", record.status),
        "inheritance_conflict": bool(meta.get("inheritance_conflict")),
        "inheritance_conflict_reason": meta.get("inheritance_conflict_reason", ""),
        "decision_hash": record.decision_hash,
    })


def assemble_contacts(sample: Optional[int] = None) -> List[ContactRec]:
    from . import codebook as _cb_mod
    _cb = _cb_mod.load()          # codebook（在场时=转换语义基础）
    gdf = sources.read_theme("boundaries")
    # 界线图形证据 sidecar（2026-11 审计 F1 界线域修复）：graphic_* 证据列
    # 由 gzbd 写入 _gzbd_semantic_interpretation.csv（_gzbd_calibration_
    # report.csv 为 verdicts 表、无图形列——材料化 materialize.py 属冻结
    # 依赖不内化 graphic_* 列，故由 build 侧车重读，与产状域同构）；
    # 键列 GZBD原码↔L1 GZBD 归一化对账，陈旧/漂移按 _graphic_sidecar 闸
    from .decisions import load_store
    _decision_store = load_store(config.SHEET_ROOT, config.SHEET_KEY)
    if _decision_store is None:
        _g_ev = _graphic_sidecar(
            [config.SHEET_ROOT / "_gzbd_semantic_interpretation.csv",
             config.CALIBRATION_CSV],
            gdf, "GZBD", csv_key_col="GZBD原码", label="界线图形证据")
    else:
        _g_ev = {}
    # 语义 id（2026-10-02 裁定）：c.{GZBD_eff}.{类内序}——图元 _src_id 不入产品
    c_ids = ids.contact_ids(gdf)
    out: List[ContactRec] = []
    for _, row in gdf.iterrows():
        code = row["GZBD_eff"]
        row_map = mapping.gzbd_row(code)
        status = row_map.get("status")
        if status == "skip_nongeologic":
            _skip_record = (_decision_store.require("GZBD", int(row["_src_id"]))
                            if _decision_store is not None else None)
            if _skip_record is None:
                continue
            _skip_base = re.sub(
                r"（.*?）", "",
                _cb_mod.semantic_from_decision(_cb, _skip_record)).strip()
            if _skip_base in ("断层接触",) or _skip_base.startswith("冰雪区界线"):
                _record_codebook_exclusion(
                    _cb, _skip_record, _skip_base,
                    "codebook_fault_duplicate" if _skip_base == "断层接触"
                    else "codebook_nongeologic_ice")
                continue
            # Native 14/81 cannot erase a different, earned segment semantic.
            # Keep resolved geological contacts and explicit unknowns; only a
            # confirmed ice boundary or fault duplicate is skipped above.
            row_map = {"term": None, "status": "pending",
                       "ref": "segment_semantic_overrides_nongeologic_code"}
        if status == "skip_fault":
            _skip_record = (_decision_store.require("GZBD", int(row["_src_id"]))
                            if _decision_store is not None else None)
            if _skip_record is None:
                continue
            _skip_base = re.sub(
                r"（.*?）", "",
                _cb_mod.semantic_from_decision(_cb, _skip_record)).strip()
            if _skip_base in ("断层接触",) or _skip_base.startswith("冰雪区界线"):
                _record_codebook_exclusion(
                    _cb, _skip_record, _skip_base,
                    "codebook_fault_duplicate" if _skip_base == "断层接触"
                    else "codebook_nongeologic_ice")
                continue
            # Native 10 alone cannot prove a fault duplicate.  Explicit unknowns
            # and segments that earned another geological contact semantic must
            # both survive; otherwise a human intrusive-contact ruling vanishes.
            if _skip_record.status == "unresolved" and not _skip_record.semantic:
                row_map = {"term": None, "status": "pending",
                           "ref": "unresolved_native_fault_code"}
            else:
                row_map = {"term": None, "status": "pending",
                           "ref": "segment_semantic_overrides_fault_code"}
        # B1：判别系统剔除裁决必须被执行——剔除=非地质接触，不发射
        if str(row.get("status") or "normal") == "excluded":
            _EXCLUDED_CONTACTS.append(int(row["_src_id"]))
            continue
        # 未标定行剔除（2026-10-05 td 全新项目案：零长度界线（GZBD=02，
        # 6 段）经 gzbd 探针「total<1e-10 跳过」不上探针/不上解释表——
        # verdict/sem_label 皆空。零长度界线无地质语义可标定，
        # 如实剔除不发射；登记备查（与 excluded 同语义：判别系统结论）
        _vd = _clean_optional_str(row.get("verdict"))
        _sl = _clean_optional_str(row.get("sem_label"))
        # Codebook-first contract: a valid native geometry with a frozen
        # unresolved projection must survive as unknown.  Blank L1 labels cannot
        # veto that projection.  Legacy no-store projects and the established
        # zero-length exclusion retain the old filter behaviour.
        if _vd is None:
            _EXCLUDED_CONTACTS.append(int(row["_src_id"]))
            continue
        if _sl is None:
            _g0 = row.get("geometry")
            if (_decision_store is None or _g0 is None or _g0.is_empty
                    or float(_g0.length) <= 0.0):
                _EXCLUDED_CONTACTS.append(int(row["_src_id"]))
                continue
        if sample is not None and len(out) >= sample:
            break
        decided = status == "decided" and row_map.get("term")
        # contactType 语义驱动（2026-10-04 用户裁定「GZBD 同样需要标定」）：
        # 图幅级映射文件在场时码查表优先（正典 pending/decided 契约）；
        # 否则段级终态语义 sem_label → CGI 词（整合接触→conformable 等），
        # 未覆盖标签回退码查表——jwss 24 案（码表 disconformable × 段级
        # 整合接触 MLE 精化）的语义一致性修复。
        # codebook 语义基础（2026-10-06/07 裁定）：codebook 在场时接触语义
        # 一律以 codebook 为准——「转换按 codebook 完成、GeoSciML 完全脱离
        # MapGIS 编码系统」。冲突段同样继承码级语义（176 案裁定：176 继承
        # 整合接触）；冲突信息留接口一影子列与置信度文件（记录职能），
        # 段级原标签经 calibration_sem_label 溯源；ContactRec.sem_label 则承载
        # 统一权威梯解析后的产品语义，确保 GML/Lite/渲染不再分裂。
        _gnote = ""
        _g = _g_ev.get(int(row["_src_id"]))
        _sl_l1 = _clean_optional_str(row["sem_label"])
        _sl_eff = _sl_l1
        # 早先逐段人工改码仅作自支持核验和矛盾标识，不能覆盖当前决定性
        # 视觉结果。普通通过/待裁定也不得冒充独立视觉证据。
        _code_sem = (_cb_mod.sem_of(
            _cb, "GZBD", row.get("GZBD_eff") or row.get("GZBD"))
            if _cb is not None else "")
        _feature_human = _contact_feature_human(row, _code_sem)
        _sheet_contact_mapping = mapping.sheet_mapping_exists()
        _decision_record = (_decision_store.require("GZBD", int(row["_src_id"]))
                            if _decision_store is not None else None)
        if _decision_record is not None:
            _sl_eff = _cb_mod.semantic_from_decision(_cb, _decision_record)
            _ct0 = mapping.contacttype_by_semantics(_sl_eff)
            if _ct0:
                decided = True
                row_map = dict(row_map, term=_ct0)
            else:
                _description_base = re.sub(r"（.*?）", "", _sl_eff).strip()
                _code_ct = mapping.contacttype_by_semantics(_code_sem)
                if (_description_base.startswith("冰雪区界线")
                        and not _decision_record.graphic_semantic
                        and not _decision_record.candidates
                        and not _decision_record.review_required and _code_ct):
                    # Ice cover is a description/context axis, not a replacement
                    # for contact type.  With no segment-level graphic counter-
                    # evidence, conversion may use the frozen sheet codebook's
                    # type while retaining the ice description and DecisionRecord.
                    decided = True
                    row_map = dict(row_map, term=_code_ct)
                    _gnote = (f"冰雪覆盖描述保留；contactType 由冻结 codebook "
                              f"{_decision_record.native_code}→{_code_sem} 提供；"
                              "无段级视觉反证，不改写段级描述")
                elif not (_sl_eff == _sl_l1 and decided and row_map.get("term")):
                    # An unchanged descriptive label may coexist with the native
                    # code's already-decided CGI type (e.g. an ice-covered reach of
                    # an unconformity).  A newly resolved but unmapped semantic must
                    # still become nil rather than silently keeping a stale type.
                    decided = False
                    row_map = dict(row_map, term=None, ref="unresolved_decision_record")
        elif not _sheet_contact_mapping:
            # 结构规则语义豁免（2026-10-15 岩相接触案）：岩相接触=两侧同单元/
            # 同组段间的段级挣得语义（verified）——优先于 codebook 码级
            # MLE（43 码级=岩性过渡渐变界线，会把它盖成 igneous_phase_contact）；
            # 与 gzbd L2/L3 豁免同构。decisive 图形证据与豁免段相左时仅
            # 登记张力注记，不覆盖豁免语义（人工裁定规则居图形证据之上）
            if _sl_eff != "岩相接触":
                # 接触域（2026-11-20最新裁定）：decisive 图形证据标定
                # codebook并主判；早先人工和自支持仅核验、发现和标识矛盾。
                _sl_eff = _cb_mod.sem_with_graphic(
                    _cb, "GZBD", row.get("GZBD_eff") or row.get("GZBD"),
                    graphic=_g, fallback=_sl_eff,
                    feature_human_semantic=_feature_human)
            _ct0 = mapping.contacttype_by_semantics(_sl_eff)
            if _ct0:
                decided = True
                row_map = dict(row_map, term=_ct0)
            elif _sl_eff != _sl_l1:
                # 解析后的语义已改变，却没有对应 CGI 词时，不得保留原码的
                # contactType；显式进入 pending，防止 GML 类型与标签相互矛盾。
                decided = False
                row_map = dict(row_map, term=None, ref="unmapped_semantic")
        else:
            # 图幅词表是正典段级裁定支路，不能因“统一”而让统计码级语义
            # 把既有段级标签整批覆盖；但 codebook 人工裁定与 decisive
            # 视觉证据不得再被 sheet_mapping_exists() 整体旁路。二者仍
            # 经同一个 semantic_with_graphic 解析，仅关闭统计码义覆盖。
            if _sl_eff != "岩相接触":
                _sl_eff = _cb_mod.sem_with_graphic(
                    _cb, "GZBD", row.get("GZBD_eff") or row.get("GZBD"),
                    graphic=_g, fallback=_sl_eff,
                    resolve_code_semantic=True,
                    feature_human_semantic=_feature_human)
            # 图幅 pending 是人工保留状态，不因视觉直判自动转 decided；
            # decided 段的产品语义改变时，CGI 类型必须同步改变或显式 pending。
            if _sl_eff != _sl_l1 and row_map.get("status") != "pending":
                _ct0 = mapping.contacttype_by_semantics(_sl_eff)
                if _ct0:
                    decided = True
                    row_map = dict(row_map, term=_ct0)
                else:
                    decided = False
                    row_map = dict(row_map, term=None, ref="unmapped_semantic")
        # 候选闭包内无合法落义时必须是显式拒绝标签，不能把原生码当作
        # 地质语义。GML/Lite/C6/A28共用该标签；contactType仍保持unknown。
        if _g is not None and _g.candidates and not _sl_eff:
            _sl_eff = "未解析（候选证据不足）"
            decided = False
            row_map = dict(row_map, term=None, ref="unresolved_visual_candidates")
        _domain_base = re.sub(r"（.*?）", "", _sl_eff).strip()
        if (not decided and (_domain_base == "水体边界"
                             or _domain_base.startswith("冰雪区界线"))):
            # Native 00 ice/water boundaries otherwise become resolved-but-nil
            # Contacts.  They are not geological Contacts: preserve the frozen
            # decision and visual candidates, but keep them out of the Contact
            # product; native 81 is skipped by the code-level mapping.
            _NONGEOLOGIC_CONTACTS.append(int(row["_src_id"]))
            continue
        # 图形证据张力溯源注记（全域，含图幅映射正典支路；登记不改码）：
        # decisive 图形语义与出站语义相左即注记——图幅级映射文件为
        # tier-1 裁定工件，码查表优先序不动
        if _decision_record is not None and (
                _decision_record.relation == "tension"
                or _decision_record.review_required):
            _gnote = (f"DecisionRecord sha256={_decision_record.decision_hash[:16]}；"
                      f"relation={_decision_record.relation}；"
                      f"review_required={_decision_record.review_required}")
        elif _g is not None and _g.decisive and _sl_eff \
                and (_g.semantic != _sl_eff
                     or (_code_sem and _code_sem != _sl_eff)):
            _gnote = (f"图形库证据：{_g.ref} {_g.form}→{_g.semantic}"
                      f"（sha256={_g.fingerprint[:12]}）；与码义/段级语义存在张力"
                      f"（登记不改码，详见界线冲突册）")
        _cid = c_ids[int(row["_src_id"])]
        _pmeta = _product_metadata(_cb, "GZBD", _decision_record)
        _pnote = _provenance_note(_pmeta)
        if _pnote:
            _gnote = (_gnote + "；" if _gnote else "") + _pnote
        out.append(
            ContactRec(
                src_id=int(row["_src_id"]),
                code=code,
                ord=int(_cid.split(".")[1]),
                sem_label=_sl_eff,
                verdict=_clean_optional_str(row["verdict"]),
                        younger_side=(
                    row.get("younger_side")
                    if isinstance(row.get("younger_side"), str)
                    else None
                ),
                geometry=row.geometry.__geo_interface__,
                decided=bool(decided),
                contacttype_term=row_map.get("term") if decided else None,
                contacttype_label=row_map.get("term", "") if decided else "",
                observation_term=row_map.get("obs") if decided else None,
                pending_ref=row_map.get("ref"),
                note=_gnote,
                calibration_sem_label=_sl_l1,
                **_provenance_fields(_pmeta),
            )
        )
    return out


def assemble_faults(sample: Optional[int] = None) -> List[FaultRec]:
    from . import codebook as _cb_mod
    _cb = _cb_mod.load()          # codebook（在场时=转换语义基础）
    gdf = sources.read_theme("faults")
    # 断层图形证据 sidecar（2026-11 审计断层域 F2 修复）：materialize.py
    # 属冻结依赖不内化 graphic_* 列，故由 build 按 _src_id 重读
    # _gzeeb_calibration_<key>.csv 图形列（与产状域同构）；键列
    # GZEEB↔GZEEB 归一化对账，陈旧/漂移按 _graphic_sidecar 闸
    from .decisions import load_store
    _decision_store = load_store(config.SHEET_ROOT, config.SHEET_KEY)
    if _decision_store is None:
        _g_ev = _graphic_sidecar(
            config.SHEET_ROOT / f"_gzeeb_calibration_{config.SHEET_KEY}.csv",
            gdf, "GZEEB", label="断层图形证据")
    else:
        _g_ev = {}
    aux_gdf = sources.read_theme("fault_aux", optional=True)
    assoc = sources.read_aux_assoc()
    pairs, pair_conflicts = sources.read_aux_pairs()   # 共享 b 隔离待裁定（09-26）
    triplets = sources.read_aux_triplets()             # 六类模式标签（09-26 定版）
    conflict_details = sources.read_fault_conflict_details()
    conflict_statuses = {key: detail["status"] for key, detail in conflict_details.items()}
    conflict_entities = set(conflict_statuses)  # 段级活动矛盾（待裁+已确认）
    # 独立韧性t-b-t证据轴：只增加deformationStyle说明，不改faultType或movementSense。
    tbt_by_seg = {}
    _tbt_path = config.SHEET_ROOT / f"_fault_tbt_{config.SHEET_KEY}.csv"
    if _tbt_path.exists():
        for _, _tr in pd.read_csv(_tbt_path, dtype=str).fillna("").iterrows():
            for _sg in str(_tr.get("host_seg_indices") or "").split("/"):
                if _sg.strip():
                    tbt_by_seg.setdefault(int(_sg), []).append(str(_tr["tbt_id"]))
    # 语义 id（2026-10-02 裁定）：sds.{fault_id}.{段序} / fp.{fault_id}.{沿弧序}
    seg_ord_of = ids.fault_seg_ordinals(gdf)
    _auxchain_csv = config.SHEET_ROOT / f"fault_aux_{config.SHEET_KEY}.csv"
    _auxchain_df = pd.read_csv(_auxchain_csv, dtype=str) \
        if _auxchain_csv.exists() else None
    mp_of = ids.measure_point_ids(aux_gdf, _auxchain_df, gdf)

    # 1894 arrows grouped by seg_idx: azimuth=dip_az;
    # dip=配对注释(1:1 合规) -> GZECE>0（含配对待裁定隔离回落） -> None
    planes_by_seg: Dict[int, List[FaultAuxPlane]] = {}
    aux_geom: Dict[int, Any] = {}  # aux_idx → b 点几何（垂足计算源，原始点位不入产品）
    for _, row in aux_gdf.iterrows():
        if row.get("kind") != "symbol" or int(row.get("sub_no") or 0) != 1894:
            continue
        # 异常册/剔除点不成平面（英吉沙 status=anomaly；库尔干 confirmed_error 已无 sub_no）
        if str(row.get("status") or "normal") not in ("normal", ""):
            continue
        seg = row.get("seg_idx")
        if seg is None:
            continue
        seg = int(seg)
        az = row.get("dip_az")
        if az is None:
            continue
        aux_idx = int(row["_src_id"])
        aux_geom[aux_idx] = row.geometry
        dip, dip_hi, dip_raw, dip_kind = None, None, "", ""
        dip_src = ""
        _nid = None
        if aux_idx in pair_conflicts:
            pass  # 注释配对争议隔离：回落段 GZECE（在下方实体循环内回填）
        elif aux_idx in pairs and pairs[aux_idx]["dip"] is not None:
            _nid = pairs[aux_idx].get("note_idx")
            # 语义化来源（2026-10-02 裁定）：注释① 而非 MapGIS 注释号
            dip = pairs[aux_idx]["dip"]
            dip_hi = pairs[aux_idx].get("dip_hi")
            dip_raw = pairs[aux_idx].get("dip_raw", "")
            dip_kind = pairs[aux_idx].get("dip_kind", "")
            dip_src = "注释①" if _nid is not None else "配对注释"
        elif aux_idx in assoc and assoc[aux_idx]["dip"] is not None:
            dip = assoc[aux_idx]["dip"]
            dip_hi = assoc[aux_idx].get("dip_hi")
            dip_raw = assoc[aux_idx].get("dip_raw", "")
            dip_kind = assoc[aux_idx].get("dip_kind", "")
            dip_src = "配对注释"
        if dip_hi is not None and (
                dip is None or not (0.0 <= float(dip) <= float(dip_hi) <= 90.0)):
            raise ValueError(f"Invalid fault dip range for aux{aux_idx}: {dip}–{dip_hi}")
        # 六类模式标签+movement_sense（2026-10-02 用户裁定：a 依附于 b，
        # 与注释共同构成 b 的断层产状测量地质语义——a 不构成实体，
        # 其语义经三联体 verdict 折叠入 b 的 mode，成员号随注记出站）
        tri = triplets.get(aux_idx)
        a_ids = ""
        if tri:
            mode = f"{tri['form']}·{tri['verdict']}"
            a_ids = tri.get("a1281", "")
            # 三态显式判别（2026-09-29 修）：存疑（点近线侧别不可判等）
            # 不得落入 reverse——原 `"正" in verdict else reverse` 缺陷
            if "正断层" in tri["verdict"]:
                msense = "normal"
            elif "逆断层" in tri["verdict"]:
                msense = "reverse"
            else:
                msense = "no_movement_sense"
        elif aux_idx in pair_conflicts:
            mode = "倾向-倾角产状点（无运动指示）"
            msense = "no_movement_sense"
        elif aux_idx in pairs or (aux_idx in assoc and assoc[aux_idx]["dip"] is not None):
            mode = "倾向-倾角产状点（无运动指示）"
            msense = "no_movement_sense"
        else:
            mode = "倾向产状点（仅倾向，无倾角无运动指示）"
            msense = "no_movement_sense"
        _mp = mp_of.get(aux_idx, {})
        planes_by_seg.setdefault(seg, []).append(
            FaultAuxPlane(azimuth=float(az) % 360.0,  # 单位圆规范化
                          # （2026-10-17 测试集 J46C001002 石棉矿案：箭头
                          # 派生方位角恰为 360.0 → A09/A24 越界 [360.0×2]）
                          dip=dip, aux_idx=aux_idx,
                          dip_hi=dip_hi, dip_raw=dip_raw, dip_kind=dip_kind,
                          mode=mode, dip_source=dip_src, movement_sense=msense,
                          a_ids=a_ids,
                          mp_id=_mp.get("mp_id", f"fp.{aux_idx}"),
                          mp_label=_mp.get("label", f"b{aux_idx}"),
                          a_label=ids.a_designation(a_ids),
                          note_label=("注释①" if _nid is not None else "")))

    # 走滑钩旋向：转换与DecisionStore共用同一个唯一性聚合器，禁止按CSV行序
    # 后写覆盖。点层和098线层的所有左右行证据一起归集；混合/未知均留空。
    from ..calibrate.decisions import strike_slip_sense_evidence
    _native_slip = strike_slip_sense_evidence(config.SHEET_ROOT, config.SHEET_KEY)
    slip_by_seg: Dict[int, str] = {
        seg: {"左行": "sinistral", "右行": "dextral"}.get(sense, "")
        for seg, (sense, _refs) in _native_slip.items()
    }
    slip_refs_by_seg = {seg: refs for seg, (_sense, refs) in _native_slip.items()}
    slip_unresolved = {seg for seg, (sense, refs) in _native_slip.items()
                       if not sense and refs}
    if slip_unresolved:
        print(f"  ⚠ 走滑钩旋向未形成唯一左右行结论: {len(slip_unresolved)} 段——留空交裁定")
    slip_span_by_seg: Dict[int, str] = {}
    _hpath = config.SHEET_ROOT / f"_fault_hooks_{config.SHEET_KEY}.csv"
    if _hpath.exists():
        _hdf = pd.read_csv(_hpath, dtype=str)
        for _, _hr in _hdf.iterrows():
            _segs = [int(x) for x in str(_hr.get("segs") or "").split(",")
                     if x.strip()]
            _span = (f"（滑移区段 {float(_hr['foot_arc1_m'])/1000:.1f}–"
                     f"{float(_hr['foot_arc2_m'])/1000:.1f}km）")
            for _sg in _segs:
                slip_span_by_seg[_sg] = _span

    out: List[FaultRec] = []
    for i, (_, row) in enumerate(gdf.iterrows()):
        if sample is not None and i >= sample:
            break
        seg_idx = int(row["_src_id"])
        code = row["gzeeb_eff"]
        row_map = mapping.gzeeb_row(code)
        obs = row_map.get("obs") or mapping.evidence_observation(row["evidence_class"])
        # movementSense（2026-10-14 用户裁定「以钩约定为准，GZELD 码
        # 不可信」）：钩通道（点层钩对+线层走滑指示线）为唯一权威源；
        # GZELD 回退通道撤销（原 P1-1 契约审计通道）——GZELD 码不再
        # 产出 movementSense，仅留属性记录
        # faultType消费最终codebook中的逐段冻结投影；DecisionRecord用于
        # 核验projection的码值、语义和decision_hash，并保留证据/状态。
        # 码级经验分布不回填段级视觉或unknown。旧项目缺库时才走兼容sidecar。
        # 级别与性质分轴，图形线宽级别随产品注记/Lite出站。
        # code_prior/拟合码义 > L1 段级回退——经 semantic_with_graphic
        # 单一实现；无人工裁定码的 decisive 图形证据可超越 MLE 码义，
        # 相左即出 GML 张力注记（含指纹，登记不改码）
        _g = _g_ev.get(seg_idx)
        _code_sem = (_cb_mod.sem_of(_cb, "GZEEB", code)
                     if _cb is not None else "")
        _sheet_fault_mapping = mapping.sheet_mapping_exists()
        _decision_record = (_decision_store.require("GZEEB", seg_idx)
                            if _decision_store is not None else None)
        _slip = slip_by_seg.get(seg_idx, "")
        # 显式人工否定冲突存在时，独立旋向轴也失败关闭；普通review、人工逆断层
        # 或合法斜滑本身不构成否定，不能抹掉唯一且合法的钩证据。
        _slip_negated = bool(
            _decision_record is not None
            and "explicit_feature_negation" in _decision_record.conflict_refs
            and _slip)
        if _slip_negated:
            _slip = ""
        if _decision_record is not None:
            _ft_src = _cb_mod.semantic_from_decision(_cb, _decision_record)
        else:
            _ft_src = _cb_mod.sem_with_graphic(
                _cb, "GZEEB", code, graphic=_g, fallback=row["structural_type"],
                resolve_code_semantic=not _sheet_fault_mapping)
        # 与 Contact 同构：图幅词表支路保留既有段级标签和 pending，但
        # 不再丢弃 codebook 人工裁定/decisive 视觉证据。结构标签与 CGI
        # faultType 必须共同消费同一解析结果。
        _structural_out = _ft_src
        _visual_level = (_decision_record.visual_level if _decision_record is not None
                         else (_g.visual_level if _g is not None else ""))
        _attribute_level = (_decision_record.attribute_level
                            if _decision_record is not None else "")
        _level_relation = (_decision_record.level_relation
                           if _decision_record is not None else "")
        if _sheet_fault_mapping and row_map.get("status") == "pending":
            _ft_term = None
        elif _sheet_fault_mapping and _ft_src == row["structural_type"]:
            _ft_term = row_map.get("term")
        else:
            _ft_term = mapping.faulttype_by_semantics(_ft_src)
        # 图形张力注记缓存——notes 列表在产状平面循环处才初始化
        _gnote_fault = (
            f"DecisionRecord sha256={_decision_record.decision_hash[:16]}；"
            f"relation={_decision_record.relation}；保留核验/冲突记录"
            if _decision_record is not None
            and (_decision_record.relation == "tension"
                 or _decision_record.review_required)
            else (f"图形库证据：{_g.ref} {_g.form}→{_g.semantic}"
                  f"（sha256={_g.fingerprint[:12]}）；与码义/段级语义存在张力"
                  f"（登记不改码，详见断层冲突册）"
                  if _g is not None and _g.decisive and (
                      _g.semantic != _structural_out
                      or (_code_sem and _code_sem != _ft_src)) else ""))
        planes = planes_by_seg.get(seg_idx, [])
        # 2026-09-29 用户对齐裁定：断层产状测量点=实测产状——缺失倾角注释点
        # 时倾角留空，不从所属断层继承（GZECE 回落废止）。GZECE 仅存于段级
        # 属性（FaultRec.gzece 记录值）供核验参考，不再注入测量点倾角。
        gzece = float(row["GZECE"]) if row.get("GZECE") not in (None, "") else 0.0
        filled: List[FaultAuxPlane] = []
        notes: List[str] = []
        if _gnote_fault:
            notes.append(_gnote_fault)
        if seg_idx in slip_unresolved:
            _refs = "；".join(slip_refs_by_seg.get(seg_idx, ()))
            notes.append(f"走滑钩旋向证据未形成唯一左右行结论，movementSense留空（{_refs}）")
        if _slip_negated:
            notes.append("存在显式人工否定冲突；钩旋向原生证据保留，movementSense不发射")
        if _visual_level:
            _level_note = f"断层级别：图形线宽={_visual_level}"
            if _attribute_level:
                _level_note += f"；GZEEE属性={_attribute_level}；relation={_level_relation}"
            notes.append(_level_note)
        seg_geom = row.geometry  # 段线几何（垂足锚定源）
        for plane in planes:
            dip, dip_hi, src = plane.dip, plane.dip_hi, plane.dip_source
            if plane.aux_idx in pair_conflicts:
                src = "配对待裁定"  # 注释争议隔离：倾角留空（候选入 note）
            # 测量点位=b 到所属段的垂足（09-27 用户裁定保留；b 原始点位不入产品）
            foot = None
            bg = aux_geom.get(plane.aux_idx)
            if bg is not None and seg_geom is not None and not seg_geom.is_empty:
                foot_pt = seg_geom.interpolate(seg_geom.project(bg))
                foot = foot_pt.__geo_interface__
            note = f"产状点 {plane.mp_label}：{plane.mode}"
            if plane.a_label:
                note += f"（{plane.a_label}）"
            note += f"；倾向 {plane.azimuth:g}°"
            if dip is not None and dip_hi is not None:
                note += f"∠{dip:g}–{dip_hi:g}°（{plane.note_label or src}；原生{plane.dip_raw}）"
            elif dip is not None:
                note += f"∠{dip:g}°（{plane.note_label or src}）"
            else:
                note += "（仅倾向）"
            if plane.aux_idx in pair_conflicts:
                cands = "、".join(
                    f"{candidate[0]}={candidate[1]:g}"
                    + (f"–{candidate[2]:g}" if len(candidate) > 2
                       and candidate[2] is not None else "") + "°"
                    for candidate in pair_conflicts[plane.aux_idx])
                _fid = mp_of.get(plane.aux_idx, {}).get("fault_id",
                                                        str(row["fault_id"]))
                _ord = mp_of.get(plane.aux_idx, {}).get("ord", 0)
                note += (f"；注释配对二义（候选 {cands}）交人工裁定"
                         f"（P-PAIR-{_fid}-{_ord}）")
            notes.append(note)
            filled.append(FaultAuxPlane(azimuth=plane.azimuth, dip=dip,
                                        dip_hi=dip_hi, dip_raw=plane.dip_raw,
                                        dip_kind=plane.dip_kind,
                                        aux_idx=plane.aux_idx, mode=plane.mode,
                                        dip_source=src,
                                        movement_sense=plane.movement_sense,
                                        a_ids=plane.a_ids,
                                        mp_id=plane.mp_id,
                                        mp_label=plane.mp_label,
                                        a_label=plane.a_label,
                                        note_label=plane.note_label,
                                        foot=foot))
        # 编图矛盾横幅（登记册驱动，不改码）
        if (str(row["fault_id"]), int(row["_src_id"])) in conflict_entities:
            _conflict_status = conflict_statuses.get(
                (str(row["fault_id"]), int(row["_src_id"])))
            _detail = conflict_details.get(
                (str(row["fault_id"]), int(row["_src_id"])), {})
            _reason = (_detail.get("evidence") or _detail.get("issue")
                       or "断层语义与原生证据存在张力")
            if _conflict_status == "confirmed_cartographic_contradiction":
                notes.append(f"【编图矛盾登记】{_reason}；"
                             "经专家核实为真实地质图编图矛盾；保留原码、反证与横幅")
            else:
                notes.append(f"【编图矛盾登记】{_reason}；"
                             "已登记交人工裁定、不改码")
        # B3（2026-09-28 用户裁定）：违反（待裁定）行如实标记——与矛盾横幅
        # 同构的 verdict 声明（登记不改码）
        _fv = _clean_optional_str(row.get("verdict"))
        if _fv and ("违反" in _fv or "待裁定" in _fv):
            notes.append(f"标定 verdict：{_fv}（已登记交人工裁定、不改码）")
        # 活动性层描述出站（2026-09-28 处置 A）：37 码经词表 description_append
        # 承载（与 31 同构）；非 37 的活动/活动候选行在此追加（登记不改码）；
        # 第四系界线重合证据注记（活动性强先验）随 checks 出站
        _act = _clean_optional_str(row.get("activity"))
        if _act and "候选" in _act:
            notes.append(f"活动性：{_act}（登记不改码）")
        elif _act and _act != "未评" and code != "37":
            notes.append("活动性：活动断层")
        _ch = _clean_optional_str(row.get("checks"))
        if _ch:
            for _tok in _ch.split("；"):
                if ("第四系界线重合" in _tok or "活动性佐证" in _tok
                        or "Q-地层边界重合" in _tok):
                    # 2026-10-02 活动断层审计：补面元拓扑通道证据串出站
                    notes.append(_tok)
        if seg_idx in tbt_by_seg:
            notes.append(f"deformationStyle=ductile（t-b-t："
                         f"{'/'.join(tbt_by_seg[seg_idx])}；独立轴，不改变faultType）")
        _pmeta = _product_metadata(_cb, "GZEEB", _decision_record)
        _pnote = _provenance_note(_pmeta)
        if _pnote:
            notes.append(_pnote)
        out.append(
            FaultRec(
                feature_id=(f"{row['fault_id']}.{seg_ord_of[int(row['_src_id'])][1]}"
                            if int(row["_src_id"]) in seg_ord_of
                            else row["FEATUREID"]),
                fault_id=row["fault_id"],
                fault_name=_clean_optional_str(row.get("fault_name")),
                gzeeb_eff=code,
                structural_type=_structural_out,
                evidence_class=row["evidence_class"],
                visual_level=_visual_level,
                attribute_level=_attribute_level,
                level_relation=_level_relation,
                faulttype_term=_ft_term,
                faulttype_label=_ft_term or "",
                observation_term=obs,
                observation_label=(obs or "").replace("_", " "),
                description_append=row_map.get("description_append", ""),
                gzehg=row.get("GZEHG") or "",
                gzece=gzece,
                attitude_note="；".join(notes),
                slip_sense=_slip,
                slip_span=slip_span_by_seg.get(seg_idx, ""),
                deformation_style=("ductile" if seg_idx in tbt_by_seg else ""),
                tbt_ids="/".join(tbt_by_seg.get(seg_idx, [])),
                planes=filled,
                geometry=row.geometry.__geo_interface__,
                **_provenance_fields(_pmeta),
            )
        )
    return out


def assemble_attitudes(
    units: Dict[str, model.UnitRec], sample: Optional[int] = None
) -> List[AttitudeRec]:
    from . import codebook as _cb_mod
    from ..calibrate.codebook import _norm_code
    _cb = _cb_mod.load()          # codebook（在场时=转换语义基础）
    gdf = sources.read_theme("attitude")
    # 产状图形证据 sidecar（2026-11 审计 F3/F8 + verify M2 修复）：
    # materialize.py 属冻结依赖不内化 graphic_* 列，由 build 按 _src_id
    # 重读 _attitude_calibration.csv；键列归一化对账、pre-integration
    # 陈旧件显式降级、覆盖不对称横幅——见 _graphic_sidecar
    from .decisions import load_store
    _decision_store = load_store(config.SHEET_ROOT, config.SHEET_KEY)
    if _decision_store is None:
        _graphic_by_src = _graphic_sidecar(
            config.SHEET_ROOT / "_attitude_calibration.csv", gdf, "GZBBGA",
            label="产状图形证据")
    else:
        _graphic_by_src = {}
    from ..calibrate.graphics import read_graphic_evidence
    _visual_by_src = read_graphic_evidence(config.SHEET_ROOT / "_attitude_calibration.csv")
    # 空/畸形测量点（2026-10-09 新疆115 K46C001004：313/613 点 GZBBGA/GZBBAC/
    # GZBBAD 全空、symbol_no=0 的图面占位符；L1 已落「数据质量门」待裁定）
    # ——无倾向测量不成 PlanarOrientation，不入产品（P-AUX-1700-1701 同例：
    # L1 异常点不入产品），登记 _attitude_no_measurement_<key>.csv 交裁定。
    # 2026-11 审计 F4 + verify 补遗修复：str(NaN)='nan' 逃逸原过滤器、
    # 非有限/畸形倾向值会产出 swe:value 'nan nan' 或 float() 未捕获崩溃——
    # 统一按 blank/malformed 登记（reason 列区分）并跳过发射
    _no_meas_rows: List[dict] = []
    _drop: List[bool] = []
    for _, _r in gdf.iterrows():
        _ac = _clean_optional_str(_r.get("GZBBAC")) or ""
        _reason = ""
        if _ac.lower() in ("", "nan", "none"):
            _reason = "blank"
        else:
            try:
                if not math.isfinite(float(_ac)):
                    _reason = "malformed"
            except (TypeError, ValueError):
                _reason = "malformed"
        if _reason:
            _d = {c: _r[c] for c in gdf.columns if c != gdf.geometry.name}
            _d["reason"] = _reason
            _d["emitted"] = 0
            _no_meas_rows.append(_d)
        _drop.append(bool(_reason))
    if any(_drop):
        gdf = gdf[[not b for b in _drop]]
    raw2norm = unit_mod.raw_to_norm_map()
    # 语义 id（2026-10-02 裁定）：fol.{host}.{宿主内序}
    fol_ids = ids.foliation_ids(gdf, raw2norm)
    out: List[AttitudeRec] = []
    for i, (_, row) in enumerate(gdf.iterrows()):
        if sample is not None and i >= sample:
            break
        # D4 制图误差剔除（2026-10-16 裁定）：materialize 登记册
        # status=excluded 行跳过不发射（源数据不改写；无 status 列的
        # 既有 L1 件 row.get 回落 normal → 零影响，逐字节一致保持）
        if str(row.get("status") or "normal") == "excluded":
            continue
        # 证据权威序：明确逐要素人工裁定（如 Pt1 时代规则）高于码级
        # codebook 编辑，其后才是码级注册/用户裁定、decisive Subgraph、
        # 静态/拟合先验和 L1 回退。“待裁定/未裁定”不是人工结论。
        _src_id = int(row["_src_id"])
        _graphic = _graphic_by_src.get(_src_id)
        _visual = _visual_by_src.get(_src_id)
        _av = _clean_optional_str(row.get("verdict"))
        _feature_human = (str(row["sem_type"])
                          if _av and "裁定" in _av
                          and "待裁定" not in _av and "未裁定" not in _av
                          else "")
        # 码值归一（2026-11 审计 F5 修复：float 化码列 '202001.0'
        # 曾使 codebook 键静默失配→图形证据越权；入口统一归一）
        _gzbbga = _norm_code(row["GZBBGA"])
        _code_sem = (_cb_mod.sem_of(_cb, "GZBBGA", _gzbbga)
                     if _cb is not None else "")
        _decision_record = (_decision_store.require("GZBBGA", _src_id)
                            if _decision_store is not None else None)
        if _decision_record is not None:
            sem = _cb_mod.semantic_from_decision(_cb, _decision_record)
        else:
            sem = _cb_mod.sem_with_graphic(
                _cb, "GZBBGA", _gzbbga, graphic=_graphic,
                fallback=row["sem_type"], feature_human_semantic=_feature_human)
        _structure_kind = structure_kind_for_form(
            (_graphic.form if _graphic is not None else
             (_visual.form if _visual is not None else "")))
        row_map = (mapping.foliation_row(sem)
                   if _structure_kind == "foliation" else {"term": None})
        if _structure_kind == "foliation" and not row_map.get("term") and sem == row["sem_type"]:
            # 只有语义未改变时才允许原码词表补缺。人工/视觉解析已给出
            # 新语义而未收录 CGI 词时，必须保留 pending，不能悄悄沿用
            # 原码 foliationType 造成“标签已改、规范类型未改”。
            row_map = mapping.foliation_row(_gzbbga)
        host_norm = raw2norm.get(row["host_code"]) if isinstance(row.get("host_code"), str) else None  # noqa: E501
        # B3（2026-09-28 用户裁定）：违反（待裁定）行如实标记
        note = (f"标定 verdict：{_av}（已登记交人工裁定、不改码）"
                if _av and ("违反" in _av or "待裁定" in _av) else "")
        if _graphic is not None and _graphic.decisive:
            _tension = ("图形库 ×" in _graphic.detail
                        or "× 用户裁定" in _graphic.detail)
            if _tension or (_code_sem and _code_sem != sem):
                _gnote = (f"图形库证据：{_graphic.ref} {_graphic.form}→"
                          f"{_graphic.semantic}（sha256={_graphic.fingerprint[:12]}）")
                if _tension:
                    _gnote += "；与码义/宿主先验存在张力，详见产状异常册"
                note = "；".join(x for x in (note, _gnote) if x)
        if _visual is not None and _visual.form:
            _vnote = (f"原生视觉形态={_visual.form}（{_visual.visual_status or _visual.status}；"
                      f"{_visual.visual_semantic or _visual.semantic or '候选未决'}；"
                      f"{_visual.ref}@{_visual.fingerprint[:12]}）")
            note = "；".join(x for x in (note, _vnote) if x)
        # 区间倾角（2026-10-09 新疆115 L45C003004 '2-3' 记法 5 点）：区间=
        # 测量本身——dip=下限，dip_hi=上限，emit 走 QuantityRange 双值；
        # 不改码不取中值
        _dip_raw = _clean_optional_str(row["GZBBAD"]) or ""
        # NaN 防空（2026-10-17 克克吐鲁克北案）：L1 空倾角经 None→NaN 后
        # str() 为 "nan"——按缺失处理（dip=None 缺省发射），否则 "nan"
        # 文本入 GML 且违 XSD
        if _dip_raw.lower() in ("nan", "none", ""):
            _dip_raw = ""
        _dip_m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*[-–]\s*(\d+(?:\.\d+)?)",
                              _dip_raw)
        _dip_lo = (_dip_m.group(1) if _dip_m else _dip_raw) or None
        dip: Optional[float] = None
        dip_hi: Optional[float] = None
        if _dip_lo is not None:
            try:
                dip = float(_dip_lo)
                if not math.isfinite(dip):
                    raise ValueError("non-finite dip")
            except (TypeError, ValueError):
                # 畸形非空倾角文本（'abc'/'30-'，2026-11 审计补遗）：置
                # dip=None 缺省发射并登记——不再是未捕获 ValueError 崩溃向量
                dip = None
                _d = {c: row[c] for c in gdf.columns if c != gdf.geometry.name}
                _d["reason"] = "malformed_dip"
                _d["emitted"] = 1
                _no_meas_rows.append(_d)
            else:
                if _dip_m is not None:
                    _hi = float(_dip_m.group(2))
                    if _hi >= dip:
                        dip_hi = _hi
                    else:
                        # 区间下上限倒置（'30-2'）：丢弃上限+登记，
                        # 不静默改写测量
                        _d = {c: row[c] for c in gdf.columns
                              if c != gdf.geometry.name}
                        _d["reason"] = "区间倾角下上限倒置"
                        _d["emitted"] = 1
                        _no_meas_rows.append(_d)
        if ((dip is not None and not (0.0 <= dip <= 90.0))
                or (dip_hi is not None and not (0.0 <= dip_hi <= 90.0))):
            # 单值与区间两端共用同一测量域；超域值不进入 GML 数值槽，
            # 记录本身保留并登记为倾角缺省，由人工裁定原始测量。
            _d = {c: row[c] for c in gdf.columns if c != gdf.geometry.name}
            _d["reason"] = "dip_out_of_range_[0,90]"
            _d["emitted"] = 1
            _no_meas_rows.append(_d)
            dip = None
            dip_hi = None
        out.append(
            AttitudeRec(
                src_id=int(row["_src_id"]),
                gzbbga=_gzbbga,
                sem_type=sem,
                azimuth=float(row["GZBBAC"]) % 360.0,  # 单位圆规范化
                # （360≡0；奥依亚依拉克 1 点 GZBBAC=360 首遇，A09 约定 [0,360)；
                # 库尔干/英吉沙无 360 值→恒等，逐字节一致保持；
                # NaN/畸形倾向已在上游测量门剔除——此处置有限值）
                dip=dip,                # 空/畸形倾角 →None 如实缺省
                dip_hi=dip_hi,          # 区间上限（倒置已弃+登记）
                foliation_term=row_map.get("term"),
                foliation_label=row_map.get("term", ""),
                overturned=(row_map.get("polarity") == "overturned"),
                host_norm=host_norm,
                host_name=units[host_norm].name if host_norm in units else None,
                note=note,
                visual_family=(_decision_record.visual_family
                               if _decision_record is not None else
                               (_visual.form if _visual is not None else "")),
                visual_status=((_visual.visual_status or _visual.status)
                               if _visual is not None else ""),
                visual_semantic=((_visual.visual_semantic or _visual.semantic)
                                 if _visual is not None else ""),
                graphic_ref=_visual.ref if _visual is not None else "",
                graphic_fingerprint=_visual.fingerprint if _visual is not None else "",
                graphic_eligibility=_visual.eligibility if _visual is not None else "",
                structure_kind=_structure_kind,
                ord=fol_ids[int(row["_src_id"])]["ord"],
                geometry=row.geometry.__geo_interface__,
            )
        )
    if _no_meas_rows:
        pd.DataFrame(_no_meas_rows).to_csv(
            config.SHEET_ROOT / f"_attitude_no_measurement_{config.SHEET_KEY}.csv",
            index=False, encoding="utf-8-sig")
        _n_skip = sum(1 for r in _no_meas_rows if not r["emitted"])
        _n_keep = len(_no_meas_rows) - _n_skip
        print(f"   空/畸形测量产状点 {_n_skip} 个不入产品"
              + (f"、{_n_keep} 个倾角缺省/修正发射" if _n_keep else "")
              + f"（L1 数据质量门），登记 "
                f"_attitude_no_measurement_{config.SHEET_KEY}.csv（reason 列）")
    return out


def assemble_specimens(units: Dict[str, model.UnitRec],
                       sample: Optional[int] = None) -> List[model.SpecimenRec]:
    """化石/泥火山产地标本（2026-09-28 转入，lite 第六视图 GeologicSpecimenView）。"""
    raw2norm = unit_mod.raw_to_norm_map()
    out: List[model.SpecimenRec] = []
    _frames = []
    for theme in ("fossil", "mudvolcano"):
        if (config.GEOJSON_L1 / f"{theme}.geojson").exists():
            _frames.append((theme, sources.read_theme(theme)))
    sp_ids = ids.specimen_ids(_frames, raw2norm)
    for theme, gdf in _frames:
        _skip_nocode = 0
        for i, (_, row) in enumerate(gdf.iterrows()):
            if sample is not None and i >= sample:
                break
            # 零码标本不入视图（2026-10-22 A27 案：symbol_no=0/空=码缺失，
            # 现存实例全为 verdict=违反（待裁定）·sem_type=未知——留 L1/审计
            # 层如实登记，产品视图不带无法符号化的记录）
            if not str(row.get("symbol_no") or "").strip() \
                    or str(row.get("symbol_no")).strip() in ("0", "0.0"):
                _skip_nocode += 1
                continue
            host_norm = raw2norm.get(row["host_code"]) \
                if isinstance(row.get("host_code"), str) else None
            v = _clean_optional_str(row.get("verdict"))
            note = (f"标定 verdict：{v}（已登记交人工裁定、不改码）"
                    if v and ("违反" in v or "待裁定" in v) else "")
            out.append(
                model.SpecimenRec(
                    src_id=int(row["_src_id"]),
                    kind=model.SPECIMEN_KINDS[theme],
                    sem_type=_clean_optional_str(row.get("sem_type")) or "未知",
                    sub_no=str(row.get("symbol_no") or ""),
                    height=str(row.get("height") or "2.0"),
                    angle=str(row.get("angle") or "0.0"),
                    verdict=v or "",
                    host_norm=host_norm,
                    host_name=(units[host_norm].name
                               if host_norm in units else None),
                    note=note,
                    ord=sp_ids[(theme, i)]["ord"],
                    geometry=row.geometry.__geo_interface__,
                )
            )
        if _skip_nocode:
            print(f"  ⚠ {theme}: {_skip_nocode} 条零码标本不入视图"
                  f"（违反/待裁定——留 L1/审计层，2026-10-22 A27 案）")
    return out


def assemble_folds(sample: Optional[int] = None) -> List[model.FoldRec]:
    from . import codebook as _cb_mod
    _cb = _cb_mod.load()
    gdf = sources.read_theme("fold", optional=True)
    out: List[model.FoldRec] = []
    for i, (_, row) in enumerate(gdf.iterrows()):
        if sample is not None and i >= sample:
            break
        if _cb is not None:
            from ..calibrate.folds import fold_geometry_closure
            semantic = _cb_mod.fold_semantic(
                _cb, row["GZCE"], row.get("CHFCAC"), name=row.get("GZCAB"),
                geometry_closure=fold_geometry_closure(row.geometry))
            profile_uri = mapping.fold_profile_by_semantic(semantic) or ""
            profile_term = profile_uri.rsplit("/", 1)[-1] if profile_uri else "pending"
        else:
            # Legacy no-codebook/no-DecisionStore compatibility only.
            semantic = ""
            _fp_row = mapping.load()["gzce_foldprofile"].get(row["GZCE"]) or {}
            profile_term = _fp_row.get("term", "pending")
            profile_uri = mapping.fold_profile(row["GZCE"])
        out.append(
            model.FoldRec(
                feature_id=str(i + 1),  # 语义 id（fold.N，2026-10-02 裁定）
                name=row["GZCAB"],
                gzce=row["GZCE"],
                profile_term=profile_term,
                geometry=row.geometry.__geo_interface__,
                semantic=semantic,
                profile_uri=profile_uri,
            )
        )
    return out


def _stale_inputs() -> list[str]:
    """时效守卫（2026-10-02 b1950 案）：装配输入（L1 主题件）不得旧于其
    标定源。违例=某标定域在 L1 物化后被单域重跑而 materialize 未跟进——
    GML 将与最新判别不一致（b1950：assoc=fault_aux 表 F061，GML 却发 F065）。
    09-28 正典件装配链教训的硬闸：build 入口拒绝陈旧 L1，点名缺失阶段，
    不再静默装配。"""
    from geosciml4china.semantics.profile import get_profile as _prof

    root, l1 = config.SHEET_ROOT, config.GEOJSON_L1
    pairs = [
        (root / f"fault_aux_{config.SHEET_KEY}.csv", l1 / "fault_aux.geojson", "auxchain"),
        (root / f"_fault_triplets_{config.SHEET_KEY}.csv", l1 / "fault_aux.geojson",
         "auxchain 三联体"),
        (root / f"_gzeeb_calibration_{config.SHEET_KEY}.csv", l1 / "faults.geojson",
         "gzeeb"),
        (root / "_attitude_calibration.csv", l1 / "attitude.geojson", "attitudes"),
        (root / f"_fossil_calibration_{config.SHEET_KEY}.csv", l1 / "fossil.geojson",
         "fossils"),
        (root / "_inferred_fault_calibration.csv", l1 / "faults.geojson",
         "inferred_faults"),
        # 泛化（2026-10-02 审计）：实体表名经剖面通道——原硬编码
        # 库尔干名致英吉沙/奥依亚依拉克/巴什库尔干 entities 时效闸被绕过
        (root / (_prof(config.SHEET_KEY).entities_csv or "fault_entities.csv"),
         l1 / "faults.geojson", "entities"),
    ]
    if config.CALIBRATION_CSV is not None:
        pairs.append((config.CALIBRATION_CSV, l1 / "boundaries.geojson", "gzbd"))
    stale = []
    for src, tgt, stage in pairs:
        if not src.exists() or not tgt.exists():
            continue
        if src.stat().st_mtime > tgt.stat().st_mtime + 2.0:
            stale.append(f"{stage}（{src.name} 新于 {tgt.name}）")
    # 反向时效闸：L0 重转后标定 CSV 未重跑时，_src_id/图形证据可能已
    # 错配。仅在两边都存在时判定；缺失文件由预检和 sidecar 闸负责。
    reverse_pairs = [
        (root / "geojson" / "L0" / "LDZOFBA016.WT.geojson",
         root / "_attitude_calibration.csv", "attitudes"),
        (root / "geojson" / "L0" / "LDZOFBA003.WL.geojson",
         root / f"_gzeeb_calibration_{config.SHEET_KEY}.csv", "gzeeb"),
        (root / "geojson" / "L0" / "LDZOFBA002.WL.geojson",
         root / "_gzbd_semantic_interpretation.csv", "gzbd"),
    ]
    for l0, calibration, stage in reverse_pairs:
        if l0.exists() and calibration.exists() \
                and l0.stat().st_mtime > calibration.stat().st_mtime + 2.0:
            stale.append(f"{stage}（{l0.name} 新于 {calibration.name}，"
                         "须重跑标定+materialize）")
    return stale


def build_gml(sample: Optional[int] = None) -> None:
    _EXCLUDED_CONTACTS.clear()
    _NONGEOLOGIC_CONTACTS.clear()
    _CODEBOOK_EXCLUSIONS.clear()
    units = assemble_units()
    n_rel = assemble_unit_relations(units)
    print(f"unit relations assembled: {n_rel}")
    features_out = []

    # 57 unit concept objects
    for norm in sorted(units):
        features_out.append(features.emit_geologic_unit(units[norm]))

    # 713 polygon MappedFeatures
    for mf in assemble_polygon_mfs(units, sample):
        features_out.append(features.emit_mapped_feature(mf))

    # 1317 contacts + their mapped features
    for c in assemble_contacts(sample):
        features_out.append(features.emit_contact(c))
        mf = MappedFeatureRec(
            feature_id=c.gml_id,
            specification_uri=c.uri,
            specification_title=c.sem_label,
            geometry=c.geometry,
            observation_term=c.observation_term,
        )
        features_out.append(features.emit_mapped_feature(mf))

    # 310 faults + mapped features（线 MF=迹线 + 点 MF=产状测量位置垂足，09-27 裁定）
    for f in assemble_faults(sample):
        features_out.append(features.emit_sds(f))
        mf = MappedFeatureRec(
            feature_id=f.feature_id,  # 语义 id（mf.F085.1，2026-10-02 裁定）
            specification_uri=f.uri,
            specification_title=f.fault_name or f.fault_id,
            geometry=f.geometry,
            observation_term=f.observation_term,
        )
        features_out.append(features.emit_mapped_feature(mf))
        for plane in f.planes:
            if plane.foot is None:
                continue
            dip_text = (f"{plane.dip:g}–{plane.dip_hi:g}"
                        if plane.dip is not None and plane.dip_hi is not None
                        else (f"{plane.dip:g}" if plane.dip is not None else ""))
            pmf = MappedFeatureRec(
                feature_id=plane.mp_id,
                specification_uri=f.uri,
                specification_title=f.fault_name or f.fault_id,
                geometry=plane.foot,
                observation_term=f.observation_term,
                description=(
                    f"断层产状测量点 {plane.mp_label} 位置（{plane.mode}"
                    + (f"，{plane.a_label}" if plane.a_label else "")
                    + (f"，∠{dip_text}°（{plane.note_label or plane.dip_source}）"
                       if dip_text and (plane.note_label or plane.dip_source) else "")
                    + "；到所属断层段垂足）"),
            )
            features_out.append(features.emit_mapped_feature(pmf))

    # Planar foliations and linear attitudes share measurement points, but use
    # distinct GeoSciML structure classes and orientation slots.
    for a in assemble_attitudes(units, sample):
        features_out.append(
            features.emit_lineation(a) if a.structure_kind == "lineation"
            else features.emit_foliation(a))
        mf = MappedFeatureRec(
            feature_id=a.gml_id,
            specification_uri=a.uri,
            specification_title=f"{a.sem_type}",
            geometry=a.geometry,
        )
        features_out.append(features.emit_mapped_feature(mf))

    # 4 folds + mapped features
    for f in assemble_folds(sample):
        # assemble_folds binds the codebook-derived URI; the code lookup remains
        # only for manually constructed legacy FoldRec objects.
        profile_uri = (f.profile_uri if f.profile_uri is not None
                       else mapping.fold_profile(f.gzce))
        features_out.append(features.emit_fold(f, profile_uri))
        mf = MappedFeatureRec(
            feature_id=f.gml_id,
            specification_uri=f.uri,
            specification_title=f.name,
            geometry=f.geometry,
        )
        features_out.append(features.emit_mapped_feature(mf))

    root = document.assemble(features_out)
    document.write(root, config.GML_OUT)
    print(f"GML written: {config.GML_OUT} ({len(features_out)} members)")
    exclusion_path = config.GML_OUT.parent / "codebook_product_exclusions.json"
    exclusion_path.write_text(json.dumps({
        "schema": "geosciml4china/codebook-product-exclusions/v1",
        "sheet": config.SHEET_KEY,
        "exclusions": _CODEBOOK_EXCLUSIONS,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if _EXCLUDED_CONTACTS:
        print(f"B1 剔除执行: 制图误差（剔除）界线未发射 {len(_EXCLUDED_CONTACTS)} 条 "
              f"（idx={sorted(_EXCLUDED_CONTACTS)}；仍登记于 gzbd_overrides）")
    if _NONGEOLOGIC_CONTACTS:
        print(f"非地质接触域: 冰雪/水体界线未发射 {len(_NONGEOLOGIC_CONTACTS)} 条 "
              f"（idx={sorted(_NONGEOLOGIC_CONTACTS)}；DecisionRecord 与视觉候选保留）")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", choices=["gml", "lite", "pending"], default=None)
    parser.add_argument("--sample", type=int, default=None)
    parser.add_argument("--allow-legacy-missing-decision-store", action="store_true",
                        help="显式允许无DecisionStore的旧项目兼容转换")
    parser.add_argument("--sheet", choices=[s.key for s in list_sheets()],
                        default="kurgan")
    args = parser.parse_args()

    config.init_sheet(args.sheet)  # 图幅参数集切换（一切装载之前）
    from .decisions import require_store
    try:
        snapshot = require_store(
            config.SHEET_ROOT, args.sheet,
            allow_legacy_missing=args.allow_legacy_missing_decision_store)
    except (FileNotFoundError, ValueError) as exc:
        print(f"!! DecisionStore/codebook 快照门中止：{exc}")
        return 2
    if snapshot is None:
        print("!! 显式旧项目兼容：DecisionStore整库缺席；仅在显式开关下继续，"
              "产品不得标记为当前标定快照")

    _stale = _stale_inputs()
    if _stale:
        print("!! 时效守卫中止：标定件新于 L1，装配将产出与最新判别不一致的 GML。")
        for _s in _stale:
            print("   -", _s)
        print("   请先按管线序重跑 materialize（必要时连同上游标定域）再 build。")
        return 2

    if args.only in (None, "gml"):
        build_gml(args.sample)
    if args.only in (None, "lite"):
        from .lite import geojson as lite_geojson

        lite_geojson.build_all(args.sample)
    if args.only in (None, "pending"):
        from . import pending as pending_mod

        pending_mod.write(config.PENDING_OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
