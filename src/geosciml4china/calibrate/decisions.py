"""Immutable feature-level decisions and codebook fitting products.

The store is built after upstream calibration.  It consumes graphic evidence,
self-support labels and the current codebook model, then freezes one decision
per native feature.  Conversion must consume this store rather than refit it.
"""
from __future__ import annotations

import datetime
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

from . import codebook as _codebook
from .graphics import GraphicEvidence, read_graphic_evidence
from .relations import semantic_relation

SCHEMA = "geosciml4china/decision-store/v2"
LEGACY_SCHEMAS = ("geosciml4china/decision-store/v1",)
UNRESOLVED_LABEL = "未解析（候选证据不足）"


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
    def product_semantic(self) -> str:
        if self.domain == "GZEEB" and not self.semantic:
            # 未判性质不等于删除断层对象：产品落泛称，但空semantic和
            # unresolved状态保证它不参与codebook标定。
            return "断层泛称"
        return self.semantic or (UNRESOLVED_LABEL if self.candidates else "")


def _feature_human(verdict: str, sem_label: str, code_sem: str) -> str:
    verdict = str(verdict or "")
    if verdict != "用户裁定改码":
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

    # GZBD: native code and earlier effective code are both preserved; the
    # latter is the current model key, never an independent source of truth.
    path = root / "_gzbd_semantic_interpretation.csv"
    if path.exists():
        import pandas as pd
        frame = pd.read_csv(path, dtype=str).fillna("")
        evidence = read_graphic_evidence(path)
        for _, row in frame.iterrows():
            idx = int(row["idx"])
            native = str(row.get("GZBD原码") or "")
            code = str(row.get("GZBD_eff") or native)
            fallback = str(row.get("标定语义") or "")
            code_sem = _codebook.semantic_of(cb, "GZBD", code)
            graphic = evidence.get(idx)
            decision = _codebook.decision_with_graphic(
                cb, "GZBD", code, graphic, fallback=fallback,
                feature_human_semantic=_feature_human(
                    row.get("状态"), fallback, code_sem))
            refs = [f"{path.name}#{idx}"]
            if graphic is not None and graphic.ref:
                refs.append(graphic.ref + ("@" + graphic.fingerprint[:12]
                                           if graphic.fingerprint else ""))
            conflicts = (["prior_human_or_self_support"]
                         if decision.relation == "tension" else [])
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
    from .gzeeb import triplet_aux_vote_weights
    aux_weights = triplet_aux_vote_weights(triplet_records)
    aux_status = {}
    aux_point_path = root / f"fault_aux_{sheet_key}.csv"
    if aux_point_path.exists():
        import pandas as pd
        _aux_frame = pd.read_csv(aux_point_path, dtype=str).fillna("")
        aux_status = {str(r["aux_idx"]): str(r.get("direction_status") or "")
                      for _, r in _aux_frame.iterrows()}
    triplets_by_fault = {}
    weak_aux_by_fault = {}
    for record in triplet_records:
        fid = str(record.get("fault_id") or "")
        triplets_by_fault.setdefault(fid, []).append(record)
        check = str(record.get("gzeeb_check") or "")
        weak = weak_aux_by_fault.setdefault(fid, set())
        if "降信" in check:
            weak.add(f"b{record.get('a1894')}:{check}")
        members = str(record.get("a1281") or "").split("/") + [str(record.get("a1894") or "")]
        for member in members:
            status = aux_status.get(member, "")
            if status in ("ambiguous", "unsupported"):
                weak.add(f"aux{member}:{status}")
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
            decision = _codebook.decision_with_graphic(
                cb, "GZEEB", code, graphic, fallback=fallback,
                feature_human_semantic=feature_human,
                feature_negated_semantics=negated)
            refs = [f"{path.name}#{idx}"]
            if graphic is not None and graphic.ref:
                refs.append(graphic.ref + ("@" + graphic.fingerprint[:12]
                                           if graphic.fingerprint else ""))
            fid = str(row.get("fault_id") or "")
            aux_verdict = str(row.get("aux_verdict") or "")
            aux_weight = (aux_weights.get(fid, 2.0) if aux_verdict else 0.0)
            aux_strength = ("not_evaluated" if not aux_verdict else
                            "weak" if aux_weight < 2 else "strong")
            weak_aux = tuple(sorted(weak_aux_by_fault.get(fid, ())))
            if aux_verdict and triplet_path.exists():
                refs.append(f"{triplet_path.name}#{fid}（组合及降信证据）")
            if weak_aux and aux_point_path.exists():
                refs.append(f"{aux_point_path.name}#{fid}（弱成员状态）")
            conflicts = (["prior_human_or_self_support"]
                         if decision.relation == "tension" else [])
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
            records.append(DecisionRecord(
                domain="GZEEB", feature_id=idx, native_code=native,
                calibrated_code=code, visual_family=graphic.visual_family if graphic else "",
                visual_level=visual_level, attribute_level=attribute_level,
                level_relation=level_relation,
                own_segment_semantic=str(row.get("own_structural_type") or ""),
                evidence_votes=parse_evidence_votes(row.get("evidence_votes")),
                aux_verdict=aux_verdict, aux_vote_weight=aux_weight,
                aux_strength=aux_strength,
                aux_group_count=len(triplets_by_fault.get(fid, [])),
                weak_aux_evidence=weak_aux,
                name_semantic=str(row.get("name_semantic") or ""),
                name_semantic_relation=str(row.get("name_semantic_relation") or ""),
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
            refs = [f"{path.name}#{idx}"]
            if graphic is not None and graphic.ref:
                refs.append(graphic.ref + ("@" + graphic.fingerprint[:12]
                                           if graphic.fingerprint else ""))
            conflicts = (["prior_human_or_self_support"]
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


def load_decision_store(root: Path, sheet_key: str) -> dict[str, Any] | None:
    path = decision_store_path(Path(root), sheet_key)
    if not path.exists():
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("schema") not in (SCHEMA, *LEGACY_SCHEMAS):
        raise ValueError(f"unsupported decision store schema: {path}")
    expected = _sha(payload.get("decisions") or [])
    if payload.get("store_sha256") != expected:
        raise ValueError(f"decision store hash mismatch: {path}")
    for raw in payload.get("decisions") or []:
        record = DecisionRecord.from_dict(raw)
        if record.decision_hash != _sha(record.payload()):
            raise ValueError(f"DecisionRecord hash mismatch: {path}#{record.feature_id}")
    return payload


def records_by_domain(payload: Mapping[str, Any], domain: str) -> dict[int, DecisionRecord]:
    return {int(r["feature_id"]): DecisionRecord.from_dict(r)
            for r in payload.get("decisions") or [] if r.get("domain") == domain}


__all__ = ["SCHEMA", "UNRESOLVED_LABEL", "DecisionRecord", "build_decision_store",
           "decision_store_path", "load_decision_store", "records_by_domain"]
