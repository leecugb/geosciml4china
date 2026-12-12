"""Immutable feature-level decisions and codebook fitting products.

The store is built after upstream calibration.  It consumes graphic evidence,
self-support labels and the current codebook model, then freezes one decision
per native feature.  Conversion must consume this store rather than refit it.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Mapping

from . import codebook as _codebook
from .aux_segments import association_by_aux, triplet_segment_ids
from .graphics import (GraphicEvidence, is_nappe_semantic, nappe_line_support,
                       read_graphic_evidence, revived_line_support)
from .fault_overlap import fault_overlap_columns_confirmed, fault_overlap_evidence_refs
from .fault_linestyles import inferred_linestyle_supported
from .relations import semantic_relation
from .visual_semantics import enforce_contact_evidence

SCHEMA = "geosciml4china/decision-store/v2"
LEGACY_SCHEMAS = ("geosciml4china/decision-store/v1",)
UNRESOLVED_LABEL = "未解析（候选证据不足）"


def apply_fault_name_priority(decision, *, fault_name: str, name_semantic: str,
                              other_semantics=()):
    """Freeze the complete attribute declaration above other segment evidence.

    Explicit feature-level human rulings are handled by the caller's separate
    channel. Graphic/codebook/auxiliary counter-evidence is not deleted: any
    distinct component keeps the record in review. Declared nappe, revived and
    activity line-style gates are still applied before the record is emitted.
    """
    name = str(name_semantic or "").strip()
    if not name:
        return decision
    from .gzeeb import fault_name_semantic_relation
    from .visual_semantics import is_first_visual_semantic

    if decision.source == "visual_semantics" and is_first_visual_semantic(decision.semantic):
        relation = fault_name_semantic_relation(fault_name, name)
        note = (f"原生线形/子图第一视觉语义优先（{decision.semantic}）；"
                f"断层名 {fault_name}→{name} 仅核验")
        if relation == "distinct":
            return replace(
                decision, relation="tension", review_required=True,
                note=(str(decision.note or "") + "；" + note + "，保留冲突").strip("；"))
        return replace(
            decision, relation="visual_first_validated" if decision.relation != "tension"
            else "tension",
            note=(str(decision.note or "") + "；" + note).strip("；"))

    others = [decision.semantic, *(str(s or "") for s in other_semantics)]
    relations = [fault_name_semantic_relation(fault_name, semantic)
                 for semantic in others if str(semantic or "").strip()]
    tension = decision.relation == "tension" or "distinct" in relations
    note = (f"断层名完整性质语义绝对优先（{fault_name}→{name}）；"
            "其他证据仅互证/冲突登记")
    return replace(
        decision, semantic=name, source="self_support",
        relation="tension" if tension else "fault_name_priority",
        review_required=tension,
        note=(str(decision.note or "") + "；" + note).strip("；"))


def _sha(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class DecisionRecord:
    domain: str
    feature_id: int
    native_code: str
    calibrated_code: str
    visual_family: str = ""
    visual_level: str = ""
    attribute_level: str = ""
    level_relation: str = ""
    own_segment_semantic: str = ""
    evidence_votes: tuple[tuple[str, float], ...] = ()
    aux_verdict: str = ""
    aux_vote_weight: float = 0.0
    aux_strength: str = "not_evaluated"
    aux_group_count: int = 0
    weak_aux_evidence: tuple[str, ...] = ()
    name_semantic: str = ""
    name_semantic_relation: str = ""
    code_signature_hit: bool = False
    cover_evidence_kind: str = ""
    cover_edge_distance_m: float | None = None
    cover_shared_boundary_m: float = 0.0
    cover_contact_type: str = ""
    candidates: tuple[str, ...] = field(default_factory=tuple)
    graphic_semantic: str = ""
    self_support_semantic: str = ""
    semantic: str = ""
    status: str = "unresolved"
    source: str = "unresolved"
    relation: str = "unresolved"
    review_required: bool = True
    evidence_refs: tuple[str, ...] = field(default_factory=tuple)
    conflict_refs: tuple[str, ...] = field(default_factory=tuple)
    decision_hash: str = ""

    def payload(self) -> dict[str, Any]:
        return {
            "domain": self.domain, "feature_id": self.feature_id,
            "native_code": self.native_code, "calibrated_code": self.calibrated_code,
            "visual_family": self.visual_family,
            "visual_level": self.visual_level,
            "attribute_level": self.attribute_level,
            "level_relation": self.level_relation,
            "own_segment_semantic": self.own_segment_semantic,
            "evidence_votes": [list(x) for x in self.evidence_votes],
            "aux_verdict": self.aux_verdict,
            "aux_vote_weight": self.aux_vote_weight,
            "aux_strength": self.aux_strength,
            "aux_group_count": self.aux_group_count,
            "weak_aux_evidence": list(self.weak_aux_evidence),
            "name_semantic": self.name_semantic,
            "name_semantic_relation": self.name_semantic_relation,
            "code_signature_hit": self.code_signature_hit,
            "cover_evidence_kind": self.cover_evidence_kind,
            "cover_edge_distance_m": self.cover_edge_distance_m,
            "cover_shared_boundary_m": self.cover_shared_boundary_m,
            "cover_contact_type": self.cover_contact_type,
            "candidates": list(self.candidates),
            "graphic_semantic": self.graphic_semantic,
            "self_support_semantic": self.self_support_semantic,
            "semantic": self.semantic, "status": self.status,
            "source": self.source, "relation": self.relation,
            "review_required": self.review_required,
            "evidence_refs": list(self.evidence_refs),
            "conflict_refs": list(self.conflict_refs),
        }

    def with_hash(self) -> "DecisionRecord":
        return DecisionRecord(**self.payload(), decision_hash=_sha(self.payload()))

    def to_dict(self) -> dict[str, Any]:
        return {**self.payload(), "decision_hash": self.decision_hash}

    @staticmethod
    def from_dict(value: Mapping[str, Any]) -> "DecisionRecord":
        return DecisionRecord(
            domain=str(value["domain"]), feature_id=int(value["feature_id"]),
            native_code=str(value.get("native_code") or ""),
            calibrated_code=str(value.get("calibrated_code") or ""),
            visual_family=str(value.get("visual_family") or ""),
            visual_level=str(value.get("visual_level") or ""),
            attribute_level=str(value.get("attribute_level") or ""),
            level_relation=str(value.get("level_relation") or ""),
            own_segment_semantic=str(value.get("own_segment_semantic") or ""),
            evidence_votes=tuple((str(x[0]), float(x[1]))
                                 for x in (value.get("evidence_votes") or ())),
            aux_verdict=str(value.get("aux_verdict") or ""),
            aux_vote_weight=float(value.get("aux_vote_weight") or 0.0),
            aux_strength=str(value.get("aux_strength") or "not_evaluated"),
            aux_group_count=int(value.get("aux_group_count") or 0),
            weak_aux_evidence=tuple(value.get("weak_aux_evidence") or ()),
            name_semantic=str(value.get("name_semantic") or ""),
            name_semantic_relation=str(value.get("name_semantic_relation") or ""),
            code_signature_hit=(str(value.get("code_signature_hit", False)).lower()
                                in ("1", "true", "yes")),
            cover_evidence_kind=str(value.get("cover_evidence_kind") or ""),
            cover_edge_distance_m=(float(value["cover_edge_distance_m"])
                                   if value.get("cover_edge_distance_m") not in (None, "")
                                   else None),
            cover_shared_boundary_m=float(value.get("cover_shared_boundary_m") or 0.0),
            cover_contact_type=str(value.get("cover_contact_type") or ""),
            candidates=tuple(value.get("candidates") or ()),
            graphic_semantic=str(value.get("graphic_semantic") or ""),
            self_support_semantic=str(value.get("self_support_semantic") or ""),
            semantic=str(value.get("semantic") or ""),
            status=str(value.get("status") or "unresolved"),
            source=str(value.get("source") or "unresolved"),
            relation=str(value.get("relation") or "unresolved"),
            review_required=bool(value.get("review_required", True)),
            evidence_refs=tuple(value.get("evidence_refs") or ()),
            conflict_refs=tuple(value.get("conflict_refs") or ()),
            decision_hash=str(value.get("decision_hash") or ""),
        )

    @property
    def generic_fault_fallback(self) -> bool:
        """Broad product fallback, never positive evidence for a fault subtype."""
        return (self.domain == "GZEEB" and not self.semantic
                and self.product_semantic == "断层泛称")

    @property
    def product_semantic(self) -> str:
        if self.domain in ("GZBD", "GZBBGA") and self.status == "review":
            # Review preserves a candidate for experts, but it is not a resolved
            # geological assertion and must not enter GeoSciML/codebook products.
            # For attitudes this also blocks an unregistered Subgraph from
            # acquiring a concrete product type through host/code priors.
            return ""
        if self.domain == "GZEEB" and not self.semantic:
            # 未判性质不等于删除断层对象：产品落泛称，但空semantic和
            # unresolved状态保证它不参与codebook标定。
            return "断层泛称"
        return self.semantic or (UNRESOLVED_LABEL if self.candidates else "")


def _feature_human(verdict: str, sem_label: str, code_sem: str) -> str:
    verdict = str(verdict or "")
    if verdict not in ("用户裁定改码", "用户裁定语义（编图错误）", "用户裁定语义"):
        return ""
    if sem_label == "实测地质界线" and code_sem:
        return code_sem
    return str(sem_label or "")


def _attitude_human(verdict: str, sem_type: str) -> str:
    text = str(verdict or "")
    return (str(sem_type or "") if text and "裁定" in text
            and "待裁定" not in text and "未裁定" not in text else "")


def fault_override_negations(override: Mapping[str, Any]) -> tuple[str, ...]:
    """Read explicit negative feature rulings independently of broad compatibility."""
    negated = {str(x or "").strip() for x in (override.get("negated_semantics") or [])
               if str(x or "").strip()}
    text = "；".join(str(override.get(k) or "") for k in
                     ("evidence", "effective_semantic", "structural_note"))
    for semantic in ("推覆体边界", "逆断层", "正断层", "复活断层", "推测断层",
                     "推测左型走滑断层", "推测右型走滑断层",
                     "左型走滑断层", "右型走滑断层", "走滑断层", "活动断层"):
        if f"不属于{semantic}" in text or f"否定{semantic}" in text:
            negated.add(semantic)
    return tuple(sorted(negated))


def parse_evidence_votes(text: Any) -> tuple[tuple[str, float], ...]:
    out = []
    for item in str(text or "").split("；"):
        if "=" not in item:
            continue
        label, raw = item.rsplit("=", 1)
        try:
            out.append((label.strip(), float(raw.strip().split("（")[0])))
        except (TypeError, ValueError):
            continue
    return tuple(out)


def _store_payload(sheet_key: str, codebook_path: Path, codebook_hash: str,
                   records: list[DecisionRecord]) -> dict[str, Any]:
    return {
        "schema": SCHEMA, "sheet": sheet_key,
        "generated": datetime.datetime.now().isoformat(timespec="seconds"),
        "model": {"codebook": codebook_path.name, "sha256": codebook_hash},
        "decisions": [r.to_dict() for r in records],
    }


def decision_store_path(root: Path, sheet_key: str) -> Path:
    return root / f"decisions_{sheet_key}.json"


def _side_codes_present(value) -> bool:
    if isinstance(value, (list, tuple, set)):
        return any(str(v or "").strip() for v in value)
    try:
        values = json.loads(str(value or "[]"))
    except (TypeError, ValueError, json.JSONDecodeError):
        return False
    return isinstance(values, list) and any(str(v or "").strip() for v in values)


def _side_entity_evidence_confirmed(row, side_row) -> bool:
    """Validate persisted two-side probes and the actual upstream side rule."""
    if side_row is None:
        return False
    left = _side_codes_present(side_row.get("left_codes"))
    right = _side_codes_present(side_row.get("right_codes"))
    method = str(side_row.get("probe_method") or "")
    if method:
        if method != "normal_ray_first_interval_v1":
            return False
        try:
            left_valid = int(float(side_row.get("left_valid_station_count") or 0))
            right_valid = int(float(side_row.get("right_valid_station_count") or 0))
        except (TypeError, ValueError):
            return False
        if left_valid < 1 or right_valid < 1:
            return False
    evidence = str(row.get("证据") or "")
    status = str(row.get("状态") or "")
    semantic = str(row.get("原标定语义") or row.get("标定语义") or "")
    if semantic.startswith("水体边界") or semantic.startswith("水体界线"):
        # The matched native water polygon is one entity; at least one probed
        # adjacent land unit is required as the other. Empty evidence is not
        # allowed to borrow the native 00 code as a water-body substitute.
        return "水体边界核验" in evidence and (left or right)
    side_rule = ("(单实线两侧单元规则:" in evidence
                 or status.startswith("用户裁定语义"))
    return left and right and side_rule


def line_aux_hook_evidence_refs(root: Path, sheet_key: str) -> dict[int, list[str]]:
    """Bind 098 hook evidence to native fault-segment DecisionRecords.

    Missing tables are legal for projects without 098.  Existing tables must
    contain valid ``seg`` and ``hook_id`` fields; malformed evidence fails
    closed instead of silently producing a resolved strike-slip label without
    a native provenance path.
    """
    path = Path(root) / f"_line_aux_slip_{sheet_key}.csv"
    if not path.exists():
        return {}
    import pandas as pd
    frame = pd.read_csv(path, dtype=str).fillna("")
    missing = {"seg", "hook_id"} - set(frame.columns)
    if missing:
        raise ValueError(f"missing line-aux hook columns {sorted(missing)}: {path}")
    refs: dict[int, list[str]] = {}
    for _, row in frame.iterrows():
        try:
            segment = int(row["seg"])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"invalid line-aux hook segment {row.get('seg')!r}: {path}") from exc
        hook_id = str(row["hook_id"]).strip()
        if not hook_id:
            raise ValueError(f"blank line-aux hook_id: {path}")
        sense = str(row.get("sense") or "走滑")
        refs.setdefault(segment, []).append(
            f"{path.name}#{hook_id}（{sense}；LDZOFBB098.WL#{hook_id}）")
    return refs


def strike_slip_sense_evidence(root: Path, sheet_key: str) -> dict[int, tuple[str, tuple[str, ...]]]:
    """Return unique native hook sense and evidence refs per fault segment.

    Certainty (for example a dashed line) and kinematic sense are independent
    axes. Mixed left/right evidence remains an explicit non-result rather than
    being resolved by vote. Both 098 line hooks and point-layer hook pairs are
    accepted only through their existing decoded products.
    """
    import pandas as pd

    grouped: dict[int, dict[str, set[str] | list[str]]] = {}

    def add(segment: int, sense: str, ref: str) -> None:
        entry = grouped.setdefault(segment, {"senses": set(), "refs": []})
        if sense in ("左行", "右行"):
            entry["senses"].add(sense)
        if ref and ref not in entry["refs"]:
            entry["refs"].append(ref)

    line_path = Path(root) / f"_line_aux_slip_{sheet_key}.csv"
    if line_path.exists():
        frame = pd.read_csv(line_path, dtype=str).fillna("")
        for _, row in frame.iterrows():
            segment = int(row["seg"])
            sense = str(row.get("sense") or "").strip()
            hook_id = str(row.get("hook_id") or "").strip()
            add(segment, sense,
                f"{line_path.name}#{hook_id}（{sense}；LDZOFBB098.WL#{hook_id}）")
    point_path = Path(root) / f"_fault_hooks_{sheet_key}.csv"
    if point_path.exists():
        frame = pd.read_csv(point_path, dtype=str).fillna("")
        if len(frame) and not {"segs", "sense"}.issubset(frame.columns):
            raise ValueError(f"missing point-hook segs/sense columns: {point_path}")
        for _, row in frame.iterrows():
            sense = str(row.get("sense") or "").strip()
            pair = "/".join(str(row.get(key) or "").strip() for key in ("id1", "id2")
                            if str(row.get(key) or "").strip())
            for value in str(row.get("segs") or "").split(","):
                if value.strip():
                    add(int(value), sense, f"{point_path.name}#{pair}（{sense}）")
    result = {}
    for segment, entry in grouped.items():
        senses = entry["senses"]
        sense = next(iter(senses)) if len(senses) == 1 else ""
        result[segment] = (sense, tuple(entry["refs"]))
    return result


def apply_inferred_strike_slip_composite(decision, sense: str, *, note: str = ""):
    """Combine independent dashed certainty and a unique native hook sense."""
    if decision.semantic != "推测断层" or sense not in ("左行", "右行"):
        return decision
    semantic = f"推测{sense[0]}型走滑断层"
    return replace(
        decision, semantic=semantic, source="visual_semantics",
        relation=("visual_first_validated" if decision.relation != "tension" else "tension"),
        note=(str(note or decision.note)
              + f"；纯虚线确定性与合法钩旋向（{sense}）分轴合并为{semantic}，"
                "不是非走滑语义携带钩证据").strip("；"))


def enforce_inferred_linestyle(decision, visual_family, *, note: str = ""):
    """Reject 推测断层 when its required dashed line style is absent.

    Cover and code-signature evidence remains in the record, but cannot turn a
    solid or pulsating-contact line into a direct inferred-fault product.
    """
    if decision.semantic != "推测断层" or inferred_linestyle_supported(visual_family):
        return decision
    return replace(
        decision, semantic="", source="unresolved",
        relation="inferred_linetype_required", review_required=True,
        note=(str(note or decision.note)
              + "；推测断层需要纯虚线或已声明虚线变体支持；第四系覆盖、"
                "码级分布和码级签名不得替代线形").strip("；"))


def apply_code_signature_provenance(decision, *, signature_hit: bool, graphic):
    """Separate independent dashed evidence from code-level signature proposals.

    A decisive, guarded dashed visual family is independent visual evidence and
    may enter MLE as ``visual_semantics``.  The code-level burial signature is
    retained as validation only.  Without that direct visual support, the source
    remains ``code_signature`` and is excluded from independent MLE samples.
    """
    if not signature_hit or decision.semantic != "推测断层":
        return decision
    if graphic is not None and graphic.decisive and inferred_linestyle_supported(
            graphic.visual_family):
        return replace(
            decision, source="visual_semantics",
            relation=("visual_linestyle" if decision.relation != "tension"
                      else decision.relation),
            note=(decision.note
                  + "；纯虚线为独立视觉证据，码级签名仅作核验").strip("；"))
    return replace(
        decision, source="code_signature",
        relation=("tension" if decision.relation == "tension"
                  else "code_level_signature"),
        note=(decision.note
              + "；码级推测签名不作为独立MLE样本").strip("；"))


def build_decision_store(sheet_key: str, out_dir=None) -> dict[str, Any]:
    """Fit and freeze feature decisions for GZBD/GZEEB/GZBBGA."""
    from ..convert import sources
    from ..sheets import get_sheet

    sh = get_sheet(sheet_key)
    root = Path(out_dir) if out_dir else Path(sh.root)
    cb_path = _codebook.codebook_path(root, sheet_key)
    cb = _codebook.load_codebook(root, sheet_key)
    if cb is None:
        raise FileNotFoundError(f"build codebook first: {cb_path}")
    cb_hash = _sha(cb)
    sources.init_sheet(sheet_key) if hasattr(sources, "init_sheet") else None
    from ..convert import config
    config.init_sheet(sheet_key)
    records: list[DecisionRecord] = []
    ablate = frozenset(x.strip() for x in os.environ.get("G4C_ABLATE", "").split(",")
                       if x.strip())

    # GZBD: native code and earlier effective code are both preserved; the
    # latter is the current model key, never an independent source of truth.
    path = root / "_gzbd_semantic_interpretation.csv"
    if path.exists():
        import pandas as pd
        frame = pd.read_csv(path, dtype=str).fillna("")
        evidence = read_graphic_evidence(path)
        side_rows = {}
        sides_path = root / "_boundary_sides.csv"
        if sides_path.exists():
            side_frame = pd.read_csv(sides_path, dtype=str).fillna("")
            side_rows = {int(r["idx"]): r for _, r in side_frame.iterrows()}
        for _, row in frame.iterrows():
            idx = int(row["idx"])
            native = str(row.get("GZBD原码") or "")
            code = str(row.get("GZBD_eff") or native)
            # L3 code inheritance is a model proposal, not segment evidence.
            # Consume the pre-inheritance label so a fitted code semantic is
            # explicitly marked code_prior+review instead of masquerading as
            # independent self-support and re-entering MLE as its own proof.
            fallback = (str(row["原标定语义"] or "") if "原标定语义" in row
                        else str(row.get("标定语义") or ""))
            code_sem = _codebook.semantic_of(cb, "GZBD", code)
            graphic = evidence.get(idx)
            feature_human = _feature_human(row.get("状态"), fallback, code_sem)
            fault_overlap_ok = fault_overlap_columns_confirmed(row)
            side_entities_ok = _side_entity_evidence_confirmed(
                row, side_rows.get(idx))
            decision = _codebook.decision_with_graphic(
                cb, "GZBD", code, graphic, fallback=fallback,
                feature_human_semantic=feature_human,
                fault_overlap_confirmed=fault_overlap_ok,
                side_entities_confirmed=side_entities_ok)
            if str(row.get("状态") or "") in (
                    "用户裁定语义（编图错误）", "用户裁定语义") and feature_human:
                _is_error = str(row.get("状态") or "") == "用户裁定语义（编图错误）"
                decision = replace(
                    decision, semantic=feature_human, source="human_ruling",
                    relation=("confirmed_cartographic_error" if _is_error else "human_ruling"),
                    review_required=False,
                    note=("用户确认原生图形为编图错误；采用裁定语义，原生图形与编码保留"
                          if _is_error else "用户按两侧地质证据作出段级语义裁定；原生图形与编码保留"))
            elif str(row.get("状态") or "") == "用户裁定语义（编图错误）":
                # Confirmed source defect without a geological type ruling:
                # close the source-quality question but keep contactType unknown.
                decision = replace(
                    decision, semantic="", source="human_ruling",
                    relation="confirmed_cartographic_error", review_required=False,
                    note="专家确认编图错误，但未给出接触类型；语义保持unknown，原码与图形保留")
            if (not feature_human and "不整合接触" in str(fallback or "")
                    and "先验建议" in str(fallback or "")):
                # Do not let a code-level conformable prior overwrite a strict
                # depositional-gap result. The unconformity subtype stays open.
                decision = replace(
                    decision, semantic="", source="unresolved",
                    relation="unresolved_unconformity_subtype", review_required=True,
                    note=("严格时代间断排除整合；不整合族级建议保留，"
                          "角度／平行细分需独立线形或人工裁定；"
                          + str(fallback or "")))
            decision = enforce_contact_evidence(
                decision, fault_overlap_confirmed=fault_overlap_ok,
                guarded_graphic_semantic=(graphic.semantic
                                          if graphic is not None and graphic.decisive
                                          and graphic.guard else ""),
                side_entities_confirmed=side_entities_ok,
                side_entity_semantic=fallback)
            refs = [f"{path.name}#{idx}"]
            refs.extend(fault_overlap_evidence_refs(row))
            if side_entities_ok:
                refs.append(f"_boundary_sides.csv#{idx}")
                if (root / "_boundary_probe_stations.csv").exists():
                    refs.append(f"_boundary_probe_stations.csv#idx={idx}")
            if graphic is not None and graphic.ref:
                refs.append(graphic.ref + ("@" + graphic.fingerprint[:12]
                                           if graphic.fingerprint else ""))
            if decision.relation in ("confirmed_cartographic_error", "human_ruling"):
                refs.append(f"data/gzbd_overrides.json#semantic_overrides.{idx}")
            conflicts = (["prior_human_or_self_support"]
                         if decision.relation == "tension" else
                         ["confirmed_cartographic_error"]
                         if decision.relation == "confirmed_cartographic_error" else [])
            records.append(DecisionRecord(
                domain="GZBD", feature_id=idx, native_code=native,
                calibrated_code=code, visual_family=graphic.visual_family if graphic else "",
                candidates=tuple(graphic.candidates) if graphic else (),
                graphic_semantic=graphic.semantic if graphic else "",
                self_support_semantic=fallback, semantic=decision.semantic,
                status=("unresolved" if not decision.semantic else
                        "review" if decision.review_required else "resolved"),
                source=decision.source, relation=decision.relation,
                review_required=decision.review_required,
                evidence_refs=tuple(refs), conflict_refs=conflicts).with_hash())

    # GZEEB：逐段证据语义优先，码级全继承结果仅作旧版核验。新版标定CSV
    # 的evidence_semantic已扣除注册码先验；空值是合法未知，不参与codebook。
    overrides_path = root / "data" / "fault_type_overrides.json"
    fault_overrides = {}
    if overrides_path.exists():
        fault_overrides = (json.loads(overrides_path.read_text(encoding="utf-8"))
                           .get("overrides") or {})
    triplet_path = root / f"_fault_triplets_{sheet_key}.csv"
    triplet_records = []
    if triplet_path.exists():
        import pandas as pd
        triplet_records = pd.read_csv(triplet_path, dtype=str).fillna("").to_dict("records")
    tbt_path = root / f"_fault_tbt_{sheet_key}.csv"
    tbt_by_segment = {}
    if tbt_path.exists():
        import pandas as pd
        for row in pd.read_csv(tbt_path, dtype=str).fillna("").to_dict("records"):
            for seg in str(row.get("host_seg_indices") or "").split("/"):
                if seg.strip():
                    tbt_by_segment.setdefault(int(seg), []).append(str(row["tbt_id"]))
    from .gzeeb import (activity_linestyle_supported,
                        triplet_aux_vote_weights_by_segment)
    line_hook_refs = line_aux_hook_evidence_refs(root, sheet_key)
    strike_sense_evidence = strike_slip_sense_evidence(root, sheet_key)
    aux_status = {}
    aux_assoc_by_id = {}
    aux_band_status = {}
    aux_point_path = root / f"fault_aux_{sheet_key}.csv"
    if aux_point_path.exists():
        import pandas as pd
        _aux_frame = pd.read_csv(aux_point_path, dtype=str).fillna("")
        aux_assoc_by_id = association_by_aux(_aux_frame)
        aux_status = {str(r["aux_idx"]): str(r.get("direction_status") or "")
                      for _, r in _aux_frame.iterrows()}
        aux_band_status = {str(r["aux_idx"]): str(r.get("dist_band_ok") or "")
                           for _, r in _aux_frame.iterrows()}
    aux_weights = triplet_aux_vote_weights_by_segment(triplet_records, aux_assoc_by_id)
    triplets_by_segment = {}
    weak_aux_by_segment = {}
    for record in triplet_records:
        for seg in triplet_segment_ids(record, aux_assoc_by_id):
            triplets_by_segment.setdefault(seg, []).append(record)
            check = str(record.get("gzeeb_check") or "")
            weak = weak_aux_by_segment.setdefault(seg, set())
            if "降信" in check:
                weak.add(f"b{record.get('a1894')}:{check}")
            members = str(record.get("a1281") or "").split("/") + [str(record.get("a1894") or "")]
            for member in members:
                status = aux_status.get(member, "")
                if status in ("ambiguous", "unsupported"):
                    weak.add(f"aux{member}:{status}")
                if aux_band_status.get(member) == "out":
                    weak.add(f"aux{member}:dist_band_out")
    path = root / f"_gzeeb_calibration_{sheet_key}.csv"
    if path.exists():
        import pandas as pd
        frame = pd.read_csv(path, dtype=str).fillna("")
        evidence = read_graphic_evidence(path)
        for _, row in frame.iterrows():
            idx = int(row["idx"])
            native = str(row.get("GZEEB") or "")
            code = str(row.get("gzeeb_eff") or native)
            fallback = (str(row.get("evidence_semantic") or "")
                        if "evidence_semantic" in frame.columns else
                        str(row.get("own_structural_type")
                            or row.get("structural_type") or ""))
            graphic = evidence.get(idx)
            override = fault_overrides.get(str(idx)) or {}
            feature_human = (str(override.get("effective_semantic") or "")
                             if override.get("status") == "adjudicated" else "")
            negated = fault_override_negations(override)
            aux_verdict = str(row.get("aux_verdict") or "")
            decision = _codebook.decision_with_graphic(
                cb, "GZEEB", code, graphic, fallback=fallback,
                feature_human_semantic=feature_human,
                feature_negated_semantics=negated, aux_verdict=aux_verdict)
            if feature_human:
                human_relation = semantic_relation(
                    decision.semantic, feature_human, domain="fault")
                human_tension = (decision.relation == "tension"
                                 or human_relation == "distinct")
                decision = replace(
                    decision, semantic=feature_human, source="human_ruling",
                    relation="tension" if human_tension else "human_ruling",
                    review_required=human_tension,
                    note=(decision.note + "；逐要素人工裁定："
                          + str(override.get("evidence") or feature_human)
                          + f"；图形关系={human_relation}").strip("；"))
            signature_hit = (str(row.get("code_signature_hit") or "").lower()
                             in ("1", "true", "yes"))
            if "code_signature_hit" not in frame.columns:
                # Legacy calibration fallback only; current products carry the
                # explicit atom so near-edge votes cannot be mistaken for a signature.
                signature_hit = "推测断层签名" in str(row.get("checks") or "")
            if decision.semantic == "推测断层" and signature_hit:
                decision = apply_code_signature_provenance(
                    decision, signature_hit=signature_hit, graphic=graphic)
            refs = [f"{path.name}#{idx}"]
            if feature_human:
                refs.append(f"{overrides_path.relative_to(root).as_posix()}#{idx}")
            if graphic is not None and graphic.ref:
                refs.append(graphic.ref + ("@" + graphic.fingerprint[:12]
                                           if graphic.fingerprint else ""))
            fid = str(row.get("fault_id") or "")
            if triplet_path.exists() and idx not in triplets_by_segment:
                aux_verdict = ""  # 旧CSV实体级verdict不得跨段补票
            aux_weight = (aux_weights.get(idx, 2.0) if aux_verdict else 0.0)
            aux_strength = ("not_evaluated" if not aux_verdict else
                            "weak" if aux_weight < 2 else "strong")
            weak_aux = tuple(sorted(weak_aux_by_segment.get(idx, ())))
            if aux_verdict and triplet_path.exists():
                refs.append(f"{triplet_path.name}#{fid}（组合及降信证据）")
            if weak_aux and aux_point_path.exists():
                refs.append(f"{aux_point_path.name}#{fid}（弱成员状态）")
            if idx in tbt_by_segment:
                refs.append(f"{tbt_path.name}#{'/'.join(tbt_by_segment[idx])}"
                            "（deformationStyle=ductile；独立轴，不改变faultType）")
            refs.extend(line_hook_refs.get(idx, []))
            name_semantic = str(row.get("name_semantic") or "")
            name_priority = bool(name_semantic and not feature_human
                                 and "name" not in ablate)
            if name_priority:
                aux_name_semantic = {
                    "逆断层产状点": "逆断层", "正断层产状点": "正断层",
                }.get(aux_verdict, "")
                decision = apply_fault_name_priority(
                    decision, fault_name=str(row.get("fault_name") or ""),
                    name_semantic=name_semantic,
                    other_semantics=(aux_name_semantic,))
                if str(row.get("name_semantic_relation") or "") == "distinct":
                    decision = replace(
                        decision, relation="tension", review_required=True,
                        note=(decision.note + "；名称的辅助反证保留").strip("；"))
                if name_semantic in negated:
                    decision = replace(
                        decision, relation="tension", review_required=True,
                        note=(decision.note + "；人工明确否定名称语义，反证保留").strip("；"))
            name_priority_tension = decision.relation == "tension"
            activity_gate = False
            nappe_gate = False
            revived_gate = False
            activity_gate_flag = str(row.get("activity_linestyle_gate") or "").lower() \
                in ("1", "true", "yes")

            def _fault_fallback():
                """Read a fallback only after rechecking every special-line gate."""
                candidate = fallback if fallback and fallback != "断层泛称" else ""
                if activity_gate_flag:
                    return "", {"activity"}
                if candidate == "活动断层" and not activity_linestyle_supported(row):
                    return "", {"activity"}
                if is_nappe_semantic(candidate) and not nappe_line_support(graphic):
                    return "", {"nappe"}
                if candidate == "复活断层" and not revived_line_support(graphic):
                    return "", {"revived"}
                return candidate, set()

            if (decision.semantic == "活动断层"
                    and not activity_linestyle_supported(row)) or activity_gate_flag:
                activity_gate = True
                decision = replace(
                    decision, semantic="", source="unresolved",
                    relation="tension", review_required=True,
                    note=(decision.note
                          + "；活动断层需要明确的活动性样式支持，通用、无关或未注册线形"
                            "以及码级分布、第四系关系均不得替代").strip("；"))
            if is_nappe_semantic(decision.semantic) and not nappe_line_support(graphic):
                nappe_gate = True
                allowed_fallback, rejected = _fault_fallback()
                activity_gate = activity_gate or "activity" in rejected
                revived_gate = revived_gate or "revived" in rejected
                family = (graphic.visual_family if graphic is not None else "") or "未判定"
                decision = replace(
                    decision, semantic=allowed_fallback,
                    source="self_support" if allowed_fallback else "unresolved",
                    relation="tension", review_required=True,
                    note=(decision.note + f"；推覆体边界线形硬门槛不满足（{family}；"
                          f"需实线+三角齿），名称/码义/老盖新/低倾角均不得绕过；"
                          "回退候选亦须重过证据闸").strip("；"))
            if decision.semantic == "复活断层" and not revived_line_support(graphic):
                revived_gate = True
                allowed_fallback, rejected = _fault_fallback()
                activity_gate = activity_gate or "activity" in rejected
                nappe_gate = nappe_gate or "nappe" in rejected
                family = (graphic.visual_family if graphic is not None else "") or "未判定"
                decision = replace(
                    decision, semantic=allowed_fallback,
                    source="self_support" if allowed_fallback else "unresolved",
                    relation="tension", review_required=True,
                    note=(decision.note + f"；复活断层特有线形硬门槛不满足（{family}；"
                          "需实线+垂直短线），名称、码级分布和其他线形不得替代；"
                          "回退候选亦须重过证据闸").strip("；"))
            decision = enforce_inferred_linestyle(
                decision, graphic.visual_family if graphic else "", note=decision.note)
            if not name_priority:
                sense, sense_refs = strike_sense_evidence.get(idx, ("", ()))
                decision = apply_inferred_strike_slip_composite(
                    decision, sense, note=decision.note)
                if decision.semantic in ("推测左型走滑断层", "推测右型走滑断层"):
                    refs.extend(ref for ref in sense_refs if ref not in refs)
            conflicts = (["prior_human_or_self_support"]
                         if decision.relation == "tension" else [])
            if nappe_gate:
                conflicts.append("nappe_linetype_required")
            if activity_gate:
                conflicts.append("activity_linetype_required")
            if revived_gate:
                conflicts.append("revived_linetype_required")
            if decision.relation == "inferred_linetype_required":
                conflicts.append("inferred_linetype_required")
            if name_priority and name_priority_tension:
                conflicts.append("fault_name_priority_contradiction")
            if decision.semantic and decision.semantic in negated:
                conflicts.append("explicit_feature_negation")
            visual_level = graphic.visual_level if graphic else ""
            attribute_level = {"101": "一级", "102": "二级", "103": "三级"}.get(
                str(row.get("GZEEE") or ""), "")
            level_relation = ("not_evaluated" if not visual_level or not attribute_level
                              else "equivalent" if visual_level == attribute_level
                              else "tension")
            if level_relation == "tension":
                conflicts.append("graphic_vs_GZEEE_level")
            review = decision.review_required or level_relation == "tension"
            if feature_human:
                refs.append(f"data/fault_type_overrides.json#{idx}（仅核验）")
            if name_priority:
                refs.append(f"LDZOFBA003.WL:GZEAB#{idx}")
            if _codebook.has_human_ruling(cb, "GZEEB", code) \
                    and _codebook.semantic_of(cb, "GZEEB", code) == "走滑断层":
                for _registry_path in (root / f"fault_semantics_{sheet_key}.json",
                                       root / "data/gzeeb_codes.json"):
                    if _registry_path.exists():
                        refs.append(f"{_registry_path.relative_to(root).as_posix()}#{code.strip()}"
                                    "（码级走滑父类；方向仅由段级证据）")
                        break
            records.append(DecisionRecord(
                domain="GZEEB", feature_id=idx, native_code=native,
                calibrated_code=code, visual_family=graphic.visual_family if graphic else "",
                visual_level=visual_level, attribute_level=attribute_level,
                level_relation=level_relation,
                own_segment_semantic=str(row.get("own_structural_type") or ""),
                evidence_votes=parse_evidence_votes(row.get("evidence_votes")),
                aux_verdict=aux_verdict, aux_vote_weight=aux_weight,
                aux_strength=aux_strength,
                aux_group_count=len(triplets_by_segment.get(idx, [])),
                weak_aux_evidence=weak_aux,
                name_semantic=str(row.get("name_semantic") or ""),
                name_semantic_relation=str(row.get("name_semantic_relation") or ""),
                code_signature_hit=signature_hit,
                cover_evidence_kind=str(row.get("cover_evidence_kind") or ""),
                cover_edge_distance_m=(float(row["cover_edge_distance_m"])
                                       if str(row.get("cover_edge_distance_m") or "").strip()
                                       else None),
                cover_shared_boundary_m=float(row.get("cover_shared_boundary_m") or 0.0),
                cover_contact_type=str(row.get("cover_contact_type") or ""),
                candidates=tuple(graphic.candidates) if graphic else (),
                graphic_semantic=graphic.semantic if graphic else "",
                self_support_semantic=fallback, semantic=decision.semantic,
                status=("unresolved" if not decision.semantic else
                        "review" if review else "resolved"),
                source=decision.source, relation=decision.relation,
                review_required=review,
                evidence_refs=tuple(refs), conflict_refs=conflicts).with_hash())

    path = root / "_attitude_calibration.csv"
    if path.exists():
        import pandas as pd
        frame = pd.read_csv(path, dtype=str).fillna("")
        evidence = read_graphic_evidence(path)
        from .attitude_adjudications import (load_attitude_cartographic_errors,
                                             load_attitude_data_quality_adjudications)
        _error_doc, _error_ids, _error_entries = load_attitude_cartographic_errors(root)
        _dq_doc, _dq_adjudications = load_attitude_data_quality_adjudications(root)
        for _, row in frame.iterrows():
            idx = int(row["idx"])
            native = str(row.get("GZBBGA") or "")
            code = native
            fallback = str(row.get("sem_type") or "")
            graphic = evidence.get(idx)
            decision = _codebook.decision_with_graphic(
                cb, "GZBBGA", code, graphic, fallback=fallback,
                feature_human_semantic=_attitude_human(
                    row.get("verdict"), fallback))
            _location_error = idx in _error_ids
            if _location_error:
                _entry = _error_entries.get(idx) or {}
                decision = replace(
                    decision, semantic=fallback or decision.semantic,
                    source="human_ruling", relation="confirmed_cartographic_error",
                    review_required=False,
                    note=(decision.note + "；" if decision.note else "")
                         + str(_entry.get("evidence") or "用户确认产状点空间位置错误")
                         + "；原生点保留，GML/Lite剔除，正确宿主unknown")
            _dq_entry = _dq_adjudications.get(idx) or {}
            if _dq_entry and not _location_error:
                decision = replace(
                    decision, source="human_ruling",
                    relation="confirmed_data_structure_defect", review_required=False,
                    note=(decision.note + "；" if decision.note else "")
                         + str(_dq_entry.get("evidence") or "用户确认原生数据结构缺陷")
                         + "；保留产状点，缺失测量值不补造")
            refs = [f"{path.name}#{idx}"]
            if _dq_entry:
                refs.append(f"data/attitude_data_quality_adjudications.json#{idx}")
            if _location_error:
                refs.append(f"data/attitude_cartographic_errors.json#{idx}")
            if graphic is not None and graphic.ref:
                refs.append(graphic.ref + ("@" + graphic.fingerprint[:12]
                                           if graphic.fingerprint else ""))
            conflicts = (["confirmed_cartographic_error"] if _location_error else
                         ["confirmed_data_structure_defect"] if _dq_entry else
                         ["prior_human_or_self_support"]
                         if decision.relation == "tension" else [])
            records.append(DecisionRecord(
                domain="GZBBGA", feature_id=idx, native_code=native,
                calibrated_code=code, visual_family=graphic.visual_family if graphic else "",
                candidates=tuple(graphic.candidates) if graphic else (),
                graphic_semantic=graphic.semantic if graphic else "",
                self_support_semantic=fallback, semantic=decision.semantic,
                status=("unresolved" if not decision.semantic else
                        "review" if decision.review_required else "resolved"),
                source=decision.source, relation=decision.relation,
                review_required=decision.review_required,
                evidence_refs=tuple(refs), conflict_refs=conflicts).with_hash())

    payload = _store_payload(sheet_key, cb_path, cb_hash, records)
    payload["store_sha256"] = _sha(payload["decisions"])
    out = decision_store_path(root, sheet_key)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    return payload


def finalize_decision_store_codebook_link(sheet_key: str, out_dir=None) -> dict[str, Any]:
    """Link the store to the final codebook after DecisionRecord-based fitting.

    The hash scope matches build_decision_store: canonical JSON content, not
    physical file bytes.  Only model provenance changes.  The decisions array
    and canonical store_sha256 remain untouched.
    """
    from ..sheets import get_sheet

    sh = get_sheet(sheet_key)
    root = Path(out_dir) if out_dir else Path(sh.root)
    store_path = decision_store_path(root, sheet_key)
    payload = load_decision_store(root, sheet_key)
    if payload is None:
        raise FileNotFoundError(f"DecisionStore missing: {store_path}")
    cb_path = _codebook.codebook_path(root, sheet_key)
    cb = _codebook.load_codebook(root, sheet_key)
    if cb is None:
        raise FileNotFoundError(f"Final codebook missing: {cb_path}")
    payload["model"] = {
        **(payload.get("model") or {}),
        "sha256": _sha(cb),
        "hash_scope": "canonical_codebook_after_decision_record_mle",
    }
    store_path.write_text(json.dumps(payload, ensure_ascii=False, indent=1),
                          encoding="utf-8")
    return payload


def load_decision_store(root: Path, sheet_key: str) -> dict[str, Any] | None:
    path = decision_store_path(Path(root), sheet_key)
    if not path.exists():
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("schema") not in (SCHEMA, *LEGACY_SCHEMAS):
        raise ValueError(f"unsupported decision store schema: {path}")
    if payload.get("sheet") != sheet_key:
        raise ValueError(
            f"decision store sheet mismatch: {path}; "
            f"expected {sheet_key!r}, found {payload.get('sheet')!r}"
        )
    decisions = payload.get("decisions")
    if not isinstance(decisions, list):
        raise ValueError(f"decision store decisions must be an array: {path}")
    expected = _sha(decisions)
    if payload.get("store_sha256") != expected:
        raise ValueError(f"decision store hash mismatch: {path}")
    seen = set()
    for raw in decisions:
        try:
            key = (str(raw["domain"]), int(raw["feature_id"]))
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"invalid DecisionRecord identity in {path}: {raw!r}") from exc
        if key in seen:
            raise ValueError(f"duplicate DecisionRecord identity {key} in {path}")
        seen.add(key)
        record = DecisionRecord.from_dict(raw)
        if record.decision_hash != _sha(record.payload()):
            raise ValueError(f"DecisionRecord hash mismatch: {path}#{record.feature_id}")
    return payload


def records_by_domain(payload: Mapping[str, Any], domain: str) -> dict[int, DecisionRecord]:
    out = {}
    for raw in payload.get("decisions") or []:
        if raw.get("domain") != domain:
            continue
        feature_id = int(raw["feature_id"])
        if feature_id in out:
            raise ValueError(f"duplicate DecisionRecord identity ({domain}, {feature_id})")
        out[feature_id] = DecisionRecord.from_dict(raw)
    return out


__all__ = ["SCHEMA", "UNRESOLVED_LABEL", "DecisionRecord", "build_decision_store",
           "finalize_decision_store_codebook_link", "decision_store_path",
           "line_aux_hook_evidence_refs", "load_decision_store", "records_by_domain"]
