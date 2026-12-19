# -*- coding: utf-8 -*-
"""MapGIS graphic-library evidence for geological-semantic calibration.

This module turns native graphic references into auditable evidence.  It does
not infer a style and never changes native graphic parameters.  A line-style
number becomes semantic evidence only after LINESTY decoding succeeds and the
optional registered geometry fingerprint/form agrees.  Attitude symbols are
classified from their actual Subgraph geometry; shared shapes remain
ambiguous instead of being promoted to an unjustified semantic decision.

Authority is deliberately narrower than human adjudication: registered/user
codebook decisions remain authoritative, while decoded graphic evidence
outranks fitted/statistical proposals.  Missing libraries and unknown shapes
are explicit non-results, so the legacy spatial/prior pipeline can fall back
without pretending that graphic parsing occurred.

Frozen fingerprint recipe ``linesty-feature-v1`` (2026-11-16, VARIANT-4 fix)
----------------------------------------------------------------------------
Line-style fingerprints describe the *effective drawn variant*, not the whole
main record.  The payload is built as::

    payload = {
        "recipe": "linesty-feature-v1",
        "no": <LINESTY record number>,
        "aux": <effective aux after the aux_flag rule>,
        "variant": "overlay" | "variant:<aux>" | "fallback:0" |
                   "native_rhythm" | "all",
        "main": [{"geometry": <subline parameter_geometry()>, "period_mm": ...}, ...],
        "aux_overlay": [<same subline dicts for an independent aux record>],
    }
    fingerprint = sha256(json.dumps(_jsonable(payload), ensure_ascii=False,
                                    sort_keys=True,
                                    separators=(",", ":")).encode("utf-8")).hexdigest()

``_jsonable`` stringifies+sorts mapping keys, keeps list order, rounds finite
floats to 8 decimals, renders non-finite floats as strings, unwraps numpy
scalars via ``.item()`` and falls back to ``str`` for anything else.  Registry
``sha256`` entries MUST be computed over exactly this recipe.

Variant selection describes the *stored structural geometry* used as semantic
evidence; it is not a claim that every renderer fallback branch reproduces that
geometry.  An independent aux record contributes its generic zero-subline
payload as an overlay.  Non-solid main records select ``main.sublines[aux]``
when in range and otherwise use the generic zero-subline fallback.  All-solid
records retain every pen overlay.  Style family 2 keeps its whole native-rhythm
record.  Unsupported renderer branches therefore remain explicitly outside the
claim of visual equivalence.

Structural form vocabulary (environment-independent, FORM-8 fix)
----------------------------------------------------------------
``structural_form()`` replicates the deterministic structural rules of
pymapgis.linesty ``classify_form`` over an explicit subline list and never
consults the lazily-loaded adjudicated table, so evidence CSVs are
byte-identical in the published wheel and in a full source checkout:

- ``坐标列花样（填充多边形族）``
- ``虚线族（沿线节奏+笔）``
- ``实线``
- ``点线族（无可见 24B 实线分量）``
- ``线+点复合``
- ``复合花样（形态待裁定）``

Native aux_flag rule (AUXFLAG-1)
--------------------------------
Any consumer of ``(linetype, aux_linetype)`` must honour the renderer rule
(pymapgis.graphic: ``if aux_flag != 0: aux = 0``).  ``effective_aux`` and
``GraphicSemanticResolver.line_style(..., aux_flag=...)`` centralise it:
``aux_flag != 0`` zeroes a phantom aux; ``aux_flag=None`` (a stale L0 without
the column) consumes the stored aux and says so in ``detail``.

Availability honesty (AVAIL-2/F3)
---------------------------------
``*_configured`` means an SLIB directory is set (or a library was injected);
``*_available`` means the library object actually opened.  A configured but
broken library yields per-record status ``unavailable`` (channel absent),
while ``decode_failed`` is reserved for per-record decode failures and
truncated subline pointer tables (TRUNC-6).

Evidence tiers (consumers: gzbd cascade branch, gzeeb MLE vote)
---------------------------------------------------------------
``graphic_vote`` returns ``(semantic, tier)``:

- ``decoded`` — status ``resolved`` with a non-empty semantic (consumers vote
  the top tier, e.g. +3);
- ``legacy`` — no evidence object exists (channel not configured) and a bare
  native-parameter registry entry supplies the semantic (+2, labelled);
- ``legacy_fallback`` — the channel is configured but this record is
  ``decode_failed``/``unavailable``/``not_registered``; the bare registry
  semantic is used and labelled (+2);
- ``("", "")`` — ``signature_mismatch``/``form_mismatch``/library identity
  failure: zero vote forever (a mismatch is evidence of library/registry
  drift, not of absence), plus an anomaly event in ``resolver.events``.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path, PureWindowsPath
from typing import Any, Mapping, Optional, Sequence

#: Frozen line-style fingerprint payload recipe identifier.  Registry sha256
#: entries are only comparable when computed over this exact recipe.
FINGERPRINT_RECIPE = "linesty-feature-v1"

#: Subline visibility threshold — mirrors linesty.SUBLINE_VISIBLE_MIN_MM.
_VISIBLE_MIN_MM = 0.1

#: Registry label normalisation applied at load time (REGISTRY-5): the
#: adjudicated vocabulary's 层理产状 is the same semantic as the calibration
#: vocabulary's 地层产状; the rename is recorded in the entry note.
_LABEL_ALIAS = {"层理产状": "地层产状"}


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and not math.isfinite(value):
        return ""
    text = str(value).strip()
    return "" if text.lower() in ("nan", "none") else text


def native_int(value: Any, default: int = 0) -> int:
    """Read an optional native integer without allowing NaN to abort a layer."""
    try:
        number = float(value)
        return int(number) if math.isfinite(number) else default
    except (TypeError, ValueError, OverflowError):
        return default


def _jsonable(value: Any) -> Any:
    """Return deterministic, JSON-safe native library geometry."""
    if isinstance(value, Mapping):
        return {str(k): _jsonable(v) for k, v in sorted(value.items(), key=lambda x: str(x[0]))}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (int, str, bool)) or value is None:
        return value
    if isinstance(value, float):
        return round(value, 8) if math.isfinite(value) else str(value)
    # numpy scalar values and similar duck-typed numeric objects.
    if hasattr(value, "item"):
        try:
            return _jsonable(value.item())
        except (TypeError, ValueError):
            pass
    return str(value)


def geometry_fingerprint(value: Any) -> str:
    """SHA-256 over decoded library geometry, independent of map coordinates."""
    payload = json.dumps(
        _jsonable(value), ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class GraphicEvidence:
    """One feature's graphic-library evidence (or an explicit non-result).

    ``variant`` records which stored structural variant the fingerprint/form
    describe (``overlay`` / ``variant:<aux>`` / ``fallback:0`` /
    ``native_rhythm`` / ``all``); ``guard`` records passed registry guards;
    ``lib_id`` is the first 12 hex chars of the decoded library file's SHA-256
    so every decisive vote is traceable to a concrete library.
    Both default to ``""`` so pre-2026-11 constructors and CSVs stay valid.
    """

    domain: str
    status: str
    semantic: str = ""
    form: str = ""
    source: str = ""
    ref: str = ""
    fingerprint: str = ""
    candidates: tuple[str, ...] = field(default_factory=tuple)
    detail: str = ""
    variant: str = ""
    guard: str = ""
    lib_id: str = ""
    visual_family: str = ""
    direction: str = ""
    # Independent visual-expression axes.  ``status/semantic`` describe the
    # product evidence result; these fields preserve what the library itself
    # expressed and whether the host admitted that expression as a product.
    # Empty values in old CSVs mean unknown, never implicit eligibility.
    visual_status: str = ""
    visual_semantic: str = ""
    eligibility: str = ""
    # Independent native line-width axis (2026-11-21 fault ruling):
    # 0.3/0.5/0.8 encode level 1/2/3, never kinematic type.
    native_width: float | None = None
    visual_level: str = ""
    # Optional evidence-only GRG envelope. It never participates in semantic
    # closure and remains absent under G4C_ABLATE=grg and in legacy CSVs.
    grg: Mapping[str, Any] | None = None

    @property
    def decisive(self) -> bool:
        return self.status == "resolved" and bool(self.semantic)

    def columns(self) -> dict[str, Any]:
        columns = {
            "graphic_domain": self.domain,
            "graphic_status": self.status,
            "graphic_semantic": self.semantic,
            "graphic_form": self.form,
            "graphic_source": self.source,
            "graphic_ref": self.ref,
            "graphic_fingerprint": self.fingerprint,
            "graphic_candidates": "|".join(self.candidates),
            "graphic_detail": self.detail,
            "graphic_variant": self.variant,
            "graphic_guard": self.guard,
            "graphic_lib_id": self.lib_id,
            "graphic_visual_family": self.visual_family,
            "graphic_direction": self.direction,
            "graphic_visual_status": self.visual_status,
            "graphic_visual_semantic": self.visual_semantic,
            "graphic_eligibility": self.eligibility,
            "graphic_native_width": ("" if self.native_width is None
                                     else format(self.native_width, ".12g")),
            "graphic_visual_level": self.visual_level,
        }
        if self.grg is not None:
            from ..grg import canonical_json
            columns["graphic_grg"] = canonical_json(self.grg)
        return columns


def is_nappe_semantic(value: Any) -> bool:
    """Whether a label is a nappe base type or a parameterized nappe refinement."""
    text = str(value or "")
    for separator in ("（", "("):
        text = text.split(separator, 1)[0]
    return text.strip() == "推覆体边界"


def nappe_line_support(evidence) -> bool:
    """Whether decoded native geometry admits the product ``推覆体边界``.

    The current visual-semantics path must resolve the solid-line + triangular-
    teeth family.  Legacy registry-only CSVs have no visual family, so they must
    instead prove a guarded, fingerprinted filled-polygon line form.  A single
    solid line, a codebook label, a fault name, low dip or old-over-young
    stratigraphy can never satisfy this gate by themselves.
    """
    if evidence is None:
        return False
    mapped = isinstance(evidence, Mapping)

    def field(name: str):
        return (evidence.get("graphic_" + name) if mapped
                else getattr(evidence, name, None))

    status = str(field("status") or "")
    semantic = str(field("semantic") or "")
    if status != "resolved" or semantic != "推覆体边界":
        return False
    family = str(field("visual_family") or "")
    if family:
        return family == "实线+三角齿"
    return (str(field("form") or "") == "坐标列花样（填充多边形族）"
            and bool(field("guard")) and bool(field("fingerprint")))


def revived_line_support(evidence) -> bool:
    """Whether native geometry explicitly supports ``复活断层``.

    The admitted visual family is solid main line + perpendicular short ticks.
    Names, code labels and unrelated point/dash patterns cannot substitute.
    Legacy rows without a decoded visual family remain unsupported.
    """
    if evidence is None:
        return False
    mapped = isinstance(evidence, Mapping)

    def field(name: str):
        return (evidence.get("graphic_" + name) if mapped
                else getattr(evidence, name, None))

    return (str(field("status") or "") == "resolved"
            and str(field("semantic") or "") in ("复活断层", "复活断层表达")
            and str(field("visual_family") or "") == "实线+垂直短线")


def graphic_columns(evidence: Optional[GraphicEvidence]) -> dict[str, Any]:
    """Stable CSV schema, including features without a library decision."""
    if evidence is not None:
        return evidence.columns()
    return GraphicEvidence(domain="", status="not_evaluated").columns()


def read_graphic_evidence(
    path: str | Path, *, id_column: str = "idx"
) -> dict[int, GraphicEvidence]:
    """Read a calibration CSV's graphic columns without recomputing semantics.

    Pre-2026-11 CSVs lack ``graphic_variant``/``graphic_lib_id``; they load
    with empty defaults (additive schema change only).
    """
    import pandas as pd

    p = Path(path)
    if not p.exists():
        return {}
    df = pd.read_csv(p, dtype=str)
    if id_column not in df.columns or "graphic_status" not in df.columns:
        return {}
    out = {}
    for _, row in df.iterrows():
        try:
            idx = int(float(row[id_column]))
        except (TypeError, ValueError):
            continue
        candidates = tuple(
            x for x in _text(row.get("graphic_candidates")).split("|") if x
        )
        try:
            native_width = float(row.get("graphic_native_width"))
            if not math.isfinite(native_width):
                native_width = None
        except (TypeError, ValueError, OverflowError):
            native_width = None
        grg_text = _text(row.get("graphic_grg"))
        grg_payload = None
        if grg_text:
            try:
                grg_payload = json.loads(grg_text)
            except ValueError as exc:
                raise ValueError(f"Invalid graphic_grg JSON for {id_column}={idx}") from exc
            if not isinstance(grg_payload, Mapping):
                raise ValueError(f"graphic_grg must be an object for {id_column}={idx}")
        out[idx] = GraphicEvidence(
            domain=_text(row.get("graphic_domain")) or "attitude",
            status=_text(row.get("graphic_status")),
            semantic=_text(row.get("graphic_semantic")),
            form=_text(row.get("graphic_form")),
            source=_text(row.get("graphic_source")),
            ref=_text(row.get("graphic_ref")),
            fingerprint=_text(row.get("graphic_fingerprint")),
            candidates=candidates,
            detail=_text(row.get("graphic_detail")),
            variant=_text(row.get("graphic_variant")),
            guard=_text(row.get("graphic_guard")),
            lib_id=_text(row.get("graphic_lib_id")),
            visual_family=_text(row.get("graphic_visual_family")),
            direction=_text(row.get("graphic_direction")),
            visual_status=_text(row.get("graphic_visual_status")),
            visual_semantic=_text(row.get("graphic_visual_semantic")),
            eligibility=_text(row.get("graphic_eligibility")),
            native_width=native_width,
            visual_level=_text(row.get("graphic_visual_level")),
            grg=grg_payload,
        )
    return out


def directed_normal(direction: str, y_coef: Any = None) -> str:
    """Apply the native Y coefficient to a signed library normal direction."""
    text = str(direction or "")
    if text not in ("positive_normal", "negative_normal") or y_coef is None:
        return text
    try:
        coefficient = float(y_coef)
    except (TypeError, ValueError, OverflowError):
        return "unknown"
    if not math.isfinite(coefficient) or math.isclose(coefficient, 0.0, abs_tol=1e-12):
        return "unknown"
    if coefficient < 0:
        return ("negative_normal" if text == "positive_normal" else "positive_normal")
    return text


def effective_aux(aux: Any, aux_flag: Any = None) -> int:
    """Native aux consumption rule (canonical: pymapgis.graphic WL renderer).

    ``aux_flag != 0`` marks a residual/phantom aux byte — the format renders
    the feature as ``(linetype, 0)``, so the aux is zeroed before any registry
    lookup or fingerprint.  ``aux_flag=None`` (a stale L0 lacking the column)
    consumes the stored aux; callers surface that in the evidence detail.
    """
    if aux_flag is None:
        return native_int(aux)
    return 0 if native_int(aux_flag) != 0 else native_int(aux)


def registry_entry(registry: Mapping[str, Any], linetype: int, aux: int) -> tuple[Any, str]:
    """Pair-key-first registry lookup: ``'lt|aux'`` then bare ``'lt'``.

    The bare fallback is backward-compatible and stays distinguishable via
    ``GraphicEvidence.source`` (``*_legacy``).  Both the decoded channel and
    the no-library legacy channel resolve entries through this one helper so
    pair-keyed registrations are visible in every environment (F7).
    """
    pair = f"{linetype}|{aux}"
    if pair in registry:
        return registry[pair], pair
    return registry.get(str(linetype)), str(linetype)


def _registry_entry(registry: Mapping[str, Any], linetype: int, aux: int) -> tuple[Any, str]:
    """Backward-compatible alias of :func:`registry_entry`."""
    return registry_entry(registry, linetype, aux)


def graphic_vote(evidence: Optional[GraphicEvidence], bare_semantic: Any) -> tuple[str, str]:
    """Unified graphic-vote arbitration → ``(semantic, tier)``.

    Tiers: ``decoded`` (decisive decoded evidence), ``legacy`` (no evidence
    object — channel not configured — bare registry vote), ``legacy_fallback``
    (channel configured but this record decode_failed/unavailable/not
    registered).  ``signature_mismatch``/``form_mismatch`` return ``("", "")``:
    a mismatch is library/registry drift, never silently fallen back from.
    """
    bare = str(bare_semantic or "").strip()
    if evidence is None:
        return (bare, "legacy") if bare else ("", "")
    if evidence.decisive:
        return evidence.semantic, "decoded"
    if evidence.status in ("signature_mismatch", "form_mismatch",
                           "recipe_mismatch", "invalid_reference"):
        return "", ""
    if evidence.status == "not_registered":
        if evidence.eligibility == "host_ineligible":
            return "", ""  # 视觉候选未获宿主资格，不得借 legacy_fallback 回入
        return (bare, "legacy_fallback") if bare else ("", "")
    # decode_failed / unavailable / unresolved / ambiguous 可在注册表明确
    # 提供裸号语义时使用 legacy_fallback；invalid_reference 已在上方归零。
    return (bare, "legacy_fallback") if bare else ("", "")


def status_summary(evidence_map: Any) -> dict[str, int]:
    """Count GraphicEvidence statuses over a mapping's values or an iterable."""
    values = evidence_map.values() if isinstance(evidence_map, Mapping) else evidence_map
    counter: Counter = Counter()
    for evidence in values:
        if evidence is not None:
            counter[str(getattr(evidence, "status", "") or "unknown")] += 1
    return dict(counter)


def format_status_summary(summary: Mapping[str, int]) -> str:
    """Honest coverage metric: per-status counts, never attempt counts."""
    if not summary:
        return "无图形证据记录"
    mismatch = sum(int(summary.get(k, 0)) for k in
                   ("signature_mismatch", "form_mismatch", "recipe_mismatch"))
    order = ("resolved", "ambiguous", "decode_failed", "unavailable",
             "not_registered", "not_symbol", "unresolved", "invalid_reference",
             "not_evaluated")
    parts = [f"{k} {summary[k]}" for k in order if summary.get(k)]
    if mismatch:
        parts.append(f"mismatch {mismatch}")
    parts.extend(f"{k} {v}" for k, v in summary.items()
                 if k not in order and k not in (
                     "signature_mismatch", "form_mismatch", "recipe_mismatch"))
    return " / ".join(parts) if parts else "无图形证据记录"


def _guard_name(spec: Mapping[str, Any]) -> str:
    """Name the registry guards that were actually declared for an entry."""
    guards = []
    if str(spec.get("sha256") or spec.get("fingerprint") or "").strip():
        guards.append("sha256")
    if str(spec.get("form") or "").strip():
        guards.append("form")
    return "+".join(guards)


def _normalize_semantics(mapping: Any) -> dict[str, Any]:
    """Apply the registry label alias (层理产状→地层产状) with a note trail."""
    out: dict[str, Any] = {}
    if not isinstance(mapping, Mapping):
        return out
    for key, value in mapping.items():
        if isinstance(value, Mapping):
            entry = dict(value)
            semantic = str(entry.get("semantic") or "").strip()
            if semantic in _LABEL_ALIAS:
                entry["semantic"] = _LABEL_ALIAS[semantic]
                note = str(entry.get("note") or "")
                entry["note"] = (
                    f"{note}（注册标签归一：{semantic}→{_LABEL_ALIAS[semantic]}）"
                ).strip()
            out[str(key)] = entry
        elif isinstance(value, str):
            out[str(key)] = _LABEL_ALIAS.get(value.strip(), value.strip())
        else:
            out[str(key)] = value
    return out


@dataclass(frozen=True)
class GraphicConfig:
    """Unified per-sheet graphic configuration (REGISTRY-5 consolidation).

    ``provenance`` records how the SLIB was resolved:
    ``sheet`` (graphic_semantics_<key>.json), ``legacy_sheet``
    (line_style_semantics_/glyph_semantics_<key>.json), ``convention``
    (SLIB directory beside the vectors), ``env`` (G4C_SLIB/PYMAPGIS_SLIB) or
    ``none``.  ``slib_sha256`` pins whole-library identity per file name
    (``Subgraph.lib``/``LINESTY.lib``); a mismatch disables the library.
    """

    slib_dir: Optional[str] = None
    slib_sha256: Mapping[str, str] = field(default_factory=dict)
    linetype_semantics: Mapping[str, Any] = field(default_factory=dict)
    fault_linetype_semantics: Mapping[str, Any] = field(default_factory=dict)
    symbol_semantics: Mapping[str, Any] = field(default_factory=dict)
    fingerprint_recipe: str = ""
    provenance: str = "none"
    source_path: str = ""
    # Explicit opt-in for structure-driven visual semantics.  Default False
    # preserves legacy zero behaviour; registry-driven decoding is unchanged.
    visual_semantics: bool = False


def _existing_directory(value: Any, root: Path) -> Optional[Path]:
    if not value:
        return None
    raw = str(value).strip()
    windows = PureWindowsPath(raw)
    if os.name != "nt":
        # A copied Windows absolute path cannot resolve to the current POSIX
        # project. Otherwise ``Path(...).parent`` could collapse it to root.
        if windows.is_absolute():
            return None
        # Relative MapGIS legacy configurations may still use backslashes.
        raw = raw.replace("\\", "/")
    p = Path(raw)
    if not p.is_absolute():
        p = root / p
    if p.suffix.lower() == ".lib":
        p = p.parent
    if not p.is_dir():
        return None
    return p


def _read_json(path: Path) -> Optional[Mapping[str, Any]]:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, Mapping) else None


def _sheet_aliases(sheet: Any) -> tuple[str, ...]:
    """Return configuration names in alias-then-code precedence order."""
    return tuple(dict.fromkeys(str(value) for value in (
        getattr(sheet, "key", ""), getattr(sheet, "code", "")) if str(value)))


def _registry_paths(root: Path, stem: str, aliases) -> list[Path]:
    paths = []
    for alias in aliases:
        paths.extend((root / "data" / f"{stem}_{alias}.json",
                      root / f"{stem}_{alias}.json"))
    return paths


def _resolve_slib(root: Path, key: str, code: str = "") -> tuple[Optional[Path], str]:
    """Sheet-before-env SLIB resolution (batch safety, gzeeb-F7).

    Priority: (1) ``graphic_semantics_<key-or-code>.json`` ``slib``; (2) legacy
    per-sheet JSONs (``slib``/``lib``); (3) conventional ``SLIB`` directories
    beside the vectors; (4) ``G4C_SLIB``/``PYMAPGIS_SLIB`` environment
    variables (last, so a global env var can never silently apply one sheet's
    library to another sheet in a batch run).
    """
    aliases = tuple(dict.fromkeys(value for value in (str(key), str(code)) if value))
    for path in _registry_paths(root, "graphic_semantics", aliases):
        if not path.exists():
            continue
        doc = _read_json(path)
        if doc is None:
            continue
        configured = _existing_directory(doc.get("slib"), root)
        if configured is not None:
            return configured, "sheet"
    for stem in ("line_style_semantics", "glyph_semantics"):
        for path in _registry_paths(root, stem, aliases):
            if not path.exists():
                continue
            doc = _read_json(path)
            if doc is None:
                continue
            configured = _existing_directory(doc.get("slib") or doc.get("lib"), root)
            if configured is not None:
                return configured, "legacy_sheet"
    for path in (root / "SLIB", root / "slib", root.parent / "SLIB"):
        if path.is_dir():
            return path, "convention"
    for env_name in ("G4C_SLIB", "PYMAPGIS_SLIB"):
        configured = _existing_directory(os.environ.get(env_name), root)
        if configured is not None:
            return configured, "env"
    return None, "none"


def slib_directory(sheet: Any) -> Optional[Path]:
    """Resolve the sheet's matching SLIB without borrowing another library.

    Sheet configuration outranks the environment: ``graphic_semantics_<key>
    .json`` (``slib``) → legacy per-sheet configs → conventional ``SLIB``
    directory beside the vectors → ``G4C_SLIB``/``PYMAPGIS_SLIB``.  No
    bundled/generic library is silently used for a sheet whose library was
    not configured; nonexistent configured directories count as unconfigured.
    """
    root = Path(sheet.root)
    resolved, _provenance = _resolve_slib(root, sheet.key, getattr(sheet, "code", ""))
    return resolved


def load_graphic_config(sheet: Any, *, include_global_adjudicated: bool = False) -> GraphicConfig:
    """Load the unified per-sheet graphic configuration.

    Resolution: ``graphic_semantics_<key>.json`` (``data/`` first, sheet root
    fallback; unified schema with ``slib``/``slib_sha256``/
    ``linetype_semantics``/``fault_linetype_semantics``/``symbol_semantics``/
    ``fingerprint_recipe``) → legacy ``line_style_semantics_<key>.json`` +
    ``glyph_semantics_<key>.json`` (native keys, ``slib``/``lib`` directory)
    → convention/env SLIB only.  The global ``adjudicated_standard`` files
    (``data/boundary_linetype_semantics.json``,
    ``data/attitude_symbol_semantics.json``) are merged under the resolved
    maps only when ``include_global_adjudicated=True`` (probe/census use) —
    they never activate the vote channel silently.  Registry labels are
    normalised (层理产状→地层产状) with the rename recorded in entry notes.
    """
    root = Path(sheet.root)
    key = sheet.key
    aliases = _sheet_aliases(sheet)
    config: Optional[GraphicConfig] = None

    for path in _registry_paths(root, "graphic_semantics", aliases):
        if not path.exists():
            continue
        doc = _read_json(path)
        if doc is None:
            continue
        slib = _existing_directory(doc.get("slib"), root)
        raw_pins = doc.get("slib_sha256")
        config = GraphicConfig(
            slib_dir=str(slib) if slib is not None else None,
            slib_sha256=({str(k): str(v) for k, v in raw_pins.items()}
                         if isinstance(raw_pins, Mapping) else {}),
            linetype_semantics=_normalize_semantics(doc.get("linetype_semantics")),
            fault_linetype_semantics=_normalize_semantics(doc.get("fault_linetype_semantics")),
            symbol_semantics=_normalize_semantics(doc.get("symbol_semantics")),
            fingerprint_recipe=str(doc.get("fingerprint_recipe") or ""),
            visual_semantics=(doc.get("visual_semantics") is True),
            provenance="sheet",
            source_path=str(path),
        )
        break

    if config is None:
        linetype: Mapping[str, Any] = {}
        fault_linetype: Mapping[str, Any] = {}
        symbols: Mapping[str, Any] = {}
        slib: Optional[Path] = None
        sources: list[str] = []
        for stem in ("line_style_semantics", "glyph_semantics"):
            for path in _registry_paths(root, stem, aliases):
                if not path.exists():
                    continue
                doc = _read_json(path)
                if doc is None:
                    continue
                sources.append(str(path))
                if slib is None:
                    slib = _existing_directory(doc.get("slib") or doc.get("lib"), root)
                if stem == "line_style_semantics":
                    linetype = _normalize_semantics(doc.get("linetype_semantics"))
                    fault_linetype = _normalize_semantics(doc.get("fault_linetype_semantics"))
                else:
                    symbols = _normalize_semantics(
                        doc.get("symbol_semantics") or doc.get("glyph_semantics"))
                break
        if sources:
            # A stale absolute path in a copied legacy registry must not disable
            # the normal convention/env SLIB resolution chain.  Keep the sheet's
            # semantic entries, but resolve the library independently; an explicit
            # unified config remains authoritative and does not take this fallback.
            provenance = "legacy_sheet"
            if slib is None:
                slib, library_provenance = _resolve_slib(root, key, getattr(sheet, "code", ""))
                if slib is not None:
                    provenance = f"legacy_sheet+{library_provenance}"
            config = GraphicConfig(
                slib_dir=str(slib) if slib is not None else None,
                linetype_semantics=linetype,
                fault_linetype_semantics=fault_linetype,
                symbol_semantics=symbols,
                provenance=provenance,
                source_path=";".join(sources),
            )

    if config is None:
        slib, provenance = _resolve_slib(root, key, getattr(sheet, "code", ""))
        config = GraphicConfig(
            slib_dir=str(slib) if slib is not None else None,
            provenance=provenance,
        )

    if include_global_adjudicated:
        config = _merge_global_adjudicated(root, config)
    return config


def _merge_global_adjudicated(root: Path, config: GraphicConfig) -> GraphicConfig:
    """Fill-missing merge of the global adjudicated_standard registries.

    Opt-in census/probe bridge: existing per-sheet entries always win; the
    global files never override sheet adjudication.
    """
    line_path = root / "data" / "boundary_linetype_semantics.json"
    sym_path = root / "data" / "attitude_symbol_semantics.json"
    linetype = dict(config.linetype_semantics)
    symbols = dict(config.symbol_semantics)
    doc = _read_json(line_path) if line_path.exists() else None
    if doc is not None:
        for k, v in _normalize_semantics(doc.get("adjudicated_standard")).items():
            linetype.setdefault(k, v)
    doc = _read_json(sym_path) if sym_path.exists() else None
    if doc is not None:
        for k, v in _normalize_semantics(doc.get("adjudicated_standard")).items():
            symbols.setdefault(k, v)
    return GraphicConfig(
        slib_dir=config.slib_dir,
        slib_sha256=config.slib_sha256,
        linetype_semantics=linetype,
        fault_linetype_semantics=config.fault_linetype_semantics,
        symbol_semantics=symbols,
        fingerprint_recipe=config.fingerprint_recipe,
        visual_semantics=config.visual_semantics,
        provenance=config.provenance,
        source_path=config.source_path,
    )


def _points(subpath: Mapping[str, Any]) -> list[tuple[float, float]]:
    out = []
    for value in subpath.get("points") or []:
        try:
            point = (float(value[0]), float(value[1]))
        except (TypeError, ValueError, IndexError):
            return []
        if not all(math.isfinite(v) for v in point):
            return []
        if not out or math.dist(point, out[-1]) > 1e-9:
            out.append(point)
    return out


def _closed(points: Sequence[tuple[float, float]], declared: Any) -> bool:
    return bool(declared) or (
        len(points) > 2 and math.dist(points[0], points[-1]) <= 1e-6
    )


def _straight(points: Sequence[tuple[float, float]]) -> bool:
    if len(points) < 2:
        return False
    if len(points) == 2:
        return True
    ax, ay = points[0]
    bx, by = points[-1]
    length = math.hypot(bx - ax, by - ay)
    if length <= 1e-9:
        return False
    tolerance = max(1e-6, length * 1e-4)
    return all(
        abs((bx - ax) * (y - ay) - (by - ay) * (x - ax)) / length <= tolerance
        for x, y in points[1:-1]
    )


def _length(points: Sequence[tuple[float, float]]) -> float:
    return math.dist(points[0], points[-1])


def _simplify_closed_vertices(points: Sequence[tuple[float, float]], tolerance: float):
    """Remove cyclic duplicate/collinear samples without changing polygon shape."""
    work = list(points)
    if len(work) > 1 and math.dist(work[0], work[-1]) <= tolerance:
        work.pop()
    changed = True
    while changed and len(work) > 3:
        changed = False
        for index in range(len(work)):
            previous = work[index - 1]
            current = work[index]
            following = work[(index + 1) % len(work)]
            ax, ay = previous
            bx, by = following
            chord = math.hypot(bx - ax, by - ay)
            if chord <= 1e-12 or math.dist(previous, current) <= tolerance:
                work.pop(index)
                changed = True
                break
            cross = abs((bx - ax) * (current[1] - ay)
                        - (by - ay) * (current[0] - ax))
            if cross / chord <= tolerance:
                work.pop(index)
                changed = True
                break
    return work


def _merge_split_strokes(paths: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Join contiguous collinear strokes before semantic shape classification."""
    work = list(paths)
    changed = True
    while changed:
        changed = False
        for i, a in enumerate(work):
            if not a["straight"] or a["closed"]:
                continue
            for j, b in enumerate(work):
                if i == j or not b["straight"] or b["closed"]:
                    continue
                ap, bp = a["points"], b["points"]
                if math.dist(ap[-1], bp[0]) <= 1e-6:
                    combined = ap + bp[1:]
                elif math.dist(ap[0], bp[-1]) <= 1e-6:
                    combined = bp + ap[1:]
                elif math.dist(ap[0], bp[0]) <= 1e-6:
                    combined = list(reversed(ap)) + bp[1:]
                elif math.dist(ap[-1], bp[-1]) <= 1e-6:
                    combined = ap + list(reversed(bp))[1:]
                else:
                    continue
                if not _straight(combined):
                    continue
                a["points"] = combined
                a["length"] = _length(combined)
                work.pop(j)
                changed = True
                break
            if changed:
                break
    return work


def _parallel(a: Sequence[tuple[float, float]], b: Sequence[tuple[float, float]]) -> bool:
    av = (a[-1][0] - a[0][0], a[-1][1] - a[0][1])
    bv = (b[-1][0] - b[0][0], b[-1][1] - b[0][1])
    denominator = math.hypot(*av) * math.hypot(*bv)
    return denominator > 0 and abs(av[0] * bv[0] + av[1] * bv[1]) / denominator >= 0.9986


def _perpendicular(a: Sequence[tuple[float, float]], b: Sequence[tuple[float, float]]) -> bool:
    av = (a[-1][0] - a[0][0], a[-1][1] - a[0][1])
    bv = (b[-1][0] - b[0][0], b[-1][1] - b[0][1])
    denominator = math.hypot(*av) * math.hypot(*bv)
    return denominator > 0 and abs(av[0] * bv[0] + av[1] * bv[1]) / denominator <= 0.05


def _point_segment_distance(point, line: Sequence[tuple[float, float]]) -> float:
    ax, ay = line[0]
    bx, by = line[-1]
    dx, dy = bx - ax, by - ay
    length2 = dx * dx + dy * dy
    if length2 <= 1e-24:
        return math.dist(point, line[0])
    fraction = ((point[0] - ax) * dx + (point[1] - ay) * dy) / length2
    fraction = max(0.0, min(1.0, fraction))
    return math.dist(point, (ax + fraction * dx, ay + fraction * dy))


def _polyline_point_distance(point, points: Sequence[tuple[float, float]]) -> float:
    """Minimum point-to-segment distance over an actual polyline, not its chord."""
    return min((_point_segment_distance(point, points[index:index + 2])
                for index in range(len(points) - 1)), default=math.inf)


def classify_attitude_geometry(geom: Mapping[str, Any]) -> GraphicEvidence:
    """Classify a planar or linear attitude glyph by rotation-independent geometry.

    Unique mappings are limited to verified structural forms: a single strike
    line with a perpendicular dip tick (bedding), a strike line with an
    attached triangle (foliation), a wavy strike line with an attached short
    dip tick (gneissic layering), a strike line with a curved overturned
    hook plus arrow (overturned bedding), and a long axis with an internal
    open arc and terminal triangular arrow (fold hinge). Double parallel
    strike lines plus a dip tick are adjudicated schistosity, not an unresolved
    fabric family.
    """
    base = GraphicEvidence(domain="attitude", status="unresolved", source="subgraph_geometry")
    if geom.get("error"):
        return GraphicEvidence(domain="attitude", status="decode_failed",
                               source="subgraph_geometry", detail=str(geom["error"]))
    paths = []
    for subpath in geom.get("subpaths") or []:
        if subpath.get("template_digit") is not None:
            return base
        pts = _points(subpath)
        if len(pts) < 2:
            continue
        closed = _closed(pts, subpath.get("closed"))
        paths.append({"points": pts, "closed": closed,
                      "straight": _straight(pts) if not closed else False,
                      "length": _length(pts)})
    if not paths or geom.get("circles"):
        return base
    paths = _merge_split_strokes(paths)
    straight = [p for p in paths if p["straight"] and p["length"] > 1e-8]
    if not straight:
        return base
    strike = max(straight, key=lambda p: p["length"])
    sp = strike["points"]
    tolerance = max(1e-6, strike["length"] * 0.02)

    # Fold-hinge attitude: a long axis, an open arc crossing its interior and
    # a triangular arrow at one end.  The arc is decoded native geometry, not a
    # host/code inference.  This branch precedes the planar-attitude arc guard.
    if len(paths) == 3 and len(straight) == 1 and len(geom.get("arcs") or []) == 1:
        closed_paths = [p for p in paths if p["closed"]]
        curved_paths = [p for p in paths if not p["closed"] and not p["straight"]
                        and len(p["points"]) >= 8]
        if len(closed_paths) == 1 and len(curved_paths) == 1:
            marker = closed_paths[0]["points"]
            unique = _simplify_closed_vertices(marker, tolerance)
            arrow_attached = min(
                _polyline_point_distance(sp[0], marker),
                _polyline_point_distance(sp[-1], marker)) <= strike["length"] * 0.05
            ax, ay = sp[0]
            bx, by = sp[-1]
            vx, vy = bx - ax, by - ay
            length2 = vx * vx + vy * vy

            def axis_fraction(point):
                return ((point[0] - ax) * vx + (point[1] - ay) * vy) / length2

            crossings = [p for p in curved_paths[0]["points"]
                         if _point_segment_distance(p, sp) <= tolerance
                         and 0.05 < axis_fraction(p) < 0.95]
            arrow_fraction = axis_fraction(
                (sum(p[0] for p in unique) / len(unique),
                 sum(p[1] for p in unique) / len(unique)))
            if (len(unique) == 3 and arrow_attached and crossings
                    and (arrow_fraction < 0.25 or arrow_fraction > 0.75)):
                from ..semantics.attitude_orientation import (
                    FOLD_HINGE_FORM, FOLD_HINGE_SEMANTIC)
                return GraphicEvidence(
                    domain="attitude", status="resolved", semantic=FOLD_HINGE_SEMANTIC,
                    form=FOLD_HINGE_FORM, source="subgraph_geometry",
                    detail="长主轴+内部相交开放弧线+端部三角；初始方向向东，逆时针旋转")

    if geom.get("arcs"):
        return base

    # One strike line + attached closed triangular marker = foliation.
    closed = [p for p in paths if p["closed"]]
    if len(paths) == 2 and len(straight) == 1 and len(closed) == 1:
        marker = closed[0]["points"]
        unique = marker[:-1] if math.dist(marker[0], marker[-1]) <= 1e-6 else marker
        attached = sum(_point_segment_distance(p, sp) <= tolerance for p in unique)
        if len(unique) == 3 and attached >= 2:
            return GraphicEvidence(
                domain="attitude", status="resolved", semantic="面理产状",
                form="strike_triangle", source="subgraph_geometry",
                detail="走向线+附着三角形")

    # A single T with a short perpendicular tick attached to the strike line.
    if len(paths) == 2 and len(straight) == 2:
        other = next(p for p in straight if p is not strike)
        op = other["points"]
        attached = min(
            _point_segment_distance(op[0], sp),
            _point_segment_distance(op[-1], sp)) <= tolerance
        if (other["length"] < strike["length"] * 0.75
                and _perpendicular(sp, op) and attached):
            return GraphicEvidence(
                domain="attitude", status="resolved", semantic="地层产状",
                form="strike_dip", source="subgraph_geometry",
                detail="单走向线+垂直倾向短刺")

    # Two long parallel strike lines + a short perpendicular tick.  The user
    # adjudicated this native form as schistosity (1249), not gneissic layering.
    if len(paths) == 3 and len(straight) == 3:
        others = [p for p in straight if p is not strike]
        parallel = next((p for p in others
                         if p["length"] >= strike["length"] * 0.75
                         and min(_point_segment_distance(p["points"][0], sp),
                                        _point_segment_distance(p["points"][-1], sp)) > tolerance
                         and _parallel(sp, p["points"])), None)
        if parallel is not None:
            tick = next(p for p in others if p is not parallel)
            tp = tick["points"]
            attached = any(
                min(_point_segment_distance(tp[0], line["points"]),
                    _point_segment_distance(tp[-1], line["points"])) <= tolerance
                for line in (strike, parallel)
            )
            if (tick["length"] < strike["length"] * 0.75
                    and _perpendicular(sp, tp) and attached):
                return GraphicEvidence(
                    domain="attitude", status="resolved", semantic="片理产状",
                    form="double_strike_dip", source="subgraph_geometry",
                    detail="双平行走向线+倾向短刺；用户于2026-12-10裁定1249为片理产状")

    # Wavy strike line + a short straight dip tick = gneissic layering.
    # Require repeated slope reversals so a generic curved line or return hook
    # cannot be promoted. The tick must attach to the actual wavy polyline.
    if len(paths) == 2 and len(straight) == 1:
        tick = straight[0]
        curved_candidates = [p for p in paths
                             if not p["closed"] and not p["straight"]
                             and len(p["points"]) >= 8]
        if curved_candidates:
            curved = max(curved_candidates, key=lambda p: p["length"])
            cp = curved["points"]
            tp = tick["points"]
            dy = [cp[index + 1][1] - cp[index][1] for index in range(len(cp) - 1)]
            signs = [1 if value > 1e-9 else -1 if value < -1e-9 else 0 for value in dy]
            reversals = sum(signs[index] * signs[index + 1] < 0
                            for index in range(len(signs) - 1))
            dx = cp[-1][0] - cp[0][0]
            chord_dy = cp[-1][1] - cp[0][1]
            tick_dx = tp[-1][0] - tp[0][0]
            tick_dy = tp[-1][1] - tp[0][1]
            attached = min(_polyline_point_distance(tp[0], cp),
                           _polyline_point_distance(tp[-1], cp)) <= max(1e-6, curved["length"] * 0.03)
            if (reversals >= 2 and abs(dx) >= 3 * abs(chord_dy)
                    and tick["length"] < curved["length"] * 0.75
                    and abs(tick_dy) > abs(tick_dx) and attached):
                return GraphicEvidence(
                    domain="attitude", status="resolved", semantic="片麻理产状",
                    form="wavy_strike_dip", source="subgraph_geometry",
                    detail="波浪形走向线+附着短直倾向线")

    # Overturned bedding: long strike line, multi-vertex curved return hook,
    # and a small separate arrow head.  Vertex limits prevent generic complex
    # symbols from being captured as an overturned attitude.
    open_curved = [p for p in paths if not p["closed"] and not p["straight"]]
    hook = [p for p in open_curved if len(p["points"]) >= 12]
    arrow = [p for p in open_curved if 3 <= len(p["points"]) <= 6]
    if len(paths) == 3 and len(straight) == 1 and hook and arrow:
        attached_pair = False
        for hook_path in hook:
            hp = hook_path["points"]
            hook_attached = min(
                _point_segment_distance(hp[0], sp),
                _point_segment_distance(hp[-1], sp)) <= tolerance
            if not hook_attached:
                continue
            for arrow_path in arrow:
                ap = arrow_path["points"]
                arrow_attached = min(
                    math.dist(endpoint, point)
                    for endpoint in (ap[0], ap[-1]) for point in hp
                ) <= strike["length"] * 0.15
                attached_pair = attached_pair or arrow_attached
        if attached_pair:
            return GraphicEvidence(
                domain="attitude", status="resolved", semantic="倒转层理",
                form="overturned_strike_hook", source="subgraph_geometry",
                detail="走向线+回转钩+箭头")
    return base


def _subline_payload(subline: Any) -> dict[str, Any]:
    try:
        geometry = subline.parameter_geometry()
    except (AttributeError, TypeError, ValueError):
        geometry = []
    return {"geometry": geometry,
            "period_mm": getattr(subline, "period_mm", None)}


def _style_payload(sublines: Any) -> Any:
    """Serialize an explicit subline list for the frozen fingerprint recipe."""
    if sublines is None:
        return None
    return [_subline_payload(subline) for subline in sublines]


def structural_form(sublines: Sequence[Any]) -> tuple[str, str]:
    """Environment-independent structural form over an explicit subline list.

    Replicates the deterministic rules of pymapgis.linesty ``classify_form``
    via public SubLine duck-attributes (``payload_geometry()``,
    ``unit_kinds``, ``is_coord_list``, ``inline_pattern``, ``is_solid``,
    ``width``) and never consults the adjudicated table, so the same library
    yields the same label in the published wheel and a full source checkout
    (FORM-8).  The label vocabulary is fixed by the module docstring.
    """
    sublines = list(sublines or [])
    dots = syms = aux = gaps = filled = 0
    strokes = 0
    stroke_w = 0.0
    explicit = 0
    coord = inline = False
    for sub in sublines:
        try:
            geometry = sub.payload_geometry()
        except AttributeError:
            try:
                geometry = sub.parameter_geometry()
            except (AttributeError, TypeError, ValueError):
                geometry = []
        except (TypeError, ValueError):
            geometry = []
        for kind, _payload in geometry or []:
            if kind == "dot":
                dots += 1
            elif kind == "fill":
                filled += 1
            elif kind == "segment":
                explicit += 1
        kinds = getattr(sub, "unit_kinds", None) or {}
        syms += kinds.get("symbol", 0)
        aux += kinds.get("aux", 0)
        gaps += kinds.get("gap", 0)
        coord = coord or bool(getattr(sub, "is_coord_list", False))
        inline = inline or getattr(sub, "inline_pattern", None) is not None
        if getattr(sub, "is_solid", False) and (getattr(sub, "width", 0) or 0) >= _VISIBLE_MIN_MM:
            strokes += 1
            stroke_w = max(stroke_w, getattr(sub, "width", 0) or 0)
    ev = (f"{len(sublines)} 子线[点{dots} 子图{syms} 填充多边形{filled} "
          f"随动{aux} 空{gaps}], 实线分量 {strokes}（w≤{stroke_w:.3g}mm）, "
          f"显式线对 {explicit}；结构形态（未查裁定表）")
    if filled or coord:
        return ("坐标列花样（填充多边形族）", ev)
    if inline and strokes > 0:
        return ("虚线族（沿线节奏+笔）", ev)
    if dots == 0 and syms == 0 and strokes > 0:
        return ("实线", ev)
    if (dots or syms) and strokes == 0:
        return ("点线族（无可见 24B 实线分量）", ev)
    if (dots or syms) and strokes > 0:
        return ("线+点复合", ev)
    return ("复合花样（形态待裁定）", ev)


def _effective_sublines(main: Any, aux: int, aux_style: Any) -> tuple[list, list, str]:
    """Select the effective *stored* structural variant for evidence hashing.

    This is a library-geometry recipe, not a promise that every renderer branch
    can draw the record.  Non-solid records use their selected subline (or the
    generic zero-subline fallback), all-solid pen records remain overlays, and
    style family 2 retains its whole native rhythm record.  Independent aux
    records contribute their generic zero-subline payload as an overlay.
    """
    def select(sublines, index):
        sublines = list(sublines or [])
        if not sublines:
            return [], "empty"
        if all(getattr(s, "is_solid", False) for s in sublines):
            return sublines, "all"
        if 0 <= index < len(sublines):
            return [sublines[index]], f"variant:{index}"
        return [sublines[0]], "fallback:0"

    main_subs = list(getattr(main, "sublines", []) or [])
    if getattr(main, "no", None) == 2:
        # Family 2 stores equivalent native-rhythm variants; aux values are not
        # independent drawing overlays in the structural evidence recipe.
        return main_subs, [], "native_rhythm"
    if aux_style is not None:
        selected_main, _ = select(main_subs, 0)
        selected_aux, _ = select(getattr(aux_style, "sublines", []) or [], 0)
        return selected_main, selected_aux, "overlay"
    selected, variant = select(main_subs, aux)
    return selected, [], variant


class GraphicSemanticResolver:
    """Lazy, cached access to the Subgraph/LINESTY semantic evidence channels.

    ``config`` carries the unified per-sheet registry/identity pins; the
    positional ``slib_dir`` plus injected ``subgraph``/``linesty`` libraries
    keep working for tests and applications with already-opened libraries.
    ``events`` collects anomaly records (identity/signature/form mismatches,
    registry×geometry tensions) for consumers to drain into their domain
    anomaly/conflict registers.
    """

    def __init__(self, slib_dir: str | Path | None = None, *,
                 subgraph: Any = None, linesty: Any = None,
                 config: Optional[GraphicConfig] = None) -> None:
        self.slib_dir = Path(slib_dir) if slib_dir is not None else None
        self._subgraph = subgraph
        self._linesty = linesty
        self._config = config if config is not None else GraphicConfig()
        self._errors: dict[str, str] = {}
        self._cache: dict[tuple, GraphicEvidence] = {}
        self.events: list[dict[str, str]] = []
        self._lib_digests: dict[str, str] = {}
        self._identity_failed: set[str] = set()
        self._event_keys: set[str] = set()
        self._env_warned = False

    @classmethod
    def from_config(cls, config: GraphicConfig) -> "GraphicSemanticResolver":
        return cls(config.slib_dir, config=config)

    @classmethod
    def from_sheet(cls, sheet: Any) -> "GraphicSemanticResolver":
        return cls.from_config(load_graphic_config(sheet))

    def _env_banner_once(self) -> None:
        if "env" in self._config.provenance and not self._env_warned:
            self._env_warned = True
            print(f"   ⚠ 全局 G4C_SLIB/PYMAPGIS_SLIB 生效（图幅未配置 SLIB）——"
                  f"批量运行注意跨幅借库，路径={self.slib_dir}")

    def _record_event(self, event: Mapping[str, Any]) -> None:
        """Deduplicate anomaly events across equivalent cached/native variants."""
        event = dict(event)
        key = geometry_fingerprint(event)
        if key not in self._event_keys:
            self._event_keys.add(key)
            self.events.append(event)

    def _pin_identity(self, key: str, filename: str, lib: Any) -> Any:
        """Whole-library identity pin; a mismatch disables the library."""
        if self.slib_dir is None:
            return lib
        path = self.slib_dir / filename
        try:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError:
            digest = ""
        self._lib_digests[filename] = digest
        pins = {str(k).casefold(): str(v)
                for k, v in (self._config.slib_sha256 or {}).items()}
        expected = pins.get(filename.casefold(), "").strip().lower()
        if expected and expected != digest:
            self._identity_failed.add(key)
            self._errors[key] = f"整库摘要与 graphic_semantics 注册不符（{filename}）"
            self._record_event({
                "domain": "*", "ref": filename, "registry_key": "",
                "status": "signature_mismatch", "rule": "图形库身份不符",
                "detail": f"整库 sha256={digest[:12]}… 与注册值 {expected[:12]}… 不符"})
            return None
        return lib

    def _get_subgraph(self) -> Any:
        if self._subgraph is None and self.slib_dir is not None and "subgraph" not in self._errors:
            self._env_banner_once()
            try:
                from pymapgis.slib import SubgraphLib
                lib = SubgraphLib(str(self.slib_dir / "Subgraph.lib"))
                self._subgraph = self._pin_identity("subgraph", "Subgraph.lib", lib)
            except Exception as exc:  # optional channel: retain an explicit non-result
                self._errors["subgraph"] = f"{type(exc).__name__}: {exc}"
        return self._subgraph

    def _get_linesty(self) -> Any:
        if self._linesty is None and self.slib_dir is not None and "linesty" not in self._errors:
            self._env_banner_once()
            try:
                from pymapgis.linesty import LinestyLib
                lib = LinestyLib(str(self.slib_dir / "LINESTY.lib"))
                self._linesty = self._pin_identity("linesty", "LINESTY.lib", lib)
            except Exception as exc:
                self._errors["linesty"] = f"{type(exc).__name__}: {exc}"
        return self._linesty

    @property
    def linesty_configured(self) -> bool:
        """A library was injected or an SLIB directory is set (open not proven)."""
        return self._linesty is not None or self.slib_dir is not None

    @property
    def subgraph_configured(self) -> bool:
        return self._subgraph is not None or self.slib_dir is not None

    @property
    def linesty_available(self) -> bool:
        """The LINESTY library actually opened (forces the lazy open once)."""
        return self._get_linesty() is not None

    @property
    def subgraph_available(self) -> bool:
        """The Subgraph library actually opened (forces the lazy open once)."""
        return self._get_subgraph() is not None

    def attitude(self, symbol_no: Any, *, point_type: Any = None) -> GraphicEvidence:
        """Subgraph glyph evidence for one attitude point.

        Gate: when ``point_type`` is supplied the format-correct test is
        ``point_type == POINT_TYPE_SYMBOL`` (reader.py: symbol numbers of text
        points are zeroed, so ``symbol_no == 0`` under a symbol point type is
        the real 0-based library symbol #0, not a placeholder).  Without
        ``point_type`` the legacy ``symbol_no <= 0`` heuristic applies and the
        detail says so.  Registry ``symbol_semantics`` entries only *guard*
        identity (optional sha256/form) and register tensions — they never
        override the classified geometry.
        """
        number = native_int(symbol_no)
        gate_note = ""
        if point_type is not None:
            try:
                from pymapgis.reader import POINT_TYPE_SYMBOL
            except Exception:  # PyPI-minimal floor: constant is stable at 1
                POINT_TYPE_SYMBOL = 1
            if native_int(point_type) != int(POINT_TYPE_SYMBOL):
                return GraphicEvidence(
                    domain="attitude", status="not_symbol",
                    detail=f"point_type={native_int(point_type)}≠{int(POINT_TYPE_SYMBOL)}"
                           "（文本注记点）")
        else:
            if number <= 0:
                return GraphicEvidence(
                    domain="attitude", status="not_symbol",
                    detail="point_type 缺席，按 symbol_no>0 推断；symbol_no<=0 视为文本点")
            gate_note = "point_type 缺席，按 symbol_no>0 推断"
        from .grg_adapter import cache_key as grg_cache_key
        cache_key = ("A", number,
                     native_int(point_type) if point_type is not None else None,
                     *grg_cache_key())
        if cache_key in self._cache:
            return self._cache[cache_key]
        lib = self._get_subgraph()
        lib_id = self._lib_digests.get("Subgraph.lib", "")[:12]
        if lib is None:
            status = ("signature_mismatch" if "subgraph" in self._identity_failed
                      else "unavailable")
            evidence = GraphicEvidence(
                domain="attitude", status=status, source="subgraph_geometry",
                ref=f"Subgraph.lib:{number}", lib_id=lib_id,
                detail=self._errors.get("subgraph", "未配置匹配 SLIB"))
            self._cache[cache_key] = evidence
            return evidence
        prefix = f"slib={self.slib_dir}；" if self.slib_dir is not None else ""
        if gate_note:
            prefix += gate_note + "；"
        try:
            from pymapgis.slib import symbol_geometries
            geom = symbol_geometries(lib, number)
            classified = classify_attitude_geometry(geom)
            fingerprint = geometry_fingerprint(geom)
            status = classified.status
            detail = classified.detail
            guard = ""
            if status != "decode_failed":
                spec = (self._config.symbol_semantics or {}).get(str(number))
                spec_map = spec if isinstance(spec, Mapping) else {}
                guard = _guard_name(spec_map) if status == "resolved" else ""
                expected_sha = str(
                    spec_map.get("sha256") or spec_map.get("fingerprint") or ""
                ).strip()
                expected_form = str(spec_map.get("form") or "").strip()
                reg_semantic = str(spec_map.get("semantic")
                                   or (spec if isinstance(spec, str) else "") or "").strip()
                if expected_sha and expected_sha != fingerprint:
                    status = "signature_mismatch"
                    detail = (detail + "；符号库几何指纹与注册值不符").strip("；")
                    self._record_event({
                        "domain": "attitude", "ref": f"Subgraph.lib:{number}",
                        "registry_key": str(number), "status": status,
                        "rule": "图形库符号核验失败",
                        "detail": "符号库几何指纹与注册值不符"})
                elif expected_form and expected_form != classified.form:
                    status = "form_mismatch"
                    detail = (detail + f"；符号库形态 {classified.form!r} "
                                       f"与注册值 {expected_form!r} 不符").strip("；")
                    self._record_event({
                        "domain": "attitude", "ref": f"Subgraph.lib:{number}",
                        "registry_key": str(number), "status": status,
                        "rule": "图形库符号核验失败",
                        "detail": f"符号库形态 {classified.form!r} 与注册值 "
                                  f"{expected_form!r} 不符"})
                elif (reg_semantic and classified.status == "resolved"
                      and reg_semantic != classified.semantic):
                    # 注册语义不覆盖几何直判——张力仅登记（report-only）
                    self._record_event({
                        "domain": "attitude", "ref": f"Subgraph.lib:{number}",
                        "registry_key": str(number), "status": "tension",
                        "rule": "图形库注册语义张力",
                        "detail": f"注册语义 {reg_semantic} × 几何直判 "
                                  f"{classified.semantic}（注册不覆盖几何，仅登记）"})
            if status != "resolved":
                guard = ""
            from .grg_adapter import evaluate_attitude_safe
            grg_envelope = evaluate_attitude_safe(classified)
            if grg_envelope is not None:
                grg_envelope["native_evidence_status"] = status
                grg_envelope["native_guard"] = guard
                if status != classified.status:
                    # Preserve the raw expression result, but do not let a
                    # registry-rejected native symbol look like a valid match.
                    grg_envelope["match_status"] = grg_envelope.get("status", "")
                    grg_envelope["status"] = "guard_rejected"
            evidence = GraphicEvidence(
                domain=classified.domain, status=status,
                semantic=classified.semantic, form=classified.form,
                source=classified.source, ref=f"Subgraph.lib:{number}",
                fingerprint=fingerprint, candidates=classified.candidates,
                detail=(prefix + detail).strip("；"), guard=guard, lib_id=lib_id,
                visual_family=classified.form,
                visual_status=classified.status,
                visual_semantic=classified.semantic,
                eligibility=("eligible" if status == "resolved"
                             and bool(classified.semantic) else "not_applicable"),
                grg=grg_envelope)
        except Exception as exc:
            evidence = GraphicEvidence(
                domain="attitude", status="decode_failed", source="subgraph_geometry",
                ref=f"Subgraph.lib:{number}", lib_id=lib_id,
                detail=f"{prefix}{type(exc).__name__}: {exc}")
        self._cache[cache_key] = evidence
        return evidence

    def line_style(self, domain: str, linetype: Any, aux: Any,
                   registry: Mapping[str, Any], *, aux_flag: Any = None,
                   host_code: Any = None, width: Any = None,
                   y_coef: Any = None) -> GraphicEvidence:
        """LINESTY decode-gated registry evidence for one line feature.

        The aux_flag contract is centralised here: a non-zero flag zeroes a
        phantom aux before the registry lookup, cache key, ref and
        fingerprint (mirroring the renderer); ``aux_flag=None`` (stale L0)
        consumes the stored aux with a detail note.  Truncated subline
        pointer tables are ``decode_failed`` (TRUNC-6).  Fingerprints/forms
        describe the effective drawn variant per the frozen
        ``linesty-feature-v1`` recipe (VARIANT-4).
        """
        lt = native_int(linetype, -1)
        if lt < 0:
            return GraphicEvidence(domain=domain, status="invalid_reference")
        raw_aux = native_int(aux)
        try:
            native_width = float(width)
            if not math.isfinite(native_width):
                native_width = None
        except (TypeError, ValueError, OverflowError):
            native_width = None
        visual_level = ""
        if domain == "fault" and native_width is not None and self._config.visual_semantics:
            from .visual_semantics import fault_level_from_width
            visual_level = fault_level_from_width(native_width)
        notes: list[str] = []
        if aux_flag is None:
            notes.append("aux_flag 列缺席（L0 未重生成）——aux 按原生值消费")
            aux_no = raw_aux
        else:
            aux_no = effective_aux(raw_aux, aux_flag)
            if aux_no != raw_aux:
                notes.append(f"aux_flag={native_int(aux_flag)}：幻影 aux 归零"
                             f"（{lt}|{raw_aux}→{lt}|{aux_no}）")
        flag_note = "；".join(notes)
        entry, registry_key = registry_entry(registry, lt, aux_no)
        # Cache by registry content, not object id: a short-lived temporary
        # registry may be garbage-collected and its id reused by another sheet.
        key = ("L", domain, lt, aux_no, registry_key,
               geometry_fingerprint(entry), flag_note, str(host_code or ""),
               native_width, visual_level, str(y_coef))
        if key in self._cache:
            return self._cache[key]
        spec = entry if isinstance(entry, Mapping) else {}
        semantic = str(
            spec.get("semantic") or (entry if isinstance(entry, str) else "") or ""
        ).strip()
        ref = f"LINESTY.lib:{lt}|{aux_no}"
        source = ("linestyle_library_registry" if registry_key == f"{lt}|{aux_no}"
                  else "linestyle_library_registry_legacy")
        lib = self._get_linesty()
        lib_id = self._lib_digests.get("LINESTY.lib", "")[:12]
        if lib is None:
            status = ("signature_mismatch" if "linesty" in self._identity_failed
                      else "unavailable")
            detail = self._errors.get("linesty", "未配置匹配 SLIB")
            evidence = GraphicEvidence(
                domain=domain, status=status, semantic=semantic, source=source,
                ref=ref, lib_id=lib_id, native_width=native_width,
                visual_level=visual_level,
                detail=(detail + "；" + flag_note).strip("；"))
            self._cache[key] = evidence
            return evidence
        try:
            from pymapgis.linesty import compose_feature_style
            style = lib.decode(lt)
            if style is None or not getattr(style, "sublines", None):
                raise ValueError("empty or undecoded LINESTY record")
            if getattr(style, "truncated", False):
                # 子线指针表截断：部分解码不得冒充完整记录（TRUNC-6）
                self._record_event({
                    "domain": domain, "ref": ref, "registry_key": registry_key,
                    "status": "decode_failed", "rule": "图形库线型核验失败",
                    "detail": "子线指针表截断（truncated）——记录不完整，不投票"})
                evidence = GraphicEvidence(
                    domain=domain, status="decode_failed", semantic=semantic,
                    source=source, ref=ref, lib_id=lib_id,
                    native_width=native_width, visual_level=visual_level,
                    detail=(f"子线指针表截断（truncated）；registry={registry_key}"
                            + ("；" + flag_note if flag_note else "")))
                self._cache[key] = evidence
                return evidence
            main, aux_style = compose_feature_style(lib, lt, aux_no)
            main = main if main is not None else style
            if aux_style is not None and getattr(aux_style, "truncated", False):
                self._record_event({
                    "domain": domain, "ref": ref, "registry_key": registry_key,
                    "status": "decode_failed", "rule": "图形库线型核验失败",
                    "detail": "辅助线型记录子线指针表截断（truncated）——不投票"})
                evidence = GraphicEvidence(
                    domain=domain, status="decode_failed", semantic=semantic,
                    source=source, ref=ref, lib_id=lib_id,
                    native_width=native_width, visual_level=visual_level,
                    detail=(f"辅助线型记录子线指针表截断（truncated）；registry={registry_key}"
                            + ("；" + flag_note if flag_note else "")))
                self._cache[key] = evidence
                return evidence
            eff_main, eff_aux_subs, variant = _effective_sublines(main, aux_no, aux_style)
            form, form_detail = structural_form(eff_main)
            visual = None
            visual_product = ""
            visual_only = False
            if self._config.visual_semantics:
                from .visual_semantics import (
                    classify_line_sublines, product_semantic)
                visual = classify_line_sublines(eff_main, domain=domain)
                visual_product = product_semantic(visual, host_code=host_code)
                generic_semantic = semantic in (
                    "实线", "单实线·通用表达线形", "通用表达")
                if visual_product and (not semantic or generic_semantic):
                    # 通用注册词不得吞掉更具体、已核验且宿主合格的视觉语义。
                    semantic = visual_product
                    source = "linestyle_visual_semantics"
                elif visual.decisive and (not semantic or generic_semantic):
                    # 宿主不合格时保留视觉表达，但通用注册词不能取得决定性
                    # 产品身份；候选闭包仍由 visual.candidates 记录。
                    semantic = visual.visual_semantic
                    visual_only = True
            if visual is not None:
                form_detail += (f"；视觉形态={visual.family or visual.status}"
                                f"（{visual.visual_semantic or '无专属语义'}）"
                                + (f"；方向={visual.direction}" if visual.direction else ""))
            payload = {"recipe": FINGERPRINT_RECIPE,
                       "no": getattr(main, "no", lt), "aux": aux_no,
                       "variant": variant,
                       "main": _style_payload(eff_main),
                       "aux_overlay": _style_payload(eff_aux_subs)}
            fingerprint = geometry_fingerprint(payload)
            expected_fingerprint = str(spec.get("sha256") or spec.get("fingerprint") or "")
            expected_form = str(spec.get("form") or "")
            status = ("ambiguous" if visual is not None and visual.status == "ambiguous"
                      else "resolved" if semantic and not visual_only
                      else "not_registered")
            guard = _guard_name(spec) if status == "resolved" else ""
            if visual_product and status == "resolved" and not guard:
                # The exact decoded structural template is itself the guard;
                # no code-frequency registry is involved in this decision.
                guard = "visual_form"
            detail = f"{form_detail}；registry={registry_key}"
            if native_width is not None:
                detail += f"；原生宽度={native_width:.12g}"
                if domain == "fault":
                    detail += f"；视觉级别={visual_level or '未注册宽度'}"
            configured_recipe = str(self._config.fingerprint_recipe or "").strip()
            if configured_recipe and configured_recipe != FINGERPRINT_RECIPE:
                status = "recipe_mismatch"
                guard = ""
                detail += (f"；注册指纹配方 {configured_recipe!r} 与运行配方 "
                           f"{FINGERPRINT_RECIPE!r} 不符")
                self._record_event({
                    "domain": domain, "ref": ref, "registry_key": registry_key,
                    "status": status, "rule": "图形库线型核验失败",
                    "detail": "指纹配方不一致——拒绝比较或投票"})
            elif expected_fingerprint and expected_fingerprint != fingerprint:
                status = "signature_mismatch"
                detail += "；库几何指纹与注册值不符"
                self._record_event({
                    "domain": domain, "ref": ref, "registry_key": registry_key,
                    "status": status, "rule": "图形库线型核验失败",
                    "detail": f"库几何指纹与注册值不符（variant={variant}）"})
            elif expected_form and expected_form != form:
                status = "form_mismatch"
                detail += f"；库形态 {form!r} 与注册值 {expected_form!r} 不符"
                self._record_event({
                    "domain": domain, "ref": ref, "registry_key": registry_key,
                    "status": status, "rule": "图形库线型核验失败",
                    "detail": f"库形态 {form!r} 与注册值 {expected_form!r} 不符"})
            if status != "resolved":
                guard = ""
            evidence = GraphicEvidence(
                domain=domain, status=status, semantic=semantic, form=form,
                source=source, ref=ref, fingerprint=fingerprint,
                candidates=(visual.candidates if visual is not None else ()),
                detail=(detail + ("；" + flag_note if flag_note else "")),
                variant=variant, guard=guard, lib_id=lib_id,
                visual_family=(visual.family if visual is not None else ""),
                direction=(directed_normal(visual.direction, y_coef)
                           if visual is not None else ""),
                visual_status=(visual.status if visual is not None else ""),
                visual_semantic=(visual.visual_semantic
                                 if visual is not None else ""),
                eligibility=("eligible" if visual_product else
                             "host_ineligible" if visual is not None
                             and visual.decisive else
                             "not_applicable" if visual is not None else ""),
                native_width=native_width, visual_level=visual_level)
        except Exception as exc:
            evidence = GraphicEvidence(
                domain=domain, status="decode_failed", semantic=semantic,
                source=source, ref=ref, lib_id=lib_id,
                native_width=native_width, visual_level=visual_level,
                detail=(f"{type(exc).__name__}: {exc}"
                        + ("；" + flag_note if flag_note else "")))
        self._cache[key] = evidence
        return evidence

    def contact(self, linetype: Any, aux: Any, registry: Mapping[str, Any],
                *, aux_flag: Any = None, host_code: Any = None,
                y_coef: Any = None) -> GraphicEvidence:
        return self.line_style("contact", linetype, aux, registry,
                               aux_flag=aux_flag, host_code=host_code, y_coef=y_coef)

    def fault(self, linetype: Any, aux: Any, registry: Mapping[str, Any],
              *, aux_flag: Any = None, host_code: Any = None,
              width: Any = None) -> GraphicEvidence:
        return self.line_style("fault", linetype, aux, registry,
                               aux_flag=aux_flag, host_code=host_code, width=width)


__all__ = [
    "FINGERPRINT_RECIPE", "GraphicConfig", "GraphicEvidence",
    "GraphicSemanticResolver", "classify_attitude_geometry", "is_nappe_semantic",
    "nappe_line_support", "revived_line_support",
    "effective_aux", "directed_normal", "format_status_summary", "geometry_fingerprint",
    "graphic_columns", "graphic_vote", "load_graphic_config", "native_int",
    "read_graphic_evidence", "registry_entry", "slib_directory",
    "status_summary", "structural_form",
]
