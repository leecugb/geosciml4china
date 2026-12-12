"""Generalized age order and exact-pair adjudication for GZBD younger_side.

The strict interval engine remains the default for contact-type entailment.
MapGIS same-system composite-stage codes have a separate, generalized ordinal
convention for younger-side products. Native side-dot/dash directions are
independent visual evidence; agreement is recorded as mutual support and a
contrary native direction is explicitly flagged and corrected by self-supported
age evidence without altering the native source.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd

from .. import temporal

SCHEMA = "geosciml4china/younger-side-adjudications/v1"
_SIDE_CODES_RE = re.compile(r"([A-Za-zΑ-ω0-9↓↑→.-]+)\(")


def registry_path(root: str | Path, sheet_key: str) -> Path | None:
    root = Path(root)
    for path in (root / "data" / f"younger_side_adjudications_{sheet_key}.json",
                 root / f"younger_side_adjudications_{sheet_key}.json"):
        if path.is_file():
            return path
    return None


def _side_codes(text) -> tuple[str, ...]:
    return tuple(temporal.normalize_mgis_code(code)
                 for code in _SIDE_CODES_RE.findall(str(text or "")))


def _validate_entry(entry: dict, sheet_key: str) -> tuple[str, str]:
    if entry.get("status") != "adjudicated":
        return "", ""
    if entry.get("source") != "human_ruling":
        raise ValueError("younger-side adjudication source must be human_ruling")
    older = temporal.normalize_mgis_code(entry.get("older_code"))
    younger = temporal.normalize_mgis_code(entry.get("younger_code"))
    if not older or not younger or older == younger:
        raise ValueError("younger-side adjudication requires distinct older/younger codes")
    return older, younger


def station_qualified_strict_directions(
        path: str | Path, *, unit_names=None, unit_layers=None) -> dict[int, dict]:
    """Derive strict age direction only from unambiguous singleton stations.

    Multi-code and empty stations remain in the native audit but are excluded
    from this directional entailment. Each side must have at least one clean
    singleton station and all clean singleton codes on that side must agree.
    This is ambiguity filtering, not a majority or youngest-unit vote.
    """
    path = Path(path)
    if not path.is_file():
        return {}
    frame = pd.read_csv(path, dtype=str).fillna("")
    unit_names = {temporal.normalize_mgis_code(key): value
                  for key, value in (unit_names or {}).items()}
    unit_layers = {temporal.normalize_mgis_code(key): value
                   for key, value in (unit_layers or {}).items()}
    result = {}
    for idx, group in frame.groupby("idx", sort=False):
        units = {}
        counts = {}
        for side_name in ("left", "right"):
            rows = group[group["side"] == side_name]
            singleton = []
            ambiguous = 0
            for _, row in rows.iterrows():
                if str(row.get("reason") or ""):
                    continue
                try:
                    codes = json.loads(row.get("codes") or "[]")
                except (TypeError, ValueError, json.JSONDecodeError):
                    continue
                if len(codes) == 1:
                    singleton.append(temporal.normalize_mgis_code(codes[0]))
                elif len(codes) > 1:
                    ambiguous += 1
            unique = sorted(set(singleton))
            if len(unique) == 1:
                code = unique[0]
                units[side_name] = {
                    "code": code, "name": unit_names.get(code, code),
                    "layer": unit_layers.get(code, "?"),
                }
                counts[side_name] = {"singleton": len(singleton), "ambiguous_excluded": ambiguous}
        if len(units) != 2:
            continue
        side = temporal.strict_younger_side([units["left"]], [units["right"]])
        if not side:
            continue
        idx_int = int(idx)
        reference = (f"{path.name}#idx={idx_int};"
                     f"left={counts['left']};right={counts['right']}")
        result[idx_int] = {
            "young_side": side, "source": "station_qualified_strict_age",
            "evidence_ref": reference,
            "left_code": units["left"]["code"], "right_code": units["right"]["code"],
            "left_unit": units["left"], "right_unit": units["right"],
            "station_counts": counts,
        }
    return result


def apply_station_unconformity_guards(
        report: pd.DataFrame, station_age_evidence, significant_gap_fn,
) -> tuple[pd.DataFrame, list[dict]]:
    """Reject a solid-line conformable suggestion after a proven age hiatus.

    The caller supplies the canonical significant-gap predicate so this module
    does not duplicate or weaken the main GZBD depositional-hiatus rule.
    """
    audit = []
    for index, row in report.iterrows():
        if str(row.get("rule_contact") or "") != "整合接触":
            continue
        idx = int(row["idx"])
        evidence = station_age_evidence.get(idx)
        if not evidence:
            continue
        if not significant_gap_fn([evidence["left_unit"]], [evidence["right_unit"]]):
            continue
        reference = evidence["evidence_ref"]
        previous = str(row.get("verdict") or "")
        native_code = str(row["gzbd"])
        verdict = "标定通过" if native_code in ("04", "24") else "分歧"
        report.at[index, "verdict"] = verdict
        report.at[index, "rule_contact"] = "不整合接触"
        report.at[index, "rule_conf"] = "conflict" if verdict == "分歧" else "verified"
        report.at[index, "expected"] = "04/24"
        report.at[index, "rule_younger"] = (
            "显著沉积间断（唯一单兀站位；仅排除整合，不自动细化角度/平行）")
        report.at[index, "rule_pair"] = (
            str(row.get("rule_pair") or "")
            + f"＋站位显著沉积间断:{reference}；单实线不得细化角度/平行")
        audit.append({
            "idx": idx, "gzbd": native_code, "previous_verdict": previous,
            "verdict": verdict, "previous_contact": "整合接触",
            "guard_contact": "不整合接触", "evidence_ref": reference,
            "left_code": evidence["left_code"], "right_code": evidence["right_code"],
            "station_counts": json.dumps(evidence["station_counts"], ensure_ascii=False),
        })
    return report, audit


def apply_younger_side_evidence(
        report: pd.DataFrame, *, native_younger_sides=None,
        native_evidence_refs=None, composite_only: bool = False,
        station_age_evidence=None,
) -> tuple[pd.DataFrame, list[dict]]:
    """Combine native direction with independent age-order self-support.

    Native side dots/dashes can directly supply young_side. Strict/existing age
    evidence or the generalized composite-stage rule independently audits it.
    A contrary native direction is preserved as a source error while the
    self-supported direction corrects the derived product. Native-only and
    mutually supported records are explicitly distinguished.
    """
    native_younger_sides = native_younger_sides or {}
    native_evidence_refs = native_evidence_refs or {}
    station_age_evidence = station_age_evidence or {}
    audit = []
    for index, row in report.iterrows():
        left = _side_codes(row.get("left"))
        right = _side_codes(row.get("right"))
        order = (temporal.composite_stage_age_order(left, right)
                 if len(left) == 1 and len(right) == 1 else temporal.CompositeAgeOrder())
        if composite_only and not order.side:
            continue
        idx = int(row["idx"])
        existing = str(row.get("young_side") or "")
        station = station_age_evidence.get(idx, {})
        station_side = str(station.get("young_side") or "") if not existing else ""
        if station_side:
            existing = station_side
        native_side = str(native_younger_sides.get(idx) or "")
        native_ref = str(native_evidence_refs.get(idx) or "")
        if native_side and not native_ref:
            raise ValueError(f"native younger-side evidence requires a reference at idx={idx}")
        if not (existing or order.side or native_side):
            continue
        rule_pair = str(row.get("rule_pair") or "")
        if existing:
            side = existing
            base_source = (str(station.get("source") or "station_qualified_strict_age")
                           if station_side else
                           "human_ruling" if "时代裁定:" in rule_pair
                           else "existing_age_evidence")
        elif order.side:
            side = order.side
            base_source = "stratigraphic_age_order"
        else:
            side = native_side
            base_source = "visual_semantics"
        rule_tension = bool(existing and order.side and existing != order.side)
        native_conflict = bool(native_side and base_source != "visual_semantics"
                               and native_side != side)
        if native_conflict:
            status = "corrected_native_direction"
            source = base_source + "+native_direction_correction"
            native_relation = "corrected_conflict"
        elif base_source == "visual_semantics":
            status = "native_only"
            source = base_source
            native_relation = "native_only"
        else:
            status = "resolved"
            if native_side:
                source = ("visual_semantics+stratigraphic_age_order"
                          if base_source == "stratigraphic_age_order"
                          else base_source + "+visual_semantics")
                native_relation = "mutual_support"
            else:
                source = base_source
                native_relation = "not_available"
        report.at[index, "young_side"] = side
        station_ref = str(station.get("evidence_ref") or "") if station_side else ""
        reference = (f"temporal:{order.rule}#{'|'.join(left)}<->{'|'.join(right)}"
                     if order.side else station_ref or native_ref
                     or f"_gzbd_calibration_report.csv#{idx}")
        rule_note = ""
        if order.side:
            rule_note += f"＋时代秩序:{reference}={order.side}"
        elif existing:
            rule_note += f"＋既有时代方向对账:{existing}"
        if station_ref:
            rule_note += f"＋站位唯一单兀严格时代:{station_ref}={station_side}"
        if native_side:
            rule_note += f"＋原生年轻侧:{native_ref}={native_side}"
        if rule_tension:
            rule_note += (f"＋时代判据重叠:existing={existing}，composite={order.side}；"
                          "保留既有方向及反证")
        if native_conflict:
            rule_note += (f"＋原生方向纠错:native={native_side}→product={side}；"
                          "原生反证保留")
        report.at[index, "rule_pair"] = rule_pair + rule_note
        conflicts = []
        if rule_tension:
            conflicts.append(f"existing={existing} != composite={order.side}")
        if native_conflict:
            conflicts.append(f"native_younger_side={native_side} != self_support={side}")
        audit.append({
            "idx": idx, "gzbd": str(row["gzbd"]),
            "left_code": "|".join(left), "right_code": "|".join(right),
            "left_ranks": "|".join(f"{value:g}" for value in order.left_ranks),
            "right_ranks": "|".join(f"{value:g}" for value in order.right_ranks),
            "age_order": order.rule, "age_order_side": order.side,
            "native_younger_side": native_side, "native_evidence_ref": native_ref,
            "native_visual_relation": native_relation,
            "self_support_source": base_source,
            "self_support_evidence_ref": station_ref,
            "station_counts": (json.dumps(station.get("station_counts") or {}, ensure_ascii=False)
                               if station_side else ""),
            "existing_younger_side": existing, "young_side": side,
            "source": source, "status": status,
            "conflict": "; ".join(conflicts), "evidence_ref": reference,
        })
    return report, audit


def apply_composite_age_order(
        report: pd.DataFrame, *, native_younger_sides=None,
        native_evidence_refs=None,
) -> tuple[pd.DataFrame, list[dict]]:
    """Backward-compatible composite-only view of the general evidence engine."""
    return apply_younger_side_evidence(
        report, native_younger_sides=native_younger_sides,
        native_evidence_refs=native_evidence_refs, composite_only=True)


def apply_younger_side_adjudications(
        report: pd.DataFrame, root: str | Path, sheet_key: str,
        *, skip_indices=None,
) -> tuple[pd.DataFrame, list[dict]]:
    """Apply exact singleton unit-pair rulings and return an audit row per hit.

    Existing contrary directions fail closed.  Multi-unit sides, unrelated
    pairs and pending proposals are unchanged.  Contact semantics are not
    edited; only young_side and its evidence reference are added.
    """
    path = registry_path(root, sheet_key)
    skip_indices = {int(value) for value in (skip_indices or ())}
    if path is None:
        return report, []
    document = json.loads(path.read_text(encoding="utf-8"))
    if document.get("schema") != SCHEMA or document.get("sheet") != sheet_key:
        raise ValueError(f"younger-side adjudication sheet/schema mismatch: {path}")
    entries = []
    raw_entries = document.get("adjudications") or []
    if not isinstance(raw_entries, list):
        raise ValueError(f"younger-side adjudications must be an array: {path}")
    for entry in raw_entries:
        if not isinstance(entry, dict):
            raise ValueError(f"younger-side adjudication entry must be an object: {path}")
        older, younger = _validate_entry(entry, sheet_key)
        if older:
            entries.append((older, younger, entry))
    audit = []
    for index, row in report.iterrows():
        if int(row["idx"]) in skip_indices:
            continue
        left = _side_codes(row.get("left"))
        right = _side_codes(row.get("right"))
        if len(left) != 1 or len(right) != 1:
            continue
        for older, younger, entry in entries:
            if {left[0], right[0]} != {older, younger}:
                continue
            side = "left" if left[0] == younger else "right"
            existing = str(row.get("young_side") or "")
            if existing and existing != side:
                raise ValueError(
                    f"younger-side adjudication conflicts with existing direction at idx={row.get('idx')}: "
                    f"{existing} != {side}")
            report.at[index, "young_side"] = side
            reference = f"{path.name}#{older}|{younger}"
            rule_pair = str(row.get("rule_pair") or "")
            if reference not in rule_pair:
                report.at[index, "rule_pair"] = rule_pair + f"＋时代裁定:{reference}"
            audit.append({
                "idx": int(row["idx"]), "gzbd": str(row["gzbd"]),
                "older_code": older, "younger_code": younger,
                "young_side": side, "source": "human_ruling",
                "evidence": str(entry.get("evidence") or ""),
                "adjudication_ref": reference,
            })
    return report, audit


__all__ = ["SCHEMA", "apply_composite_age_order", "apply_younger_side_evidence",
           "apply_station_unconformity_guards", "apply_younger_side_adjudications",
           "registry_path", "station_qualified_strict_directions"]
