"""Visual geological semantics decoded from graphic-library structure.

This layer recognises cartographic visual families from native vector and
style parameters, not final geological facts. The specialised GZBD labels are
parsed here before geological priors are consulted. Self-supporting expert
rules subsequently verify consistency, preserve counter-evidence and inform
confidence; they cannot manufacture a specialised label when its required
vector evidence is absent. Unknown rhythms remain ambiguous.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Any, Mapping, Sequence

from .relations import semantic_relation


# 形态族只限定候选闭包，不从码频反推图形语义。具体落义由上游标定完成，
# codebook 仅在其生成后被转换消费。单实线的多义性由用户于2026-11-20明确。
_SOLID_CONTACT_CANDIDATES = (
    "整合接触", "侵入接触", "第四系界线", "冰雪区界线", "水体边界",
)

# 2026-11-21 用户裁定：断层线宽表达级别，而非断层运动学类型。
# 键为原生 MapGIS 宽度值；浮点读取误差由 isclose 容差吸收。
_FAULT_WIDTH_LEVELS = ((0.3, "一级"), (0.5, "二级"), (0.8, "三级"))


def fault_level_from_width(value: Any) -> str:
    """Decode the adjudicated native fault-width level, or return no result."""
    try:
        width = float(value)
    except (TypeError, ValueError, OverflowError):
        return ""
    if not math.isfinite(width):
        return ""
    return next((level for reference, level in _FAULT_WIDTH_LEVELS
                 if math.isclose(width, reference, rel_tol=0.0, abs_tol=1e-6)), "")


@dataclass(frozen=True)
class VisualSemantic:
    domain: str
    status: str                 # resolved / ambiguous / unresolved
    family: str
    visual_semantic: str
    candidates: tuple[str, ...] = ()
    direction: str = ""
    detail: str = ""

    @property
    def decisive(self) -> bool:
        return self.status == "resolved" and bool(self.family)


@dataclass(frozen=True)
class SemanticDecision:
    semantic: str
    source: str
    visual_family: str = ""
    relation: str = "unresolved"
    candidates: tuple[str, ...] = ()
    review_required: bool = False
    note: str = ""


def _primitives(sublines: Sequence[Any]) -> list[dict]:
    out = []
    for subline in sublines or []:
        kinds = getattr(subline, "unit_kinds", {}) or {}
        try:
            payload = subline.payload_geometry() or []
        except Exception:
            return []
        for item in payload:
            if not isinstance(item, (tuple, list)) or len(item) != 2:
                return []
            kind, value = item
            if kind not in ("segment", "dot", "fill"):
                return []
            out.append({"kind": str(kind), "value": value,
                        "symbol_dot": bool(kinds.get("symbol")) and kind == "dot",
                        "gap": int(kinds.get("gap") or 0)})
    return out


def _segment(value) -> tuple[float, float, float, float] | None:
    try:
        x1, y1, x2, y2 = (float(v) for v in value)
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in (x1, y1, x2, y2)):
        return None
    return x1, y1, x2, y2


def _triangle(value) -> bool:
    """Recognise a filled triangle without rejecting redundant native vertices.

    MapGIS may repeat the apex and retain collinear points along the base. Those
    storage details do not change the outer triangle. Simplify only for shape
    recognition; native coordinates and renderer geometry remain unchanged.
    """
    try:
        points = [(float(p[0]), float(p[1])) for p in value]
    except (TypeError, ValueError, IndexError):
        return False
    if not all(math.isfinite(value) for point in points for value in point):
        return False
    if len(points) > 2 and points[0] == points[-1]:
        points = points[:-1]
    unique = []
    for point in points:
        if not unique or math.dist(point, unique[-1]) > 1e-9:
            unique.append(point)
    if len(unique) < 3:
        return False

    def cross(origin, a, b):
        return ((a[0] - origin[0]) * (b[1] - origin[1])
                - (a[1] - origin[1]) * (b[0] - origin[0]))

    ordered = sorted(unique)
    lower = []
    for point in ordered:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], point) <= 0:
            lower.pop()
        lower.append(point)
    upper = []
    for point in reversed(ordered):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], point) <= 0:
            upper.pop()
        upper.append(point)
    hull = lower[:-1] + upper[:-1]
    if len(hull) != 3:
        return False
    (ax, ay), (bx, by), (cx, cy) = hull
    area = abs((bx - ax) * (cy - ay) - (by - ay) * (cx - ax)) / 2.0
    return area > 1e-9


def classify_line_sublines(sublines: Sequence[Any], *, domain: str = "") -> VisualSemantic:
    """Recognise visual line families from public SubLine payload geometry."""
    primitives = _primitives(sublines)
    if not primitives:
        return VisualSemantic(domain, "unresolved", "", "", detail="无可识别结构图元")
    segments = []
    for p in primitives:
        if p["kind"] == "segment":
            seg = _segment(p["value"])
            if seg is None:
                return VisualSemantic(domain, "unresolved", "", "", detail="非法线段坐标")
            p["segment"] = seg
            segments.append(p)
    main = [p for p in segments
            if abs(p["segment"][2] - p["segment"][0]) >= 0.5
            and abs(p["segment"][3] - p["segment"][1]) <= 0.03
            and abs((p["segment"][1] + p["segment"][3]) / 2.0) <= 0.03]
    off_parallel = [p for p in segments
                    if abs(p["segment"][2] - p["segment"][0]) >= 0.1
                    and abs(p["segment"][3] - p["segment"][1]) <= 0.03
                    and abs((p["segment"][1] + p["segment"][3]) / 2.0) > 0.03]
    dots = [p for p in primitives if p["kind"] == "dot"]
    fills = [p for p in primitives if p["kind"] == "fill"]

    # Solid/dashed main line with attached triangular teeth: nappe family.
    if main and fills and all(_triangle(p["value"]) for p in fills):
        ys = []
        for p in fills:
            ys.extend(float(q[1]) for q in p["value"])
        mean_y = sum(ys) / len(ys) if ys else 0.0
        direction = ("positive_normal" if mean_y > 0.03 else
                     "negative_normal" if mean_y < -0.03 else "unknown")
        return VisualSemantic(
            domain, "resolved", "实线+三角齿", "推覆断层表达",
            ("推覆体边界",) if domain == "fault" else (),
            direction, "主线与闭合三角面共存；齿侧仅作方向候选")

    # 2026-11-21 用户裁定：实线带垂直短线=复活断层。该模板与纯虚线
    # 分开识别；短刺侧不是断层倾向或上盘方向，不作方向产品。
    perpendicular_ticks = []
    for p in segments:
        x1, y1, x2, y2 = p["segment"]
        if (abs(x2 - x1) <= 0.03
                and 0.01 < abs(y2 - y1) <= 0.5
                and min(abs(y1), abs(y2)) <= 0.03):
            perpendicular_ticks.append(p)
    if (domain == "fault" and main and perpendicular_ticks
            and not dots and not fills
            and len(segments) == len(main) + len(perpendicular_ticks)):
        return VisualSemantic(
            domain, "resolved", "实线+垂直短线", "复活断层表达",
            ("复活断层",), "",
            "主线与垂直接触短刺共存；短刺侧不解释为断层倾向")

    # Symbol-derived offset dot trains are the decoded representation of the
    # user's solid + parallel dotted-line angular-unconformity template.
    if main and dots and not fills:
        off_dots = []
        for p in dots:
            try:
                if abs(float(p["value"][1])) > 0.03:
                    off_dots.append(p)
            except (TypeError, ValueError, IndexError):
                pass
        if (len(main) == 1 and len(segments) == 1 and len(dots) == 2
                and len(off_dots) == 2 and not off_parallel):
            ys = [float(p["value"][1]) for p in off_dots]
            if all(y > 0.03 for y in ys) or all(y < -0.03 for y in ys):
                # 2026-11-23 用户裁定：50|0型连续主线+同侧双点=角度不整合。
                # 其他点数、异侧点组、平行伴线仍走未裁定候选闭包。
                return VisualSemantic(
                    domain, "resolved", "实线+侧点串", "角度不整合表达",
                    ("角度不整合",) if domain == "contact" else (),
                    "positive_normal" if ys[0] > 0 else "negative_normal",
                    "50|0型连续主线与同侧双点；用户裁定角度不整合")
        if off_dots and all(p["symbol_dot"] for p in off_dots):
            # 已核验的“实线＋侧点子图点串”是典型角度不整合模板；
            # 不得与一般短线—点组合或未注册节奏混作同一拒判族。
            dot_ys = [float(p["value"][1]) for p in off_dots]
            direction = ("positive_normal" if all(y > 0.03 for y in dot_ys) else
                         "negative_normal" if all(y < -0.03 for y in dot_ys) else "unknown")
            return VisualSemantic(
                domain, "resolved", "实线+侧点串", "角度不整合表达",
                ("角度不整合",) if domain == "contact" else (),
                direction, "子图点串偏离主线；角度不整合专用模板已核")
        if all(p["symbol_dot"] for p in dots):
            return VisualSemantic(
                domain, "resolved", "点线", "岩相界线表达",
                ("岩相接触",) if domain == "contact" else (),
                "on_axis_dots", "线上点列表达岩相界线；具体编码由上游标定")
        if off_dots:
            return VisualSemantic(
                domain, "ambiguous", "实线+侧点组（未裁定节奏）", "侧点组表达",
                ("角度不整合", "平行不整合"),
                "offset_dots", "原点组节奏非已裁定角度不整合模板")

    # 点与短线相间组成的单线=脉动接触；纯点线=岩相界线。
    # 放在平行伴线之前，防止将短划节奏误作虚线。
    short_segments = [p for p in segments
                      if 0.01 < abs(p["segment"][2] - p["segment"][0]) < 0.5
                      and abs(p["segment"][3] - p["segment"][1]) <= 0.03
                      and abs((p["segment"][1] + p["segment"][3]) / 2.0) <= 0.03]
    on_axis_dots = []
    for p in dots:
        try:
            if abs(float(p["value"][1])) <= 0.03:
                on_axis_dots.append(p)
        except (TypeError, ValueError, IndexError):
            pass
    if dots and not fills and len(on_axis_dots) == len(dots) and (
            (short_segments and not main)
            or (segments and any(p["gap"] > 0 for p in segments))):
        return VisualSemantic(
            domain, "resolved", "点-短线相间线", "脉动接触表达",
            ("脉动接触界线",) if domain == "contact" else (),
            "alternating_dot_short", "点与短线沿同一轴线相间；脉动接触专用模板")
    if dots and not segments and not fills and len(on_axis_dots) == len(dots):
        return VisualSemantic(
            domain, "resolved", "点线", "岩相界线表达",
            ("岩相接触",) if domain == "contact" else (),
            "pure_dots", "纯点列表达岩相界线")

    # Parallel dashed companion line, not a dotted contact.
    if main and off_parallel and not dots and not fills \
            and any(p["gap"] > 0 for p in off_parallel):
        parallel_ys = [(float(p["segment"][1]) + float(p["segment"][3])) / 2.0
                       for p in off_parallel]
        direction = ("positive_normal" if all(y > 0.03 for y in parallel_ys) else
                     "negative_normal" if all(y < -0.03 for y in parallel_ys) else "unknown")
        return VisualSemantic(
            domain, "resolved", "实线+平行断线", "平行不整合表达",
            ("平行不整合",) if domain == "contact" else (),
            direction, "主线与平行断续线并置")

    # Pure dashed rhythm: visual inference only; host context chooses object.
    # Every segment must remain on the main axis.  Perpendicular/single-tick
    # families (e.g. 18|0) are not dashed lines merely because they have gaps.
    off_axis = []
    for p in segments:
        x1, y1, x2, y2 = p["segment"]
        if abs(y2 - y1) > 0.03 or abs((y1 + y2) / 2.0) > 0.03:
            off_axis.append(p)
    has_gap = any(p["gap"] > 0 for p in primitives)
    if segments and len(segments) == len(primitives) and has_gap \
            and not off_axis and not fills:
        candidates = (("推测断层",) if domain == "fault" else
                      ("推测界线",) if domain == "contact" else ())
        return VisualSemantic(
            domain, "resolved", "纯虚线", "推测/推断表达", candidates,
            "", "虚线只直接表达推测，不单独决定地质对象类别")

    if main and len(primitives) == len(segments) and not off_axis:
        if domain == "contact":
            # 单实线是形态族而非单一接触类型；整合、侵入、第四系、冰雪
            # 进入候选闭包。角度/平行不整合必须命中各自专属线形，不能由
            # 单实线两侧的时序或码级先验补缺。
            return VisualSemantic(
                domain, "ambiguous", "单实线", "多义地质界线表达",
                _SOLID_CONTACT_CANDIDATES,
                detail="单实线多义；禁止脱离上游标定直接等同整合接触")
        return VisualSemantic(domain, "ambiguous", "单实线", "通用表达",
                              detail="非界线域单实线无专属地质语义")
    return VisualSemantic(domain, "unresolved", "", "",
                          detail="未命中已裁定视觉形态模板")


def product_semantic(visual: VisualSemantic, *, host_code: Any = None) -> str:
    """Map visual semantics to a product label only when host context permits."""
    if not visual.decisive:
        return ""
    code = str(host_code or "").strip().replace(".0", "").zfill(2)
    if visual.family == "点-短线相间线" and visual.domain == "contact":
        return "脉动接触界线"
    if visual.family == "点线" and visual.domain == "contact":
        return "岩相接触"
    if visual.family == "实线+侧点串" and visual.domain == "contact":
        return "角度不整合"
    if visual.family == "实线+平行断线" and visual.domain == "contact":
        return "平行不整合"
    if visual.family == "实线+三角齿" and visual.domain == "fault":
        return "推覆体边界"
    if visual.family == "实线+垂直短线" and visual.domain == "fault":
        return "复活断层"
    if visual.family == "纯虚线":
        if visual.domain == "fault":
            return "推测断层"
        if visual.domain == "contact" and code not in ("10", "81"):
            # 2026-11-23 用户裁定：单虚线的推测语义跨原生码成立；
            # 10/81专用非地质接触域仍由各自空间规则处理，不被本规则越权改写。
            return "推测界线"
    return ""


FIRST_VISUAL_SEMANTICS = frozenset({
    "推测断层", "推测左型走滑断层", "推测右型走滑断层",
    "正断层", "逆断层", "推覆体边界", "推覆断层",
    "走滑断层", "左型走滑断层", "右型走滑断层",
})


def is_first_visual_semantic(value) -> bool:
    """Whether a label belongs to the declared first-visual-semantic families."""
    return str(value or "").strip() in FIRST_VISUAL_SEMANTICS


def first_fault_visual_semantic(visual_family, aux_verdict="") -> str:
    """Map admitted native visual evidence to its first geological semantic.

    The attitude pair itself supplies the normal/reverse declaration only when
    the host family is a plain solid line.  Triangular faces and pure dashed
    lines use their own native family instead of a codebook or name lookup.
    """
    family = str(visual_family or "").strip()
    verdict = str(aux_verdict or "").strip()
    if family == "纯虚线":
        return "推测断层"
    if family == "实线+三角齿":
        return "推覆体边界"
    if family == "单实线" and verdict == "正断层产状点":
        return "正断层"
    if family == "单实线" and verdict == "逆断层产状点":
        return "逆断层"
    return ""


def _integrate_visual_semantics(
    visual: VisualSemantic,
    *,
    host_code: Any = None,
    human_semantic: str = "",
    self_support_semantic: str = "",
    prior_semantic: str = "",
    validation: str = "not_evaluated",  # consistent / not_evaluated / contradicted
    product_override: str | None = None,
) -> SemanticDecision:
    """Fuse visual semantics with auxiliary self-support and prior knowledge.

    Human adjudication is evaluated first, but the declared GZBD evidence
    gates still apply. Decisive visual semantics otherwise lead; self-support
    validates or supplies missing context. Lack of corroboration never
    downgrades a direct visual result, while an explicit contradiction remains
    visible and requires review rather than silent majority voting.

    ``product_override`` adapts an already decoded and host-admitted
    GraphicEvidence product label; it does not bypass the authority ladder.
    """
    product = (product_semantic(visual, host_code=host_code)
               if product_override is None else str(product_override).strip())
    if product and is_first_visual_semantic(product):
        # Native line styles and Subgraph geometry are the first information
        # source for these products.  Human/codebook/name channels only verify;
        # a distinct label remains a reviewable contradiction, never an override.
        rel = semantic_relation(product, human_semantic or self_support_semantic,
                                domain=visual.domain)
        review = validation == "contradicted" or rel == "distinct"
        relation = ("tension" if review else
                    "visual_first_validated" if rel in ("equivalent", "compatible_refinement")
                    else "visual_first")
        note = ("原生线形/子图第一视觉语义优先；人工或码级意见仅核验"
                if not review else "原生视觉语义优先，但存在相异证据，保留审查")
        return SemanticDecision(
            product, "visual_semantics", visual.family, relation,
            visual.candidates, review, note)
    if human_semantic:
        rel = semantic_relation(product, human_semantic, domain=visual.domain)
        tension = rel == "distinct"
        relation = ("human_override_visual" if tension else
                    "human_ruling_compatible" if rel == "compatible_refinement"
                    else "human_ruling")
        note = ("人工裁定优先；图形张力登记" if tension else
                "人工裁定与视觉细化为相容关系，不登记矛盾"
                if rel == "compatible_refinement" else "人工裁定")
        return SemanticDecision(
            human_semantic, "human_ruling", visual.family,
            relation, visual.candidates, tension, note)
    if product:
        rel = semantic_relation(product, self_support_semantic,
                                domain=visual.domain)
        explicit_conflict = validation == "contradicted"
        review = explicit_conflict or rel == "distinct"
        validated = (not review and (validation == "consistent"
                     or rel in ("equivalent", "compatible_refinement")))
        relation = ("tension" if review else
                    "validated" if validated else "visual_uncorroborated")
        note = ("图形与地质语境存在显式冲突，交裁定" if explicit_conflict else
                "图形与语境语义相异，登记张力而不直接判定地质矛盾"
                if rel == "distinct" else
                "图形直判；广义类别与运动学细化相容，不登记矛盾"
                if rel == "compatible_refinement" else
                "图形直判；自支持证据未覆盖不降级")
        return SemanticDecision(
            product, "visual_semantics", visual.family, relation,
            visual.candidates, review, note)

    # Ambiguous visual objects define a closed candidate set.  Context may
    # identify one candidate, but neither context nor a weaker prior may
    # replace the ambiguity with an out-of-set label.  A candidate selected
    # only by prior remains reviewable because the ambiguity was not resolved
    # by independent geological context.
    ambiguous_closed = visual.status == "ambiguous" and bool(visual.candidates)
    # A resolved visual family with no product has failed its host-eligibility
    # gate.  Its own candidate must not re-enter through the context backdoor;
    # an independent host semantic outside that candidate set remains valid.
    host_blocked = visual.decisive and bool(visual.candidates)
    if self_support_semantic:
        outside_ambiguous = (ambiguous_closed
                             and self_support_semantic not in visual.candidates)
        blocked_candidate = (host_blocked
                             and self_support_semantic in visual.candidates)
        if not outside_ambiguous and not blocked_candidate:
            return SemanticDecision(
                self_support_semantic, "self_support", visual.family,
                "self_support_context", visual.candidates, False,
                "图形无唯一产品语义，由自支持语境判别")
    if prior_semantic:
        if ambiguous_closed:
            if prior_semantic in visual.candidates:
                return SemanticDecision(
                    prior_semantic, "code_prior", visual.family,
                    "prior_candidate_selection", visual.candidates, True,
                    "仅在视觉候选内给出先验建议，歧义仍需语境或人工裁定")
        else:
            return SemanticDecision(
                prior_semantic, "code_prior", visual.family,
                "host_context_fallback" if host_blocked else "prior_fallback",
                visual.candidates, True,
                "视觉候选未获宿主资格，保留宿主码义建议，仍需审查" if host_blocked else
                "图形非决定性，码义/先验仅作建议，仍需审查")
    if ambiguous_closed or host_blocked:
        return SemanticDecision(
            "", "unresolved", visual.family,
            "ambiguous_candidates" if ambiguous_closed else "host_ineligible",
            visual.candidates, True,
            "候选内证据不足，拒绝候选外覆写" if ambiguous_closed else
            "视觉候选未获宿主资格，且无独立宿主语义可回退")
    return SemanticDecision("", "unresolved", visual.family,
                            "unresolved", visual.candidates, True,
                            "证据不足，待裁定")


_CONTACT_LINE_REQUIREMENTS = {
    "角度不整合": ({"实线+侧点串", "实线+平行点线"}, "实线+平行点线"),
    "平行不整合": ({"实线+平行断线", "实线+平行虚线"}, "实线+平行虚线"),
    "推测地质界线": ({"纯虚线", "虚线"}, "虚线"),
    "岩相界线": ({"点线",}, "点线"),
    "脉动接触": ({"点-短线相间线", "短线与点相间虚点线"}, "短线与点相间虚点线"),
}


def _contact_requirement_kind(semantic) -> str:
    text = str(semantic or "").strip()
    if text.startswith("不整合接触"):
        return "不整合接触"
    if text.startswith("角度不整合"):
        return "角度不整合"
    if text.startswith("平行不整合"):
        return "平行不整合"
    if text.startswith("推测界线") or text.startswith("推测地质界线"):
        return "推测地质界线"
    if text.startswith("岩相接触") or text.startswith("岩相界线"):
        return "岩相界线"
    if text.startswith("脉动接触"):
        return "脉动接触"
    if text.startswith("断层接触"):
        return "断层接触"
    if text.startswith("整合接触"):
        return "整合接触"
    if text.startswith("第四系界线"):
        return "第四系界线"
    if text.startswith("水体边界") or text.startswith("水体界线"):
        return "水体界线"
    return ""


def enforce_contact_evidence(
    decision: SemanticDecision, *, fault_overlap_confirmed: bool = False,
    guarded_graphic_semantic: str = "", side_entities_confirmed: bool = False,
    side_entity_semantic: str = "",
) -> SemanticDecision:
    """Hard GZBD evidence gates aligned on 2026-12-02.

    Fault contact requires confirmed native fault overlap. Five specialised
    contact axes require their decoded native line family. Conformable,
    Quaternary and water boundaries additionally require single solid lines
    and matching two-side entity evidence. Unit-side ages, code priors and
    human suggestions remain auditable but cannot substitute for these gates.
    """
    kind = _contact_requirement_kind(decision.semantic)
    original = str(decision.semantic or "").strip()
    if "先验建议" in original and not kind:
        return SemanticDecision(
            "", "unresolved", decision.visual_family,
            "prior_suggestion_not_product", decision.candidates, True,
            f"建议型标签{original!r}不得直接成为GeoSciML产品语义")
    if not kind:
        return decision
    if kind == "断层接触":
        if fault_overlap_confirmed:
            return decision
        relation = "missing_required_fault_overlap"
        requirement = "与断层的严格空间重叠（exact_shared/tight_coincident）"
    elif kind == "不整合接触":
        # 间断通则先否决整合；独立的专属线形只负责角度／平行细分。
        # 有 guarded angle/parallel 时允许细化，否则保留族级未决，禁止按秩差猜角度。
        if guarded_graphic_semantic in ("角度不整合", "平行不整合"):
            return replace(decision, semantic=guarded_graphic_semantic)
        relation = "unresolved_unconformity_subtype"
        requirement = "独立角度或平行不整合线形（或人工细化）"
    elif kind in ("整合接触", "第四系界线", "水体界线"):
        guarded_match = (_contact_requirement_kind(guarded_graphic_semantic) == kind)
        if decision.visual_family != "单实线" and not guarded_match:
            relation = "missing_required_linestyle"
            requirement = "单实线"
        elif (not side_entities_confirmed
                or _contact_requirement_kind(side_entity_semantic) != kind):
            relation = "missing_required_side_entities"
            requirement = "单实线+两侧地质实体的同义证据"
        else:
            return decision
    else:
        families, required_family = _CONTACT_LINE_REQUIREMENTS[kind]
        guarded_match = (_contact_requirement_kind(guarded_graphic_semantic) == kind)
        if decision.visual_family in families or guarded_match:
            return decision
        relation = "missing_required_linestyle"
        requirement = required_family
    original = str(decision.semantic or "").strip()
    return SemanticDecision(
        "", "unresolved", decision.visual_family, relation,
        decision.candidates, True,
        f"{kind}必须依赖{requirement}；原建议{original!r}"
        f"（source={decision.source}）仅保留审计，不作产品语义")


def integrate_visual_semantics(
    visual: VisualSemantic,
    *,
    host_code: Any = None,
    human_semantic: str = "",
    self_support_semantic: str = "",
    prior_semantic: str = "",
    validation: str = "not_evaluated",
    product_override: str | None = None,
    fault_overlap_confirmed: bool = False,
    side_entities_confirmed: bool = False,
    side_entity_semantic: str = "",
) -> SemanticDecision:
    decision = _integrate_visual_semantics(
        visual, host_code=host_code, human_semantic=human_semantic,
        self_support_semantic=self_support_semantic,
        prior_semantic=prior_semantic, validation=validation,
        product_override=product_override)
    if visual.domain == "contact":
        return enforce_contact_evidence(
            decision, fault_overlap_confirmed=fault_overlap_confirmed,
            guarded_graphic_semantic=(str(product_override or "")
                                      if visual.status == "resolved" else ""),
            side_entities_confirmed=side_entities_confirmed,
            side_entity_semantic=(side_entity_semantic or self_support_semantic))
    return decision


__all__ = [
    "SemanticDecision", "VisualSemantic", "classify_line_sublines",
    "fault_level_from_width", "integrate_visual_semantics", "product_semantic",
    "enforce_contact_evidence",
]
