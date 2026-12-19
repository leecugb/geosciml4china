# -*- coding: utf-8 -*-
"""图幅 codebook（编码-地质语义映射表，2026-10-06 用户裁定）：

    「geosciml4china 完成编码-地质语义解析后，应以 json 格式输出映射表，
     并允许用户修改 json，后续转换 geosciml 应建立在这个 json 基础上。
     这个 json 文件就是 codebook」

**codebook_<key>.json 就是 codebook**——L2 码级语义的单一权威工件：
  · 生产：校准域产物（code_semantics_map/boundary_semantics_map/
    gzeld_semantics_map 三 CSV）+ 图幅注册表 + 包数据全局先验合并生成；
  · 用户修改：直接编辑 JSON（user_semantic/user_note 字段跨轮保留）；保留不等于获得产品
    效力——GZBD/GZEEB 的 registry/user_semantic 仅作核验，正式逐要素人工语义须走
    gzbd_overrides/fault_type_overrides 并重跑 prepare；GZBBGA/GZCE 按既定规则消费；
  · 消费：convert.build 以 codebook 为唯一语义基础；仅显式兼容开关允许无DecisionStore
    旧项目回退现行 L1 通道（向后兼容，PyPI/CI 极简环境不受影响）。

  接触/断层域（2026-11-21最新裁定）：段级视觉与自支持先形成DecisionRecord，
  再按semantic非空段经验MLE拟合codebook；注册表和早先人工仅核验。
  断层未知段不进入N(k,z)或其分母，码级多数类不得回填未知DecisionRecord；
  唯一合格码级语义只可作显式产品兜底，且兜底结果不得重新入样。

管线钩子：② 校准阶段末尾（终态物化后）重新生成并保留用户编辑。
CLI: g4c codebook --sheet K（重新生成 + 摘要）。
"""
from __future__ import annotations

import argparse
import datetime
from collections import Counter
from dataclasses import replace
from functools import lru_cache
import hashlib
import json
import re
from pathlib import Path

import pandas as pd

from ..data import data_path
from .. import temporal
from .fault_linestyles import inferred_linestyle_supported
from .registry import direction_policy
from ..sheets import get_sheet
from .graphics import GraphicEvidence
from .visual_semantics import (SemanticDecision, VisualSemantic,
                               first_fault_visual_semantic,
                               integrate_visual_semantics, product_semantic)
from .relations import semantic_relation

CODEBOOK_SCHEMA = "geosciml4china/codebook/v1"

# 族 → (CSV 映射表名, 码列名)
_FAMILIES = {
    "GZEEB": ("code_semantics_map_{key}.csv", "GZEEB"),
    "GZBD": ("boundary_semantics_map_{key}.csv", "GZBD"),
    "GZELD": ("gzeld_semantics_map_{key}.csv", "GZELD"),
}


def _load_attitude_entries(root: Path, key: str) -> dict:
    """GZBBGA/GZCE 族收录（codebook v1.1，2026-10-07 复审 F-1 修复）：

    GZBBGA 码义来源 = 标定 CSV 的 code_sem/code_source 列（先验拟合标定：
    registry 注册转录 / fitted 拟合提案 / pending 未拟合）——逐码聚合；
    GZCE 褶皱 = 词表码义标定域。
    用户编辑 user_semantic 经 attitudes/folds 标定域消费生效（编辑→
    prepare 回路，与 GZEEB 修改-再转化同构）。

    静态先验不冒充裁定（2026-11 权威序统一审计 F1/F2 修复）：产状 CSV 的
    code_source='registry' 唯一来源是 attitudes.py 内置静态表 _CODE_SEM
    （attitudes.py:65-67,126-127），GZCE 词表码义同理——均非图幅裁定
    注册表产物，入册一律改标 source='code_prior'：has_human_ruling 对其
    为 False（decisive 图形证据居先，与标定层 attitudes.py:311-327 同序），
    user_semantic 跨重建保留且在 semantic_of 居先（codebook 编辑→重跑
    接口二即生效，pipeline.py:11 契约恢复）。仅图幅级裁定工件
    （fault_semantics_<key>.json 等，见 _load_registry）可携带
    source='registry'。
    """
    out = {}
    p = root / "_attitude_calibration.csv"
    if p.exists():
        df = pd.read_csv(p, dtype=str)
        fam_d = {}
        for code, grp in df.groupby("GZBBGA"):
            # mode() 对全 NaN 组返回空 Series（2026-10-08 新疆115 泛化：
            # K43C004004 案——校准件在、某码语义全空）→ dropna 后兜底空串
            _mo_sem = (grp["code_sem"].dropna() if "code_sem" in df.columns
                       else grp["sem_type"].dropna())
            if "code_sem" not in df.columns:
                _mo_sem = grp["sem_type"].dropna().mode()
            sem = str(_mo_sem.iloc[0]) if len(_mo_sem) else ""
            src = str(grp["code_source"].iloc[0]) \
                if "code_source" in df.columns else "code_prior"
            if src == "registry":
                # 静态码义先验（_CODE_SEM）改标 code_prior——见模块 docstring
                src = "code_prior"
            # 码值归一统一（2026-11 审计 F5 修复：float 化码列 '202001.0'
            # 曾直传为键致 codebook 查找静默失配；原 '2' 前缀旁路撤销）
            fam_d[_norm_code(code)] = {
                "semantic": sem, "source": src,
                "segs": int(len(grp)), "confidence": "",
                "user_semantic": "", "user_note": "",
            }
        out["GZBBGA"] = fam_d
    p = root / f"_fold_calibration_{key}.csv"
    if p.exists():
        df = pd.read_csv(p, dtype=str)
        fam_d = {}
        for code, grp in df.groupby("GZCE"):
            # Human and fold-auxiliary feature products stay out of the code
            # prior population; same-code features must not be merged semantically.
            # Only the original code-prior population contributes to the
            # code-level distribution. Human and fold-auxiliary feature products
            # remain in fold_products and cannot redefine the whole native code.
            sources = grp["source"].fillna("") if "source" in df.columns \
                else pd.Series("", index=grp.index)
            prior = grp[sources.isin(("", "code_prior"))]
            _mo = prior["semantic"].dropna().mode() if "semantic" in df.columns \
                else pd.Series(dtype=str)
            sem = str(_mo.iloc[0]) if len(_mo) else ""
            # GZCE 词表码义=静态词表先验（folds.py 词表驱动域），同标
            # code_prior——不冒充图幅裁定注册表
            fam_d[_norm_code(code)] = {
                "semantic": sem, "source": "code_prior",
                "segs": int(len(grp)), "confidence": "",
                "feature_rulings": int((grp.get("source", pd.Series("", index=grp.index))
                                        == "human_ruling").sum()),
                "feature_auxiliary": int((grp.get("source", pd.Series("", index=grp.index))
                                          == "fold_auxiliary").sum()),
                "user_semantic": "", "user_note": "",
            }
        out["GZCE"] = fam_d
    return out


def _fold_products(root: Path, key: str) -> dict:
    """Materialize fold semantics by native feature id inside the codebook.

    This is deliberately separate from DecisionRecord.decision_products: folds
    currently have a calibration CSV rather than a DecisionStore domain. The
    conversion side still consumes only the codebook, never the CSV/registry.
    """
    p = root / f"_fold_calibration_{key}.csv"
    if not p.exists():
        return {}
    df = pd.read_csv(p, dtype=str)
    if "CHFCAC" not in df.columns:
        return {}  # legacy calibration CSV: use the declared code-level route
    products = {}
    for _, row in df.iterrows():
        feature_id = _norm_txt(row.get("CHFCAC"))
        if not feature_id:
            raise ValueError(f"Fold calibration feature id is blank in {p}")
        if feature_id in products:
            raise ValueError(f"Duplicate fold calibration feature id {feature_id} in {p}")
        products[feature_id] = {
            "native_code": _norm_code(row.get("GZCE")),
            "name": _norm_txt(row.get("name") if "name" in df.columns
                              else row.get("GZCAB")),
            "semantic": _clean_semantic_label(row.get("semantic")),
            "profile": _norm_txt(row.get("profile")) or "pending",
            "geometry_closure": _norm_txt(row.get("geometry_closure")),
            "geometry_role": _norm_txt(row.get("geometry_role")),
            "source": _norm_txt(row.get("source")) or "code_prior",
            "verdict": _norm_txt(row.get("verdict")),
            "note": _norm_txt(row.get("note")),
        }
    return products


def codebook_path(root: Path, key: str) -> Path:
    return Path(root) / f"codebook_{key}.json"


def _norm_code(c) -> str:
    """码值归一：strip + 尾部 '.0' 剥离 + zfill(2)。

    2026-11 审计 F5 + verify 补遗修复：pandas 读回码列遇任一 NaN 即
    float64 化，得 '202001.0'/'43.0'——剥离尾部 '.0' 使 _CODE_SEM/码簿/
    注册表键命中（folds.py:46、build.py:69 既有先例在入口统一）。
    """
    if c is None:
        return ""
    t = str(c).strip()
    if t.lower() in ("", "nan", "none"):
        return ""
    if t.endswith(".0") and t[:-2].lstrip("-").isdigit():
        t = t[:-2]
    return t.zfill(2)


def _norm_txt(v) -> str:
    """CSV 空单元（pandas NaN→'nan'）归一为空串。"""
    t = str(v or "").strip()
    return "" if t in ("nan", "None") else t


def _csv_authority_source(family: str, source: Any) -> str:
    """Normalise per-sheet registry provenance without elevating GZBD priors.

    gzeeb/gzeld CSV maps are generated from the sheet's user-verified
    fault_semantics/data registry and use the Chinese label ``注册表``.
    They must enter the codebook as ``registry`` just like the JSON bridge;
    otherwise decisive graphics could overturn a human code ruling.  GZBD is
    deliberately excluded: its registry fallback was abolished by the
    2026-10-11 ruling and its map sources are statistical/prior provenance.
    """
    text = str(source or "").strip()
    if family in ("GZEEB", "GZELD") and text in ("注册表", "图幅注册表", "registry"):
        return "registry"
    return text


def _load_csv_entries(root: Path, key: str) -> dict:
    """三 CSV 映射表 → {family: {code: entry}}（校准推导层）。"""
    out = {}
    for fam, (tmpl, code_col) in _FAMILIES.items():
        p = root / tmpl.format(key=key)
        if not p.exists():
            continue
        if p.stat().st_size == 0:
            out[fam] = {}
            continue
        try:
            df = pd.read_csv(p, dtype=str)
        except pd.errors.EmptyDataError:
            out[fam] = {}
            continue
        fam_d = {}
        for _, r in df.iterrows():
            code = _norm_code(r.get(code_col) or "")
            if not code.strip("0"):
                continue
            fam_d[code] = {
                "semantic": str(r.get("semantic") or "").strip(),
                "source": _csv_authority_source(
                    fam, str(r.get("source") or "校准推导").strip()),
                "segs": int(float(r.get("segs") or 0)),
                "confidence": str(r.get("confidence") or "").strip(),
                "user_semantic": _norm_txt(r.get("user_semantic")),
                "user_note": _norm_txt(r.get("user_note")),
            }
        out[fam] = fam_d
    return out


def _load_registry(root: Path, key: str) -> dict:
    """图幅注册表（fault_semantics_<key>.json）→ {family: {code: entry}}。

    注册表居最高权威（2026-10-04 裁定链：图幅注册表 > 用户编辑 > 全局
    先验 > 统计推导）；条目 source=registry。
    """
    p = root / f"fault_semantics_{key}.json"
    if not p.exists():
        return {}
    j = json.load(open(p, encoding="utf-8"))
    out = {}
    for fam, jkey in (("GZEEB", "gzeeb_semantics"),
                      ("GZBD", "gzbd_semantics"),
                      ("GZELD", "gzeld_semantics")):
        fam_d = {}
        for code, ent in (j.get(jkey) or {}).items():
            if fam == "GZEEB":
                try:
                    direction_policy(ent)
                except ValueError as exc:
                    raise ValueError(f"{p}: GZEEB={code}: {exc}") from exc
            sem = ent.get("semantic", ent) if isinstance(ent, dict) else str(ent)
            note = ent.get("verdict", "") if isinstance(ent, dict) else ""
            fam_d[_norm_code(code)] = {
                "semantic": str(sem).strip(), "source": "registry",
                "segs": 0, "confidence": "adjudicated",
                "user_semantic": "", "user_note": str(note)[:200],
                **({field: ent[field] for field in (
                    "segment_refinement_policy", "direction_semantics",
                    "mle_direction_inheritance_allowed", "code_level_inheritance_allowed",
                    "code_level_inheritance_note", "adjudicator", "date",
                    "native_value_preserved", "evidence")
                   if isinstance(ent, dict) and field in ent}),
            }
        if fam_d:
            out[fam] = fam_d
    return out


def _load_global_priors() -> dict:
    """包数据全局先验（GZELD 101-104；2026-10-04 裁定）。"""
    try:
        j = json.load(open(data_path("gzeld_codes.json"), encoding="utf-8"))
    except Exception:
        return {}
    fam_d = {}
    for code, ent in (j.get("gzeld_semantics") or {}).items():
        sem = ent.get("semantic", ent) if isinstance(ent, dict) else str(ent)
        fam_d[_norm_code(code)] = {
            "semantic": str(sem).strip(), "source": "global_prior",
            "segs": 0, "confidence": "", "user_semantic": "", "user_note": "",
        }
    return {"GZELD": fam_d} if fam_d else {}


def load_codebook(root: Path, key: str) -> dict | None:
    p = codebook_path(root, key)
    if not p.exists():
        return None
    return json.load(open(p, encoding="utf-8"))


def _mle_quality(resolved: bool, eligible_n: int, top_n: int):
    """Describe conditional resolved-sample frequency, not geological accuracy."""
    share = top_n / eligible_n if eligible_n else 0.0
    mixed = bool(resolved and share < 0.5)
    if not resolved:
        confidence = "未决（无有效已决样本或最高票并列）"
    elif mixed:
        confidence = (f"多义(已决{eligible_n}段·{share * 100:.0f}%，"
                      "最高票不足半数；不得视为稳定码义)")
    elif eligible_n >= 10:
        confidence = f"已决条件频率({eligible_n}段·{share * 100:.0f}%)"
    else:
        confidence = f"已决薄样本({eligible_n}段·{share * 100:.0f}%；已决样本<10)"
    return confidence, round(share, 6), mixed


_MLE_ALLOWED_SOURCES = {
    "GZBD": frozenset({"self_support", "visual_semantics", "human_ruling"}),
    "GZEEB": frozenset({"self_support", "visual_semantics", "human_ruling"}),
}


def _eligible_mle_records(items, domain: str):
    """Shared fail-closed MLE membership for native-code populations."""
    allowed = _MLE_ALLOWED_SOURCES[domain]
    return [
        r for r in items
        if _clean_semantic_label(r.semantic)
        and not (domain == "GZEEB"
                 and _clean_semantic_label(r.semantic) == "断层泛称")
        and r.status == "resolved"
        and not r.review_required
        and not r.conflict_refs
        and bool(r.evidence_refs)
        and r.source in allowed
        and r.relation != "code_level_parent_ruling"
    ]


def _mle_audit_fields(items, eligible, domain: str) -> dict:
    """Overlapping exclusion reasons plus a unique, non-additive total."""
    allowed = _MLE_ALLOWED_SOURCES[domain]
    sources = Counter(r.source for r in eligible)
    return {
        "excluded_unresolved": sum(r.status == "unresolved" for r in items),
        "excluded_review": sum(r.status == "review" for r in items),
        "excluded_missing_evidence_ref": sum(not r.evidence_refs for r in items),
        "excluded_open_conflict": sum(bool(r.conflict_refs) for r in items),
        "excluded_source_policy": sum(r.source not in allowed for r in items),
        "excluded_code_level_parent_ruling": sum(
            r.relation == "code_level_parent_ruling" for r in items),
        "excluded_total": len(items) - len(eligible),
        "exclusion_reasons_overlap": True,
        "source_distribution": "；".join(
            f"{source}×{n}" for source, n in sorted(
                sources.items(), key=lambda kv: (-kv[1], kv[0]))),
        "human_ruling_count": sum(r.source == "human_ruling" for r in eligible),
        "human_ruling_policy": (
            "eligible_only_when_resolved_traceable_and_conflict_free; "
            "code_level_parent_rulings_excluded"),
        "statistical_independence_claim": False,
        "resolved_coverage": round(len(eligible) / len(items), 6) if items else 0.0,
        "estimand": "conditional_label_distribution_on_evidence_resolved",
        "not_for_unresolved_backfill": True,
    }


def _fit_gzbd_from_decisions(codes: dict, root: Path, sheet_key: str) -> None:
    """Empirical native-code MLE for GZBD, excluding unresolved segments.

    Effective-code routing stays on the segment record but cannot move evidence
    into another native-code population.  No eligible segment or a highest-vote
    tie remains explicitly unresolved; stale CSV semantics never fill the gap.
    """
    from .decisions import decision_store_path, load_decision_store, records_by_domain
    path = decision_store_path(root, sheet_key)
    if not path.exists():
        return
    store = load_decision_store(root, sheet_key)
    grouped: dict[str, list] = {}
    for record in records_by_domain(store, "GZBD").values():
        if record.native_code:
            grouped.setdefault(record.native_code, []).append(record)
    for code, items in grouped.items():
        eligible = _eligible_mle_records(items, "GZBD")
        entry = dict(codes.setdefault("GZBD", {}).get(code, {}))
        if str(entry.get("source") or "") == "registry" and entry.get("semantic"):
            entry["validation_semantic"] = str(entry.get("semantic") or "")
            entry["validation_source"] = "registry"
        counts: dict[str, int] = {}
        for record in eligible:
            label = _clean_semantic_label(record.semantic)
            counts[label] = counts.get(label, 0) + 1
        top_n = max(counts.values(), default=0)
        winners = [label for label, n in counts.items() if n == top_n]
        resolved = len(winners) == 1 and top_n > 0
        families = Counter(r.visual_family or "未登记视觉族" for r in eligible)
        confidence, top_share, mixed = _mle_quality(resolved, len(eligible), top_n)
        entry.update({
            "semantic": winners[0] if resolved and not mixed else "",
            "source": "MLE多义" if mixed else ("MLE精化" if resolved else "MLE未决"),
            "segs": len(eligible),
            "native_total": len(items),
            "excluded_unresolved": len(items) - len(eligible),
            "sample_policy": "native_code; semantic_nonblank_only",
            "confidence": confidence,
            "mle_top_share": top_share,
            "mle_mixed": mixed,
            "label_distribution": "；".join(
                f"{label}×{n}" for label, n in sorted(
                    counts.items(), key=lambda kv: (-kv[1], kv[0]))),
            "visual_family_distribution": "；".join(
                f"{label}×{n}" for label, n in sorted(families.items())),
            "mle_tie": len(winners) > 1,
            "divergent_segs": sum(r.review_required for r in eligible),
        })
        entry.update(_mle_audit_fields(items, eligible, "GZBD"))
        entry["excluded_code_prior"] = sum(r.source == "code_prior" for r in items)
        entry["sample_policy"] = (
            "native_code; resolved_only; evidence_ref_required; "
            "open_conflict_excluded; source_allowlist; code_prior_excluded")
        codes["GZBD"][code] = entry


def _gzeeb_code_fallback_from_entry(entry) -> str:
    """Unique codebook semantics allowed to backfill a product, not a DecisionRecord."""
    entry = entry or {}
    semantic = _clean_semantic_label(entry.get("semantic"))
    if not semantic or semantic == "断层泛称":
        return ""
    if entry.get("source") in ("human_ruling", "code_level_parent_ruling"):
        return semantic
    if entry.get("code_level_parent_only"):
        # Explicit sheet-level parent semantics (for example strike-slip without
        # a direction) are admissible for product inheritance, but never become
        # MLE samples or erase segment-level left/right refinements.
        return semantic
    if (entry.get("source") == "MLE精化" and not entry.get("mle_mixed")
            and not entry.get("mle_tie") and int(entry.get("segs") or 0) > 0):
        return semantic
    return ""


def _gzeeb_code_fallback(codes: dict | None, code) -> str:
    entry = (((codes or {}).get("GZEEB") or {}).get(_norm_code(code)) or {})
    return _gzeeb_code_fallback_from_entry(entry)


def _boundary_unit_pairs(root: Path) -> dict[int, str]:
    path = Path(root) / "_boundary_sides.csv"
    if not path.is_file():
        return {}
    frame = pd.read_csv(path, dtype=str).fillna("")
    pairs = {}
    for _, row in frame.iterrows():
        try:
            codes = json.loads(row["left_codes"]) + json.loads(row["right_codes"])
        except (TypeError, ValueError, json.JSONDecodeError):
            continue
        normalized = sorted({temporal.normalize_mgis_code(code) for code in codes if code})
        if len(normalized) >= 2:
            pairs[int(row["idx"])] = "|".join(normalized)
    return pairs


def _direct_unconformity_donor(record, semantic: str) -> bool:
    if record.domain != "GZBD" or record.status != "resolved" \
            or record.review_required or record.conflict_refs \
            or record.source != "visual_semantics" or not record.evidence_refs:
        return False
    if semantic == "角度不整合":
        return record.visual_family in ("实线+侧点串", "实线+平行点线")
    if semantic == "平行不整合":
        return record.visual_family == "实线+平行断线"
    return False


@lru_cache(maxsize=32)
def _conditional_unit_pair_products_cached(
        root: str, sheet_key: str, store_sha256: str, boundary_sha256: str) -> dict:
    """Derive conditional fallbacks from direct visual siblings of one unit pair."""
    from .decisions import load_decision_store, records_by_domain

    store = load_decision_store(Path(root), sheet_key)
    records = records_by_domain(store, "GZBD")
    pairs = _boundary_unit_pairs(Path(root))
    donors_by_pair = {}
    for feature_id, record in records.items():
        pair = pairs.get(feature_id)
        if not pair or record.semantic not in ("角度不整合", "平行不整合"):
            continue
        if _direct_unconformity_donor(record, record.semantic):
            donors_by_pair.setdefault(pair, []).append(record)
    conditional = {}
    for feature_id, record in records.items():
        if record.relation != "unresolved_unconformity_subtype":
            continue
        if record.status == "resolved" and record.semantic:
            continue
        pair = pairs.get(feature_id)
        donors = donors_by_pair.get(pair, [])
        semantics = {record.semantic for record in donors}
        if not pair or len(semantics) != 1:
            continue
        semantic = next(iter(semantics))
        donor_ids = sorted(int(record.feature_id) for record in donors)
        donor_hashes = [records[idx].decision_hash for idx in donor_ids]
        conditional[str(feature_id)] = {
            "semantic": semantic, "unit_pair": pair,
            "donor_feature_ids": donor_ids, "donor_decision_hashes": donor_hashes,
            "donor_evidence_refs": [ref for idx in donor_ids for ref in records[idx].evidence_refs],
            "sample_n": len(donor_ids), "top_share": 1.0,
            "thin_evidence": len(donor_ids) < 10,
            "fallback_source": "unit_pair_conditional_visual",
            "store_sha256": store_sha256,
        }
    return conditional


def _boundary_sides_sha256(root: str) -> str:
    path = Path(root) / "_boundary_sides.csv"
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else "missing"


def _conditional_unit_pair_products(root: str, sheet_key: str, store_sha256: str) -> dict:
    """Cache conditional products by DecisionStore AND current side evidence bytes."""
    return _conditional_unit_pair_products_cached(
        root, sheet_key, store_sha256, _boundary_sides_sha256(root))


def _code_fallback_from_entry(entry, family: str) -> str:
    """Unique codebook mapping eligible for conversion inheritance."""
    if entry.get("code_level_inheritance_allowed") is False:
        return ""
    semantic = _gzeeb_code_fallback_from_entry(entry)
    if family == "GZEEB" or semantic != "断层泛称":
        return semantic
    return ""


def _code_entry(codes: dict | None, family: str, code) -> dict:
    return (((codes or {}).get(family) or {}).get(_norm_code(code)) or {})


def _base_semantic(value) -> str:
    text = _clean_semantic_label(value)
    text = re.sub(r"[（(].*?[)）]", "", text)
    return text.replace("先验建议", "").strip()


def _inheritance_conflict(record, inherited: str, family: str) -> tuple[bool, str]:
    """Keep target counter-evidence without vetoing codebook conversion."""
    domain = "contact" if family == "GZBD" else "fault"
    reasons = []
    observed = (record.semantic, record.self_support_semantic,
                record.own_segment_semantic)
    inherited_base = _base_semantic(inherited)
    activity_rejected = "activity_linetype_required" in record.conflict_refs
    for value in observed:
        candidate = _base_semantic(value)
        if not candidate or candidate == "断层泛称":
            continue
        if candidate == "活动断层" and activity_rejected and inherited_base != "活动断层":
            # A rejected activity candidate is a gate outcome, not independent
            # counter-evidence against another inherited semantic.
            continue
        if semantic_relation(candidate, inherited, domain=domain) == "distinct":
            reasons.append(f"{candidate}≠{inherited}")
    other_conflicts = [ref for ref in record.conflict_refs
                       if ref != "activity_linetype_required"
                       and not (activity_rejected and inherited_base != "活动断层"
                                and ref == "prior_human_or_self_support")]
    if other_conflicts:
        reasons.append("开放conflict_refs")
    if record.relation == "tension" and not (
            activity_rejected and inherited_base != "活动断层"):
        reasons.append("relation=tension")
    gate_semantics = {
        "nappe_linetype_required": "推覆体边界",
        "revived_linetype_required": "复活断层",
        "activity_linetype_required": "活动断层",
        "missing_required_fault_overlap": "断层接触",
    }
    required = gate_semantics.get(str(record.relation or ""))
    if required and _base_semantic(inherited) == required:
        reasons.append(str(record.relation))
    reasons = list(dict.fromkeys(reasons))
    return bool(reasons), "；".join(reasons)


def _project_record_product(record, codes: dict | None, conditional: dict | None = None) -> dict:
    """Single per-record partition used by products, counts and validation."""
    family = record.domain
    entry = _code_entry(codes, family, record.native_code)
    direct_product = bool(record.product_semantic)
    if family == "GZBD":
        direct_product = record.status == "resolved" and bool(record.semantic)
    code_semantic = ""
    conditional_semantic = (str((conditional or {}).get("semantic") or "")
                            if family == "GZBD" and not direct_product else "")
    if conditional_semantic:
        code_semantic = conditional_semantic
    elif family == "GZEEB" and record.generic_fault_fallback:
        code_semantic = _code_fallback_from_entry(entry, family)
    elif family == "GZBD" and not direct_product:
        # Missing or contradictory segment evidence still follows the frozen
        # codebook at conversion. The original review/conflict state is retained.
        code_semantic = _code_fallback_from_entry(entry, family)

    explicit_generic = (family == "GZEEB"
                        and _clean_semantic_label(record.semantic) == "断层泛称")
    inferred_gate_rejected = (
        family == "GZEEB"
        and (record.product_semantic == "推测断层" or code_semantic == "推测断层")
        and not inferred_linestyle_supported(record.visual_family))
    if inferred_gate_rejected:
        basis = "generic_fallback"
        semantic = "断层泛称"
        code_semantic = ""
    elif code_semantic:
        basis = "codebook_fallback"
        semantic = code_semantic
    elif family == "GZEEB" and (record.generic_fault_fallback or explicit_generic):
        basis = "generic_fallback"
        semantic = "断层泛称"
    else:
        basis = "segment_evidence" if direct_product else "unresolved"
        semantic = record.product_semantic

    inherited = basis == "codebook_fallback"
    if conditional_semantic:
        conflict = True
        conflict_reason = (f"原生码{_norm_code(record.native_code)}；本段缺专属线形，"
                           f"单元对条件继承{conditional_semantic}")
    else:
        conflict, conflict_reason = (
            _inheritance_conflict(record, semantic, family) if inherited else (False, ""))
    generic = basis == "generic_fallback"
    result = {
        "native_code": _norm_code(record.native_code),
        "visual_family": record.visual_family,
        "graphic_semantic": record.graphic_semantic,
        "visual_level": record.visual_level,
        "attribute_level": record.attribute_level,
        "level_relation": record.level_relation,
        "semantic": semantic,
        "status": record.status,
        "source": record.source,
        "review_required": record.review_required,
        "decision_hash": record.decision_hash,
        "product_basis": basis,
        "evidence_status": record.status,
        "segment_semantic": record.semantic,
        "specific_semantic": record.semantic if basis == "segment_evidence" else "",
        "codebook_semantic": code_semantic,
        "code_fallback": inherited,
        "code_fallback_semantic": code_semantic,
        "generic_fallback": generic,
        "fallback_source": ("inferred_linetype_required" if inferred_gate_rejected else
                            "unit_pair_conditional_visual" if conditional_semantic else
                            ("codebook_native_code" if inherited else
                             ("generic_fault" if generic else ""))),
        "linestyle_gate_rejected": inferred_gate_rejected,
        "linestyle_gate_reason": "inferred_linetype_required" if inferred_gate_rejected else "",
        "inheritance_conflict": conflict,
        "inheritance_conflict_reason": conflict_reason,
        "conflict_refs": list(record.conflict_refs),
        "codebook_sample_n": (int(conditional.get("sample_n") or 0) if conditional_semantic
                              else int(entry.get("segs") or 0) if inherited else 0),
        "codebook_top_share": (float(conditional.get("top_share") or 0.0) if conditional_semantic
                               else float(entry.get("mle_top_share") or 0.0) if inherited else 0.0),
        "codebook_confidence": (
            (f"单元对条件频率({int(conditional.get('sample_n') or 0)}段·100%"
             + ("，薄证据<10)" if conditional.get("thin_evidence") else ")"))
            if conditional_semantic else str(entry.get("confidence") or "") if inherited else ""),
    }
    if conditional_semantic:
        result.update({
            "unit_pair": conditional.get("unit_pair") or "",
            "unit_pair_donor_feature_ids": list(conditional.get("donor_feature_ids") or []),
            "unit_pair_donor_decision_hashes": list(conditional.get("donor_decision_hashes") or []),
            "unit_pair_donor_evidence_refs": list(conditional.get("donor_evidence_refs") or []),
            "unit_pair_thin_evidence": bool(conditional.get("thin_evidence")),
        })
    return result


def _refresh_product_partition_metadata(codes: dict, projected: dict) -> None:
    """Derive code-level fallback counts from the actual emitted products."""
    for family in ("GZBD", "GZEEB"):
        grouped: dict[str, list] = {}
        for product in (projected.get(family) or {}).values():
            grouped.setdefault(_norm_code(product.get("native_code")), []).append(product)
        for code, items in grouped.items():
            entry = ((codes.setdefault(family, {})).setdefault(code, {}))
            code_items = [p for p in items if p.get("product_basis") == "codebook_fallback"]
            generic_items = [p for p in items if p.get("product_basis") == "generic_fallback"]
            conflict_items = [p for p in code_items if p.get("inheritance_conflict")]
            code_semantic = _code_fallback_from_entry(entry, family)
            fallback_n = len(code_items) + len(generic_items)
            entry.update({
                "fallback_semantic": (code_semantic if code_items else
                                      ("断层泛称" if generic_items and family == "GZEEB" else "")),
                "fallback_kind": ("mixed" if code_items and generic_items else
                                  ("code_level" if code_items else
                                   ("generic_fault" if generic_items else ""))),
                "fallback_segments": fallback_n,
                "code_fallback_semantic": code_semantic if code_items else "",
                "code_fallback_segments": len(code_items),
                "generic_fallback_segments": len(generic_items),
                "inheritance_conflict_segments": len(conflict_items),
                "direct_product_segments": sum(
                    p.get("product_basis") == "segment_evidence" for p in items),
                "unresolved_product_segments": sum(
                    p.get("product_basis") == "unresolved" for p in items),
                "conversion_code_fallback_allowed": bool(code_semantic),
                "not_for_unresolved_decision_record_backfill": True,
                "fallback_mle_eligible": False,
                "fallback_policy": (
                    "strict_codebook_product_inheritance; conflicts_preserved; "
                    "decision_records_unchanged; never_sample"),
            })
            conditional_items = [p for p in code_items
                                 if p.get("fallback_source") == "unit_pair_conditional_visual"]
            entry.update({
                "unit_pair_fallback_segments": len(conditional_items),
                "unit_pair_fallback_semantics": "；".join(
                    f"{semantic}×{count}" for semantic, count in sorted(Counter(
                        p["semantic"] for p in conditional_items).items())),
                "unit_pair_fallback_mle_eligible": False,
            })


def _update_gzeeb_fallback_metadata(entry: dict) -> None:
    generic_count = int(entry.get("excluded_generic_fault") or 0)
    code_fallback = _gzeeb_code_fallback_from_entry(entry)
    use_code_fallback = bool(code_fallback and generic_count)
    entry.update({
        "fallback_semantic": (code_fallback if use_code_fallback else
                              ("断层泛称" if generic_count else "")),
        "fallback_kind": ("code_level" if use_code_fallback else
                          ("generic_fault" if generic_count else "")),
        "fallback_segments": generic_count,
        "code_fallback_semantic": code_fallback if use_code_fallback else "",
        "code_fallback_segments": generic_count if use_code_fallback else 0,
        "generic_fallback_segments": 0 if use_code_fallback else generic_count,
        "conversion_code_fallback_allowed": bool(code_fallback),
        "not_for_unresolved_decision_record_backfill": True,
        "fallback_mle_eligible": False,
        "fallback_policy": (
            "specific_type_mle_then_unique_code_semantic_then_generic_fault; "
            "decision_records_unchanged; never_sample"),
    })


def _fit_gzeeb_from_decisions(codes: dict, root: Path, sheet_key: str) -> None:
    """Empirical MLE for native GZEEB codes, excluding unresolved segments.

    The sample key is the *native* code so feature-level effective-code rulings
    cannot move a segment between code populations.  Only non-empty segment
    semantics enter N(k,z) or its denominator.  A tied code remains unresolved
    rather than winning by dictionary order; segment records are never mutated.
    """
    from .decisions import decision_store_path, load_decision_store, records_by_domain
    path = decision_store_path(root, sheet_key)
    if not path.exists():
        return
    store = load_decision_store(root, sheet_key)
    grouped: dict[str, list] = {}
    for record in records_by_domain(store, "GZEEB").values():
        code = _norm_code(record.native_code)
        if code:
            grouped.setdefault(code, []).append(record)
    for code, items in grouped.items():
        eligible = _eligible_mle_records(items, "GZEEB")
        entry = dict(codes.setdefault("GZEEB", {}).get(code, {}))
        if str(entry.get("source") or "") == "registry" and entry.get("semantic"):
            entry["validation_semantic"] = str(entry.get("semantic") or "")
            entry["validation_source"] = "registry"
        counts: dict[str, int] = {}
        for record in eligible:
            label = _clean_semantic_label(record.semantic)
            counts[label] = counts.get(label, 0) + 1
        top_n = max(counts.values(), default=0)
        winners = [label for label, n in counts.items() if n == top_n]
        resolved = len(winners) == 1 and top_n > 0
        families = Counter(r.visual_family or "未登记视觉族" for r in eligible)
        confidence, top_share, mixed = _mle_quality(resolved, len(eligible), top_n)
        entry.update({
            "semantic": winners[0] if resolved and not mixed else "",
            "source": "MLE多义" if mixed else ("MLE精化" if resolved else "MLE未决"),
            "segs": len(eligible),
            "native_total": len(items),
            "sample_policy": (
                "native_code; resolved_only; evidence_ref_required; "
                "open_conflict_excluded; source_allowlist; code_signature_excluded; "
                "code_level_parent_rulings_excluded; generic_fault_excluded"),
            "confidence": confidence,
            "mle_top_share": top_share,
            "mle_mixed": mixed,
            "label_distribution": "；".join(
                f"{label}×{n}" for label, n in sorted(
                    counts.items(), key=lambda kv: (-kv[1], kv[0]))),
            "visual_family_distribution": "；".join(
                f"{label}×{n}" for label, n in sorted(families.items())),
            "mle_tie": len(winners) > 1,
            "divergent_segs": sum(r.review_required for r in eligible),
        })
        entry.update(_mle_audit_fields(items, eligible, "GZEEB"))
        generic_items = [
            r for r in items
            if r.generic_fault_fallback
            or _clean_semantic_label(r.semantic) == "断层泛称"]
        entry["excluded_generic_fault"] = len(generic_items)
        # Product fallback never mutates the frozen records used by MLE.
        _update_gzeeb_fallback_metadata(entry)
        entry["excluded_code_signature"] = sum(
            r.source == "code_signature" for r in items)
        codes["GZEEB"][code] = entry


def _decision_product_projection(root: Path, sheet_key: str, codes: dict | None = None) -> dict:
    """Project records through one typed, provenance-bearing product partition."""
    from .decisions import decision_store_path, load_decision_store, records_by_domain
    if not decision_store_path(root, sheet_key).exists():
        return {}
    store = load_decision_store(root, sheet_key)
    conditional = _conditional_unit_pair_products(
        str(Path(root)), sheet_key, store.get("store_sha256", ""))
    projected = {}
    for family in ("GZBD", "GZEEB", "GZBBGA"):
        entries = {}
        for feature_id, record in records_by_domain(store, family).items():
            entries[str(feature_id)] = _project_record_product(
                record, codes, conditional.get(str(feature_id)) if family == "GZBD" else None)
        if entries:
            projected[family] = entries
    if conditional:
        projected["_conditional_unit_pairs"] = conditional
    if codes is not None:
        _refresh_product_partition_metadata(codes, projected)
    return projected


def build_codebook(sheet_key: str, out_dir=None) -> dict:
    """合并生成 codebook_<key>.json（用户编辑跨轮保留）。

    合并权威序（低→高覆盖）：校准推导（CSV）→ 全局先验（补缺）→
    图幅注册表（覆盖 semantic）→ 既有 codebook 的 user_* 字段（保留）。
    """
    sh = get_sheet(sheet_key)
    root = Path(out_dir) if out_dir else Path(sh.root)
    root.mkdir(parents=True, exist_ok=True)

    codes = _load_csv_entries(root, sheet_key)
    # GZBBGA/GZCE 族收录（v1.1）：先验拟合/词表域的码义入册
    for fam, fam_d in _load_attitude_entries(root, sheet_key).items():
        codes.setdefault(fam, {}).update(fam_d)
    # 全局先验补缺（不覆盖校准推导）
    for fam, fam_d in _load_global_priors().items():
        dst = codes.setdefault(fam, {})
        for code, ent in fam_d.items():
            dst.setdefault(code, ent)
    # 若已有逐要素决策库，则用其分布更新GZBD/GZEEB模型；这是模型拟合，
    # 不是读取codebook为自身提供独立证据。GZEEB未知段不参与统计。
    _fit_gzbd_from_decisions(codes, root, sheet_key)
    _fit_gzeeb_from_decisions(codes, root, sheet_key)
    # 图幅注册表：接触/断层域的早先人工只进入核验层，不覆盖由图形、
    # 自支持和决策分布拟合出的semantic；其他域保留既有权威。
    for fam, fam_d in _load_registry(root, sheet_key).items():
        dst = codes.setdefault(fam, {})
        if fam == "GZBD":
            for code, ent in fam_d.items():
                current = dst.setdefault(code, {})
                current["validation_semantic"] = str(ent.get("semantic") or "")
                current["validation_source"] = "registry"
                current["validation_note"] = str(ent.get("note") or ent.get("user_note") or "")
                for field in ("code_level_inheritance_allowed", "code_level_inheritance_note",
                              "adjudicator", "date", "native_value_preserved", "evidence"):
                    if field in ent:
                        current[field] = ent[field]
            continue
        if fam == "GZEEB":
            for code, ent in fam_d.items():
                current = dst.setdefault(code, {})
                if ent.get("segment_refinement_policy") == "preserve_directional_evidence":
                    # Explicit parent-only human code semantics outrank the MLE
                    # proposal but do not erase segment refinements. Preserve all
                    # MLE audit fields as a diagnostic, never as effective code semantics.
                    if str(current.get("source") or "").startswith("MLE"):
                        current["mle_proposal_semantic"] = str(current.get("semantic") or "")
                        current["mle_proposal_source"] = str(current.get("source") or "")
                        current["mle_proposal_confidence"] = str(current.get("confidence") or "")
                    for field in ("segment_refinement_policy", "direction_semantics",
                                  "mle_direction_inheritance_allowed", "adjudicator", "date",
                                  "native_value_preserved", "evidence", "user_note"):
                        if field in ent:
                            current[field] = ent[field]
                    current["semantic"] = str(ent.get("semantic") or "")
                    current["source"] = "registry"
                    current["confidence"] = "adjudicated_parent_only"
                    current["code_level_parent_only"] = True
                elif str(current.get("source") or "").startswith("MLE"):
                    current["validation_semantic"] = str(ent.get("semantic") or "")
                    current["validation_source"] = "registry"
                    current["validation_note"] = str(ent.get("note") or ent.get("user_note") or "")
                else:
                    # Legacy registry behavior is unchanged without the explicit
                    # parent-only refinement policy.
                    dst[code] = ent
            continue
        dst.update(fam_d)
    # 既有 codebook 的用户编辑跨轮保留（2026-11 权威序统一审计 F2 修复：
    # 仅真正图幅裁定注册表条目（source='registry'，来自
    # fault_semantics_<key>.json 等图幅裁定工件）豁免——注册表权威更高；
    # code_prior（静态码义/词表先验）/fitted/global_prior 条目的
    # user_semantic/user_note 一律保留，编辑→重跑接口二即生效）
    old = load_codebook(root, sheet_key)
    if old:
        for fam, fam_d in (old.get("codes") or {}).items():
            dst = codes.get(fam)
            if dst is None:
                continue
            for code, ent in fam_d.items():
                if code not in dst:
                    continue
                if dst[code]["source"] == "registry":
                    continue
                u = str(ent.get("user_semantic") or "").strip()
                n = str(ent.get("user_note") or "").strip()
                if u and u not in ("nan", "None"):
                    dst[code]["user_semantic"] = u
                if n and n not in ("nan", "None"):
                    dst[code]["user_note"] = n

    # User codebook edits are applied after MLE fitting; refresh fallback audit
    # metadata so it matches the final code semantics used by the projection.
    for entry in codes.get("GZEEB", {}).values():
        if "excluded_generic_fault" in entry:
            _update_gzeeb_fallback_metadata(entry)

    decision_link = None
    from .decisions import decision_store_path
    ds_path = decision_store_path(root, sheet_key)
    if ds_path.exists():
        ds_payload = json.loads(ds_path.read_text(encoding="utf-8"))
        decision_link = {"path": ds_path.name,
                         "sha256": ds_payload.get("store_sha256", "")}

    projected_products = _decision_product_projection(root, sheet_key, codes)
    conditional_products = projected_products.pop("_conditional_unit_pairs", {})
    cb = {
        "codebook": CODEBOOK_SCHEMA,
        "sheet": sheet_key,
        "generated": datetime.datetime.now().isoformat(timespec="seconds"),
        # GZBD/GZEEB均由段级视觉与自支持决策拟合；注册表仅核验。
        # GZEEB未知段保持空语义并排除MLE；码级语义只可作显式产品兜底，
        # 不得回填DecisionRecord或让兜底结果重新入样。
        "authority": "GZBD/GZEEB：段级decisive graphic-library evidence + self-support "
                     "> registry/早先人工（仅核验）；按native_code独立段语义经验MLE拟合，"
                     "unknown与code_prior补缺不参与；GZBBGA/GZCE保留registry/user_semantic权威",
        "contact_authority": "graphic_primary_with_prior_human_and_self_support_as_validation",
        "fault_authority": "segment_visual_self_support_then_native_code_empirical_MLE_exclude_unresolved_and_generic; unique_code_product_fallback_then_generic_fault; fallbacks_never_reenter_MLE",
        "conversion_contract": {
            "schema": "geosciml4china/codebook-decision-projection/v2",
            "semantic_source": "decision_products; code-level user authority applied by semantic_from_decision",
            "codebook_required_when_decision_store_present": True,
            "feature_human_ruling_preserved": True,
            "gzeeb_code_fallback_requires_unique_admissible_code_semantic": True,
            "gzeeb_code_fallback_excluded_from_mle": True,
            "gzeeb_generic_fallback_only_without_code_semantic": True,
            "gzeeb_generic_fallback_product_only": True,
            "gzeeb_generic_fallback_excluded_from_mle": True,
            "codebook_inheritance_applies_to_missing_and_conflicting_evidence": True,
            "inheritance_conflicts_preserved_not_conversion_vetoes": True,
            "unit_pair_conditional_fallback_excluded_from_mle": True,
            "product_provenance_fields_required": True,
        },
        "decision_store": decision_link,
        "decision_products": projected_products,
        "conditional_unit_pair_products": conditional_products,
        "fold_products": _fold_products(root, sheet_key),
        "codes": codes,
    }
    p = codebook_path(root, sheet_key)
    p.write_text(json.dumps(cb, ensure_ascii=False, indent=1),
                 encoding="utf-8")
    return cb


def _clean_semantic_label(value) -> str:
    """Missing-value sentinels are absence of evidence, never geological labels."""
    text = str(value or "").strip()
    return "" if text.casefold() in ("nan", "none", "null", "nat") else text


def semantic_of(cb: dict | None, family: str, code) -> str:
    """codebook 语义解析（消费侧唯一入口）：registry > user > 校准推导。"""
    if not cb:
        return ""
    ent = ((cb.get("codes") or {}).get(family) or {}).get(_norm_code(code))
    if not ent:
        return ""
    if ent.get("source") == "registry":
        return _clean_semantic_label(ent.get("semantic"))
    u = _clean_semantic_label(ent.get("user_semantic"))
    if u:
        return u
    return _clean_semantic_label(ent.get("semantic"))


def fold_semantic(cb: dict | None, code, feature_id, *, name="",
                  geometry_closure="") -> str:
    """Resolve one fold through codebook feature products, then legacy codes.

    Feature-level human rulings outrank code-level edits only for their own
    native feature. For prior-only products, a legal registry/user code edit is
    still honoured. Empty feature semantics never receive a code-level majority.
    Native code, name and geometry closure bind the ruling to the same feature.
    """
    if not cb:
        return ""
    products = cb.get("fold_products") or {}
    if not products:
        return semantic_of(cb, "GZCE", code)
    fid = str(feature_id or "").strip()
    product = products.get(fid)
    if product is None:
        raise ValueError(f"Codebook fold product missing CHFCAC={fid}")
    expected = _norm_code(code)
    actual = _norm_code(product.get("native_code"))
    if actual != expected:
        raise ValueError(
            f"Codebook fold product native-code mismatch CHFCAC={fid}: "
            f"codebook={actual}, native={expected}")
    if "name" in product and _norm_txt(product.get("name")) != _norm_txt(name):
        raise ValueError(
            f"Codebook fold product name mismatch CHFCAC={fid}: "
            f"codebook={_norm_txt(product.get('name'))!r}, native={_norm_txt(name)!r}")
    expected_closure = _norm_txt(geometry_closure)
    actual_closure = _norm_txt(product.get("geometry_closure"))
    if expected_closure and actual_closure and expected_closure != actual_closure:
        raise ValueError(
            f"Codebook fold product geometry-closure mismatch CHFCAC={fid}: "
            f"codebook={actual_closure}, native={expected_closure}")
    if (product.get("source") == "human_ruling"
            and product.get("geometry_role") == "fold_axis"
            and expected_closure != "open"):
        raise ValueError(
            f"Codebook fold-axis ruling requires open geometry CHFCAC={fid}: "
            f"actual={expected_closure or 'unknown'}")
    if product.get("source") == "human_ruling":
        return _clean_semantic_label(product.get("semantic"))
    entry = ((cb.get("codes") or {}).get("GZCE") or {}).get(_norm_code(code)) or {}
    if entry.get("source") == "registry" or _clean_semantic_label(entry.get("user_semantic")):
        return semantic_of(cb, "GZCE", code)
    return _clean_semantic_label(product.get("semantic"))


def has_human_ruling(cb: dict | None, family: str, code) -> bool:
    """Whether a sheet registry or explicit user edit outranks graphic evidence.

    仅真正人工裁定返回 True：source='registry'（图幅裁定工件，如
    fault_semantics_<key>.json）或非空 user_semantic。code_prior（静态
    码义/词表先验）、fitted、global_prior 均非裁定——decisive 图形证据
    居其先（2026-11 权威序统一：静态先验不得冒充人工注册表）。
    """
    if not cb:
        return False
    ent = ((cb.get("codes") or {}).get(family) or {}).get(_norm_code(code))
    if not ent:
        return False
    if ent.get("source") == "registry":
        return True
    user = str(ent.get("user_semantic") or "").strip()
    return bool(user and user not in ("nan", "None"))


def semantic_from_decision(cb: dict | None, record, *, root=None) -> str:
    """Resolve one feature's product semantic through the final codebook.

    The codebook projection, not a direct DecisionRecord property, is the
    conversion source.  Its hash and value must still match the linked frozen
    record.  A current code-level registry/user ruling applies to GZBBGA only
    where no explicit feature-level human ruling exists.  GZBD registry and
    earlier user labels remain validation evidence. GZBD/GZEEB products inherit
    admissible native-code semantics when segment evidence is missing or
    contradictory. Inheritance conflicts remain visible and never change the
    frozen segment record or re-enter MLE. Generic fault is the GZEEB fallback
    only when no codebook semantics exists.
    """
    if cb is None:
        raise ValueError(
            f"Codebook required for {record.domain} idx={int(record.feature_id)}")
    family = record.domain
    feature_id = int(record.feature_id)
    entry = ((cb.get("decision_products") or {}).get(family) or {}).get(str(feature_id))
    if entry is None:
        raise ValueError(f"Codebook decision product missing {family} idx={feature_id}")
    expected_code = _norm_code(record.native_code)
    actual_code = _norm_code(entry.get("native_code"))
    if actual_code != expected_code:
        raise ValueError(
            f"Codebook decision product native-code mismatch {family} idx={feature_id}: "
            f"codebook={actual_code}, record={expected_code}")
    if str(entry.get("decision_hash") or "") != str(record.decision_hash):
        raise ValueError(f"Codebook decision product hash mismatch {family} idx={feature_id}")
    frozen = _clean_semantic_label(entry.get("semantic"))
    conditional_registry = cb.get("conditional_unit_pair_products") or {}
    conditional = None
    if conditional_registry:
        if root is None:
            raise ValueError(
                f"root required to validate conditional unit-pair product {family} idx={feature_id}")
        store_link = cb.get("decision_store") or {}
        current_conditional = _conditional_unit_pair_products(
            str(Path(root)), str(cb.get("sheet") or ""), str(store_link.get("sha256") or ""))
        if current_conditional != conditional_registry:
            raise ValueError(
                f"Conditional unit-pair registry mismatch {family} idx={feature_id}")
        conditional = current_conditional.get(str(feature_id))
    expected_product = _project_record_product(record, cb.get("codes"), conditional)
    if expected_product["code_fallback"] and not entry.get("code_fallback"):
        raise ValueError(f"Codebook {family} code fallback missing idx={feature_id}")
    compare_fields = (
        "semantic", "status", "source", "review_required", "product_basis",
        "evidence_status", "segment_semantic", "specific_semantic",
        "codebook_semantic", "code_fallback", "code_fallback_semantic",
        "generic_fallback", "fallback_source", "inheritance_conflict",
        "inheritance_conflict_reason", "conflict_refs", "codebook_sample_n",
        "codebook_top_share", "codebook_confidence", "linestyle_gate_rejected",
        "linestyle_gate_reason", "unit_pair", "unit_pair_donor_feature_ids",
        "unit_pair_donor_decision_hashes", "unit_pair_donor_evidence_refs",
        "unit_pair_thin_evidence")
    for field_name in compare_fields:
        if entry.get(field_name) != expected_product.get(field_name):
            if field_name == "semantic":
                raise ValueError(
                    f"Codebook decision product semantic mismatch {family} idx={feature_id}")
            raise ValueError(
                f"Codebook decision product {field_name} mismatch {family} idx={feature_id}")
    if family == "GZBBGA" and record.source != "human_ruling" \
            and has_human_ruling(cb, family, expected_code):
        return semantic_of(cb, family, expected_code)
    return frozen


def decision_with_graphic(cb: dict | None, family: str, code,
                          graphic: GraphicEvidence | None = None,
                          fallback: str = "", *,
                          resolve_code_semantic: bool = True,
                          feature_human_semantic: str = "",
                          feature_negated_semantics=(),
                          fault_overlap_confirmed: bool = False,
                          side_entities_confirmed: bool = False,
                          aux_verdict: str = "") -> SemanticDecision:
    """Return the shared visual/self-support/codebook decision object.

    This is the production adapter for the reference fusion function.  Existing
    self-support assemblers supply their already assembled result through the
    codebook/fallback inputs; the adapter does not re-run topology or invent
    semantics.  Closed visual candidates remain closed under prior/fallback.
    """
    feature_human = str(feature_human_semantic or "").strip()
    human = has_human_ruling(cb, family, code)
    code_sem = (semantic_of(cb, family, code)
                if resolve_code_semantic or human else "")
    product_override = ""
    if graphic is not None and (graphic.decisive or (
            graphic.status == "resolved" and aux_verdict)):
        # 产状的唯一 Subgraph 形态可作直判；界线/断层注册语义还必须有
        # sha256/form 守卫，否则只保留码义或自支持结果。
        is_line_registry = (graphic.domain in ("contact", "fault")
                            or graphic.source.startswith("linestyle_library_registry"))
        if not is_line_registry or graphic.guard:
            product_override = graphic.semantic
            if family == "GZEEB":
                product_override = first_fault_visual_semantic(
                    graphic.visual_family, aux_verdict) or product_override
    if graphic is None:
        visual = VisualSemantic(domain="", status="unresolved", family="",
                                visual_semantic="")
    else:
        failed_graphic = graphic.status in (
            "signature_mismatch", "form_mismatch", "recipe_mismatch",
            "invalid_reference", "decode_failed", "unavailable")
        # Overall failed evidence cannot be resurrected by a preserved visual
        # status/family. Independent self-support may remain, but special-line
        # gates receive no visual family from the failed atom.
        status = graphic.status if failed_graphic else (graphic.visual_status or graphic.status)
        visual_family = "" if failed_graphic else (graphic.visual_family or graphic.form)
        if product_override:
            status = "resolved"
            visual_family = visual_family or "decoded_graphic"
        visual = VisualSemantic(
            domain=graphic.domain, status=status, family=visual_family,
            visual_semantic=graphic.visual_semantic or graphic.semantic,
            candidates=tuple(graphic.candidates), direction=graphic.direction,
            detail=graphic.detail)
    human_label = feature_human or (code_sem if human else "")
    if family in ("GZBD", "GZEEB"):
        if family == "GZBD" and fault_overlap_confirmed:
            # GZBD 自动解析的首要分支：严格断层重叠已经唯一确定接触关系，
            # 不得再进入其他线形、自支持或码级接触类型竞争。上游 gzbd.py
            # 已在视觉编译前短路；此处保证DecisionStore重建遵循同一顺序。
            decision = SemanticDecision(
                "断层接触（断裂界线）", "self_support", visual.family,
                "fault_overlap_priority", visual.candidates, False,
                "严格断层空间重叠优先；已排除其他接触关系解析")
            # 解析短路不等于跳过专家规则核验。先验只在这里验证已形成的
            # 图形/空间结果；相异时保留反证，而不是回头改写解析标签。
            verification = human_label or _clean_semantic_label(fallback)
            if verification:
                relation = semantic_relation(
                    decision.semantic, verification, domain="contact")
                if relation == "distinct":
                    return replace(
                        decision, relation="tension", review_required=True,
                        note="断层接触已由严格重叠解析；先验性质不同，保留反证并交裁定")
                if relation in ("equivalent", "compatible_refinement"):
                    return replace(
                        decision,
                        note="严格断层空间重叠优先；先验性质核验一致")
            return decision
        # 段级证据先决策，码级分布随后拟合codebook。GZBD允许已拟合码义在
        # 候选闭包内提出补缺建议，但该建议必须code_prior+review且不得回到MLE
        # 充当独立样本；GZEEB严禁码级多数类回填未知段——未知段保持空语义，
        # 因而不进入codebook经验MLE。注册表/早先人工只作核验和张力登记。
        entry = ((cb.get("codes") or {}).get(family) or {}).get(_norm_code(code)) \
            if cb else None
        calibrated_sem = (_clean_semantic_label((entry or {}).get("semantic"))
                          if family == "GZBD" and entry
                          and (entry or {}).get("source") != "registry"
                          and resolve_code_semantic else "")
        support = (_clean_semantic_label(fallback) if family == "GZEEB" else
                   ("" if human_label else _clean_semantic_label(fallback)))
        # A fitted code may propose a label only inside an existing visual
        # candidate closure.  With neither self-support nor visual candidates,
        # an explicitly empty calibration result (including failed age-interval
        # ordering) must remain unresolved; code/MLE priors cannot invent a new
        # review label and then leak it into decision_products.
        gzbd_prior = ((calibrated_sem or support)
                      if support or (visual.status == "ambiguous"
                                     and bool(visual.candidates)) else "")
        decision = integrate_visual_semantics(
            visual, host_code=code,
            self_support_semantic=support,
            prior_semantic=(gzbd_prior if family == "GZBD" else ""),
            product_override=product_override or None,
            fault_overlap_confirmed=fault_overlap_confirmed,
            side_entities_confirmed=side_entities_confirmed,
            side_entity_semantic=fallback)
        negated = {str(x or "").strip() for x in feature_negated_semantics if str(x or "").strip()}
        if family == "GZEEB" and decision.semantic and decision.semantic in negated:
            return replace(
                decision, relation="tension", review_required=True,
                note="人工明确否定该视觉解释；类别相容不得吞掉否定，保留视觉结果并登记冲突")
        if human_label and decision.semantic:
            relation = semantic_relation(
                decision.semantic, human_label,
                domain=("fault" if family == "GZEEB" else "contact"))
            if relation == "distinct":
                return replace(
                    decision, relation="tension", review_required=True,
                    note="图形/上游标定结果与早先人工或自支持相异；保留反证，交裁定")
            if relation in ("equivalent", "compatible_refinement"):
                return replace(
                    decision,
                    relation=("validated" if decision.source == "visual_semantics"
                              else decision.relation),
                    note="图形/上游标定结果与早先人工或自支持一致")
        if family == "GZEEB" and human and not feature_human \
                and code_sem == "走滑断层" and not decision.semantic:
            # An explicit sheet code ruling may establish the broad fault type,
            # but it carries no direction. This is not an MLE/code-prior backfill
            # and the resulting parent-only record is excluded from segment MLE.
            return SemanticDecision(
                "走滑断层", "human_ruling", visual.family,
                "code_level_parent_ruling", visual.candidates, False,
                "图幅码级人工裁定仅确定走滑父类；无段级旋向证据，方向保持unknown")
        if human_label and not decision.semantic:
            return replace(
                decision, review_required=True,
                note=(decision.note + "；早先人工仅作核验，未参与候选选择").strip("；"))
        return decision
    return integrate_visual_semantics(
        visual, host_code=code,
        human_semantic=feature_human or (code_sem if human else ""),
        prior_semantic=code_sem or str(fallback or ""),
        product_override=(product_override if graphic is not None else None))


def semantic_with_graphic(cb: dict | None, family: str, code,
                          graphic: GraphicEvidence | None = None,
                          fallback: str = "", *,
                          resolve_code_semantic: bool = True,
                          feature_human_semantic: str = "",
                          feature_negated_semantics=(),
                          fault_overlap_confirmed: bool = False,
                          side_entities_confirmed: bool = False) -> str:
    """统一权威梯的单一实现（标定与转换两阶段同序，2026-11 审计定版）：

    逐要素人工裁定（非接触域） > 图幅码级注册/用户裁定（非接触域）；
    接触域执行“矢量图形参数先解析、先验后核验”：decisive 图形库证据标定
    codebook 并主判，自支持和早先人工随后核验、发现和标识矛盾，并作为
    置信度评价输入。无决定性视觉时，自支持仍可作为语境候选，但仍受断层
    重叠、专属线形和两侧实体硬门槛约束，六类专属语义不得由先验补造。
    静态先验与 L1 回退居后；其建议不是独立真值或 resolved 保证。
    GZEEB同样先由原生线形、属性性质声明和合法辅助组合形成段级结果，再以
    规则化专家先验核验性质、登记张力并评价置信度；registry/codebook MLE只作
    后验核验，unknown不得回填，阶段二不得冒充独立验证者。

    codebook 保持唯一裁定面；要素级 decisive 图形证据仅可超越静态先验与
    拟合/MLE 码义，永不翻人工裁定。歧义/解码失败/库缺席等非 decisive
    证据绝不移动码义。GZBBGA/GZBD/GZEEB 三族共用本函数。

    ``resolve_code_semantic=False`` 是图幅词表裁定支路的迁移桥：统计码级
    语义不得抹平该支路已经审定的段级 L1 标签，但 codebook 人工裁定与
    decisive 视觉证据仍必须通过本函数生效。它不是第二套权威规则。

    ``feature_human_semantic`` 只由调用方在存在明确逐要素人工裁定时传入；
    它比码级 registry/user_semantic 更具体，防止码级编辑覆盖 Pt1 等点位裁定。
    普通“标定通过/拟合/待裁定”标签不得冒充该通道。
    """
    return decision_with_graphic(
        cb, family, code, graphic=graphic, fallback=fallback,
        resolve_code_semantic=resolve_code_semantic,
        feature_human_semantic=feature_human_semantic,
        feature_negated_semantics=feature_negated_semantics,
        fault_overlap_confirmed=fault_overlap_confirmed,
        side_entities_confirmed=side_entities_confirmed).semantic


def summary(cb: dict) -> str:
    lines = [f"codebook {cb['sheet']}（{cb['codebook']}，生成 {cb['generated']}）"]
    for fam, fam_d in cb["codes"].items():
        n_user = sum(1 for e in fam_d.values()
                     if _norm_txt(e.get("user_semantic")))
        n_reg = sum(1 for e in fam_d.values() if e.get("source") == "registry")
        lines.append(f"  {fam}: {len(fam_d)} 码"
                     f"（注册表 {n_reg} / 用户编辑 {n_user}）")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(prog="g4c codebook",
                                 description="生成图幅 codebook（编码-地质"
                                             "语义映射表 JSON，用户可改，"
                                             "转换唯一语义基础）")
    ap.add_argument("--sheet", required=True)
    args = ap.parse_args()
    cb = build_codebook(args.sheet)
    print(summary(cb))
    print(f"已写出: {codebook_path(Path(get_sheet(args.sheet).root), args.sheet)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
