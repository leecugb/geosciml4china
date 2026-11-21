"""Read-only access to the frozen feature DecisionRecord store."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ..calibrate.decisions import (DecisionRecord, UNRESOLVED_LABEL,
                                   load_decision_store, records_by_domain)


class DecisionStore:
    def __init__(self, payload: dict[str, Any]):
        self.payload = payload
        self._domains: dict[str, dict[int, DecisionRecord]] = {}

    def get(self, domain: str, feature_id: int) -> DecisionRecord | None:
        if domain not in self._domains:
            self._domains[domain] = records_by_domain(self.payload, domain)
        return self._domains[domain].get(int(feature_id))

    def semantic(self, domain: str, feature_id: int) -> str | None:
        record = self.get(domain, feature_id)
        return record.product_semantic if record is not None else None

    def coverage(self, domain: str) -> dict[str, int]:
        records = records_by_domain(self.payload, domain)
        return {
            "total": len(records),
            "resolved": sum(r.status == "resolved" for r in records.values()),
            "review": sum(r.status == "review" for r in records.values()),
            "unresolved": sum(r.status == "unresolved" for r in records.values()),
            "tension": sum(r.relation == "tension" for r in records.values()),
        }


def load_store(root: Path, sheet_key: str) -> DecisionStore | None:
    payload = load_decision_store(Path(root), sheet_key)
    return DecisionStore(payload) if payload is not None else None


__all__ = ["DecisionStore", "UNRESOLVED_LABEL", "load_store"]
