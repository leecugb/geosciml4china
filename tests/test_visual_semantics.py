# -*- coding: utf-8 -*-
"""Visual-semantic grammar and self-support integration tests."""
from types import SimpleNamespace

import pytest
from geosciml4china.calibrate.visual_semantics import (
    classify_line_sublines,
    integrate_visual_semantics,
    product_semantic,
)


def sub(payload, **kinds):
    return SimpleNamespace(unit_kinds=kinds, payload_geometry=lambda: payload)


def test_angular_parallel_dashed_and_thrust_visual_families():
    angular = classify_line_sublines([sub([
        ("dot", (0.5, 0.15, 0.04, True)),
        ("segment", (0.0, 0.0, 1.0, 0.0)),
    ], symbol=1)], domain="contact")
    assert angular.family == "实线+侧点串"
    assert angular.status == "resolved"
    assert product_semantic(angular) == "角度不整合"

    facies = classify_line_sublines([sub([
        ("dot", (0.5, 0.0, 0.04, True)),
        ("segment", (0.0, 0.0, 1.0, 0.0)),
    ], symbol=1)], domain="contact")
    assert facies.family == "点线"
    assert product_semantic(facies) == "岩相接触"

    parallel = classify_line_sublines([sub([
        ("segment", (0.0, 0.0, 1.0, 0.0)),
        ("segment", (0.1, 0.1, 0.4, 0.1)),
        ("segment", (0.6, 0.1, 0.9, 0.1)),
    ], gap=2)], domain="contact")
    assert parallel.family == "实线+平行断线"
    assert product_semantic(parallel) == "平行不整合"

    dashed = classify_line_sublines([sub([
        ("segment", (0.0, 0.0, 0.35, 0.0)),
        ("segment", (0.65, 0.0, 1.0, 0.0)),
    ], gap=2)], domain="fault")
    assert dashed.visual_semantic == "推测/推断表达"
    assert product_semantic(dashed, host_code="04") == "推测断层"
    assert product_semantic(dashed, host_code="05") == "推测断层"

    thrust = classify_line_sublines([sub([
        ("segment", (0.0, 0.0, 1.0, 0.0)),
        ("fill", [(0.5, 0.15), (0.45, 0.0), (0.55, 0.0), (0.5, 0.15)]),
    ], filled=1)], domain="fault")
    assert thrust.family == "实线+三角齿"
    assert thrust.direction == "positive_normal"
    assert product_semantic(thrust) == "推覆体边界"


def test_five_decisive_contact_visual_templates():
    dashed = classify_line_sublines([sub([
        ("segment", (0.0, 0.0, 0.35, 0.0)),
        ("segment", (0.65, 0.0, 1.0, 0.0)),
    ], gap=2)], domain="contact")
    assert product_semantic(dashed, host_code="16") == "推测界线"

    facies = classify_line_sublines([sub([
        ("dot", (0.15, 0.0, 0.03, True)),
        ("dot", (0.55, 0.0, 0.03, True)),
    ])], domain="contact")
    assert facies.family == "点线"
    assert product_semantic(facies) == "岩相接触"

    pulsative = classify_line_sublines([sub([
        ("dot", (0.1, 0.0, 0.03, True)),
        ("segment", (0.25, 0.0, 0.40, 0.0)),
    ], symbol=1, gap=2)], domain="contact")
    assert pulsative.family == "点-短线相间线"
    assert product_semantic(pulsative) == "脉动接触界线"

    solid_parallel = classify_line_sublines([sub([
        ("segment", (0.0, 0.0, 1.0, 0.0)),
        ("segment", (0.1, 0.1, 0.4, 0.1)),
        ("segment", (0.6, 0.1, 0.9, 0.1)),
    ])], domain="contact")
    assert not solid_parallel.decisive
    assert product_semantic(solid_parallel) == ""


def test_cross_use_and_unregistered_rhythms_do_not_overresolve():
    dashed_contact = classify_line_sublines([sub([
        ("segment", (0.0, 0.0, 0.35, 0.0)),
        ("segment", (0.65, 0.0, 1.0, 0.0)),
    ], gap=2)], domain="contact")
    assert product_semantic(dashed_contact, host_code="16") == "推测界线"
    assert product_semantic(dashed_contact, host_code="14") == "推测界线"
    assert product_semantic(dashed_contact, host_code="02") == "推测界线"
    assert product_semantic(dashed_contact, host_code="11") == "推测界线"
    assert product_semantic(dashed_contact, host_code="10") == ""
    assert product_semantic(dashed_contact, host_code="81") == ""

    raw_dots = classify_line_sublines([sub([
        ("dot", (0.5, 0.08, 0.03, True)),
        ("segment", (0.0, 0.0, 1.0, 0.0)),
    ], dot=1)], domain="contact")
    assert raw_dots.status == "ambiguous"
    assert product_semantic(raw_dots) == ""

    opposite_side_dots = classify_line_sublines([sub([
        ("segment", (0.0, 0.0, 1.0, 0.0)),
        ("dot", (0.5, 0.08, 0.03, True)),
        ("dot", (0.7, -0.08, 0.03, True)),
    ], dot=2)], domain="contact")
    assert opposite_side_dots.status == "ambiguous"
    assert set(opposite_side_dots.candidates) == {"角度不整合", "平行不整合"}

    solid = classify_line_sublines([sub([
        ("segment", (0.0, 0.0, 1.0, 0.0)),
    ])], domain="contact")
    assert not solid.decisive
    assert set(("整合接触", "侵入接触", "第四系界线")) <= set(solid.candidates)
    assert product_semantic(solid, host_code="01") == ""
    assert product_semantic(solid, host_code="02") == ""
    fault_solid = classify_line_sublines([sub([
        ("segment", (0.0, 0.0, 1.0, 0.0)),
    ])], domain="fault")
    assert not fault_solid.decisive

    single_tick = classify_line_sublines([sub([
        ("segment", (0.0, 0.125, 0.0, 0.0)),
        ("segment", (0.0, 0.0, 1.0, 0.0)),
    ], gap=1)], domain="fault")
    assert single_tick.family == "实线+垂直短线"
    assert single_tick.decisive
    assert product_semantic(single_tick) == "复活断层"
    assert single_tick.direction == ""  # 短刺侧不是断层倾向


def test_fusion_visual_leads_but_human_ruling_and_tension_survive():
    visual = classify_line_sublines([sub([
        ("segment", (0.0, 0.0, 1.0, 0.0)),
        ("segment", (0.1, 0.1, 0.4, 0.1)),
        ("segment", (0.6, 0.1, 0.9, 0.1)),
    ], gap=2)], domain="contact")
    decided = integrate_visual_semantics(visual, self_support_semantic="平行不整合")
    assert decided.semantic == "平行不整合"
    assert decided.source == "visual_semantics"
    assert decided.relation == "validated"
    assert not decided.review_required

    # 地质志/自支持未覆盖不降低图形直判等级。
    uncovered = integrate_visual_semantics(visual)
    assert uncovered.semantic == "平行不整合"
    assert uncovered.relation == "visual_uncorroborated"
    assert not uncovered.review_required

    tension = integrate_visual_semantics(visual, self_support_semantic="整合接触")
    assert tension.semantic == "平行不整合"
    assert tension.relation == "tension"
    assert tension.review_required

    human = integrate_visual_semantics(visual, human_semantic="整合接触")
    assert human.semantic == ""
    assert human.relation == "missing_required_linestyle"
    assert human.review_required


def test_ambiguous_visual_candidates_are_closed_to_context_and_priors():
    raw_dots = classify_line_sublines([sub([
        ("dot", (0.5, 0.08, 0.03, True)),
        ("segment", (0.0, 0.0, 1.0, 0.0)),
    ], dot=1)], domain="contact")
    outside = integrate_visual_semantics(
        raw_dots, self_support_semantic="整合接触", prior_semantic="第四系界线")
    assert outside.semantic == ""
    assert outside.relation == "ambiguous_candidates"
    assert outside.review_required

    suggested = integrate_visual_semantics(raw_dots, prior_semantic="平行不整合")
    assert suggested.semantic == ""
    assert suggested.relation == "missing_required_linestyle"
    assert suggested.review_required

    contextual = integrate_visual_semantics(
        raw_dots, self_support_semantic="角度不整合")
    assert contextual.semantic == ""
    assert contextual.source == "unresolved"
    assert contextual.relation == "missing_required_linestyle"
    assert contextual.review_required

    human = integrate_visual_semantics(raw_dots, human_semantic="整合接触")
    assert human.semantic == ""  # 整合接触仍须单实线+两侧实体证据
    assert human.relation == "missing_required_linestyle"


def test_host_ineligible_visual_candidate_cannot_reenter_through_context():
    dashed = classify_line_sublines([sub([
        ("segment", (0.0, 0.0, 0.35, 0.0)),
        ("segment", (0.65, 0.0, 1.0, 0.0)),
    ], gap=2)], domain="contact")
    blocked = integrate_visual_semantics(
        dashed, host_code="10", self_support_semantic="推测界线")
    assert blocked.semantic == ""
    assert blocked.relation == "host_ineligible"
    assert blocked.review_required

    fallback = integrate_visual_semantics(
        dashed, host_code="10", self_support_semantic="推测界线",
        prior_semantic="整合接触")
    assert fallback.semantic == ""
    assert fallback.relation == "missing_required_linestyle"
    assert fallback.review_required

    host_context = integrate_visual_semantics(
        dashed, host_code="10", self_support_semantic="整合接触")
    assert host_context.semantic == ""
    assert host_context.relation == "missing_required_linestyle"


def test_fault_dashed_and_width_rulings_are_host_and_float_tolerant():
    from geosciml4china.calibrate.visual_semantics import fault_level_from_width
    dashed = classify_line_sublines([sub([
        ("segment", (0.0, 0.0, 0.35, 0.0)),
        ("segment", (0.65, 0.0, 1.0, 0.0)),
    ], gap=2)], domain="fault")
    decided = integrate_visual_semantics(
        dashed, host_code="05", self_support_semantic="逆断层")
    assert decided.semantic == "推测断层"
    assert decided.source == "visual_semantics"
    assert decided.relation == "tension"
    assert decided.review_required
    assert fault_level_from_width(0.30000001192092896) == "一级"
    assert fault_level_from_width("0.5") == "二级"
    assert fault_level_from_width(0.8) == "三级"
    assert fault_level_from_width(0.9) == ""
    assert fault_level_from_width("not-a-width") == ""


def test_semantic_relation_is_domain_typed_and_distinct_is_not_contradiction():
    from geosciml4china.calibrate.relations import semantic_relation

    assert semantic_relation("", "逆断层") == "unspecified"
    assert semantic_relation("逆断层", "逆断层") == "equivalent"
    assert semantic_relation(
        "边界断裂", "逆断层", domain="fault") == "compatible_refinement"
    assert semantic_relation(
        "逆断层", "边界断裂", domain="fault") == "compatible_refinement"
    assert semantic_relation(
        "断层", "角度不整合", domain="contact") == "distinct"
    assert semantic_relation(
        "复活断层", "逆断层", domain="fault") == "compatible_refinement"
    assert semantic_relation(
        "复活断层", "角度不整合", domain="contact") == "distinct"


def test_broad_category_and_visual_kinematic_refinement_are_compatible():
    thrust = classify_line_sublines([sub([
        ("segment", (0.0, 0.0, 1.0, 0.0)),
        ("fill", [(0.5, 0.15), (0.45, 0.0), (0.55, 0.0), (0.5, 0.15)]),
    ], filled=1)], domain="fault")
    refined = integrate_visual_semantics(
        thrust, self_support_semantic="边界断裂")
    assert refined.semantic == "推覆体边界"
    assert refined.relation == "visual_first_validated"
    assert not refined.review_required

    human = integrate_visual_semantics(thrust, human_semantic="边界断裂")
    assert human.semantic == "推覆体边界"
    assert human.relation == "visual_first_validated"
    assert not human.review_required

    revived = integrate_visual_semantics(thrust, human_semantic="复活断层")
    assert revived.semantic == "推覆体边界"
    assert revived.relation == "visual_first_validated"
    assert not revived.review_required

    angular = classify_line_sublines([sub([
        ("dot", (0.5, 0.15, 0.04, True)),
        ("segment", (0.0, 0.0, 1.0, 0.0)),
    ], symbol=1)], domain="contact")
    cross_domain = integrate_visual_semantics(angular, human_semantic="断层")
    assert cross_domain.relation == "human_override_visual"
    assert cross_domain.review_required


def test_non_decisive_visual_semantics_use_self_support_then_prior():
    ambiguous = classify_line_sublines([], domain="contact")
    assert ambiguous.status == "unresolved"
    contextual = integrate_visual_semantics(
        ambiguous, self_support_semantic="侵入接触", prior_semantic="第四系界线")
    assert contextual.semantic == "侵入接触"
    assert contextual.source == "self_support"
    fallback = integrate_visual_semantics(ambiguous, prior_semantic="侵入接触")
    assert fallback.semantic == "侵入接触"
    assert fallback.source == "code_prior"
    assert fallback.review_required
    assert fallback.source == "code_prior"


def test_real_bundled_library_matches_curated_visual_templates():
    try:
        from pymapgis.linesty import LinestyLib, compose_feature_style
        from pymapgis.testing import slib_path
        from geosciml4china.calibrate.graphics import _effective_sublines
        lib = LinestyLib(str(slib_path("LINESTY.lib")))
    except (ImportError, FileNotFoundError):
        pytest.skip("optional bundled LINESTY fixture unavailable")
    expectations = {
        (17, 0): ("contact", "实线+侧点串", "角度不整合"),
        (17, 2): ("contact", "实线+侧点串", "角度不整合"),
        (50, 0): ("contact", "实线+侧点串", "角度不整合"),
        (3, 0): ("contact", "点-短线相间线", "脉动接触界线"),
        (16, 0): ("contact", "点线", "岩相接触"),
        (48, 0): ("contact", "实线+平行断线", "平行不整合"),
        (2, 0): ("fault", "纯虚线", "推测断层"),
        (38, 2): ("fault", "实线+三角齿", "推覆体边界"),
        (18, 0): ("fault", "实线+垂直短线", "复活断层"),
    }
    for (number, aux), (domain, family, semantic) in expectations.items():
        main, overlay = compose_feature_style(lib, number, aux)
        effective, _, _ = _effective_sublines(main or lib.decode(number), aux, overlay)
        visual = classify_line_sublines(effective, domain=domain)
        assert visual.family == family, (number, aux, visual)
        if family == "实线+侧点串":
            assert visual.status == "resolved"
            assert product_semantic(visual) == semantic
        else:
            assert product_semantic(
                visual, host_code="04" if domain == "fault" else None) == semantic
def test_resolver_emits_guarded_visual_evidence_only_when_enabled():
    try:
        from pymapgis.testing import slib_path
        slib = str(slib_path())
    except FileNotFoundError:
        pytest.skip("optional bundled SLIB fixture unavailable")
    from geosciml4china.calibrate.graphics import (
        GraphicConfig, GraphicSemanticResolver)
    resolver = GraphicSemanticResolver.from_config(
        GraphicConfig(slib_dir=slib, visual_semantics=True))
    angular = resolver.contact(17, 0, {}, host_code="04")
    assert angular.status == "resolved"
    assert angular.decisive and angular.semantic == "角度不整合"
    assert angular.guard == "visual_form"
    assert angular.visual_family == "实线+侧点串"
    assert angular.direction == "positive_normal"
    assert angular.visual_status == "resolved"
    assert angular.visual_semantic == "角度不整合表达"
    assert angular.eligibility == "eligible"
    assert resolver.contact(17, 0, {}, host_code="04", y_coef=-2.5).direction == \
        "negative_normal"
    assert resolver.contact(17, 0, {}, host_code="04", y_coef=0).direction == "unknown"

    angular50 = resolver.contact(50, 0, {}, host_code="24")
    assert angular50.status == "resolved"
    assert angular50.decisive and angular50.semantic == "角度不整合"
    assert angular50.guard == "visual_form"
    assert angular50.visual_family == "实线+侧点串"
    assert angular50.direction == "positive_normal"
    assert angular50.eligibility == "eligible"

    parallel = resolver.contact(48, 0, {}, host_code="24")
    assert parallel.decisive and parallel.semantic == "平行不整合"
    thrust = resolver.fault(38, 2, {}, host_code="07")
    assert thrust.decisive and thrust.semantic == "推覆体边界"
    assert thrust.visual_family == "实线+三角齿"
    assert thrust.direction == "positive_normal"
    inferred = resolver.fault(2, 0, {}, host_code="04")
    assert inferred.decisive and inferred.semantic == "推测断层"
    inferred_reverse_host = resolver.fault(2, 0, {}, host_code="05", width=0.5)
    assert inferred_reverse_host.decisive
    assert inferred_reverse_host.semantic == "推测断层"
    assert inferred_reverse_host.visual_level == "二级"
    tick = resolver.fault(18, 0, {}, host_code="31", width=0.3)
    assert tick.visual_family == "实线+垂直短线"
    assert tick.decisive and tick.semantic == "复活断层"
    assert tick.visual_level == "一级"
    assert tick.native_width == 0.3

    # 同一虚线在断层接触/冰雪界线宿主上不得越权改写产品语义。
    cross = resolver.contact(2, 0, {}, host_code="10")
    assert not cross.decisive
    assert cross.status == "not_registered"
    assert cross.visual_status == "resolved"
    assert cross.visual_semantic == "推测/推断表达"
    assert cross.eligibility == "host_ineligible"
    qualified = resolver.contact(2, 0, {}, host_code="16")
    assert qualified.decisive and qualified.semantic == "推测界线"
    assert qualified.eligibility == "eligible"

    solid = resolver.contact(1, 0, {}, host_code="01")
    assert not solid.decisive and solid.status == "ambiguous"
    assert solid.visual_family == "单实线"
    assert solid.visual_semantic == "多义地质界线表达"
    assert set(("整合接触", "侵入接触", "第四系界线")) <= set(solid.candidates)
    assert solid.eligibility == "not_applicable"
    special = resolver.contact(1, 0, {}, host_code="02")
    assert not special.decisive
    assert special.eligibility == "not_applicable"
    generic = {"1|0": {"semantic": "实线"}}
    generic_ok = resolver.contact(1, 0, generic, host_code="01")
    assert not generic_ok.decisive and generic_ok.status == "ambiguous"
    generic_blocked = resolver.contact(1, 0, generic, host_code="02")
    assert not generic_blocked.decisive
    assert generic_blocked.status == "ambiguous"
    assert "整合接触" in generic_blocked.candidates
    assert generic_blocked.eligibility == "not_applicable"
    from geosciml4china.calibrate.graphics import graphic_vote
    assert graphic_vote(generic_blocked, generic_blocked.semantic) == ("实线", "legacy_fallback")

    # 默认配置严格零行为：无注册表即非结果。
    legacy = GraphicSemanticResolver.from_config(GraphicConfig(slib_dir=slib))
    old = legacy.contact(17, 0, {}, host_code="04")
    assert old.status == "not_registered"
    assert not old.decisive
    assert old.visual_status == ""
    assert old.eligibility == ""


def test_visual_family_and_direction_survive_csv_roundtrip(tmp_path):
    import pandas as pd
    from geosciml4china.calibrate.graphics import (
        GraphicEvidence, read_graphic_evidence)
    evidence = GraphicEvidence(
        domain="fault", status="resolved", semantic="推覆体边界",
        source="linestyle_visual_semantics", guard="visual_form",
        visual_family="实线+三角齿", direction="positive_normal",
        visual_status="resolved", visual_semantic="推覆类构造",
        eligibility="eligible")
    path = tmp_path / "evidence.csv"
    pd.DataFrame([{"idx": 7, **evidence.columns()}]).to_csv(path, index=False)
    loaded = read_graphic_evidence(path)[7]
    assert loaded.visual_family == "实线+三角齿"
    assert loaded.direction == "positive_normal"
    assert loaded.visual_status == "resolved"
    assert loaded.visual_semantic == "推覆类构造"
    assert loaded.eligibility == "eligible"
    assert loaded.decisive


def test_graphic_config_visual_flag_preserves_positional_compatibility():
    from geosciml4china.calibrate.graphics import GraphicConfig
    cfg = GraphicConfig(None, {}, {}, {}, {}, "recipe", "sheet", "path")
    assert cfg.fingerprint_recipe == "recipe"
    assert cfg.provenance == "sheet"
    assert cfg.source_path == "path"
    assert cfg.visual_semantics is False


def test_visual_form_guard_enters_codebook_authority_ladder():
    from geosciml4china.calibrate.codebook import semantic_with_graphic
    from geosciml4china.calibrate.graphics import GraphicEvidence
    evidence = GraphicEvidence(
        domain="contact", status="resolved", semantic="角度不整合",
        source="linestyle_visual_semantics", guard="visual_form",
        fingerprint="a" * 64)
    cb = {"codes": {"GZBD": {"04": {
        "semantic": "整合接触", "source": "fitted", "user_semantic": ""}}}}
    assert semantic_with_graphic(cb, "GZBD", "04", evidence) == "角度不整合"
    cb["codes"]["GZBD"]["04"]["source"] = "registry"
    assert semantic_with_graphic(cb, "GZBD", "04", evidence) == "角度不整合"


def test_single_solid_visual_leads_self_support_and_prior_human_ruling():
    from geosciml4china.calibrate.codebook import semantic_with_graphic
    from geosciml4china.calibrate.graphics import GraphicEvidence
    evidence = GraphicEvidence(
        domain="contact", status="ambiguous", semantic="",
        source="linestyle_visual_semantics", guard="",
        visual_family="单实线", visual_status="ambiguous",
        visual_semantic="多义地质界线表达",
        candidates=("整合接触", "侵入接触", "第四系界线", "冰雪区界线",
                    "角度不整合", "平行不整合"),
        eligibility="not_applicable")
    cb = {"codes": {"GZBD": {"01": {
        "semantic": "整合接触", "source": "code_prior", "user_semantic": ""}}}}
    assert semantic_with_graphic(
        cb, "GZBD", "01", evidence, fallback="整合接触") == ""
    assert semantic_with_graphic(
        cb, "GZBD", "01", evidence, fallback="整合接触",
        side_entities_confirmed=True) == "整合接触"
    cb["codes"]["GZBD"]["01"]["user_semantic"] = "角度不整合"
    assert semantic_with_graphic(
        cb, "GZBD", "01", evidence, fallback="整合接触",
        side_entities_confirmed=True) == "整合接触"
    from geosciml4china.calibrate.codebook import decision_with_graphic
    decision = decision_with_graphic(
        cb, "GZBD", "01", evidence, fallback="整合接触",
        side_entities_confirmed=True)
    assert decision.source == "code_prior"
    assert decision.relation == "tension"
    assert decision.review_required  # 早先人工反证只标识，不覆盖视觉与两侧证据


def test_cretaceous_two_part_top_and_undivided_units_in_gap_rule():
    from geosciml4china.calibrate.gzbd import _missing_stage_gap
    assert not _missing_stage_gap([1002, 1100])  # K2顶部→未分E，可含底部
    assert not _missing_stage_gap([1002, 1101])  # K2→E1，连续位置可成立
    assert _missing_stage_gap([1001, 1100])      # K1→E，仍缺K2
    assert _missing_stage_gap([1002, 1102])      # K2→E2，缺E1
    assert _missing_stage_gap([501, 602])        # 既有D1→C2间断不因本修复消失
    assert not _missing_stage_gap([503, 601])    # D3→C1连续位置仍可成立


@pytest.mark.parametrize("semantic", [
    "角度不整合", "平行不整合", "推测界线", "岩相接触", "脉动接触界线",
])
def test_contact_semantics_cannot_bypass_required_linestyle(semantic):
    from geosciml4china.calibrate.visual_semantics import VisualSemantic
    solid = VisualSemantic(
        "contact", "ambiguous", "单实线", "多义地质界线表达", (semantic,))
    contextual = integrate_visual_semantics(solid, self_support_semantic=semantic)
    assert contextual.semantic == ""
    assert contextual.relation == "missing_required_linestyle"
    assert contextual.review_required
    assert semantic in contextual.note  # 原建议保留审计，不是静默删除

    human = integrate_visual_semantics(solid, human_semantic=semantic)
    assert human.semantic == ""
    assert human.relation == "missing_required_linestyle"
    assert human.review_required


@pytest.mark.parametrize("semantic,relation", [
    ("不整合接触（先验建议→04/24）", "unresolved_unconformity_subtype"),
    ("侵入接触（先验建议→11）", "prior_suggestion_not_product"),
])
def test_prior_suggestion_labels_never_become_resolved_products(semantic, relation):
    from geosciml4china.calibrate.visual_semantics import VisualSemantic
    visual = VisualSemantic("contact", "unresolved", "", "")
    decision = integrate_visual_semantics(visual, self_support_semantic=semantic)
    assert decision.semantic == ""
    assert decision.source == "unresolved"
    assert decision.relation == relation
    assert decision.review_required


def test_single_solid_candidates_exclude_style_specific_unconformities():
    solid = classify_line_sublines([sub([
        ("segment", (0.0, 0.0, 1.0, 0.0)),
    ])], domain="contact")
    assert "角度不整合" not in solid.candidates
    assert "平行不整合" not in solid.candidates


def test_fault_contact_requires_confirmed_spatial_overlap():
    from geosciml4china.calibrate.visual_semantics import VisualSemantic
    visual = VisualSemantic("contact", "unresolved", "", "")
    semantic = "断层接触（断裂界线）"
    rejected = integrate_visual_semantics(visual, self_support_semantic=semantic)
    assert rejected.semantic == ""
    assert rejected.relation == "missing_required_fault_overlap"
    assert rejected.review_required

    accepted = integrate_visual_semantics(
        visual, self_support_semantic=semantic, fault_overlap_confirmed=True)
    assert accepted.semantic == semantic
    assert accepted.source == "self_support"
    assert not accepted.review_required


def test_fault_overlap_priority_short_circuits_other_contact_semantics():
    from geosciml4china.calibrate.codebook import decision_with_graphic
    from geosciml4china.calibrate.graphics import GraphicEvidence
    evidence = GraphicEvidence(
        domain="contact", status="resolved", semantic="角度不整合",
        source="linestyle_visual_semantics", guard="visual_form",
        fingerprint="a" * 64, visual_family="实线+侧点串",
        visual_status="resolved", visual_semantic="角度不整合表达")
    cb = {"codes": {"GZBD": {"04": {
        "semantic": "整合接触", "source": "code_prior", "user_semantic": ""}}}}
    decision = decision_with_graphic(
        cb, "GZBD", "04", evidence, fallback="断层接触（断裂界线）",
        fault_overlap_confirmed=True)
    assert decision.semantic == "断层接触（断裂界线）"
    assert decision.source == "self_support"
    assert decision.relation == "fault_overlap_priority"
    assert not decision.review_required
    assert "先验性质核验一致" in decision.note

    contradictory = decision_with_graphic(
        cb, "GZBD", "04", evidence, fallback="整合接触",
        fault_overlap_confirmed=True)
    assert contradictory.semantic == "断层接触（断裂界线）"
    assert contradictory.relation == "tension"
    assert contradictory.review_required
    assert "保留反证" in contradictory.note

    without_overlap = decision_with_graphic(
        cb, "GZBD", "04", evidence, fallback="整合接触",
        fault_overlap_confirmed=False)
    assert without_overlap.semantic == "角度不整合"
    assert without_overlap.relation != "fault_overlap_priority"


@pytest.mark.parametrize("semantic", ["整合接触", "第四系界线"])
def test_single_solid_contact_requires_matching_two_side_entities(semantic):
    solid = classify_line_sublines([sub([
        ("segment", (0.0, 0.0, 1.0, 0.0)),
    ])], domain="contact")
    assert semantic in solid.candidates
    rejected = integrate_visual_semantics(solid, self_support_semantic=semantic)
    assert rejected.semantic == ""
    assert rejected.relation == "missing_required_side_entities"
    assert rejected.review_required

    accepted = integrate_visual_semantics(
        solid, self_support_semantic=semantic, side_entities_confirmed=True)
    assert accepted.semantic == semantic
    assert accepted.source == "self_support"
    assert not accepted.review_required

    prior_only = integrate_visual_semantics(
        solid, prior_semantic=semantic, side_entities_confirmed=True)
    assert prior_only.semantic == ""
    assert prior_only.relation == "missing_required_side_entities"


def test_vector_parse_precedes_prior_verification_for_special_contacts():
    visuals = [
        (classify_line_sublines([sub([
            ("dot", (0.5, 0.15, 0.04, True)),
            ("segment", (0.0, 0.0, 1.0, 0.0)),
        ], symbol=1)], domain="contact"), "角度不整合"),
        (classify_line_sublines([sub([
            ("segment", (0.0, 0.0, 1.0, 0.0)),
            ("segment", (0.1, 0.1, 0.4, 0.1)),
            ("segment", (0.6, 0.1, 0.9, 0.1)),
        ], gap=2)], domain="contact"), "平行不整合"),
        (classify_line_sublines([sub([
            ("segment", (0.0, 0.0, 0.35, 0.0)),
            ("segment", (0.65, 0.0, 1.0, 0.0)),
        ], gap=2)], domain="contact"), "推测界线"),
        (classify_line_sublines([sub([
            ("dot", (0.15, 0.0, 0.03, True)),
            ("dot", (0.55, 0.0, 0.03, True)),
        ])], domain="contact"), "岩相接触"),
        (classify_line_sublines([sub([
            ("dot", (0.1, 0.0, 0.03, True)),
            ("segment", (0.25, 0.0, 0.40, 0.0)),
        ], symbol=1, gap=2)], domain="contact"), "脉动接触界线"),
    ]
    for visual, expected in visuals:
        decision = integrate_visual_semantics(
            visual, self_support_semantic="整合接触", prior_semantic="第四系界线")
        assert decision.semantic == expected
        assert decision.source == "visual_semantics"
        assert decision.relation == "tension"
        assert decision.review_required
