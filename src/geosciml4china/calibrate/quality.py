"""MapGIS source structural-quality summaries derived from DecisionRecord.

Calibration confidence and native-source defects are different ledgers.  A
codebook tension is a candidate, not a confirmed native defect.  Confirmed
entries come only from an independent adjudication register.
"""
from __future__ import annotations

import csv
import datetime
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from .decisions import (UNRESOLVED_LABEL, decision_store_path,
                        load_decision_store, records_by_domain)

SCHEMA = "geosciml4china/mapgis-source-quality/v1"


def source_quality_path(root: Path, sheet_key: str) -> Path:
    return root / f"mapgis_source_quality_{sheet_key}.json"


def build_source_quality(sheet_key: str, out_dir=None) -> dict[str, Any]:
    from ..sheets import get_sheet
    root = Path(out_dir) if out_dir else Path(get_sheet(sheet_key).root)
    store = load_decision_store(root, sheet_key)
    if store is None:
        raise FileNotFoundError(f"build DecisionRecord store first: {sheet_key}")

    domains = {}
    quality_records = []
    for domain in ("GZBD", "GZEEB", "GZBBGA"):
        records = list(records_by_domain(store, domain).values())
        by_code = defaultdict(list)
        for record in records:
            by_code[record.native_code].append(record)
        domains[domain] = {
            "total": len(records),
            "resolved": sum(r.status == "resolved" for r in records),
            "review": sum(r.status == "review" for r in records),
            "unresolved": sum(r.status == "unresolved" for r in records),
            "candidate": sum(r.relation == "tension" or r.level_relation == "tension"
                             for r in records),
            "confirmed": 0,
            "by_code": {},
        }
        for code, items in sorted(by_code.items()):
            semantics = Counter(
                r.semantic or ("未解析（断层性质证据不足）" if domain == "GZEEB"
                               else UNRESOLVED_LABEL) for r in items)
            top, n_top = semantics.most_common(1)[0]
            domains[domain]["by_code"][code] = {
                "total": len(items),
                "semantic_distribution": dict(semantics),
                "top_semantic": top,
                "top_share": round(n_top / len(items), 6),
                "candidate": sum(r.relation == "tension" or r.level_relation == "tension"
                                 for r in items),
                "unresolved": sum(r.status == "unresolved" for r in items),
            }
        for record in records:
            type_tension = record.relation == "tension"
            level_tension = record.level_relation == "tension"
            if record.status == "unresolved" or type_tension or level_tension:
                native_structure = (domain == "GZBD" and bool(record.graphic_semantic)
                                    and (record.status == "unresolved" or type_tension))
                conflict_type = ("mapgis_native_structure_conflict" if native_structure else
                                 "evidence_gap" if record.status == "unresolved" else
                                 "semantic_and_level_tension" if type_tension and level_tension
                                 else "graphic_vs_attribute_level" if level_tension
                                 else "codebook_vs_native_evidence")
                quality_records.append({
                    "domain": domain, "feature_id": record.feature_id,
                    "native_code": record.native_code,
                    "native_semantic": record.self_support_semantic,
                    "graphic_semantic": record.graphic_semantic,
                    "codebook_semantic": record.semantic,
                    "visual_level": record.visual_level,
                    "attribute_level": record.attribute_level,
                    "level_relation": record.level_relation,
                    "status": ("unresolved" if record.status == "unresolved"
                               else "candidate"),
                    "conflict_type": conflict_type,
                    "source_origin": ("mapgis_native_data_structure" if native_structure else ""),
                    "native_structure_conflict": native_structure,
                    "relation": record.relation,
                    "evidence_refs": list(record.evidence_refs),
                    "conflict_refs": list(record.conflict_refs),
                    "decision_hash": record.decision_hash,
                    "original_value_preserved": True,
                })

    # Point-level attitude spatial errors are independently adjudicated source
    # defects.  They remain in L0/L1 and DecisionStore but are excluded from GML/Lite.
    from .attitude_adjudications import load_attitude_cartographic_errors
    _att_doc, _att_error_ids, _att_entries = load_attitude_cartographic_errors(root)
    if _att_error_ids:
        att_records = records_by_domain(store, "GZBBGA")
        att_path = root / "data/attitude_cartographic_errors.json"
        for idx in sorted(_att_error_ids):
            entry = _att_entries.get(idx) or {}
            record = att_records.get(idx)
            domains["GZBBGA"]["confirmed"] += 1
            quality_records.append({
                "domain": "GZBBGA", "feature_id": idx, "native_segment": idx,
                "native_code": (record.native_code if record else
                                str(entry.get("native_code") or "")),
                "native_semantic": (record.self_support_semantic if record else
                                    str(entry.get("native_semantic") or "")),
                "graphic_semantic": record.graphic_semantic if record else "",
                "codebook_semantic": record.semantic if record else "",
                "expected_semantic": "GML/Lite不发射；正确宿主unknown",
                "status": "confirmed", "conflict_type": "spatial_location",
                "relation": "confirmed_cartographic_error",
                "evidence_refs": [str(entry.get("evidence") or "")],
                "conflict_refs": [f"{att_path.name}#{idx}"],
                "decision_hash": record.decision_hash if record else "",
                "original_value_preserved": True,
            })

    # Confirmed attitude data-structure defects (e.g. a missing dip) remain valid
    # observations with unknown measurement slots; they are not cartographic exclusions.
    from .attitude_adjudications import load_attitude_data_quality_adjudications
    _dq_doc, _dq_entries = load_attitude_data_quality_adjudications(root)
    if _dq_entries:
        att_records = records_by_domain(store, "GZBBGA")
        dq_path = root / "data/attitude_data_quality_adjudications.json"
        for idx, entry in sorted(_dq_entries.items()):
            record = att_records.get(idx)
            domains["GZBBGA"]["confirmed"] += 1
            quality_records.append({
                "domain": "GZBBGA", "feature_id": idx, "native_segment": idx,
                "native_code": record.native_code if record else str(entry.get("native_code") or ""),
                "native_semantic": record.self_support_semantic if record else "",
                "graphic_semantic": record.graphic_semantic if record else "",
                "codebook_semantic": record.semantic if record else "",
                "expected_semantic": "GML/Lite保留；缺失测量值unknown，不补造",
                "status": "confirmed", "conflict_type": str(entry["defect_type"]),
                "relation": "confirmed_data_structure_defect",
                "evidence_refs": [str(entry.get("evidence") or "")],
                "conflict_refs": [f"{dq_path.name}#{idx}"],
                "decision_hash": record.decision_hash if record else "",
                "original_value_preserved": True,
            })

    # Code-level fault-aux exclusions are outside the segment DecisionStore.
    # Keep their native point-level audit in the same source-quality product;
    # only an explicit confirmed status enters the confirmed defect ledger.
    aux_domain = {"total": 0, "resolved": 0, "review": 0, "unresolved": 0,
                  "candidate": 0, "confirmed": 0, "adjudicated_non_attitude": 0,
                  "by_code": {}}
    domains["FAULT_AUX"] = aux_domain
    aux_registry_path = root / "data" / f"fault_aux_code_semantics_{sheet_key}.json"
    aux_registry = {}
    if aux_registry_path.exists():
        aux_doc = json.loads(aux_registry_path.read_text(encoding="utf-8"))
        aux_registry = aux_doc.get("codes", aux_doc) or {}
    aux_ledger_path = root / f"_fault_aux_excluded_{sheet_key}.csv"
    aux_rows = []
    if aux_ledger_path.exists():
        with aux_ledger_path.open(encoding="utf-8-sig", newline="") as stream:
            aux_rows = list(csv.DictReader(stream))
    aux_domain["total"] = len(aux_rows)
    aux_by_code = defaultdict(list)
    for row in aux_rows:
        aux_by_code[str(row.get("sub_no") or "")].append(row)
        if row.get("status") == "adjudicated_non_attitude":
            aux_domain["resolved"] += 1
            aux_domain["adjudicated_non_attitude"] += 1
            continue
        if row.get("status") != "confirmed_cartographic_error":
            continue
        aux_domain["confirmed"] += 1
        code = str(row.get("sub_no") or "")
        entry = aux_registry.get(code) or {}
        reason = str(row.get("reason") or entry.get("reason") or "")
        quality_records.append({
            "domain": "FAULT_AUX", "feature_id": str(row.get("aux_idx") or ""),
            "native_code": code,
            "native_semantic": str(entry.get("semantics") or "断层辅助点"),
            "graphic_semantic": str(entry.get("glyph_class") or ""),
            "codebook_semantic": "",
            "expected_semantic": "不进入断层产状解析",
            "status": "confirmed", "conflict_type": "confirmed_cartographic_error",
            "relation": "confirmed_cartographic_error",
            "class": str(row.get("class") or entry.get("class") or ""),
            "provisional": str(row.get("provisional") or "").lower() == "true",
            "evidence_refs": [reason] if reason else [],
            "conflict_refs": [
                f"{aux_registry_path.name}#codes.{code}",
                f"{aux_ledger_path.name}#aux_idx={row.get('aux_idx')}",
            ],
            "decision_hash": "", "original_value_preserved": True,
        })
    for code, items in sorted(aux_by_code.items()):
        confirmed = sum(r.get("status") == "confirmed_cartographic_error"
                        for r in items)
        non_attitude = sum(r.get("status") == "adjudicated_non_attitude"
                           for r in items)
        sample = items[0]
        aux_domain["by_code"][code] = {
            "total": len(items), "confirmed": confirmed,
            "resolved": non_attitude, "adjudicated_non_attitude": non_attitude,
            "class": str(sample.get("class") or (aux_registry.get(code) or {}).get("class") or ""),
            "reason": str(sample.get("reason") or (aux_registry.get(code) or {}).get("reason") or ""),
        }

    # Only independently confirmed contradictions enter the confirmed ledger.
    confirmed_path = root / "data" / f"fault_conflict_adjudications_{sheet_key}.json"
    gzeeb_records = records_by_domain(store, "GZEEB")
    if confirmed_path.exists():
        doc = json.loads(confirmed_path.read_text(encoding="utf-8"))
        for entry in doc.get("entries") or []:
            if entry.get("status") != "confirmed_cartographic_contradiction":
                continue
            fault_id = str(entry.get("fault_id") or "")
            seg = int(entry["seg"])
            record = gzeeb_records.get(seg)
            native_code = str(entry.get("native_code") or
                              (record.native_code if record else "05"))
            native_semantic = str(
                entry.get("native_semantic") or
                (record.name_semantic or record.semantic if record else "逆断层/压性"))
            counterevidence = str(entry.get("counterevidence_semantic") or
                                  "正断层产状点（反证保留）")
            conflict_type = str(entry.get("conflict_type") or "encoding_vs_aux_attitude")
            domains["GZEEB"]["confirmed"] += 1
            quality_records.append({
                "domain": "GZEEB", "feature_id": fault_id or seg,
                "native_segment": seg, "native_code": native_code,
                "native_semantic": native_semantic,
                "codebook_semantic": counterevidence,
                "status": "confirmed", "conflict_type": conflict_type,
                "relation": "confirmed_cartographic_contradiction",
                "evidence_refs": [str(entry.get("evidence") or "")],
                "conflict_refs": [confirmed_path.name],
                "decision_hash": record.decision_hash if record else "",
                "original_value_preserved": True,
            })

    contact_path = root / "data" / "gzbd_overrides.json"
    if contact_path.exists():
        doc = json.loads(contact_path.read_text(encoding="utf-8"))
        gzbd_records = records_by_domain(store, "GZBD")
        for idx_text, raw_entry in (doc.get("semantic_overrides") or {}).items():
            entry = raw_entry if isinstance(raw_entry, dict) else {"semantic": str(raw_entry)}
            if entry.get("status", "confirmed_cartographic_error") != "confirmed_cartographic_error":
                continue
            idx = int(idx_text)
            record = gzbd_records.get(idx)
            domains["GZBD"]["confirmed"] += 1
            quality_records.append({
                "domain": "GZBD", "feature_id": idx, "native_segment": idx,
                "native_code": record.native_code if record else "",
                "native_semantic": record.self_support_semantic if record else "",
                "graphic_semantic": record.graphic_semantic if record else "",
                "codebook_semantic": record.semantic if record else "",
                "expected_semantic": str(entry.get("semantic") or ""),
                "status": "confirmed", "conflict_type": "confirmed_cartographic_error",
                "relation": "confirmed_cartographic_error",
                "native_graphic_pair": str(entry.get("native_graphic_pair") or ""),
                "evidence_refs": [str(entry.get("evidence") or "")],
                "conflict_refs": [contact_path.name + f"#semantic_overrides.{idx}"],
                "decision_hash": record.decision_hash if record else "",
                "original_value_preserved": True,
            })

    topology_path = root / "data" / f"topology_defect_adjudications_{sheet_key}.json"
    if topology_path.exists():
        doc = json.loads(topology_path.read_text(encoding="utf-8"))
        gzbd_records = records_by_domain(store, "GZBD")
        for entry in doc.get("entries") or []:
            if entry.get("status") != "confirmed_cartographic_topology_error":
                continue
            idx = int(entry["idx"])
            record = gzbd_records.get(idx)
            domains["GZBD"]["confirmed"] += 1
            quality_records.append({
                "domain": "GZBD", "feature_id": idx, "native_segment": idx,
                "native_code": record.native_code if record else "",
                "native_semantic": record.self_support_semantic if record else "",
                "codebook_semantic": record.semantic if record else "",
                "status": "confirmed", "conflict_type": "cartographic_topology_error",
                "relation": "confirmed_cartographic_topology_error",
                "expected_left": str(entry.get("expected_left") or ""),
                "expected_right": str(entry.get("expected_right") or ""),
                "evidence_refs": [str(entry.get("evidence") or "")],
                "conflict_refs": [topology_path.name],
                "decision_hash": record.decision_hash if record else "",
                "original_value_preserved": True,
            })

    payload = {
        "schema": SCHEMA, "sheet": sheet_key,
        "generated": datetime.datetime.now().isoformat(timespec="seconds"),
        "decision_store": {
            "path": decision_store_path(root, sheet_key).name,
            "sha256": store["store_sha256"],
        },
        "quality_scope": "MapGIS source structural quality; not codebook self-confidence",
        "status_definition": {
            "candidate": "与codebook相异，尚未证明为源库缺陷",
            "confirmed": "独立登记册已确认的源数据结构矛盾",
            "unresolved": "候选或证据不足，不计确认缺陷",
        },
        "domains": domains, "records": quality_records,
    }
    out = source_quality_path(root, sheet_key)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    return payload


__all__ = ["SCHEMA", "source_quality_path", "build_source_quality"]
