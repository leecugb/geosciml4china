"""MapGIS source structural-quality summaries derived from DecisionRecord.

Calibration confidence and native-source defects are different ledgers.  A
codebook tension is a candidate, not a confirmed native defect.  Confirmed
entries come only from an independent adjudication register.
"""
from __future__ import annotations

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
                conflict_type = ("evidence_gap" if record.status == "unresolved" else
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
                    "relation": record.relation,
                    "evidence_refs": list(record.evidence_refs),
                    "conflict_refs": list(record.conflict_refs),
                    "decision_hash": record.decision_hash,
                    "original_value_preserved": True,
                })

    # Only independently confirmed contradictions enter the confirmed ledger.
    confirmed_path = root / "data" / f"fault_conflict_adjudications_{sheet_key}.json"
    if confirmed_path.exists():
        doc = json.loads(confirmed_path.read_text(encoding="utf-8"))
        for entry in doc.get("entries") or []:
            if entry.get("status") != "confirmed_cartographic_contradiction":
                continue
            fault_id = str(entry.get("fault_id") or "")
            seg = int(entry["seg"])
            domains["GZEEB"]["confirmed"] += 1
            quality_records.append({
                "domain": "GZEEB", "feature_id": fault_id or seg,
                "native_segment": seg, "native_code": "05",
                "native_semantic": "逆断层/压性",
                "codebook_semantic": "正断层产状点（反证保留）",
                "status": "confirmed", "conflict_type": "encoding_vs_aux_attitude",
                "relation": "confirmed_cartographic_contradiction",
                "evidence_refs": [str(entry.get("evidence") or "")],
                "conflict_refs": [confirmed_path.name],
                "decision_hash": "", "original_value_preserved": True,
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
