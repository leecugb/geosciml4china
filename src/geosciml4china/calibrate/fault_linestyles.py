"""Line-style gates for inferred-fault semantics."""
from __future__ import annotations

INFERRED_DASHED_FAMILIES = frozenset({"纯虚线", "虚线"})


def inferred_linestyle_supported(visual_family, *, allowed_families=None) -> bool:
    """Whether a fault has an explicit dashed-line style for 推测断层.

    Quaternary cover, code signatures, native-code frequency and generic fault
    labels are corroborating evidence only.  They cannot replace the required
    dashed family.  Dot-short alternating lines belong to pulsating contacts,
    not to the inferred-fault family.  A sheet may declare additional dashed
    aliases through ``allowed_families``; an empty or missing family fails closed.
    """
    allowed = INFERRED_DASHED_FAMILIES if allowed_families is None else frozenset(
        str(value).strip() for value in allowed_families)
    family = str(visual_family or "").strip()
    return bool(family and family in allowed)
