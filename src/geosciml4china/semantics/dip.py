"""Dip annotation parsing for single values and true measurement ranges."""
from __future__ import annotations

from dataclasses import dataclass
import math
import re
import unicodedata


@dataclass(frozen=True)
class DipMeasurement:
    """A validated dip measurement; ``upper`` is present only for a range."""

    raw: str
    lower: float
    upper: float | None
    kind: str
    normalized: str

    @property
    def is_range(self) -> bool:
        return self.upper is not None


def _number(value: str) -> float:
    number = float(value)
    if not math.isfinite(number) or not 0.0 <= number <= 90.0:
        raise ValueError("dip outside [0,90]")
    return number


def parse_fault_dip_annotation(value) -> DipMeasurement | None:
    """Parse a native fault-dip annotation without inventing a point estimate.

    Accepted examples: ``40``, ``40°``, ``35-40``, ``40～35`` and decimal
    equivalents.  Range endpoints are normalized to lower/upper order because
    the native notation expresses an interval, not a direction or subtraction.
    The raw text is always retained.  Invalid and out-of-domain values return
    ``None`` for the caller's unresolved/anomaly ledger.
    """
    raw = str(value if value is not None else "").strip()
    if not raw or raw.lower() in ("nan", "none", "null"):
        return None
    text = unicodedata.normalize("NFKC", raw).strip()
    number = r"(\d+(?:\.\d+)?)"
    single = re.fullmatch(number + r"\s*°?", text)
    try:
        if single:
            lower = _number(single.group(1))
            return DipMeasurement(raw, lower, None, "single", f"{lower:g}")
        ranged = re.fullmatch(
            number + r"\s*°?\s*[~\-–—]\s*" + number + r"\s*°?", text)
        if not ranged:
            return None
        first, second = _number(ranged.group(1)), _number(ranged.group(2))
    except (TypeError, ValueError):
        return None
    lower, upper = sorted((first, second))
    if lower == upper:
        return DipMeasurement(raw, lower, None, "single", f"{lower:g}")
    return DipMeasurement(raw, lower, upper, "range", f"{lower:g}–{upper:g}")


__all__ = ["DipMeasurement", "parse_fault_dip_annotation"]
