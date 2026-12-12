"""Read point-level attitude cartographic-error adjudications.

The registry may live at the historical project root or under ``data/`` in an
isolated, sheet-scoped adjudication overlay.  Exclusion never edits native WT;
L0/L1 retain the point, while conversion excludes it from GML/Lite.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

SCHEMA = "geosciml4china/attitude-cartographic-errors/v1"
UNIT_MIX_SCHEMA = "geosciml4china/attitude-unit-mix-overrides/v1"
DATA_QUALITY_SCHEMA = "geosciml4china/attitude-data-quality-adjudications/v1"


def load_attitude_cartographic_errors(root: str | Path) -> tuple[dict[str, Any], set[int], dict[int, dict]]:
    root = Path(root)
    candidates = [root / "data/attitude_cartographic_errors.json",
                  root / "attitude_cartographic_errors.json"]
    path = next((p for p in candidates if p.exists()), None)
    if path is None:
        return {"schema": SCHEMA, "excluded_ids": [], "entries": []}, set(), {}
    doc = json.loads(path.read_text(encoding="utf-8"))
    if doc.get("schema", SCHEMA) != SCHEMA:
        raise ValueError(f"Unsupported attitude cartographic-error schema: {path}")
    entries = {}
    for entry in doc.get("entries") or []:
        idx = int(entry["idx"])
        if entry.get("status") != "confirmed_cartographic_error":
            continue
        if entry.get("error_type") != "spatial_location":
            raise ValueError(f"Unsupported attitude cartographic-error type: {path}#{idx}")
        entries[idx] = entry
    excluded = {int(x) for x in doc.get("excluded_ids") or []}
    excluded.update(entries)
    if "entries" in doc and not excluded:
        raise ValueError(f"Confirmed attitude error entries are not excluded: {path}")
    for idx in sorted(excluded):
        if idx not in entries:
            entries[idx] = {"idx": idx, "status": "confirmed_cartographic_error",
                            "error_type": "spatial_location"}
    return doc, excluded, entries


def load_attitude_unit_mix_overrides(root: str | Path) -> tuple[dict[str, Any], dict[str, dict]]:
    """Load sheet+unit-specific allowed attitude-category mixtures."""
    root = Path(root)
    candidates = [root / "data/attitude_unit_mix_overrides.json",
                  root / "attitude_unit_mix_overrides.json"]
    path = next((p for p in candidates if p.exists()), None)
    if path is None:
        return {"schema": UNIT_MIX_SCHEMA, "overrides": {}}, {}
    doc = json.loads(path.read_text(encoding="utf-8"))
    if doc.get("schema", UNIT_MIX_SCHEMA) != UNIT_MIX_SCHEMA:
        raise ValueError(f"Unsupported attitude unit-mix schema: {path}")
    allowed_vocab = {"层理", "倒转层理", "片理", "片麻理", "面理"}
    result = {}
    for code, entry in (doc.get("overrides") or {}).items():
        if entry.get("status") != "adjudicated":
            continue
        allowed = set(entry.get("allowed_categories") or [])
        if not allowed or not allowed <= allowed_vocab:
            raise ValueError(f"Invalid attitude unit-mix categories: {path}#{code}")
        normalized = re.sub(r"[→↓↑.]", "", str(code)).strip()
        result[normalized] = dict(entry, allowed_categories=sorted(allowed))
    return doc, result


def load_attitude_data_quality_adjudications(root: str | Path) -> tuple[dict[str, Any], dict[int, dict]]:
    """Load confirmed native attitude data-structure defects without exclusion."""
    root = Path(root)
    candidates = [root / "data/attitude_data_quality_adjudications.json",
                  root / "attitude_data_quality_adjudications.json"]
    path = next((p for p in candidates if p.exists()), None)
    if path is None:
        return {"schema": DATA_QUALITY_SCHEMA, "entries": []}, {}
    doc = json.loads(path.read_text(encoding="utf-8"))
    if doc.get("schema", DATA_QUALITY_SCHEMA) != DATA_QUALITY_SCHEMA:
        raise ValueError(f"Unsupported attitude data-quality schema: {path}")
    result = {}
    for entry in doc.get("entries") or []:
        idx = int(entry["idx"])
        if entry.get("status") != "confirmed_data_structure_defect":
            continue
        if not entry.get("defect_type"):
            raise ValueError(f"Missing attitude defect type: {path}#{idx}")
        if not entry.get("native_value_preserved", False):
            raise ValueError(f"Native attitude values must be preserved: {path}#{idx}")
        result[idx] = entry
    return doc, result


__all__ = ["SCHEMA", "UNIT_MIX_SCHEMA", "DATA_QUALITY_SCHEMA",
           "load_attitude_cartographic_errors", "load_attitude_unit_mix_overrides",
           "load_attitude_data_quality_adjudications"]
