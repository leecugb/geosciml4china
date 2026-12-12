"""Read-only access to the frozen feature DecisionRecord store."""
from __future__ import annotations

from pathlib import Path
import json
from typing import Any

from ..calibrate.codebook import codebook_path

from ..calibrate.decisions import (DecisionRecord, UNRESOLVED_LABEL,
                                   decision_store_path, load_decision_store,
                                   records_by_domain)


class DecisionStore:
    def __init__(self, payload: dict[str, Any]):
        self.payload = payload
        self._domains: dict[str, dict[int, DecisionRecord]] = {}

    def get(self, domain: str, feature_id: int) -> DecisionRecord | None:
        if domain not in self._domains:
            self._domains[domain] = records_by_domain(self.payload, domain)
        return self._domains[domain].get(int(feature_id))

    def require(self, domain: str, feature_id: int) -> DecisionRecord:
        """Return a feature record or fail rather than mix semantic epochs."""
        record = self.get(domain, feature_id)
        if record is None:
            raise ValueError(f"DecisionRecord missing {domain} idx={int(feature_id)}")
        return record

    def semantic(self, domain: str, feature_id: int, cb=None) -> str | None:
        """Resolve product semantics only through the linked codebook."""
        record = self.require(domain, feature_id)
        if cb is None:
            raise ValueError(
                f"Codebook required for {domain} idx={int(feature_id)}")
        from .codebook import semantic_from_decision
        return semantic_from_decision(cb, record)

    def coverage(self, domain: str) -> dict[str, int]:
        records = records_by_domain(self.payload, domain)
        return {
            "total": len(records),
            "resolved": sum(r.status == "resolved" for r in records.values()),
            "review": sum(r.status == "review" for r in records.values()),
            "unresolved": sum(r.status == "unresolved" for r in records.values()),
            "tension": sum(r.relation == "tension" for r in records.values()),
        }


def validate_codebook_decision_link(root: Path, sheet_key: str,
                                    payload: dict[str, Any] | None = None) -> dict:
    """Require a codebook to reference the same canonical DecisionStore snapshot.

    User edits to codebook entries do not change this link.  The calibration-time
    codebook hash in store.model is separate provenance and is not compared with
    the current edited codebook here.
    """
    cb_path = codebook_path(Path(root), sheet_key)
    if not cb_path.exists():
        raise FileNotFoundError(
            f"Codebook required when DecisionStore exists: {cb_path}")
    cb = json.loads(cb_path.read_text(encoding="utf-8"))
    if cb.get("sheet") != sheet_key:
        raise ValueError(
            f"Codebook sheet mismatch for {sheet_key}: {cb_path}; "
            f"found {cb.get('sheet')!r}"
        )
    store = payload if payload is not None else load_decision_store(Path(root), sheet_key)
    if store is None:
        raise ValueError(f"Codebook exists without DecisionStore: {cb_path}")
    link = str((cb.get("decision_store") or {}).get("sha256") or "")
    if not link:
        raise ValueError(f"Codebook DecisionStore link missing: {cb_path}")
    if link != store["store_sha256"]:
        raise ValueError(
            f"Codebook DecisionStore mismatch for {sheet_key}: "
            f"codebook={link}, store={store['store_sha256']}")
    return {"status": "linked", "valid": True,
            "codebook_sha256": link, "store_sha256": store["store_sha256"]}


def load_store(root: Path, sheet_key: str) -> DecisionStore | None:
    payload = load_decision_store(Path(root), sheet_key)
    if payload is not None:
        validate_codebook_decision_link(Path(root), sheet_key, payload)
    return DecisionStore(payload) if payload is not None else None


def require_store(root: Path, sheet_key: str, *, allow_legacy_missing=False):
    """Load the calibrated snapshot, requiring an explicit legacy absence opt-in."""
    store = load_store(root, sheet_key)
    if store is None and not allow_legacy_missing:
        path = decision_store_path(Path(root), sheet_key)
        raise FileNotFoundError(
            f"DecisionStore missing: {path}. Run prepare to calibrate the project; "
            "legacy conversion requires an explicit missing-store compatibility option."
        )
    return store


__all__ = ["DecisionStore", "UNRESOLVED_LABEL", "load_store", "require_store",
           "validate_codebook_decision_link"]
