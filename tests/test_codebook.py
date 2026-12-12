# -*- coding: utf-8 -*-
"""codebook 单元测试（2026-10-06 用户裁定：编码-地质语义映射表以 JSON
输出 = codebook；用户可改；转换建立在其上）。

CI 契约：合成件（临时 root + 手写 CSV 映射表/注册表 JSON），不依赖
geosciml4china.semantics——只测合并、权威序、用户编辑跨轮保留与 semantic_of
解析。codebook 模块无模块级 pymapgis 依赖，极简环境可跑。
"""
import json
from pathlib import Path

import pandas as pd
import pytest

from geosciml4china.calibrate.codebook import (CODEBOOK_SCHEMA,
                                               _norm_code,
                                               build_codebook,
                                               codebook_path,
                                               decision_with_graphic,
                                               has_human_ruling,
                                               load_codebook,
                                               semantic_of,
                                               semantic_with_graphic)
from geosciml4china.calibrate.graphics import GraphicEvidence
from geosciml4china.sheets import Sheet, register_sheet


@pytest.fixture()
def cb_root(tmp_path):
    """临时图幅：GZEEB/GZBD/GZELD 三 CSV + GZEEB 注册表。"""
    register_sheet(Sheet(
        key="cbu", code="J43T009999", title="codebook unit",
        root=tmp_path, aux_pairs_csv="", aux_assoc_csv="",
        aux_triplets_csv="", calibration_csv=""))
    pd.DataFrame([
        dict(GZEEB="01", segs=10, semantic="断层泛称", source="MLE无族义(泛称)",
             confidence="", mle_distribution="", final_distribution="",
             evidence_votes="", user_semantic="", user_note=""),
        dict(GZEEB="16", segs=5, semantic="走滑断层", source="签名",
             confidence="", mle_distribution="", final_distribution="",
             evidence_votes="", user_semantic="", user_note=""),
    ]).to_csv(tmp_path / "code_semantics_map_cbu.csv", index=False)
    pd.DataFrame([
        dict(GZBD="01", segs=20, semantic="整合接触", source="MLE精化",
             confidence="", national_label="", contactType_term="",
             label_distribution="", divergent_segs=0,
             user_semantic="", user_note=""),
    ]).to_csv(tmp_path / "boundary_semantics_map_cbu.csv", index=False)
    pd.DataFrame([
        dict(GZELD="103", segs=1, semantic="右行走滑", source="全局先验",
             confidence="", structural_distribution="",
             user_semantic="", user_note=""),
    ]).to_csv(tmp_path / "gzeld_semantics_map_cbu.csv", index=False)
    (tmp_path / "fault_semantics_cbu.json").write_text(json.dumps(
        {"gzeeb_semantics": {"16": {"semantic": "左型走滑断层",
                                     "verdict": "adjudicated"}},
         "gzeld_semantics": {}}, ensure_ascii=False), encoding="utf-8")
    # GZBBGA 标定件（先验拟合族收录源，v1.1）
    pd.DataFrame([
        dict(idx=0, GZBBGA="202001", host_code="N1k", host_layer="sediment",
             host_era="Mz-Cz", sem_type="地层产状", verdict="通过",
             code_sem="地层产状", code_source="registry"),
        dict(idx=1, GZBBGA="999999", host_code="ηγT2", host_layer="intrusive",
             host_era="Mz-Cz", sem_type="面理产状", verdict="标定（拟合提案待裁定）",
             code_sem="面理产状", code_source="fitted"),
        dict(idx=2, GZBBGA="999999", host_code="ηγT2", host_layer="intrusive",
             host_era="Mz-Cz", sem_type="面理产状", verdict="标定（拟合提案待裁定）",
             code_sem="面理产状", code_source="fitted"),
    ]).to_csv(tmp_path / "_attitude_calibration.csv", index=False)
    pd.DataFrame([
        dict(idx=0, GZCE="01", semantic="背斜", profile="overturned",
             verdict="decided"),
    ]).to_csv(tmp_path / "_fold_calibration_cbu.csv", index=False)
    return tmp_path


def test_build_schema_and_merge(cb_root):
    cb = build_codebook("cbu")
    assert cb["codebook"] == CODEBOOK_SCHEMA
    assert cb["sheet"] == "cbu"
    assert codebook_path(cb_root, "cbu").exists()
    # 注册表覆盖 CSV：16 = 左型走滑断层（registry 居最高权威）
    e16 = cb["codes"]["GZEEB"]["16"]
    assert e16["source"] == "registry"
    assert e16["semantic"] == "左型走滑断层"
    # CSV 推导层：01 = 断层泛称
    assert cb["codes"]["GZEEB"]["01"]["semantic"] == "断层泛称"
    # GZELD 全局先验补缺（101 不在 CSV 但在包数据全局先验中）
    assert cb["codes"]["GZELD"]["101"]["semantic"] == "压性"
    assert cb["codes"]["GZELD"]["101"]["source"] == "global_prior"


def test_semantic_of_authority(cb_root):
    cb = build_codebook("cbu")
    assert semantic_of(cb, "GZEEB", "16") == "左型走滑断层"   # registry
    assert semantic_of(cb, "GZEEB", "01") == "断层泛称"      # 校准推导
    assert semantic_of(cb, "GZBD", "01") == "整合接触"
    assert semantic_of(cb, "GZEEB", "99") == ""              # 未注册码
    assert semantic_of(None, "GZEEB", "01") == ""            # codebook 缺席


def test_user_edit_preserved_across_regeneration(cb_root):
    cb = build_codebook("cbu")
    # 用户直接编辑 JSON（codebook 就是 codebook——允许用户修改）
    cb["codes"]["GZEEB"]["01"]["user_semantic"] = "边界断裂"
    cb["codes"]["GZEEB"]["01"]["user_note"] = "人工裁定"
    codebook_path(cb_root, "cbu").write_text(
        json.dumps(cb, ensure_ascii=False, indent=1), encoding="utf-8")
    # 再生成（管线二跑）：用户编辑跨轮保留
    cb2 = build_codebook("cbu")
    assert semantic_of(cb2, "GZEEB", "01") == "边界断裂"
    assert cb2["codes"]["GZEEB"]["01"]["user_note"] == "人工裁定"
    # 注册表条目豁免用户编辑（注册表权威更高）
    assert semantic_of(cb2, "GZEEB", "16") == "左型走滑断层"
    # load_codebook 读取
    assert load_codebook(cb_root, "cbu")["codes"]["GZBD"]["01"]["semantic"] \
        == "整合接触"


def test_attitude_fold_families_in_codebook(cb_root):
    """codebook v1.1：GZBBGA/GZCE 族收录——注册转录 + 拟合提案入册。"""
    cb = build_codebook("cbu")
    g = cb["codes"]["GZBBGA"]
    assert g["202001"]["semantic"] == "地层产状"
    assert g["202001"]["source"] == "code_prior"
    assert g["999999"]["semantic"] == "面理产状"
    assert g["999999"]["source"] == "fitted"
    assert g["999999"]["segs"] == 2
    f = cb["codes"]["GZCE"]
    assert f["01"]["semantic"] == "背斜"
    assert f["01"]["source"] == "code_prior"


def test_code_prior_graphic_and_user_authority(cb_root):
    cb = build_codebook("cbu")
    graphic = GraphicEvidence(domain="attitude", status="resolved",
                              semantic="面理产状", fingerprint="abc")
    assert not has_human_ruling(cb, "GZBBGA", "202001")
    assert semantic_with_graphic(cb, "GZBBGA", "202001", graphic) == "面理产状"
    assert has_human_ruling(cb, "GZEEB", "16")

    cb["codes"]["GZBBGA"]["202001"]["user_semantic"] = "人工产状语义"
    cb["codes"]["GZBBGA"]["202001"]["user_note"] = "专家裁定"
    codebook_path(cb_root, "cbu").write_text(
        json.dumps(cb, ensure_ascii=False, indent=1), encoding="utf-8")
    rebuilt = build_codebook("cbu")
    assert has_human_ruling(rebuilt, "GZBBGA", "202001")
    assert semantic_with_graphic(
        rebuilt, "GZBBGA", "202001", graphic) == "人工产状语义"
    assert rebuilt["codes"]["GZBBGA"]["202001"]["user_note"] == "专家裁定"


def test_chinese_registry_csv_is_retained_but_fault_visual_leads(cb_root):
    """注册表来源和人工核验身份保留；新断层模型中不再覆盖明确视觉。"""
    path = cb_root / "code_semantics_map_cbu.csv"
    df = pd.read_csv(path, dtype=str)
    row = {c: "" for c in df.columns}
    row.update(GZEEB="41", segs="21", semantic="边界断裂", source="注册表")
    pd.concat([df, pd.DataFrame([row])], ignore_index=True).to_csv(path, index=False)
    cb = build_codebook("cbu")
    assert cb["codes"]["GZEEB"]["41"]["source"] == "registry"
    assert has_human_ruling(cb, "GZEEB", "41")
    visual = GraphicEvidence(
        domain="fault", status="resolved", semantic="正断层",
        source="linestyle_visual_semantics", guard="visual_form")
    decision = decision_with_graphic(cb, "GZEEB", "41", visual)
    assert decision.semantic == "正断层"
    assert decision.source == "visual_semantics"
    assert decision.relation == "validated"  # 边界断裂×正断层为已登记相容细化
    assert not decision.review_required


def test_sheet_adjudication_bridge_keeps_statistical_code_semantics_out():
    """接触域统计码义不得覆盖视觉；早先人工user_semantic仅作核验。"""
    cb = {"codes": {"GZBD": {"01": {
        "semantic": "整合接触", "source": "fitted", "user_semantic": ""}}}}
    visual = GraphicEvidence(
        domain="contact", status="resolved", semantic="角度不整合",
        source="linestyle_visual_semantics", guard="visual_form")
    assert semantic_with_graphic(
        cb, "GZBD", "01", fallback="段级裁定",
        resolve_code_semantic=False) == "段级裁定"
    assert semantic_with_graphic(
        cb, "GZBD", "01", visual, fallback="段级裁定",
        resolve_code_semantic=False) == "角度不整合"
    cb["codes"]["GZBD"]["01"]["user_semantic"] = "人工界线语义"
    assert semantic_with_graphic(
        cb, "GZBD", "01", visual, fallback="段级裁定",
        resolve_code_semantic=False) == "角度不整合"


def test_codebook_builder_does_not_consume_its_own_decision_adapter():
    """codebook由上游标定生成，不得通过消费适配器支持自身生成。"""
    import ast
    import inspect
    from geosciml4china.calibrate import codebook as module
    tree = ast.parse(inspect.getsource(module.build_codebook))
    called = {node.func.id for node in ast.walk(tree)
              if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
    assert "decision_with_graphic" not in called
    assert "semantic_with_graphic" not in called


def test_feature_human_ruling_outranks_code_level_registry_and_graphic():
    cb = {"codes": {"GZBBGA": {"202001": {
        "semantic": "地层产状", "source": "registry", "user_semantic": ""}}}}
    visual = GraphicEvidence(
        domain="attitude", status="resolved", semantic="面理产状",
        source="subgraph_library_geometry", fingerprint="abc")
    assert semantic_with_graphic(
        cb, "GZBBGA", "202001", visual, fallback="宿主拟合",
        feature_human_semantic="片麻理产状") == "片麻理产状"


def test_code_normalization_handles_float_and_missing():
    assert _norm_code("202001.0") == "202001"
    assert _norm_code(43.0) == "43"
    assert _norm_code(None) == ""
    assert _norm_code(float("nan")) == ""
    assert _norm_code("None") == ""


def test_unguarded_line_registry_does_not_override_product_semantics(cb_root):
    cb = build_codebook("cbu")
    unguarded = GraphicEvidence(
        domain="fault", status="resolved", semantic="推覆体边界",
        source="linestyle_library_registry")
    guarded = GraphicEvidence(
        domain="fault", status="resolved", semantic="推覆体边界",
        source="linestyle_library_registry", guard="sha256")
    # 无守卫线形不能赋义；注册表也不得回填一个unknown段。
    assert semantic_with_graphic(cb, "GZEEB", "01", unguarded) == ""
    assert semantic_with_graphic(cb, "GZEEB", "01", guarded) == "推覆体边界"


def test_low_frequency_code_prefers_decisive_geometry_over_fitted_prior():
    cb = {"codes": {"GZBBGA": {"209999": {
        "semantic": "宿主拟合", "source": "fitted", "segs": 1,
        "user_semantic": "",
    }}}}
    decisive = GraphicEvidence(
        domain="attitude", status="resolved", semantic="面理产状",
        source="subgraph_library_geometry", fingerprint="abc")
    ambiguous = GraphicEvidence(
        domain="attitude", status="ambiguous", candidates=("片理产状", "片麻理产状"),
        source="subgraph_library_geometry", fingerprint="abc")
    assert semantic_with_graphic(cb, "GZBBGA", "209999", decisive) == "面理产状"
    # 封闭视觉候选之外的拟合先验不得借回退重新进入。
    assert semantic_with_graphic(cb, "GZBBGA", "209999", ambiguous) == ""
    decision = decision_with_graphic(cb, "GZBBGA", "209999", ambiguous)
    assert decision.review_required and decision.relation == "ambiguous_candidates"
    in_set = GraphicEvidence(
        domain="attitude", status="ambiguous", candidates=("宿主拟合", "片理产状"),
        source="subgraph_library_geometry", fingerprint="abc")
    decision = decision_with_graphic(cb, "GZBBGA", "209999", in_set)
    assert decision.semantic == "宿主拟合"
    assert decision.source == "code_prior" and decision.review_required
