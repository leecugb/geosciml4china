"""Resolve reviewed native auxiliary-point profiles without private audit drivers."""
from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path


def apply_native_aux_profile(root: Path, key: str, values: dict, *,
                             native_root: Path | None = None,
                             layer_loader) -> dict:
    """Apply sheet-scoped native auxiliary conventions and return their audit.

    The caller supplies a public native-layer loader. Generic category labels
    never acquire fault semantics globally and no production feature-ID branch
    is introduced.
    """
    root = Path(root)
    registry_path = root / "data" / f"fault_aux_code_semantics_{key}.json"
    registry = (json.loads(registry_path.read_text(encoding="utf-8"))
                if registry_path.exists() else {})
    roles = {"1281": "tick_variant", "1894": "arrow_variant"}
    for code, entry in (registry.get("codes", registry) or {}).items():
        if isinstance(entry, dict) and entry.get("role") in (
                "tick_variant", "arrow_variant", "hook_variant"):
            roles[str(code)] = str(entry["role"])
    frame = layer_loader(str(native_root or root), "LDZOFBB099.WT", graphic=True)

    def native_code(value) -> str:
        try:
            return str(int(float(value)))
        except (TypeError, ValueError):
            return str(value or "")

    category_counts: Counter = Counter()
    arrow_counts: Counter = Counter()
    for _, row in frame.iterrows():
        code = native_code(row.get("symbol_no"))
        role = roles.get(code)
        if not role:
            continue
        category = str(row.get("CHFCEC") or "")
        category_counts[category] += 1
        if role == "arrow_variant":
            arrow_counts[(category, code)] += 1
    before = {k: values.get(k) for k in (
        "aux_filter", "b_symbol_raw", "b_dip_offset_deg", "b_angle_remap_deg")}
    overlay_path = root / "data" / f"fault_aux_profile_{key}.json"
    overlay = {}
    if overlay_path.exists():
        overlay = json.loads(overlay_path.read_text(encoding="utf-8"))
        if str(overlay.get("sheet") or key) != key:
            raise ValueError(f"{key}: auxiliary profile sheet mismatch: {overlay_path}")
        allowed = {
            "aux_filter", "b_symbol_raw", "b_dip_offset_deg", "b_angle_remap_deg",
            "aux_dip_annotation_categories", "aux_dip_annotation_style_match",
            "aux_dip_annotation_max_pair_m",
        }
        for field in allowed:
            if field in overlay:
                values[field] = overlay[field]
        selected_native = str(values["aux_filter"])
        if selected_native not in category_counts:
            raise ValueError(f"{key}: reviewed aux category {selected_native!r} has no "
                             f"registered native symbols; available={dict(category_counts)}")
    candidates = {cat for cat in category_counts
                  if cat and ("断层" in cat or "断裂" in cat)}
    if values["aux_filter"] not in candidates and not overlay:
        if len(candidates) == 1:
            values["aux_filter"] = next(iter(candidates))
        elif candidates:
            raise ValueError(f"{key}: multiple native aux categories require adjudication: "
                             f"{sorted(candidates)}")
    selected = values["aux_filter"]
    b_counts = {code: n for (cat, code), n in arrow_counts.items() if cat == selected}
    if "1894" in b_counts:
        primary = "1894"
    elif "1851" in b_counts:
        primary = "1851"
    else:
        primary = str(values["b_symbol_raw"])
    if primary in ("1894", "1851"):
        values["b_symbol_raw"] = int(primary)
        glyph_path = root / "data" / f"glyph_semantics_{key}.json"
        glyph = (json.loads(glyph_path.read_text(encoding="utf-8"))
                 if glyph_path.exists() else {})
        rotation = (glyph.get("rotations") or {}).get(primary) or {}
        if "base" in rotation:
            base = float(rotation["base"])
            values["b_dip_offset_deg"] = base
            values["b_angle_remap_deg"] = base
    after = {k: values.get(k) for k in before}
    return {
        "schema": "a-class/native-aux-profile-audit/v1",
        "sheet": key,
        "before": before,
        "after": after,
        "changed": before != after,
        "native_symbol_category_counts": dict(sorted(category_counts.items())),
        "selected_category_arrow_counts": dict(sorted(b_counts.items())),
        "selected_category_symbol_count": category_counts.get(str(selected), 0),
        "profile_overlay": ({
            "path": str(overlay_path.relative_to(root)),
            "sha256": hashlib.sha256(overlay_path.read_bytes()).hexdigest(),
            "settings": {k: overlay[k] for k in overlay if k in {
                "aux_filter", "b_symbol_raw", "b_dip_offset_deg", "b_angle_remap_deg",
                "aux_dip_annotation_categories", "aux_dip_annotation_style_match",
                "aux_dip_annotation_max_pair_m"}},
        } if overlay else {}),
        "selection_rule": ("reviewed sheet profile overlay takes precedence; otherwise "
                           "unique fault-named native category; primary 1894 > 1851; "
                           "variants retain abstract base"),
    }
