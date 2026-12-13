"""Deterministic, precision-aware ordinal time relations for geological evidence.

This module does not provide numerical geochronology.  Native stratigraphic and
intrusive codes are represented as conservative ordinal intervals.  A relation
is directional only when every interval on one side is entirely younger than
every interval on the other side.  Parent/child codes (C versus C2), overlap,
containment and unknown values never acquire an arbitrary direction.  A separate
MapGIS same-system composite-stage convention (for example C1 < C1-2 < C2) is
available only for independent younger-side evidence; it never relaxes the
strict interval comparator used for contact-type and intrusive-age entailment.
"""
from __future__ import annotations

from enum import Enum
from dataclasses import dataclass
import math
import os
import re


_ERA_TOKENS = [
    ("Ar", 50), ("Pt", 100), ("Ht", 101), ("Ch", 230), ("Jx", 240),
    ("Qb", 250), ("Z", 260), ("Q", 1300), ("N", 1200), ("E", 1100),
    ("K", 1000), ("J", 900), ("T", 800), ("P", 700), ("C", 600),
    ("D", 500), ("S", 400), ("O", 300),
]
_SYSTEM_TOP_STAGE = {10: 2}  # K uses a two-part subdivision.
_AGE_PREFIX_RE = re.compile(
    r"^(Pt|Jx|Qb|Ht|Ch|Ar|Z|Q|N|E|K|J|T|P|C|D|S|O)")
_ERA_NAMES = (
    ("全新世", 1340.0), ("全新统", 1340.0),
    ("更新世", 1320.0), ("更新统", 1320.0), ("第四系", 1300.0),
    ("新近纪", 1200.0), ("新近系", 1200.0),
    ("古近纪", 1100.0), ("古近系", 1100.0),
    ("白垩纪", 1000.0), ("白垩系", 1000.0), ("白垩世", 1000.0),
    ("侏罗纪", 900.0), ("侏罗系", 900.0), ("侏罗世", 900.0),
    ("三叠纪", 800.0), ("三叠系", 800.0), ("三叠世", 800.0),
    ("二叠纪", 700.0), ("二叠系", 700.0), ("二叠世", 700.0),
    ("石炭纪", 600.0), ("石炭系", 600.0), ("石炭世", 600.0),
    ("泥盆纪", 500.0), ("泥盆系", 500.0), ("泥盆世", 500.0),
    ("志留纪", 400.0), ("志留系", 400.0), ("志留世", 400.0),
    ("奥陶纪", 300.0), ("奥陶系", 300.0), ("奥陶世", 300.0),
    ("寒武纪", 200.0), ("寒武系", 200.0), ("寒武世", 200.0),
)


class IntervalOrder(str, Enum):
    """Directional entailment between two sets of ordinal intervals."""

    LEFT_YOUNGER = "left_younger"
    RIGHT_YOUNGER = "right_younger"
    OVERLAP_OR_CONTAINMENT = "overlap_or_containment"
    UNKNOWN = "unknown"


def normalize_mgis_code(code: str) -> str:
    if not code:
        return ""
    value = str(code)
    for char in ("→", "↓", "↑", " ", "\x00", "\x01", "\x02", "\x03"):
        value = value.replace(char, "")
    value = value.replace("#-", "").replace("#=", "").replace("#+", "")
    return value.replace(".", "").strip()


def unit_age_rank(code: str) -> float | None:
    """Legacy ordinal display rank; never sufficient alone for direction."""
    value = normalize_mgis_code(code)
    if not value:
        return None
    value = re.sub(r"[Ͱ-Ͽἀ-῿]+", "", value)
    if not value:
        return None
    for token, base in _ERA_TOKENS:
        if value.startswith(token):
            rest = value[len(token):]
            if token == "Q":
                if rest.startswith("h"):
                    return base + 40
                match = re.match(r"p(\d)", rest)
                if match:
                    stage = int(match.group(1))
                    return base + stage * 10 if stage >= 1 else None
                match = re.match(r"(\d)", rest)
                if match and int(match.group(1)) < 1:
                    return None
                return base + (int(match.group(1)) * 10 if match else 0)
            match = re.match(r"(\d+)(?:-(\d+))?", rest)
            if match and (int(match.group(1)) < 1 or
                          (match.group(2) is not None and int(match.group(2)) < 1)):
                return None
            if match and match.group(2):
                return base + (int(match.group(1)) + int(match.group(2))) / 2.0
            return base + (int(match.group(1)) if match else 0)
    return None


def era_suffix(code: str) -> str:
    """Strip native Greek/control prefixes while retaining ASCII age suffixes."""
    return re.sub(r"[^A-Za-z0-9\-]+", "", str(code or ""))


def era_from_name(name: str) -> float | None:
    for keyword, rank in _ERA_NAMES:
        if keyword in str(name or ""):
            return rank
    return None


def age_prefix_span(code: str) -> tuple[float, float] | None:
    match = _AGE_PREFIX_RE.match(str(code or ""))
    if not match:
        return None
    token = match.group(1)
    rest = str(code or "")[match.end():]
    base = unit_age_rank(token)
    if base is None:
        return None
    if token == "Ht" and not rest:
        return float(base), float(base)
    if token == "Q":
        if rest.startswith("h"):
            return float(base + 40), float(base + 40)
        qp = re.match(r"p(\d)", rest)
        if qp:
            stage = int(qp.group(1))
            if stage < 1:
                return None
            rank = float(base + stage * 10)
            return rank, rank
    numbered = re.match(r"(\d+)(?:-(\d+))?", rest)
    if numbered:
        first = int(numbered.group(1))
        second = int(numbered.group(2)) if numbered.group(2) else first
        if first < 1 or second < 1:
            return None
        step = 10 if token == "Q" else 1
        return (float(base + min(first, second) * step),
                float(base + max(first, second) * step))
    span = 40 if token == "Q" else _SYSTEM_TOP_STAGE.get(int(base // 100), 3)
    return float(base), float(base + span)


_EXPLICIT_ERA_STAGE_RE = re.compile(
    r"(Pt|Jx|Qb|Ht|Ch|Ar|Z|Q|N|E|K|J|T|P|C|D|S|O)(\d+(?:-\d+)?)")


def _single_age_code_evidence(code: str):
    """Return one member's conservative span and all explicit era ranks.

    Juxtaposed cross-era tokens must be contiguous and carry explicit stages.
    Stratigraphic age codes lead their native unit code, so a trailing formation
    suffix such as the K in ``Pt1K`` remains a suffix, while ``P3T1g`` and
    ``E3N1t`` retain both era observations.  Intrusive-rock age codes instead
    follow the rock/body prefix.  The legacy prefix fallback therefore remains
    only a full-code candidate for codes such as QλP1; role-aware terminal-age
    resolution happens in resolve_unit_age().
    """
    stripped = era_suffix(code)
    if not stripped:
        return None, ()
    cross = re.match(r"^([A-Za-z]+)(\d*)-([A-Za-z]+)(\d*)", stripped)
    if cross:
        left_code = cross.group(1) + cross.group(2)
        right_code = cross.group(3) + cross.group(4)
        left = age_prefix_span(left_code)
        right = age_prefix_span(right_code)
        left_rank = unit_age_rank(left_code)
        right_rank = unit_age_rank(right_code)
        if left is not None and right is not None:
            ranks = tuple(rank for rank in (left_rank, right_rank) if rank is not None)
            return (min(left[0], right[0]), max(left[1], right[1])), ranks
    spans = []
    ranks = []
    position = 0
    while position < len(stripped):
        match = _EXPLICIT_ERA_STAGE_RE.match(stripped, position)
        if match is None:
            break
        token = match.group(1) + match.group(2)
        span = age_prefix_span(token)
        rank = unit_age_rank(token)
        if span is None or rank is None:
            break
        spans.append(span)
        ranks.append(rank)
        position = match.end()
    if len(spans) >= 2:
        return (min(s[0] for s in spans), max(s[1] for s in spans)), tuple(ranks)
    span = age_prefix_span(stripped)
    rank = unit_age_rank(stripped)
    return span, (() if rank is None else (rank,))


def _cross_era_ablated() -> bool:
    """Test-only restoration of the pre-2026-12-13 prefix-only age parser."""
    return "cross_era" in {
        token.strip() for token in os.environ.get("G4C_ABLATE", "").split(",")}


def _legacy_age_span_from_code(code: str):
    """Frozen prefix-only behavior used only by the cross_era ablation."""
    stripped = era_suffix(code)
    if not stripped:
        return None
    cross = re.match(r"^([A-Za-z]+)(\d*)-([A-Za-z]+)(\d*)", stripped)
    if cross:
        left = age_prefix_span(cross.group(1) + cross.group(2))
        right = age_prefix_span(cross.group(3) + cross.group(4))
        if left is None or right is None:
            return None
        return min(left[0], right[0]), max(left[1], right[1])
    return age_prefix_span(stripped)


def _age_code_evidence(code: str):
    """Parse age composites without mistaking genetic suffixes for era members."""
    if _cross_era_ablated():
        span = _legacy_age_span_from_code(code)
        rank = unit_age_rank(era_suffix(code))
        return span, (() if rank is None else (rank,))
    value = str(code or "").replace("#+", "")
    members = value.split("+")
    if not members or any(not member.strip() for member in members):
        return None, ()
    # A plus sign can also join genetic suffixes, for example (Qp3-Qh)eol+pl.
    # Enable member-wise age parsing only when at least two members explicitly
    # start with an era prefix.  Otherwise preserve the legacy whole-code path.
    age_members = sum(_AGE_PREFIX_RE.match(era_suffix(member)) is not None
                      for member in members)
    if len(members) == 1 or age_members < 2:
        return _single_age_code_evidence(value)
    spans = []
    ranks = []
    for member in members:
        span, member_ranks = _single_age_code_evidence(member)
        if span is None:
            return None, ()
        spans.append(span)
        ranks.extend(member_ranks)
    return (min(s[0] for s in spans), max(s[1] for s in spans)), tuple(ranks)


def age_span_from_code(code: str) -> tuple[float, float] | None:
    """Conservative interval from native cross-era and '+' composite codes."""
    return _age_code_evidence(code)[0]


def unit_age_ranks(code: str) -> tuple[float, ...]:
    """All explicit era ranks represented by a native code.

    Same-system composite stages retain their single ordinal convention.  A
    cross-era unit contributes each explicitly represented era rank, which is
    required by whole-missing-stage checks.  Unknown composite members fail
    closed instead of disappearing from the evidence set.
    """
    span, ranks = _age_code_evidence(code)
    return ranks if span is not None else ()


def _span_from_name_rank(rank: float | None) -> tuple[float, float] | None:
    if rank is None:
        return None
    rank = float(rank)
    if rank == 1320:
        return 1310.0, 1330.0
    if rank == 1340:
        return rank, rank
    span = 40 if rank == 1300 else _SYSTEM_TOP_STAGE.get(int(rank // 100), 3)
    return rank, rank + span


def is_magmatic_unit(unit) -> bool:
    layer = str(unit.get("layer") or unit.get("layer_role") or "")
    return layer in ("侵入", "火山", "侵入岩", "火山岩", "火山岩性岩相", "intrusive", "volcanic")


def _terminal_age_candidate(code: str):
    """Read the last valid era token without deleting meaningful rock prefixes."""
    stripped = era_suffix(normalize_mgis_code(code))
    tokens = "|".join(sorted((token for token, _ in _ERA_TOKENS),
                             key=len, reverse=True))
    matches = list(re.finditer(rf"({tokens})(\d*)", stripped))
    for match in reversed(matches):
        token = match.group(1) + match.group(2)
        span = age_prefix_span(token)
        if span is not None:
            return token, span, unit_age_rank(token)
    return "", None, None


def _name_age_compatible(rank: float | None, span: tuple[float, float] | None) -> bool:
    if rank is None or span is None:
        return False
    band = int(float(rank) // 100)
    low, high = int(span[0] // 100), int(span[1] // 100)
    return low <= band <= high


@dataclass(frozen=True)
class CompositeAgeOrder:
    """Direction from the MapGIS same-system composite-stage convention."""

    side: str = ""
    rule: str = ""
    left_ranks: tuple[float, ...] = ()
    right_ranks: tuple[float, ...] = ()


@dataclass(frozen=True)
class UnitAgeResolution:
    span: tuple[float, float] | None
    rank: float | None
    source: str
    conflict: str
    selected_code: str
    full_code_span: tuple[float, float] | None
    terminal_code: str
    terminal_code_span: tuple[float, float] | None
    name_rank: float | None
    layer: str


def resolve_unit_age(unit) -> UnitAgeResolution:
    """Resolve code, terminal era and native attributes without Q-prefix leakage.

    QDUECC/code, QDUECD/name and layer/layer_role are independent observations.
    A magmatic Q-prefixed code cannot become Quaternary merely by lexicographic
    precedence. A terminal era compatible with the native name and layer wins;
    unresolved code/name/layer disagreement returns no age and an audit reason.
    """
    code = str(unit.get("code") or unit.get("QDUECC") or "")
    name = str(unit.get("name") or unit.get("QDUECD") or "")
    layer = str(unit.get("layer") or unit.get("layer_role") or "")
    full_span = age_span_from_code(code)
    stripped_code = era_suffix(code)
    full_rank = unit_age_rank(stripped_code)
    if full_rank is None:
        cross = re.match(r"^([A-Za-z]+)(\d*)-([A-Za-z]+)(\d*)", stripped_code)
        if cross:
            left_rank = unit_age_rank(cross.group(1) + cross.group(2))
            right_rank = unit_age_rank(cross.group(3) + cross.group(4))
            if left_rank is not None and right_rank is not None:
                full_rank = (left_rank + right_rank) / 2.0
    terminal_code, terminal_span, terminal_rank = _terminal_age_candidate(code)
    name_rank = era_from_name(name)
    name_span = _span_from_name_rank(name_rank)
    magmatic = is_magmatic_unit(unit)
    selected_span = full_span
    selected_rank = full_rank
    selected_code = code
    source = "full_code"
    conflict = ""

    if magmatic and full_span is not None and terminal_span is not None \
            and terminal_span != full_span:
        full_ok = _name_age_compatible(name_rank, full_span)
        terminal_ok = _name_age_compatible(name_rank, terminal_span)
        if terminal_ok and not full_ok:
            selected_span, selected_rank, selected_code = terminal_span, terminal_rank, terminal_code
            source = "terminal_code+name+layer"
        elif full_ok:
            source = "full_code+name+layer"
        elif terminal_ok:
            selected_span, selected_rank, selected_code = terminal_span, terminal_rank, terminal_code
            source = "terminal_code+name+layer"
        else:
            if normalize_mgis_code(code).startswith("Q"):
                selected_span = selected_rank = None
                selected_code = ""
                conflict = (f"岩浆岩Q前缀与尾部时代码不一致且缺名称时代证据：{code}；"
                            f"尾部={terminal_code or '无'}；层类={layer or '空'}")
            else:
                # Keep a valid full cross-era span when no independent name age
                # exists; the interval comparator will reject overlap/containment.
                source = "full_code+layer_unverified"
    if selected_span is None and not conflict:
        if terminal_span is not None:
            selected_span, selected_rank, selected_code = terminal_span, terminal_rank, terminal_code
            source = "terminal_code"
        elif name_span is not None:
            selected_span, selected_rank = name_span, name_rank
            selected_code = ""
            source = "name"
    if selected_span is not None and name_rank is not None \
            and not _name_age_compatible(name_rank, selected_span):
        # Preserve legacy code precedence for ordinary stratigraphic aliases,
        # but never let Q or magmatic identity silently override native attributes.
        if magmatic or normalize_mgis_code(code).startswith("Q"):
            conflict = (f"代号时代与名称／层类不一致：{code}→{selected_span}；"
                        f"名称={name}（时代秩{name_rank:g}）；层类={layer or '空'}")
            selected_span = selected_rank = None
            selected_code = ""
            source = "conflict"
    return UnitAgeResolution(
        span=selected_span, rank=selected_rank, source=source, conflict=conflict,
        selected_code=selected_code, full_code_span=full_span,
        terminal_code=terminal_code, terminal_code_span=terminal_span,
        name_rank=name_rank, layer=layer)


def is_quaternary_loose_unit(unit) -> bool:
    """Loose Quaternary requires compatible non-magmatic age evidence."""
    if is_magmatic_unit(unit):
        return False
    resolution = resolve_unit_age(unit)
    if resolution.conflict or resolution.span is None:
        return False
    if resolution.name_rank is not None and resolution.name_rank < 1300:
        return False
    return resolution.span[0] >= 1300


def unit_age_rank_of(unit) -> float | None:
    return resolve_unit_age(unit).rank


def unit_age_ranks_of(unit) -> tuple[float, ...]:
    """Complete era-rank coverage from the role-aware selected age evidence."""
    resolution = resolve_unit_age(unit)
    if resolution.conflict or resolution.span is None:
        return ()
    if resolution.selected_code:
        ranks = unit_age_ranks(resolution.selected_code)
        if ranks:
            return ranks
    if resolution.name_rank is not None:
        return (float(resolution.name_rank),)
    if resolution.rank is not None:
        return (float(resolution.rank),)
    return ()


def age_span_of(unit) -> tuple[float, float] | None:
    return resolve_unit_age(unit).span


def _valid_intervals(spans) -> list[tuple[float, float]] | None:
    result = []
    try:
        values = list(spans)
    except TypeError:
        return None
    if not values:
        return None
    for span in values:
        if span is None:
            return None
        try:
            low, high = float(span[0]), float(span[1])
        except (TypeError, ValueError, IndexError):
            return None
        if not math.isfinite(low) or not math.isfinite(high) or low > high:
            return None
        result.append((low, high))
    return result


def compare_interval_sets(left, right) -> IntervalOrder:
    """Return direction only under strict separation of all intervals."""
    left_values = _valid_intervals(left)
    right_values = _valid_intervals(right)
    if left_values is None or right_values is None:
        return IntervalOrder.UNKNOWN
    if min(s[0] for s in left_values) > max(s[1] for s in right_values):
        return IntervalOrder.LEFT_YOUNGER
    if min(s[0] for s in right_values) > max(s[1] for s in left_values):
        return IntervalOrder.RIGHT_YOUNGER
    return IntervalOrder.OVERLAP_OR_CONTAINMENT


def _composite_stage_code(code: str) -> tuple[str, float, bool] | None:
    """Read ``C1-2a1`` as an ordinal between C1 and C2, not a date midpoint.

    The notation is accepted only for a single system with ascending numeric
    stage bounds and an optional formation/member suffix. Cross-era ranges,
    reversed ranges, rock-prefix codes and parent-only C/C2 comparisons are not
    part of this convention.
    """
    value = normalize_mgis_code(code)
    match = _AGE_PREFIX_RE.match(value)
    if not match:
        return None
    token = match.group(1)
    if token == "Q":
        return None
    rest = value[match.end():]
    numbered = re.fullmatch(r"(\d+)(?:-(\d+))?([A-Za-z0-9]*)", rest)
    if not numbered:
        return None
    first = int(numbered.group(1))
    second = int(numbered.group(2)) if numbered.group(2) else first
    base = unit_age_rank(token)
    if base is None:
        return None
    top = _SYSTEM_TOP_STAGE.get(int(base // 100), 3)
    if first < 1 or second > top or second < first:
        return None
    composite = numbered.group(2) is not None
    if composite and second == first:
        return None
    return token, float(base + (first + second) / 2.0), composite


def composite_stage_age_order(left_codes, right_codes) -> CompositeAgeOrder:
    """Generalize ``X1 < X1-2 < X2`` for independent younger-side evidence.

    Every cross-side code pair must have the same strict rank direction. The
    conservative interval comparator is deliberately unchanged: this cartographic
    ordering convention cannot create a contact type or an intrusive-age relation.
    """
    left = [_composite_stage_code(str(code or "")) for code in left_codes]
    right = [_composite_stage_code(str(code or "")) for code in right_codes]
    if not left or not right or any(item is None for item in left + right):
        return CompositeAgeOrder()
    tokens = {item[0] for item in left + right}
    if len(tokens) != 1 or not any(item[2] for item in left + right):
        return CompositeAgeOrder()
    left_ranks = tuple(item[1] for item in left)
    right_ranks = tuple(item[1] for item in right)
    if all(a > b for a in left_ranks for b in right_ranks):
        side = "left"
    elif all(a < b for a in left_ranks for b in right_ranks):
        side = "right"
    else:
        return CompositeAgeOrder()
    return CompositeAgeOrder(
        side=side, rule="same_system_composite_stage_order:v1",
        left_ranks=left_ranks, right_ranks=right_ranks)


def strict_younger_side(left_units, right_units) -> str:
    relation = compare_interval_sets(
        [age_span_of(u) for u in left_units],
        [age_span_of(u) for u in right_units],
    )
    if relation == IntervalOrder.LEFT_YOUNGER:
        return "left"
    if relation == IntervalOrder.RIGHT_YOUNGER:
        return "right"
    return ""


def format_age_span(span: tuple[float, float]) -> str:
    return f"{span[0]:g}" if span[0] == span[1] else f"{span[0]:g}–{span[1]:g}"


__all__ = [
    "IntervalOrder", "CompositeAgeOrder", "UnitAgeResolution", "age_span_from_code",
    "age_span_of", "compare_interval_sets", "composite_stage_age_order",
    "era_from_name", "era_suffix", "format_age_span",
    "is_magmatic_unit", "is_quaternary_loose_unit", "normalize_mgis_code",
    "resolve_unit_age", "strict_younger_side", "unit_age_rank", "unit_age_rank_of",
    "unit_age_ranks", "unit_age_ranks_of",
]
