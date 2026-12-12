# -*- coding: utf-8 -*-
"""Graphic-library semantic evidence: geometry, failure and authority tests."""
import json
import math
from pathlib import Path
from types import SimpleNamespace

import pytest
from geosciml4china.calibrate.codebook import semantic_with_graphic
from geosciml4china.calibrate.graphics import (
    GraphicConfig,
    GraphicEvidence,
    GraphicSemanticResolver,
    classify_attitude_geometry,
    effective_aux,
    format_status_summary,
    graphic_columns,
    graphic_vote,
    load_graphic_config,
    read_graphic_evidence,
    status_summary,
    structural_form,
)
from geosciml4china.convert.mapping import foliation_row


def _geometry(paths):
    return {"subpaths": [{"points": points, "closed": closed,
                          "circle": None, "arc": None, "template_digit": None}
                         for points, closed in paths],
            "circles": [], "arcs": [], "elements": [], "bbox": None}


def _bedding():
    return _geometry([
        ([[-0.50006, -0.00214], [0.50072, -0.00214]], False),
        ([[0.00033, -0.00214], [0.00033, 0.19802]], False),
    ])


def test_single_strike_and_dip_tick_is_bedding():
    evidence = classify_attitude_geometry(_bedding())
    assert evidence.decisive
    assert evidence.semantic == "地层产状"
    assert evidence.form == "strike_dip"


def test_attitude_geometry_is_rotation_and_translation_invariant():
    angle = math.radians(37.0)
    ca, sa = math.cos(angle), math.sin(angle)
    paths = []
    for subpath in _bedding()["subpaths"]:
        points, closed = subpath["points"], subpath["closed"]
        transformed = [[3.0 + x * ca - y * sa, -2.0 + x * sa + y * ca]
                       for x, y in points]
        paths.append((transformed, closed))
    evidence = classify_attitude_geometry(_geometry(paths))
    assert evidence.decisive and evidence.semantic == "地层产状"


def test_double_strike_tick_is_schistosity_by_user_adjudication():
    evidence = classify_attitude_geometry(_geometry([
        ([[-0.50006, -0.05218], [0.50072, -0.05218]], False),
        ([[-0.50006, 0.0479], [0.50072, 0.0479]], False),
        ([[0.00033, 0.0479], [0.00033, 0.24805]], False),
    ]))
    assert evidence.decisive
    assert evidence.status == "resolved"
    assert evidence.semantic == "片理产状"
    assert evidence.form == "double_strike_dip"


def test_strike_and_attached_triangle_is_foliation():
    evidence = classify_attitude_geometry(_geometry([
        ([[-0.09998, 0.00075], [0.00002, 0.20075],
          [0.10001, 0.00075], [-0.09998, 0.00075]], True),
        ([[-0.49996, 0.00075], [0.5, 0.00075]], False),
    ]))
    assert evidence.decisive
    assert evidence.semantic == "面理产状"
    assert evidence.form == "strike_triangle"


def test_overturned_hook_and_arrow_are_direct_evidence():
    hook = [[-0.1, 0.0]] + [
        [-0.1 + 0.2 * i / 18.0, -0.2 * math.sin(math.pi * i / 18.0)]
        for i in range(1, 18)
    ] + [[0.1, 0.0], [0.1, 0.3]]
    evidence = classify_attitude_geometry(_geometry([
        ([[-0.5, 0.0], [0.5, 0.0]], False),
        (hook, False),
        ([[0.06151, 0.22334], [0.09978, 0.30017],
          [0.10006, 0.30017], [0.13833, 0.22334]], False),
    ]))
    assert evidence.decisive
    assert evidence.semantic == "倒转层理"
    assert foliation_row(evidence.semantic)["polarity"] == "overturned"


def test_tick_beyond_strike_segment_is_not_bedding():
    evidence = classify_attitude_geometry(_geometry([
        ([[-0.5, 0.0], [0.5, 0.0]], False),
        ([[1.0, 0.0], [1.0, 0.2]], False),
    ]))
    assert not evidence.decisive


def test_parallel_double_lines_are_not_misread_as_bedding():
    evidence = classify_attitude_geometry(_geometry([
        ([[-0.2505, -0.5002], [-0.2505, 0.5003]], False),
        ([[0.2498, -0.5002], [0.2498, 0.5003]], False),
    ]))
    assert not evidence.decisive
    assert evidence.status == "unresolved"


def test_collinear_split_strike_is_merged_before_classification():
    evidence = classify_attitude_geometry(_geometry([
        ([[-0.5, 0.0], [0.0, 0.0]], False),
        ([[0.0, 0.0], [0.5, 0.0]], False),
        ([[0.0, 0.0], [0.0, 0.2]], False),
    ]))
    assert evidence.decisive
    assert evidence.semantic == "地层产状"
    assert evidence.form == "strike_dip"


def test_missing_library_is_explicit_non_result():
    evidence = GraphicSemanticResolver().attitude(1245)
    assert evidence.status == "unavailable"
    assert not evidence.decisive
    assert graphic_columns(evidence)["graphic_ref"] == "Subgraph.lib:1245"


class _FakeSubline:
    period_mm = 1.0
    is_solid = True
    width = 0.1
    is_coord_list = False
    inline_pattern = None
    unit_kinds = {"symbol": 0, "aux": 0, "gap": 0}

    def parameter_geometry(self):
        return [("segment", (0.0, 0.0, 1.0, 0.0))]

    def payload_geometry(self):
        return self.parameter_geometry()


class _FakeStyle:
    adjudicated = None

    def __init__(self, no):
        self.no = no
        self.sublines = [_FakeSubline()]


class _FakeLinesty:
    def decode(self, no):
        return _FakeStyle(no) if no == 38 else None


def test_linestyle_semantics_require_real_decode_and_support_aux():
    resolver = GraphicSemanticResolver(linesty=_FakeLinesty())
    evidence = resolver.fault(38, 2, {"38|2": {"semantic": "推覆体边界"}})
    assert evidence.decisive
    assert evidence.semantic == "推覆体边界"
    assert evidence.ref == "LINESTY.lib:38|2"
    assert len(evidence.fingerprint) == 64
    assert evidence.source == "linestyle_library_registry"


def test_linestyle_legacy_registry_is_marked_but_decoded():
    resolver = GraphicSemanticResolver(linesty=_FakeLinesty())
    evidence = resolver.contact(38, 0, {"38": "断层接触"})
    assert evidence.decisive
    assert evidence.source == "linestyle_library_registry_legacy"


def test_linestyle_fingerprint_mismatch_is_not_decisive():
    resolver = GraphicSemanticResolver(linesty=_FakeLinesty())
    evidence = resolver.fault(38, 0, {
        "38|0": {"semantic": "推覆体边界", "fingerprint": "wrong"}
    })
    assert evidence.status == "signature_mismatch"
    assert not evidence.decisive


def test_linestyle_nan_aux_is_zero_and_cache_is_registry_specific():
    resolver = GraphicSemanticResolver(linesty=_FakeLinesty())
    first = resolver.fault(38, float("nan"), {"38|0": "推覆体边界"})
    second = resolver.fault(38, 0, {"38|0": "断层泛称"})
    assert first.decisive and first.semantic == "推覆体边界"
    assert second.decisive and second.semantic == "断层泛称"


def test_linestyle_decode_failure_does_not_fall_back_to_native_vote():
    resolver = GraphicSemanticResolver(linesty=_FakeLinesty())
    evidence = resolver.fault(2, 0, {"2": "推测断层"})
    assert evidence.status == "decode_failed"
    assert not evidence.decisive


def test_codebook_human_ruling_outranks_graphic_but_fit_does_not():
    cb = {"codes": {"GZBBGA": {
        "202101": {"semantic": "宿主拟合", "source": "fitted", "user_semantic": ""},
        "202102": {"semantic": "注册语义", "source": "registry", "user_semantic": ""},
        "202103": {"semantic": "拟合语义", "source": "fitted",
                   "user_semantic": "人工语义"},
    }}}
    graphic = GraphicEvidence(domain="attitude", status="resolved",
                              semantic="地层产状")
    assert semantic_with_graphic(cb, "GZBBGA", "202101", graphic) == "地层产状"
    assert semantic_with_graphic(cb, "GZBBGA", "202102", graphic) == "注册语义"
    assert semantic_with_graphic(cb, "GZBBGA", "202103", graphic) == "人工语义"
    ambiguous = GraphicEvidence(domain="attitude", status="ambiguous",
                                candidates=("片理产状", "片麻理产状"))
    # 候选集外的拟合语义不得绕过视觉歧义闭包。
    assert semantic_with_graphic(cb, "GZBBGA", "202101", ambiguous) == ""


def test_graphic_evidence_csv_roundtrip(tmp_path):
    path = tmp_path / "calibration.csv"
    evidence = GraphicEvidence(
        domain="attitude", status="resolved", semantic="地层产状",
        form="strike_dip", source="subgraph_geometry", ref="Subgraph.lib:1245",
        fingerprint="abc", detail="单走向线+短刺")
    import pandas as pd
    pd.DataFrame([{"idx": 7, **evidence.columns()}]).to_csv(path, index=False)
    loaded = read_graphic_evidence(path)
    assert loaded[7].decisive
    assert loaded[7].semantic == "地层产状"
    assert loaded[7].fingerprint == "abc"


# ---- 2026-11-16 图形核重整回归（合成桩，无图幅数据依赖） ----


def test_aux_flag_zeroes_phantom_aux():
    """AUXFLAG-1：aux_flag!=0 的幻影 aux 归零后再查注册表/解码。"""
    resolver = GraphicSemanticResolver(linesty=_FakeLinesty())
    evidence = resolver.fault(38, 2, {"38|0": {"semantic": "推覆体边界"}},
                              aux_flag=1)
    assert evidence.decisive
    assert evidence.semantic == "推覆体边界"
    assert evidence.ref == "LINESTY.lib:38|0"
    assert "归零" in evidence.detail
    kept = GraphicSemanticResolver(linesty=_FakeLinesty())
    ev2 = kept.fault(38, 2, {"38|2": {"semantic": "推覆体边界"}}, aux_flag=0)
    assert ev2.decisive and ev2.ref == "LINESTY.lib:38|2"
    assert "归零" not in ev2.detail
    # aux_flag 缺席（陈旧 L0）：原生值消费且 detail 如实标注
    legacy = GraphicSemanticResolver(linesty=_FakeLinesty())
    ev3 = legacy.fault(38, 2, {"38|2": {"semantic": "推覆体边界"}})
    assert ev3.decisive and "aux_flag 列缺席" in ev3.detail


class _VariantSubline:
    period_mm = 1.0
    is_solid = False
    width = 0.0
    is_coord_list = False
    inline_pattern = None
    unit_kinds = {"symbol": 0, "aux": 0, "gap": 0}

    def __init__(self, x):
        self._x = float(x)

    def parameter_geometry(self):
        return [("segment", (0.0, 0.0, self._x, 0.0))]

    def payload_geometry(self):
        return self.parameter_geometry()


class _VariantStyle:
    adjudicated = None
    truncated = False

    def __init__(self, no, n=3):
        self.no = no
        self.sublines = [_VariantSubline(i + 1) for i in range(n)]


class _VariantLinesty:
    def decode(self, no):
        return _VariantStyle(no) if no == 38 else None


def test_variant_fingerprints_distinguish_aux_variants():
    """VARIANT-4：同记录不同 aux 变体的指纹/形态描述实际库内结构变体。"""
    resolver = GraphicSemanticResolver(linesty=_VariantLinesty())
    ev1 = resolver.fault(38, 1, {"38|1": {"semantic": "推覆体边界"}})
    ev2 = resolver.fault(38, 2, {"38|2": {"semantic": "推覆体边界"}})
    assert ev1.decisive and ev2.decisive
    assert ev1.variant == "variant:1" and ev2.variant == "variant:2"
    assert ev1.fingerprint != ev2.fingerprint
    # 注册 variant:1 的 sha256 只核验 (38,1)——(38,2) 不得冒充
    registry = {"38|1": {"semantic": "推覆体边界", "sha256": ev1.fingerprint},
                "38|2": {"semantic": "推覆体边界", "sha256": ev1.fingerprint}}
    guarded = GraphicSemanticResolver(linesty=_VariantLinesty())
    ok = guarded.fault(38, 1, registry)
    bad = guarded.fault(38, 2, registry)
    assert ok.status == "resolved"
    assert ok.guard == "sha256"
    assert bad.status == "signature_mismatch" and not bad.decisive
    assert bad.guard == ""


def test_variant_zero_fallback_and_native_rhythm_rules():
    resolver = GraphicSemanticResolver(linesty=_VariantLinesty())
    registry = {"38|0": {"semantic": "推覆体边界"},
                "38|9": {"semantic": "推覆体边界"}}
    zero = resolver.fault(38, 0, registry)
    fallback = resolver.fault(38, 9, registry)
    assert zero.variant == "variant:0"
    assert fallback.variant == "fallback:0"

    class FamilyLib(_VariantLinesty):
        def decode(self, no):
            return _VariantStyle(no) if no == 2 else super().decode(no)

    native = GraphicSemanticResolver(linesty=FamilyLib()).fault(
        2, 1, {"2|1": {"semantic": "推测断层"}})
    assert native.variant == "native_rhythm"


def test_equivalent_phantom_aux_variants_do_not_duplicate_events():
    resolver = GraphicSemanticResolver(linesty=_VariantLinesty())
    registry = {"38|0": {"semantic": "推覆体边界", "sha256": "wrong"}}
    resolver.fault(38, 2, registry, aux_flag=1)
    resolver.fault(38, 5, registry, aux_flag=1)
    assert len(resolver.events) == 1


def test_fingerprint_recipe_mismatch_is_zero_vote():
    registry = {"38|1": {"semantic": "推覆体边界"}}
    cfg = GraphicConfig(fingerprint_recipe="obsolete-recipe")
    resolver = GraphicSemanticResolver(linesty=_VariantLinesty(), config=cfg)
    evidence = resolver.fault(38, 1, registry)
    assert evidence.status == "recipe_mismatch"
    assert not evidence.decisive
    assert graphic_vote(evidence, "推覆体边界") == ("", "")
    assert any(e.get("status") == "recipe_mismatch" for e in resolver.events)


class _TruncatedLinesty:
    def decode(self, no):
        style = _VariantStyle(no)
        style.truncated = True
        return style if no == 5 else None


def test_truncated_record_is_decode_failed():
    """TRUNC-6：子线指针表截断=显性 decode_failed，不投票、记事件。"""
    resolver = GraphicSemanticResolver(linesty=_TruncatedLinesty())
    evidence = resolver.fault(5, 0, {"5|0": {"semantic": "推测断层"}})
    assert evidence.status == "decode_failed"
    assert not evidence.decisive
    assert "截断" in evidence.detail
    assert any(e.get("status") == "decode_failed" for e in resolver.events)


def test_configured_but_broken_library_is_unavailable(tmp_path):
    """AVAIL-2/F3：configured≠available——配置在场但库装载失败。"""
    resolver = GraphicSemanticResolver(slib_dir=tmp_path)
    assert resolver.linesty_configured
    assert not resolver.linesty_available
    assert resolver.subgraph_configured
    assert not resolver.subgraph_available
    evidence = resolver.contact(38, 0, {"38|0": {"semantic": "断层接触"}})
    assert evidence.status == "unavailable"
    assert not evidence.decisive
    # 证据对象仍在场（域/引用可诊断），bare 语义随证据携带
    assert evidence.semantic == "断层接触"


def test_graphic_vote_tier_matrix():
    """票档矩阵：decoded/legacy/legacy_fallback/mismatch 零票。"""
    decisive = GraphicEvidence(domain="fault", status="resolved", semantic="正断层")
    assert graphic_vote(decisive, "逆断层") == ("正断层", "decoded")
    mismatch = GraphicEvidence(domain="fault", status="signature_mismatch",
                               semantic="正断层")
    assert graphic_vote(mismatch, "逆断层") == ("", "")
    mismatch2 = GraphicEvidence(domain="fault", status="form_mismatch",
                                semantic="正断层")
    assert graphic_vote(mismatch2, "逆断层") == ("", "")
    failed = GraphicEvidence(domain="fault", status="decode_failed",
                             semantic="正断层")
    assert graphic_vote(failed, "正断层") == ("正断层", "legacy_fallback")
    unavailable = GraphicEvidence(domain="fault", status="unavailable",
                                  semantic="正断层")
    assert graphic_vote(unavailable, "") == ("", "")
    assert graphic_vote(None, "推测断层") == ("推测断层", "legacy")
    assert graphic_vote(None, "") == ("", "")
    not_registered = GraphicEvidence(domain="fault", status="not_registered")
    assert graphic_vote(not_registered, "断层") == ("断层", "legacy_fallback")


class _FakeSubpath:

    def __init__(self, points, closed=False):
        self.points = points
        self.closed = closed
        self.circle = None
        self.arc = None
        self.template_digit = None


class _FakeSymbol:

    def __init__(self, subpaths):
        self.type = 19644
        self.subpaths = subpaths
        self.elements = []


class _FakeSubgraph:

    def __init__(self, symbols):
        self._symbols = symbols

    def decode(self, no):
        return self._symbols.get(no)


def _bedding_symbol():
    return _FakeSymbol([
        _FakeSubpath([(-0.5, 0.0), (0.5, 0.0)]),
        _FakeSubpath([(0.0, 0.0), (0.0, 0.2)]),
    ])


def test_point_type_gates_symbol_zero_and_text_points():
    """SYMBOL0-10：point_type==1 时符号 #0 是真实可解码符号；文本点不判。"""
    resolver = GraphicSemanticResolver(subgraph=_FakeSubgraph({0: _bedding_symbol()}))
    evidence = resolver.attitude(0, point_type=1)
    assert evidence.status == "resolved"
    assert evidence.semantic == "地层产状"
    text = resolver.attitude(5, point_type=2)
    assert text.status == "not_symbol"
    # point_type 缺席 → 旧 symbol_no<=0 启发式（标注推断依据）
    legacy = resolver.attitude(0)
    assert legacy.status == "not_symbol"
    assert "point_type 缺席" in legacy.detail


def test_graphic_evidence_csv_roundtrip_variant_and_lib_id(tmp_path):
    """新列 graphic_variant/graphic_lib_id 往返；旧 CSV 缺席列回读空串。"""
    import pandas as pd
    path = tmp_path / "calibration.csv"
    evidence = GraphicEvidence(
        domain="contact", status="resolved", semantic="断层接触", form="实线",
        source="linestyle_library_registry", ref="LINESTY.lib:38|2",
        fingerprint="def", detail="变体证据", variant="variant:2",
        guard="sha256+form", lib_id="0123456789ab")
    pd.DataFrame([{"idx": 3, **evidence.columns()}]).to_csv(path, index=False)
    loaded = read_graphic_evidence(path)
    assert loaded[3].variant == "variant:2"
    assert loaded[3].guard == "sha256+form"
    assert loaded[3].lib_id == "0123456789ab"
    pd.DataFrame([{"idx": 4, "graphic_status": "resolved",
                   "graphic_semantic": "断层接触"}]).to_csv(path, index=False)
    legacy = read_graphic_evidence(path)
    assert legacy[4].variant == "" and legacy[4].lib_id == ""


def test_load_graphic_config_unified_schema(tmp_path):
    """统一 graphic_semantics_<key>.json：slib+摘要+三族语义+标签归一。"""
    sheet = SimpleNamespace(root=tmp_path, key="testsheet")
    (tmp_path / "data").mkdir()
    (tmp_path / "SLIB").mkdir()
    doc = {"slib": "SLIB", "slib_sha256": {"LINESTY.lib": "abc"},
           "fingerprint_recipe": "linesty-feature-v1",
           "linetype_semantics": {"16|0": {"semantic": "推测地质界线"}},
           "fault_linetype_semantics": {"2|0": "推测断层"},
           "symbol_semantics": {"1245": {"semantic": "层理产状"}}}
    (tmp_path / "data" / "graphic_semantics_testsheet.json").write_text(
        json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    cfg = load_graphic_config(sheet)
    assert cfg.provenance == "sheet"
    assert Path(cfg.slib_dir) == tmp_path / "SLIB"
    assert cfg.slib_sha256["LINESTY.lib"] == "abc"
    assert cfg.linetype_semantics["16|0"]["semantic"] == "推测地质界线"
    # 标签归一：层理产状→地层产状，note 留痕
    assert cfg.symbol_semantics["1245"]["semantic"] == "地层产状"
    assert "归一" in cfg.symbol_semantics["1245"]["note"]


def test_load_graphic_config_alias_falls_back_to_sheet_code(tmp_path):
    """kurgan alias must not silently skip graphic_semantics_J43C001002.json."""
    sheet = SimpleNamespace(root=tmp_path, key="kurgan", code="J43C001002")
    (tmp_path / "data").mkdir()
    (tmp_path / "SLIB").mkdir()
    doc = {"slib": "SLIB", "visual_semantics": True,
           "fingerprint_recipe": "linesty-feature-v1",
           "linetype_semantics": {"17|0": {"semantic": "角度不整合"}}}
    (tmp_path / "data" / "graphic_semantics_J43C001002.json").write_text(
        json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    cfg = load_graphic_config(sheet)
    assert cfg.visual_semantics is True
    assert cfg.source_path.endswith("graphic_semantics_J43C001002.json")
    assert cfg.linetype_semantics["17|0"]["semantic"] == "角度不整合"
    assert Path(cfg.slib_dir) == tmp_path / "SLIB"


def test_load_graphic_config_legacy_bridge_and_isdir(tmp_path):
    """legacy line_style_semantics 桥接；不存在的 slib 目录不计入配置。"""
    sheet = SimpleNamespace(root=tmp_path, key="legacysheet")
    (tmp_path / "data").mkdir()
    doc = {"slib": "SLIB", "linetype_semantics": {"38": "断层接触"},
           "fault_linetype_semantics": {"2": "推测断层"}}
    (tmp_path / "data" / "line_style_semantics_legacysheet.json").write_text(
        json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    cfg = load_graphic_config(sheet)
    assert cfg.provenance == "legacy_sheet"
    assert cfg.slib_dir is None  # SLIB 目录不存在——is_dir 门
    assert cfg.linetype_semantics["38"] == "断层接触"
    assert cfg.fault_linetype_semantics["2"] == "推测断层"


def test_legacy_stale_slib_path_uses_env_without_losing_registry(tmp_path, monkeypatch):
    """复制的旧注册表路径失效时，库路径回退不得清空本幅语义注册项。"""
    sheet = SimpleNamespace(root=tmp_path, key="copiedsheet")
    (tmp_path / "data").mkdir()
    fallback = tmp_path / "fallback-slib"
    fallback.mkdir()
    monkeypatch.setenv("G4C_SLIB", str(fallback))
    doc = {"lib": r"D:\missing\新疆115\shared\SLIB\Subgraph.lib",
           "linetype_semantics": {"17": "角度不整合"}}
    (tmp_path / "data" / "line_style_semantics_copiedsheet.json").write_text(
        json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    cfg = load_graphic_config(sheet)
    assert cfg.provenance == "legacy_sheet+env"
    assert Path(cfg.slib_dir) == fallback
    assert cfg.linetype_semantics["17"] == "角度不整合"


def test_global_adjudicated_requires_opt_in(tmp_path):
    """全局 adjudicated_standard 注册表默认不激活，仅显式 opt-in 并入。"""
    sheet = SimpleNamespace(root=tmp_path, key="gsheet")
    (tmp_path / "data").mkdir()
    doc = {"adjudicated_standard": {"1|0": {"semantic": "单实线·通用表达线形"}}}
    (tmp_path / "data" / "boundary_linetype_semantics.json").write_text(
        json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    cfg = load_graphic_config(sheet)
    assert dict(cfg.linetype_semantics) == {}
    cfg_opt = load_graphic_config(sheet, include_global_adjudicated=True)
    assert cfg_opt.linetype_semantics["1|0"]["semantic"] == "单实线·通用表达线形"


def _slib_or_skip():
    try:
        from pymapgis.testing import slib_path
        return slib_path()
    except Exception:
        pytest.skip("bundled SLIB fixture unavailable")


def test_slib_identity_pin_mismatch_disables_library():
    """LIBID-7 扩展：整库摘要钉不符→库禁用、逐段 signature_mismatch、事件登记。"""
    slib = _slib_or_skip()
    cfg = GraphicConfig(
        slib_dir=str(slib), slib_sha256={"linesty.lib": "0" * 64},
        linetype_semantics={"38|0": {"semantic": "推覆体边界"}},
        provenance="sheet")
    resolver = GraphicSemanticResolver.from_config(cfg)
    assert not resolver.linesty_available
    evidence = resolver.contact(38, 0, cfg.linetype_semantics)
    assert evidence.status == "signature_mismatch"
    assert not evidence.decisive
    assert any(e.get("rule") == "图形库身份不符" for e in resolver.events)


def test_slib_identity_pin_match_keeps_library():
    """正确整库摘要钉通过核验；lib_id 前 12 位随证据出站。"""
    import hashlib
    slib = _slib_or_skip()
    digest = hashlib.sha256((slib / "LINESTY.lib").read_bytes()).hexdigest()
    cfg = GraphicConfig(
        slib_dir=str(slib), slib_sha256={"LINESTY.lib": digest},
        linetype_semantics={"38|0": {"semantic": "推覆体边界"}},
        provenance="sheet")
    resolver = GraphicSemanticResolver.from_config(cfg)
    assert resolver.linesty_available
    evidence = resolver.contact(38, 0, cfg.linetype_semantics)
    assert evidence.status == "resolved" and evidence.decisive
    assert evidence.lib_id == digest[:12]
    assert evidence.variant


def test_structural_form_vocabulary_is_stable():
    """FORM-8：结构形态词表冻结，不随裁定表在场与否漂移。"""
    label, evidence_text = structural_form([_FakeSubline()])
    assert label == "实线"
    assert "结构形态" in evidence_text
    assert label in {"坐标列花样（填充多边形族）", "虚线族（沿线节奏+笔）", "实线",
                     "点线族（无可见 24B 实线分量）", "线+点复合",
                     "复合花样（形态待裁定）"}


def test_status_summary_and_format_counts_resolved():
    """状态汇总按 resolved/decode_failed/… 分列，不再按尝试数计数。"""
    mapping = {
        0: GraphicEvidence(domain="contact", status="resolved", semantic="断层接触"),
        1: GraphicEvidence(domain="contact", status="decode_failed"),
        2: GraphicEvidence(domain="contact", status="unavailable"),
        3: GraphicEvidence(domain="contact", status="signature_mismatch"),
        4: None,
    }
    summary = status_summary(mapping)
    assert summary == {"resolved": 1, "decode_failed": 1, "unavailable": 1,
                       "signature_mismatch": 1}
    text = format_status_summary(summary)
    assert "resolved 1" in text and "mismatch 1" in text
    assert format_status_summary({}) == "无图形证据记录"


def test_effective_aux_rule():
    """aux_flag 规则单源：flag!=0 归零；None=陈旧 L0 按原生值消费。"""
    assert effective_aux(11, 1) == 0
    assert effective_aux(11, 0) == 11
    assert effective_aux(11, None) == 11
    assert effective_aux(float("nan"), 1) == 0
