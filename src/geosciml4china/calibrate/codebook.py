# -*- coding: utf-8 -*-
"""图幅 codebook（编码-地质语义映射表，2026-10-06 用户裁定）：

    「geosciml4china 完成编码-地质语义解析后，应以 json 格式输出映射表，
     并允许用户修改 json，后续转换 geosciml 应建立在这个 json 基础上。
     这个 json 文件就是 codebook」

**codebook_<key>.json 就是 codebook**——L2 码级语义的单一权威工件：
  · 生产：校准域产物（code_semantics_map/boundary_semantics_map/
    gzeld_semantics_map 三 CSV）+ 图幅注册表 + 包数据全局先验合并生成；
  · 用户修改：直接编辑 JSON（user_semantic/user_note 字段跨轮保留）；
  · 消费：convert.build 以 codebook 为唯一语义基础；codebook 缺席时回退
    现行 L1 通道（向后兼容，PyPI/CI 极简环境不受影响）。

  接触/断层域（2026-11-21最新裁定）：段级视觉与自支持先形成DecisionRecord，
  再按semantic非空段经验MLE拟合codebook；注册表和早先人工仅核验。
  断层未知段不进入N(k,z)或其分母，码级多数类不得回填未知段。

管线钩子：② 校准阶段末尾（终态物化后）重新生成并保留用户编辑。
CLI: g4c codebook --sheet K（重新生成 + 摘要）。
"""
from __future__ import annotations

import argparse
import datetime
from collections import Counter
from dataclasses import replace
import json
from pathlib import Path

import pandas as pd

from ..data import data_path
from ..sheets import get_sheet
from .graphics import GraphicEvidence
from .visual_semantics import (SemanticDecision, VisualSemantic,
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
            _mo = grp["semantic"].dropna().mode() if "semantic" in df.columns \
                else pd.Series(dtype=str)
            sem = str(_mo.iloc[0]) if len(_mo) else ""
            # GZCE 词表码义=静态词表先验（folds.py 词表驱动域），同标
            # code_prior——不冒充图幅裁定注册表
            fam_d[_norm_code(code)] = {
                "semantic": sem, "source": "code_prior",
                "segs": int(len(grp)), "confidence": "",
                "user_semantic": "", "user_note": "",
            }
        out["GZCE"] = fam_d
    return out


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
        df = pd.read_csv(p, dtype=str)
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
                      ("GZELD", "gzeld_semantics")):
        fam_d = {}
        for code, ent in (j.get(jkey) or {}).items():
            sem = ent.get("semantic", ent) if isinstance(ent, dict) else str(ent)
            note = ent.get("verdict", "") if isinstance(ent, dict) else ""
            fam_d[_norm_code(code)] = {
                "semantic": str(sem).strip(), "source": "registry",
                "segs": 0, "confidence": "adjudicated",
                "user_semantic": "", "user_note": str(note)[:200],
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


def _fit_gzbd_from_decisions(codes: dict, root: Path, sheet_key: str) -> None:
    """Update GZBD distributions from a frozen DecisionRecord store, if present."""
    from .decisions import decision_store_path, load_decision_store, records_by_domain
    path = decision_store_path(root, sheet_key)
    if not path.exists():
        return
    store = load_decision_store(root, sheet_key)
    records = list(records_by_domain(store, "GZBD").values())
    grouped: dict[str, list] = {}
    for record in records:
        if record.semantic:
            grouped.setdefault(record.calibrated_code, []).append(record)
    for code, items in grouped.items():
        counts: dict[str, int] = {}
        for record in items:
            counts[record.semantic] = counts.get(record.semantic, 0) + 1
        total = len(items)
        semantic, n_top = max(counts.items(), key=lambda kv: kv[1])
        entry = dict(codes.setdefault("GZBD", {}).get(code, {}))
        entry.update({
            "semantic": semantic, "source": "MLE精化", "segs": total,
            "confidence": (f"强证({total}段·{n_top / total * 100:.0f}%)"
                           if total >= 10 or n_top / total >= 0.25
                           else f"薄证({total}段·{n_top / total * 100:.0f}%)"),
            "label_distribution": "；".join(
                f"{label}×{n}" for label, n in sorted(
                    counts.items(), key=lambda kv: -kv[1])),
            "divergent_segs": sum(r.review_required for r in items),
        })
        codes["GZBD"][code] = entry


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
        if record.native_code:
            grouped.setdefault(record.native_code, []).append(record)
    for code, items in grouped.items():
        eligible = [r for r in items if r.semantic and r.status != "unresolved"]
        entry = dict(codes.setdefault("GZEEB", {}).get(code, {}))
        if str(entry.get("source") or "") == "registry" and entry.get("semantic"):
            entry["validation_semantic"] = str(entry.get("semantic") or "")
            entry["validation_source"] = "registry"
        counts: dict[str, int] = {}
        for record in eligible:
            counts[record.semantic] = counts.get(record.semantic, 0) + 1
        top_n = max(counts.values(), default=0)
        winners = [label for label, n in counts.items() if n == top_n]
        resolved = len(winners) == 1 and top_n > 0
        families = Counter(r.visual_family or "未登记视觉族" for r in eligible)
        entry.update({
            "semantic": winners[0] if resolved else "",
            "source": "MLE精化" if resolved else "MLE未决",
            "segs": len(eligible),
            "native_total": len(items),
            "excluded_unresolved": len(items) - len(eligible),
            "sample_policy": "native_code; semantic_nonblank_only",
            "confidence": ((f"强证({len(eligible)}段·{top_n / len(eligible) * 100:.0f}%)"
                            if len(eligible) >= 10 or top_n / len(eligible) >= 0.25
                            else f"薄证({len(eligible)}段·{top_n / len(eligible) * 100:.0f}%)")
                           if resolved else "未决（无有效段或最高票并列）"),
            "label_distribution": "；".join(
                f"{label}×{n}" for label, n in sorted(
                    counts.items(), key=lambda kv: (-kv[1], kv[0]))),
            "visual_family_distribution": "；".join(
                f"{label}×{n}" for label, n in sorted(families.items())),
            "mle_tie": len(winners) > 1,
            "divergent_segs": sum(r.review_required for r in eligible),
        })
        codes["GZEEB"][code] = entry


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
            continue
        if fam == "GZEEB":
            for code, ent in fam_d.items():
                current = dst.setdefault(code, {})
                if str(current.get("source") or "").startswith("MLE"):
                    current["validation_semantic"] = str(ent.get("semantic") or "")
                    current["validation_source"] = "registry"
                    current["validation_note"] = str(ent.get("note") or ent.get("user_note") or "")
                else:
                    # 旧项目尚无断层DecisionRecord时保留兼容注册表；一旦该码
                    # 由段级分布拟合，注册表只作validation，不再覆盖MLE。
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

    decision_link = None
    from .decisions import decision_store_path
    ds_path = decision_store_path(root, sheet_key)
    if ds_path.exists():
        ds_payload = json.loads(ds_path.read_text(encoding="utf-8"))
        decision_link = {"path": ds_path.name,
                         "sha256": ds_payload.get("store_sha256", "")}

    cb = {
        "codebook": CODEBOOK_SCHEMA,
        "sheet": sheet_key,
        "generated": datetime.datetime.now().isoformat(timespec="seconds"),
        # GZBD/GZEEB均由段级视觉与自支持决策拟合；注册表仅核验。
        # GZEEB未知段保持空语义并排除MLE，码级多数类不得回填。
        "authority": "GZBD/GZEEB：段级decisive graphic-library evidence + self-support "
                     "> registry/早先人工（仅核验）；codebook按semantic非空段经验MLE拟合，"
                     "未知段不参与；GZBBGA/GZCE保留registry/user_semantic权威",
        "contact_authority": "graphic_primary_with_prior_human_and_self_support_as_validation",
        "fault_authority": "segment_visual_self_support_then_native_code_empirical_MLE_exclude_unresolved",
        "decision_store": decision_link,
        "codes": codes,
    }
    p = codebook_path(root, sheet_key)
    p.write_text(json.dumps(cb, ensure_ascii=False, indent=1),
                 encoding="utf-8")
    return cb


def semantic_of(cb: dict | None, family: str, code) -> str:
    """codebook 语义解析（消费侧唯一入口）：registry > user > 校准推导。"""
    if not cb:
        return ""
    ent = ((cb.get("codes") or {}).get(family) or {}).get(_norm_code(code))
    if not ent:
        return ""
    if ent.get("source") == "registry":
        return str(ent.get("semantic") or "").strip()
    u = str(ent.get("user_semantic") or "").strip()
    if u and u not in ("nan", "None"):
        return u
    return str(ent.get("semantic") or "").strip()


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


def decision_with_graphic(cb: dict | None, family: str, code,
                          graphic: GraphicEvidence | None = None,
                          fallback: str = "", *,
                          resolve_code_semantic: bool = True,
                          feature_human_semantic: str = "",
                          feature_negated_semantics=()) -> SemanticDecision:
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
    if graphic is not None and graphic.decisive:
        # 产状的唯一 Subgraph 形态可作直判；界线/断层注册语义还必须有
        # sha256/form 守卫，否则只保留码义或自支持结果。
        is_line_registry = (graphic.domain in ("contact", "fault")
                            or graphic.source.startswith("linestyle_library_registry"))
        if not is_line_registry or graphic.guard:
            product_override = graphic.semantic
    if graphic is None:
        visual = VisualSemantic(domain="", status="unresolved", family="",
                                visual_semantic="")
    else:
        status = graphic.visual_status or graphic.status
        visual_family = graphic.visual_family or graphic.form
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
        # 段级证据先决策，码级分布随后拟合codebook。GZBD允许已拟合码义在
        # 候选闭包内补缺；GZEEB严禁码级多数类回填未知段——未知段保持空语义，
        # 因而不进入codebook经验MLE。注册表/早先人工只作核验和张力登记。
        entry = ((cb.get("codes") or {}).get(family) or {}).get(_norm_code(code)) \
            if cb else None
        calibrated_sem = (str((entry or {}).get("semantic") or "").strip()
                          if family == "GZBD" and entry
                          and (entry or {}).get("source") != "registry"
                          and resolve_code_semantic else "")
        support = (str(fallback or "") if family == "GZEEB" else
                   ("" if human_label else str(fallback or "")))
        decision = integrate_visual_semantics(
            visual, host_code=code,
            self_support_semantic=support,
            prior_semantic=((calibrated_sem or support) if family == "GZBD" else ""),
            product_override=(product_override if graphic is not None else None))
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
                          feature_negated_semantics=()) -> str:
    """统一权威梯的单一实现（标定与转换两阶段同序，2026-11 审计定版）：

    逐要素人工裁定（非接触域） > 图幅码级注册/用户裁定（非接触域）；
    接触域则由 decisive 图形库证据标定 codebook 并主判，自支持和早先人工
    只核验、发现和标识矛盾。无决定性视觉时，自支持仍可作为语境候选。
    静态先验与 L1 回退居后。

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
        feature_negated_semantics=feature_negated_semantics).semantic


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
