# -*- coding: utf-8 -*-
"""图幅码义注册表共享装载（2026-10-01 泛化优化：gzeeb/auxchain 双域复用）。

注册表链（图幅文件优先、无叠加合并——勿跨幅套码义教训在案）：
  1. <root>/fault_semantics_<key>.json
  2. <root>/data/gzeeb_codes.json
  ——无图幅注册表即无码义（2026-10-02 用户对齐裁定：每个图幅的编码值
  地质语义映射依赖自身数据空间结构模式、可能各不相同；不再跨幅回退
  包数据——未注册码走 MLE 提案→待裁定）
"""
from __future__ import annotations

import json
from pathlib import Path


def direction_policy(entry: dict) -> str:
    """Return and validate a sheet's strike-slip direction semantics policy.

    ``none_at_code_level`` is legal only for an explicit strike-slip parent with
    preserved segment refinements. ``left_right_at_code_level`` requires a
    specific left- or right-lateral semantic. Unknown or contradictory policies
    fail closed instead of silently changing code meaning.
    """
    entry = entry if isinstance(entry, dict) else {"semantic": entry}
    raw = str(entry.get("direction_semantics") or "unspecified").strip()
    semantic = str(entry.get("semantic", entry.get("meaning", ""))).strip()
    if raw == "unspecified":
        return "unspecified"
    if raw == "none_at_code_level":
        if semantic != "走滑断层":
            raise ValueError("direction-free parent requires semantic=走滑断层")
        if entry.get("segment_refinement_policy") != "preserve_directional_evidence":
            raise ValueError(
                "direction-free parent requires segment_refinement_policy="
                "preserve_directional_evidence")
        return "parent_only"
    if raw == "left_right_at_code_level":
        if semantic not in ("左型走滑断层", "右型走滑断层"):
            raise ValueError(
                "left_right_at_code_level requires a left- or right-lateral semantic")
        return "directional"
    raise ValueError(f"unsupported direction_semantics: {raw!r}")


def load_gzeeb_semantics(sheet_root, sheet_key: str):
    """装载图幅 GZEEB/GZELD 码义注册表。

    返回 (gsem: dict, gzeld_sem: dict)——gsem 键=两位码，值=dict 含
    semantic/meaning 字段（或直接字符串）；gzeld_sem 键=GZELD 码值。
    """
    _cands = [
        Path(sheet_root) / f"fault_semantics_{sheet_key}.json",
        Path(sheet_root) / "data" / "gzeeb_codes.json",
    ]
    sem_p = None
    for _c in _cands:
        if _c.exists():
            sem_p = str(_c)
            break
    if sem_p is None:
        # 2026-10-02 用户对齐裁定：无图幅注册表 → 空语义（库尔干码义
        # 不套他幅）；未注册码的语义由本幅 MLE 数据模式提案、用户裁定
        # 后写入图幅注册表
        return {}, {}
    sem_j = json.load(open(sem_p, encoding="utf-8"))
    gsem = dict(sem_j.get("gzeeb_semantics") or sem_j.get("codes") or {})
    gzeld_sem = dict(sem_j.get("gzeld_semantics", {}))
    return gsem, gzeld_sem


def load_gzeld_global_priors() -> dict:
    """GZELD 运动学全局先验（2026-10-04 用户裁定：101=压性、102=张性、
    103=右行走滑、104=左行走滑——全局默认层）。返回 {码值: 语义}；
    图幅注册表裁定仍优先于本层，统计推导让位于本层。"""
    from ..data import data_path
    try:
        j = json.load(open(data_path("gzeld_codes.json"), encoding="utf-8"))
    except Exception:
        return {}
    out = {}
    for code, entry in (j.get("gzeld_semantics") or {}).items():
        if isinstance(entry, dict):
            out[str(code)] = entry.get("semantic", entry.get("meaning", ""))
        else:
            out[str(code)] = str(entry)
    return out


def reverse_codes(gsem: dict, norm_sem) -> set:
    """逆断层期望码集（aux 互验基准，注册表驱动）：语义 ∈ {逆断层,
    推覆体边界} 的码——推覆=逆冲分量，aux 组期望逆判。
    """
    out = set()
    for code, entry in gsem.items():
        if not isinstance(entry, dict):
            continue
        sem = norm_sem(entry.get("semantic", entry.get("meaning", "")))
        if sem in ("逆断层", "推覆体边界"):
            out.add(str(code))
    return out


def activity_codes(gsem: dict, norm_sem) -> set:
    """活动断层码集（活动性层，注册表驱动）：语义=活动断层的码。"""
    out = set()
    for code, entry in gsem.items():
        if not isinstance(entry, dict):
            continue
        sem = norm_sem(entry.get("semantic", entry.get("meaning", "")))
        if sem == "活动断层":
            out.add(str(code))
    return out
