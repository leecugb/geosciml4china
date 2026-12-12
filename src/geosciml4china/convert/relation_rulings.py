"""Exact, auditable A25 expert relation-set adjudications.

A ruling binds the previous expert portrait by the SHA-256 of its sorted GML
relation IDs and explicitly lists accepted additions.  Count-only acceptance is
not sufficient: a missing old relation plus an unruled new one must not pass.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Iterable

SCHEMA = "geosciml4china/a25-relation-adjudications/v1"


def relation_ids_sha256(ids: Iterable[str]) -> str:
    payload = "\n".join(sorted(str(x) for x in ids)).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def ruling_path(root: Path, sheet_key: str) -> Path:
    return Path(root) / "data" / f"a25_relation_adjudications_{sheet_key}.json"


def load_relation_ruling(root: Path, sheet_key: str) -> dict[str, Any] | None:
    path = ruling_path(root, sheet_key)
    if not path.exists():
        return None
    doc = json.loads(path.read_text(encoding="utf-8"))
    if doc.get("schema") != SCHEMA or doc.get("sheet") != sheet_key:
        raise ValueError(f"A25 relation ruling identity mismatch: {path}")
    int(doc["base_portrait"]["relations"])
    digest = str(doc["base_portrait"]["relation_ids_sha256"])
    if len(digest) != 64:
        raise ValueError(f"A25 base relation hash missing: {path}")
    ids = [str(e["relation_id"]) for e in doc.get("entries") or []]
    if any(not x.strip() for x in ids):
        raise ValueError(f"Empty A25 relation ruling ID: {path}")
    statuses = {str(e.get("status") or "") for e in doc.get("entries") or []}
    if not statuses <= {"accepted", "rejected"}:
        raise ValueError(f"Unsupported A25 relation ruling status: {path} {statuses}")
    if len(ids) != len(set(ids)):
        raise ValueError(f"Duplicate A25 relation ruling ID: {path}")
    accepted = {str(e["relation_id"]) for e in doc.get("entries") or []
                if e.get("status") == "accepted"}
    rejected = {str(e["relation_id"]) for e in doc.get("entries") or []
                if e.get("status") == "rejected"}
    if accepted & rejected:
        raise ValueError(f"A25 relation both accepted and rejected: {path}")
    return doc


def assess_relation_ruling(actual_ids: Iterable[str], ruling: dict[str, Any]) -> dict[str, Any]:
    actual = {str(x) for x in actual_ids}
    entries = ruling.get("entries") or []
    accepted = {str(e["relation_id"]) for e in entries if e.get("status") == "accepted"}
    rejected = {str(e["relation_id"]) for e in entries if e.get("status") == "rejected"}
    missing_accepted = sorted(accepted - actual)
    present_rejected = sorted(rejected & actual)
    residual = actual - accepted
    base = ruling["base_portrait"]
    base_match = (len(residual) == int(base["relations"])
                  and relation_ids_sha256(residual) == base["relation_ids_sha256"])
    return {
        "actual": len(actual), "accepted": len(accepted), "rejected": len(rejected),
        "expected": int(base["relations"]) + len(accepted),
        "missing_accepted": missing_accepted,
        "present_rejected": present_rejected,
        "base_match": base_match,
        "base_actual": len(residual),
        "base_expected": int(base["relations"]),
        "structural_bad": bool(missing_accepted or present_rejected),
        "portrait_diff": not base_match,
        "passed": not missing_accepted and not present_rejected and base_match,
    }


__all__ = ["SCHEMA", "relation_ids_sha256", "ruling_path",
           "load_relation_ruling", "assess_relation_ruling"]
