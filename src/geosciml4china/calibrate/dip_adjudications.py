"""Human annotation ownership and fault/general annotation class separation."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from ..semantics.dip import parse_fault_dip_annotation
from .auxchain import native_annotation_text

SCHEMA = "geosciml4china/fault-dip-annotation-adjudications/v1"


def load_dip_annotation_adjudications(root: str | Path, sheet_key: str,
                                      wt: pd.DataFrame, general: pd.DataFrame | None) -> dict:
    """Load and validate native annotation-to-general-attitude ownership rulings.

    Version 1 intentionally supports only ``disposition=general_attitude``.
    Spatial proximity never substitutes for these explicit ownership links.
    """
    root = Path(root)
    path = next((p for p in (root / f"data/fault_dip_annotation_adjudications_{sheet_key}.json",
                            root / f"fault_dip_annotation_adjudications_{sheet_key}.json")
                 if p.exists()), None)
    if path is None:
        return {}
    doc = json.loads(path.read_text(encoding="utf-8"))
    if doc.get("schema") != SCHEMA or doc.get("sheet") != sheet_key:
        raise ValueError(f"Fault-dip annotation ruling identity mismatch: {path}")
    wt_native = wt[wt["CHFCAC"].astype(str).str.strip() != ""]
    general_native = general[general["CHFCAC"].astype(str).str.strip() != ""] \
        if general is not None else pd.DataFrame()
    wt_by_chfcac = {str(r.CHFCAC): r for _, r in wt_native.iterrows()}
    general_by_chfcac = {str(r.CHFCAC): r for _, r in general_native.iterrows()} \
        if general is not None else {}
    if len(wt_by_chfcac) != len(wt_native) \
            or len(general_by_chfcac) != len(general_native):
        raise ValueError("Annotation ruling requires unique native CHFCAC keys")
    out = {}
    for entry in doc.get("entries") or []:
        if entry.get("status") != "adjudicated" \
                or entry.get("disposition") != "general_attitude" \
                or entry.get("fault_b_assignment") is not False:
            raise ValueError(f"Unsupported annotation ownership ruling: {entry}")
        annotation_code = str(entry.get("annotation_CHFCAC") or "")
        owner_code = str(entry.get("owner_CHFCAC") or "")
        if annotation_code not in wt_by_chfcac or owner_code not in general_by_chfcac:
            raise ValueError(f"Annotation/owner native CHFCAC not found: {annotation_code}→{owner_code}")
        annotation = wt_by_chfcac[annotation_code]
        owner = general_by_chfcac[owner_code]
        measurement = parse_fault_dip_annotation(native_annotation_text(annotation))
        owner_measurement = parse_fault_dip_annotation(str(owner.get("GZBBAD") or ""))
        if measurement is None or owner_measurement is None \
                or measurement.lower != owner_measurement.lower \
                or measurement.upper != owner_measurement.upper:
            raise ValueError(f"Annotation/owner dip mismatch: {annotation_code}→{owner_code}")
        if measurement.raw != str(entry.get("dip_raw") or ""):
            raise ValueError(f"Annotation raw-text mismatch: {annotation_code}")
        num_id = int(annotation._src_id)
        owner_id = int(owner._src_id)
        if num_id != int(entry.get("annotation_feature_id")) \
                or owner_id != int(entry.get("owner_feature_id")):
            raise ValueError(f"Annotation ruling source-id mismatch: {annotation_code}")
        if num_id in out:
            raise ValueError(f"Duplicate annotation ruling: {annotation_code}")
        out[num_id] = {
            **entry, "annotation_feature_id": num_id, "owner_feature_id": owner_id,
            "annotation_text": measurement.raw, "adjudication_ref": path.name,
        }
    return out


def build_dip_annotation_class_audit(wt: pd.DataFrame, primary_ids: set[int],
                                     adjudications: dict) -> pd.DataFrame:
    """Record class-boundary decisions without any spatial cross-class competition."""
    rows = []
    for _, row in wt[wt["symbol_no"].astype(int) == 0].iterrows():
        measurement = parse_fault_dip_annotation(native_annotation_text(row))
        if measurement is None:
            continue
        num_id = int(row["_src_id"])
        ruling = adjudications.get(num_id)
        if ruling is not None:
            status = "adjudicated_general_attitude"
            reason = "human_annotation_owner_ruling"
            fault_eligible = False
        elif num_id in primary_ids:
            status = "eligible_fault_annotation"
            reason = "fault_class_or_explicit_profile_pool"
            fault_eligible = True
        else:
            status = "excluded_non_fault_annotation_class"
            reason = "ordinary_or_unregistered_annotation_not_a_fault_dip_candidate"
            fault_eligible = False
        rows.append({
            "num_idx": num_id, "CHFCAC": str(row.get("CHFCAC") or ""),
            "CHFCEC": str(row.get("CHFCEC") or ""), "dip_raw": measurement.raw,
            "dip_lower": measurement.lower, "dip_upper": measurement.upper,
            "fault_dip_eligible": fault_eligible, "status": status, "reason": reason,
            "owner_layer": str(ruling.get("owner_layer") or "") if ruling else "",
            "owner_CHFCAC": str(ruling.get("owner_CHFCAC") or "") if ruling else "",
            "owner_feature_id": ruling.get("owner_feature_id") if ruling else "",
            "adjudication_ref": str(ruling.get("adjudication_ref") or "") if ruling else "",
            "spatial_cross_class_competition_used": False,
            "native_value_preserved": True,
        })
    return pd.DataFrame(rows)


__all__ = ["load_dip_annotation_adjudications", "build_dip_annotation_class_audit"]
