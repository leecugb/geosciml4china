"""Segment-local scope for fault-attitude triplets.

A triplet is evidence only for the segment interval covered by its members,
never automatically for the whole fault entity.  Current products carry an
explicit ``segs`` column; legacy tables fall back to their members' ``seg_idx``
without reviving entity-wide propagation.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence


def triplet_member_ids(row: Mapping) -> tuple[int, ...]:
    ids = []
    for value in str(row.get("a1281") or "").split("/") + [str(row.get("a1894") or "")]:
        try:
            ids.append(int(value))
        except (TypeError, ValueError):
            continue
    return tuple(ids)


def association_by_aux(assoc) -> dict[int, dict]:
    """Normalize a DataFrame/record sequence/mapping for legacy-scope lookup."""
    if assoc is None:
        return {}
    if hasattr(assoc, "to_dict"):
        try:
            records = assoc.to_dict("records")
        except TypeError:
            records = assoc
    else:
        records = assoc
    if isinstance(records, Mapping):
        return {int(k): dict(v) for k, v in records.items()}
    out = {}
    for record in records or []:
        try:
            out[int(record["aux_idx"])] = dict(record)
        except (KeyError, TypeError, ValueError):
            continue
    return out


def triplet_segment_ids(row: Mapping, assoc=None) -> tuple[int, ...]:
    """Return explicit segment scope, or a conservative member-only legacy scope."""
    explicit = [int(x) for x in str(row.get("segs") or "").split(",") if x.strip()]
    if explicit:
        return tuple(sorted(set(explicit)))
    by_aux = association_by_aux(assoc)
    segs = set()
    for member in triplet_member_ids(row):
        try:
            segs.add(int(by_aux[member]["seg_idx"]))
        except (KeyError, TypeError, ValueError):
            continue
    return tuple(sorted(segs))


def assign_triplet_segments(rows: Sequence[Mapping], assoc, seg_arc: Mapping):
    """Attach ``segs`` using member arc intervals, never entity-wide fallback.

    Single-segment combinations stay on that segment even when an endpoint lies
    on a shared boundary.  Multi-segment combinations cover their chain-arc
    interval plus every member segment (protecting endpoint numeric edge cases).
    Missing geometry/arc evidence degrades to member segments only.
    """
    by_aux = association_by_aux(assoc)
    out = []
    for raw in rows or []:
        row = dict(raw)
        fid = str(row.get("fault_id") or "")
        members = triplet_member_ids(row)
        member_segs = set()
        arcs = []
        for member in members:
            record = by_aux.get(member) or {}
            try:
                member_segs.add(int(record["seg_idx"]))
            except (KeyError, TypeError, ValueError):
                pass
            try:
                arcs.append(float(record["arc_s"]))
            except (KeyError, TypeError, ValueError):
                pass
        if len(member_segs) <= 1:
            segs = set(member_segs)
        else:
            segs = set(member_segs)
            if arcs:
                lo, hi = min(arcs), max(arcs)
                segs.update(int(sg) for (f, sg), (s0, s1) in (seg_arc or {}).items()
                            if f == fid and s1 > lo and s0 < hi)
        row["segs"] = ",".join(str(sg) for sg in sorted(segs))
        out.append(row)
    return out


__all__ = ["association_by_aux", "assign_triplet_segments", "triplet_member_ids",
           "triplet_segment_ids"]
