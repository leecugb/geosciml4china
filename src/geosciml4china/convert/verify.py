# ruff: noqa: E501
"""Verify GeoSciML outputs: XSD validation + business assertions + reconciliation.

CLI: g4c verify --sheet kurgan [--gml path] [--lite-dir path] [--report path]
Exit code 1 on any FAIL assertion.（驱动移植自 verify_geosciml_output.py，2026-09-28 入包）
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import List, Optional, Tuple
from urllib.parse import unquote

from lxml import etree
import numpy as np
import pandas as pd

from ..sheets import list_sheets
# pymapgis 完整地质栈导入懒化（2026-10-04 CI 泛化：PyPI mapgis2shp 仅含
# 极简读取器——semantics 子包未发布；导入移入 main()，模块 import 安全）
from . import config, mapping, model, sources, validate
from . import ids as semantic_ids
from . import units as unit_mod

GSMLB = "{http://www.opengis.net/gsml/4.1/GeoSciML-Basic}"
GSMLE = "{http://www.opengis.net/gsml/4.1/GeoSciML-Extension}"
GML = "{http://www.opengis.net/gml/3.2}"
XLINK = "{http://www.w3.org/1999/xlink}"

# 双幅期望画像（2026-09-27 英吉沙接入实测核定）
class _NoPortrait:
    """首接无画像占位（2026-10-09 新疆115 泛化）：缺失键访问返回自身——
    一切比较恒 False（记 FAIL 供 --accept-portrait 画像回填），f-string 显
    ∅，算术/迭代/下标不崩。仅用于包级 EXPECT 与画像文件双缺的首跑。"""
    def __eq__(self, o): return False
    def __ne__(self, o): return True
    def __getitem__(self, k): return self
    def __iter__(self): return iter(())
    def __sub__(self, o): return self
    __rsub__ = __sub__
    def __abs__(self): return float("inf")
    def __bool__(self): return False
    def __repr__(self): return "∅"


_NO_PORTRAIT = _NoPortrait()


def _a23_confirmed_matches(conflict_status, expected_confirmed: int) -> bool:
    """Confirmed rows must equal independent rulings; other rows may stay pending."""
    actual = sum(status == "confirmed_cartographic_contradiction"
                 for status in conflict_status.values())
    return actual == int(expected_confirmed)


EXPECT = {
    # 库尔干幅副本（全管线测试幅，2026-10-02）——画像=库尔干镜像
    # 2026-11-19 严格重叠裁定：14 条原 02 码段仅 100m 近邻、无严格共享线，
    # 不得路由断层域，恢复第四系 Contact；Contact=1316，member=4733。
    # 仅更新确定性结构计数；A25 地质未决项保持原画像。
    # 2026-11-20 A23：旧7条含4条实体过度广播；复活相容消解2条；其余
    # F018/96、F067/143、F048/258 经用户核实为真实编图矛盾，画像更新为3。
    # 2026-11-20 A22 专家裁定：F006/b1712、F079/b1826、F096/b1765 三组
    # 均为当前双 a 的 a-b-a 逆；三段谱系与计数闭合，画像更新为54/0。
    "jws": dict(
        units=57, poly_mfs=713, contacts=1316, contact_nil=0, sds=310,
        sds_nil_faulttype=0, planes=93, polarity=2, folds=4, fold_nil=0,
        members=4733, compositions=12, six_mode=(54, 5, 0, 0, 29, 5),
        regional_norms=("ChA", "ChSt", "Pt1K"),
        banners=3, dv_blocks=97,  # 2026-10-02 实测：Qp1X 箭头归一修复后
        # 活动候选队列 8→1（F038/F070/F093/F032/F004/F001/F067 消解）
        ms_dist={"reverse": 54, "normal": 5, "no_movement_sense": 34,
                 "dextral": 1, "sinistral": 3},
        hwd=93, relations=153, measure_points=93, char_dist_b=277.0,  # 全链基线 160→153（区域单元年代不可判 7 对，2026-10-02 裁定）
        lite_counts={"geologic_unit_view": 713, "contact_view": 1316,
                     "shear_displacement_structure_view": 310,
                     "site_observation_view": 305,
                     "fault_attitude_point_view": 93,
                     "fossil_specimen_view": 48},
        fossil_violations=1,
    ),
    "kurgan": dict(
        units=57, poly_mfs=713, contacts=1316, contact_nil=0, sds=310,
        sds_nil_faulttype=0, planes=93, polarity=2, folds=4, fold_nil=0,
        members=4733, compositions=12, six_mode=(54, 5, 0, 0, 29, 5),
        regional_norms=("ChA", "ChSt", "Pt1K"),
        banners=3, dv_blocks=97,
        ms_dist={"reverse": 54, "normal": 5, "no_movement_sense": 34,
                 "dextral": 1, "sinistral": 3},
        hwd=93, relations=160, measure_points=93, char_dist_b=277.0,
        lite_counts={"geologic_unit_view": 713, "contact_view": 1316,
                     "shear_displacement_structure_view": 310,
                     "site_observation_view": 305,
                     "fault_attitude_point_view": 93,
                     "fossil_specimen_view": 48},
        fossil_violations=1,
    ),
    # jwss（英吉沙幅副本独立项目，2026-10-02 泛化测试）：画像=英吉沙镜像
    # 初始猜测——独立跑测后按实测回填
    # jwss（英吉沙幅副本独立项目，2026-10-02 泛化测试）：零数据件复制的
    # 裸接入基线——派生映射 pending 接触 405、gzeeb 兜底决定（nil 6）、
    # 自身登记册 27 对、关系 163（均实测）
    # jwss（英吉沙幅副本独立项目，2026-10-02 泛化测试）：码义对齐裁定后
    # 基线——全新裸项目（2026-10-03 首跑实测画像；库尔干幅副本 J43C001002，
    # 无注册表无裁定——未注册码 MLE 提案 pending 通道验证）
    "jwsss": dict(
        units=57, poly_mfs=713, contacts=1318, contact_nil=80, sds=310,
        # 2026-10-04 实测：contactType 语义驱动后 nil 278→80
        # （整合接触→conformable 等段级终态语义→CGI 词；余侵入接触
        # 78+推测界线 1+复合标签 1 待词表裁定）
        sds_nil_faulttype=0, planes=94, polarity=2, folds=4, fold_nil=0,
        members=4738, compositions=12, six_mode=(51, 5, 3, 0, 30, 5),
        orphan_tolerance=True, fossil_violations=1,
        banners=22,  # 2026-10-04 实测：无族义即无冲突后（全继承 18+
                      # 真实 3+码义未注册 5 基线——归一通道撤销）
        dv_blocks=98,
        ms_dist={"no_movement_sense": 35, "reverse": 54, "normal": 5,
                 "sinistral": 3, "dextral": 1},
        hwd=94, relations=113, measure_points=94, char_dist_b=277.7,
        lite_counts={"geologic_unit_view": 713, "contact_view": 1318,
                     "shear_displacement_structure_view": 310,
                     "site_observation_view": 305,
                     "fault_attitude_point_view": 94,
                     "fossil_specimen_view": 48},
    ),
    # 基线——图幅注册表仅 {02: 推测断层}，未注册码 MLE 提案待裁定
    "jwss": dict(
        units=95, poly_mfs=808, contacts=1199, contact_nil=192, sds=289,
        # 2026-10-04 实测：contactType 语义驱动后 nil 405→192
        # （jwss 24 案对齐——段级整合接触⇄CGI conformable；余侵入
        # 接触 186 等未覆盖标签待词表裁定）
        sds_nil_faulttype=0, planes=134, polarity=0, folds=7, fold_nil=0,
        members=4357, compositions=0, six_mode=(46, 22, 11, 7, 47, 1),
        orphan_tolerance=True,
        banners=7,  # 2026-10-04 实测：类别编码值最高优先级裁定（全继承
                    # 含泛称，一般断层兼容一切）——8 条 01 码 dip-gate 被
                    # 兼容吸收，余 4 真实张力+3 全继承登记（F026 单条去重）
        dv_blocks=137,
        ms_dist={"reverse": 57, "normal": 29, "no_movement_sense": 48,
                 "sinistral": 3},
        hwd=134, relations=163, measure_points=134, char_dist_b=297.0,
        lite_counts={"geologic_unit_view": 808, "contact_view": 1199,
                     "shear_displacement_structure_view": 289,
                     "site_observation_view": 165,
                     "fault_attitude_point_view": 134,
                     "fossil_specimen_view": 40},
    ),
    "yingjisha": dict(
        units=95, poly_mfs=808, contacts=1199, contact_nil=0, sds=289,
        sds_nil_faulttype=51, planes=134, polarity=0, folds=7, fold_nil=0,
        members=4357, compositions=0, six_mode=(46, 22, 11, 7, 47, 1),
        orphan_tolerance=True,  # 色库 95 > 图面引用（泛化审计 2026-10-02 画像化）
        banners=7, dv_blocks=137,  # 2026-10-02 语义 id 迁移实测
        # auxchain 版画像（2026-09-29 重测）；238/239 钩旋向未提取
        # （sinistral 3 丢失——登记缺口）
        # 2026-09-30 距离带四案+主路降级终版后画像
        # 2026-10-02 slip_sense 接线后画像（+sinistral 3 走滑旋向块）；
        # 语义 id 迁移实测更新
        ms_dist={"reverse": 57, "normal": 29, "no_movement_sense": 48,
                 "sinistral": 3},
        hwd=134, relations=23, measure_points=134, char_dist_b=297.0,
        lite_counts={"geologic_unit_view": 808, "contact_view": 1199,
                     "shear_displacement_structure_view": 289,
                     "site_observation_view": 165,
                     "fault_attitude_point_view": 134,
                     "fossil_specimen_view": 40},
    ),
    # 巴什库尔干（2026-09-29 首接+aux 基线）：无倾角注释类别→倾角留空
    # （仅倾向 12）；三联体 8 组（距离带约束后：逆 3/存疑 5，互证 3）；
    # GZEEB 02/23/39 pending（20 段）；水系面/化石本幅无。
    "bashkurgan": dict(
        units=40, poly_mfs=403, contacts=546, contact_nil=0, sds=213,
        sds_nil_faulttype=20, planes=20, polarity=0, folds=10, fold_nil=0,
        members=2525, compositions=0, six_mode=(8, 0, 1, 0, 0, 11),
        orphan_tolerance=True,
        banners=3, dv_blocks=20,  # 2026-10-02 gzeeb 现版重跑实测
        # 2026-09-30 距离带四案+主路降级终版后画像：逆 6→7
        ms_dist={"reverse": 9, "no_movement_sense": 11},
        hwd=20, relations=78, measure_points=20, char_dist_b=190.4,
        lite_counts={"geologic_unit_view": 403, "contact_view": 546,
                     "shear_displacement_structure_view": 213,
                     "site_observation_view": 262,
                     "fault_attitude_point_view": 20,
                     "fossil_specimen_view": 0},
    ),
    # 奥依亚依拉克首接基线（2026-09-29 实测核定）：aux 标定链未接入
    # （pairs/triplets/entities 缺省→planes/dv/hwd/measure_points/relations=0）；
    # GZEEB 02/03/35/40（73 段）与 GZCE 01（44 段）pending 中——
    # 画像随 pending_review.md 裁定逐轮收紧。
    # 2026-09-29 二轮：aux 基线关联（箭头×61 归属+配对×27）；
    # 三轮：三联体基线（35 组；距离带约束 2026-09-29 用户裁定）。四轮：
    # 实体链判别（auxchain，2026-09-29 泛化优化）——36 组（跨段恢复 1 组）：
    # 逆 22/正 5（带外组禁止成组严格化后，2026-09-29）；配对 21；
    # 六类画像随实体链版更新。
    # testdata（2026-10-05 用户指令）：首跑画像占位
    "td": dict(
        units=20, poly_mfs=107, contacts=143, contact_nil=0, sds=52,
        sds_nil_faulttype=0, planes=8, polarity=1, folds=2, fold_nil=0,
        members=575, compositions=2, six_mode=(1, 1, 0, 0, 6, 0),
        orphan_tolerance=True, fossil_violations=1,
        banners=0, dv_blocks=8,  # 2026-10-05 首跑实测（零信息接入自证；
        # units 21 原码 norm 归一后 20；poly_mfs 107=86 面元多重展开；
        # contacts 143=149−6（零长度界线未标定剔除）；members 575=587−6−6）
        ms_dist={"no_movement_sense": 6, "normal": 1, "reverse": 1},
        hwd=8, relations=10, measure_points=8, char_dist_b=0.0,
        lite_counts={"geologic_unit_view": 107, "contact_view": 143,
                     "shear_displacement_structure_view": 52,
                     "site_observation_view": 23,
                     "fault_attitude_point_view": 8,
                     "fossil_specimen_view": 3},
    ),
    # ---- 零信息接入三联 y1/y2/y3（2026-10-05 用户指令「不要使用其他信息」）：
    # 首跑画像占位（L0 普查计数；其余零值=待首跑实测回填）
    "y1": dict(
        units=57, poly_mfs=713, contacts=1318, contact_nil=80, sds=310,
        sds_nil_faulttype=0, planes=94, polarity=2, folds=4, fold_nil=0,
        members=4738, compositions=12, six_mode=(51, 5, 3, 0, 30, 5),
        orphan_tolerance=True, fossil_violations=1,
        banners=19, dv_blocks=98,  # 2026-10-05 首跑实测（零信息接入自证）
        ms_dist={"no_movement_sense": 35, "reverse": 54, "normal": 5,
                 "sinistral": 3, "dextral": 1},
        hwd=94, relations=113, measure_points=94, char_dist_b=277.0,
        lite_counts={"geologic_unit_view": 713, "contact_view": 1318,
                     "shear_displacement_structure_view": 310,
                     "site_observation_view": 305,
                     "fault_attitude_point_view": 94,
                     "fossil_specimen_view": 48},
    ),
    "y2": dict(
        units=95, poly_mfs=808, contacts=1199, contact_nil=192, sds=289,
        sds_nil_faulttype=0, planes=134, polarity=0, folds=7, fold_nil=0,
        members=4357, compositions=3, six_mode=(46, 22, 11, 7, 47, 1),
        orphan_tolerance=True,
        banners=14, dv_blocks=137,  # 2026-10-05 首跑实测（零信息接入自证；
        # 1851 约定=180° 由 a-b-a 组装率自裁——off0 54 vs off180 68）
        ms_dist={"no_movement_sense": 48, "normal": 29, "reverse": 57,
                 "sinistral": 3},
        hwd=134, relations=163, measure_points=134, char_dist_b=297.0,
        lite_counts={"geologic_unit_view": 808, "contact_view": 1199,
                     "shear_displacement_structure_view": 289,
                     "site_observation_view": 165,
                     "fault_attitude_point_view": 134,
                     "fossil_specimen_view": 40},
    ),
    "y3": dict(
        units=58, poly_mfs=543, contacts=734, contact_nil=72, sds=341,
        sds_nil_faulttype=0, planes=61, polarity=12, folds=60, fold_nil=0,
        members=3744, compositions=0, six_mode=(27, 6, 2, 0, 9, 17),
        orphan_tolerance=True,
        banners=35, dv_blocks=76,  # 2026-10-05 首跑实测（零信息接入自证；
        # units 60 原码 norm 归一后 58——自身数据自证值）
        ms_dist={"reverse": 29, "no_movement_sense": 26,
                 "sinistral": 10, "normal": 6, "dextral": 5},
        hwd=61, relations=47, measure_points=61, char_dist_b=209.6,
        lite_counts={"geologic_unit_view": 543, "contact_view": 734,
                     "shear_displacement_structure_view": 341,
                     "site_observation_view": 406,
                     "fault_attitude_point_view": 61,
                     "fossil_specimen_view": 20},
    ),
    # ---- 全新项目三联（2026-10-05 用户指令：D:/1 D:/2 D:/3 全量泛化测试）----
    # 首跑画像占位（L0 实测计数；其余零值=待首跑 verify 实测回填）
    "x1": dict(
        units=57, poly_mfs=713, contacts=1318, contact_nil=80, sds=310,
        sds_nil_faulttype=0, planes=94, polarity=2, folds=4, fold_nil=0,
        members=4738, compositions=12, six_mode=(51, 5, 3, 0, 30, 5),
        orphan_tolerance=True, fossil_violations=1,
        banners=19, dv_blocks=98,  # 2026-10-05 首跑实测（库尔干型画像）
        ms_dist={"no_movement_sense": 35, "reverse": 54, "normal": 5,
                 "sinistral": 3, "dextral": 1},
        hwd=94, relations=113, measure_points=94, char_dist_b=277.0,
        lite_counts={"geologic_unit_view": 713, "contact_view": 1318,
                     "shear_displacement_structure_view": 310,
                     "site_observation_view": 305,
                     "fault_attitude_point_view": 94,
                     "fossil_specimen_view": 48},
    ),
    "x2": dict(
        units=95, poly_mfs=808, contacts=1199, contact_nil=192, sds=289,
        sds_nil_faulttype=0, planes=134, polarity=0, folds=7, fold_nil=0,
        members=4357, compositions=3, six_mode=(46, 22, 11, 7, 47, 1),
        orphan_tolerance=True,
        banners=14, dv_blocks=137,  # 2026-10-05 首跑实测（英吉沙型画像）
        ms_dist={"no_movement_sense": 48, "normal": 29, "reverse": 57,
                 "sinistral": 3},
        hwd=134, relations=163, measure_points=134, char_dist_b=297.0,
        lite_counts={"geologic_unit_view": 808, "contact_view": 1199,
                     "shear_displacement_structure_view": 289,
                     "site_observation_view": 165,
                     "fault_attitude_point_view": 134,
                     "fossil_specimen_view": 40},
    ),
    "x3": dict(
        units=58, poly_mfs=543, contacts=734, contact_nil=72, sds=341,
        sds_nil_faulttype=0, planes=61, polarity=12, folds=60, fold_nil=0,
        members=3744, compositions=0, six_mode=(27, 6, 2, 0, 9, 17),
        orphan_tolerance=True,
        banners=35, dv_blocks=76,  # 2026-10-05 首跑实测（奥幅型画像；
        # 独立裸项目无 16=走滑注册表——banners 35 vs aoy 37）
        ms_dist={"reverse": 29, "no_movement_sense": 26,
                 "sinistral": 10, "normal": 6, "dextral": 5},
        hwd=61, relations=47, measure_points=61, char_dist_b=209.6,
        lite_counts={"geologic_unit_view": 543, "contact_view": 734,
                     "shear_displacement_structure_view": 341,
                     "site_observation_view": 406,
                     "fault_attitude_point_view": 61,
                     "fossil_specimen_view": 20},
    ),
    "aoyiyayilake": dict(
        units=58, poly_mfs=543, contacts=734, contact_nil=72, sds=341,
        sds_nil_faulttype=0, planes=61, polarity=12, folds=60, fold_nil=0,
        members=3744, compositions=0, six_mode=(27, 6, 2, 0, 9, 17),
        orphan_tolerance=True,
        banners=37, dv_blocks=76,  # 2026-10-04 全管线实测（GZELD 全局先验+
        # 16=走滑断层注册表+走滑强档票+QDUECD 兜底通道裁决后重基线）：
        # contact_nil 87→72（QDUECD 兜底 14 段修复）、sds_nil 73→0（8 码
        # 全部获语义）、banners 33→37（16/18 码义全继承登记出站）、
        # relations 0→47；polarity 13→12（idx333 编码错误待裁定，裁定后
        # 可能回 13）
        # 2026-10-05 movementSense 回退通道接线（契约审计 P1-1）：dv 65→76、
        # dextral 1→5（16 码 4 段回退）、sinistral 3→10（18 码 7 段回退）
        ms_dist={"reverse": 29, "normal": 6, "no_movement_sense": 26,
                 "sinistral": 10, "dextral": 5},
        hwd=61, relations=47, measure_points=61, char_dist_b=209.6,
        lite_counts={"geologic_unit_view": 543, "contact_view": 734,
                     "shear_displacement_structure_view": 341,
                     "site_observation_view": 406,
                     "fault_attitude_point_view": 61,
                     "fossil_specimen_view": 20},
    ),
}

def explicit_contact_pending(record) -> bool:
    """Unresolved records and product-empty review candidates are audited abstentions."""
    return bool(record is not None and (
        (record.status == "unresolved" and not record.semantic)
        or (record.status == "review" and not record.product_semantic)))


def resolved_suggestion_issues(store) -> list[str]:
    """Resolved DecisionRecords must never expose prior-suggestion labels."""
    if store is None:
        return []
    return [
        f"{r.get('domain')}:{r.get('feature_id')}"
        for r in store.payload.get("decisions", [])
        if r.get("status") == "resolved"
        and "先验建议" in str(r.get("semantic") or "")
    ]


def review_product_issues(codebook: dict | None) -> list[str]:
    """Only direct review candidates are non-products; codebook inheritance stays."""
    issues = []
    for domain, records in ((codebook or {}).get("decision_products") or {}).items():
        if domain != "GZBD":
            continue
        for feature_id, record in records.items():
            if (record.get("status") == "review"
                    and str(record.get("semantic") or "").strip()
                    and record.get("product_basis") != "codebook_fallback"):
                issues.append(f"{domain}:{feature_id}")
    return issues


_NIL_TERM_TOKENS = {"", "unknown", "pending", "nil", "none", "nan"}


def _norm_controlled_uri(value) -> Optional[str]:
    """受控词 URI 规范化：OGC nil/空值归 None（合法未决），两侧统一解码
    百分编码——GML quote_uri 与未编码 Lite 标识可恒等 join。

    绝不调用 vocab.cgi_term/foliation_uri 反查词表：未收录但合法的受控词
    按 URI 原样精确比对，不因词表未识别而 KeyError。
    """
    text = str(value or "").strip()
    if not text or text.lower() in _NIL_TERM_TOKENS:
        return None
    if text == config.NIL_URI or text.startswith("http://www.opengis.net/def/nil/"):
        return None
    return unquote(text)


def _norm_controlled_term(value) -> Optional[str]:
    """受控词或 URI 归一为解码后的末段词项（FoldView.profile 无 *_uri 槽）。"""
    text = str(value or "").strip()
    if not text or text.lower() in _NIL_TERM_TOKENS:
        return None
    if text == config.NIL_URI or text.startswith("http://www.opengis.net/def/nil/"):
        return None
    leaf = unquote(text).rstrip("/").rsplit("/", 1)[-1]
    return None if leaf.lower() in _NIL_TERM_TOKENS else leaf


# F03 受控词槽逐要素核验规格：只声明既有 GML 槽与 Lite 视图的对应关系，
# 不从中文语义标签反推 CGI 词、不改判任何产品（码本回退/未决均合法）。
CONTROLLED_SLOT_SPECS = {
    "Contact": {
        "gml_tag": f"{GSMLB}Contact",
        "gml_slot": f"{GSMLB}contactType",
        "slot_name": "contactType",
        "lite_view": "contact_view.geojson",
        "lite_uri_key": "contactType_uri",
        "lite_term_key": None,
    },
    "ShearDisplacementStructure": {
        "gml_tag": f"{GSMLB}ShearDisplacementStructure",
        "gml_slot": f"{GSMLB}faultType",
        "slot_name": "faultType",
        "lite_view": "shear_displacement_structure_view.geojson",
        "lite_uri_key": "faultType_uri",
        "lite_term_key": None,
    },
    "Foliation": {
        "gml_tag": f"{GSMLB}Foliation",
        "gml_slot": f"{GSMLB}foliationType",
        "slot_name": "foliationType",
        "lite_view": "site_observation_view.geojson",
        "lite_uri_key": "propertyType_uri",
        "lite_term_key": None,
        # 线状枢纽与面理共用 SiteObservationView；GML 侧为 gsmle:Lineation
        # （lineationType 恒 unknown），不混入 Foliation 核验。
        "lite_filter": lambda props: props.get("structure_kind") != "lineation",
    },
    "Fold": {
        "gml_tag": f"{GSMLB}Fold",
        "gml_slot": f"{GSMLB}profileType",
        "slot_name": "profileType",
        "lite_view": "fold_view.geojson",
        "lite_uri_key": None,
        "lite_term_key": "profile",
    },
}

_CONTROLLED_ISSUE_KINDS = (
    "missing_view",
    "missing_identifier",
    "duplicate_id",
    "missing_gml_slot",
    "missing_lite_feature",
    "missing_lite_slot",
    "missing_gml_feature",
    "mismatch",
)


def controlled_slot_issues(doc, lite_dir: str | Path, *,
                           domains: Optional[Tuple[str, ...]] = None) -> dict[str, dict]:
    """按稳定要素标识逐要素核验 GML 受控词槽与 Lite 产品槽一致。

    以规范化 gml:identifier ↔ Lite identifier.value（回退 feature.id）join，
    绝不按成员行序或标签 Counter 比对（两要素互换词项亦逐段报错）。
    双侧 nil/unknown/pending 均合法；缺视图、缺标识、缺槽、缺对应要素与
    词项错配分桶显式报告，样本携带稳定 gml:id 与 identifier URI。
    """
    lite_dir = Path(lite_dir)
    selected = tuple(domains) if domains is not None else tuple(CONTROLLED_SLOT_SPECS)
    report: dict[str, dict] = {}
    for domain in selected:
        spec = CONTROLLED_SLOT_SPECS[domain]
        entry = {
            "slot": spec["slot_name"],
            "lite_view": spec["lite_view"],
            "checked": 0,
            **{kind: [] for kind in _CONTROLLED_ISSUE_KINDS},
        }
        report[domain] = entry

        gml_elements = doc.findall(f".//{spec['gml_tag']}")
        gml_by_uri: dict[str, tuple[str, etree._Element]] = {}
        for el in gml_elements:
            gml_id = el.get(f"{GML}id", "") or "<missing gml:id>"
            ident_el = el.find(f"{GML}identifier")
            uri = _norm_controlled_uri(ident_el.text if ident_el is not None else "")
            if not uri:
                entry["missing_identifier"].append(gml_id)
                continue
            if uri in gml_by_uri:
                entry["duplicate_id"].append(gml_id)
                continue
            gml_by_uri[uri] = (gml_id, el)

        view_path = lite_dir / spec["lite_view"]
        lite_by_uri: dict[str, dict] = {}
        if gml_by_uri or entry["missing_identifier"] or view_path.is_file():
            if not view_path.is_file():
                entry["missing_view"].append(spec["lite_view"])
            else:
                try:
                    lite_features = json.loads(
                        view_path.read_text(encoding="utf-8")).get("features") or []
                except (OSError, ValueError) as exc:
                    entry["missing_view"].append(f"{spec['lite_view']} ({exc})")
                    lite_features = []
                for ft in lite_features:
                    props = ft.get("properties") or {}
                    lite_filter = spec.get("lite_filter")
                    if lite_filter is not None and not lite_filter(props):
                        continue
                    ident = str((props.get("identifier") or {}).get("value")
                                or ft.get("id") or "")
                    uri = _norm_controlled_uri(ident)
                    if not uri:
                        continue
                    if uri in lite_by_uri:
                        entry["duplicate_id"].append(uri)
                        continue
                    lite_by_uri[uri] = props

        for uri, (gml_id, el) in gml_by_uri.items():
            slot_el = el.find(spec["gml_slot"])
            if slot_el is None or not str(slot_el.get(f"{XLINK}href") or "").strip():
                entry["missing_gml_slot"].append(
                    {"id": gml_id, "identifier": uri, "slot": spec["slot_name"]})
                continue
            if uri not in lite_by_uri:
                entry["missing_lite_feature"].append(
                    {"id": gml_id, "identifier": uri, "slot": spec["slot_name"]})
                continue
            props = lite_by_uri[uri]
            gml_uri = _norm_controlled_uri(slot_el.get(f"{XLINK}href"))
            if spec["lite_uri_key"]:
                key = spec["lite_uri_key"]
                if key not in props or not str(props.get(key) or "").strip():
                    entry["missing_lite_slot"].append(
                        {"id": gml_id, "identifier": uri, "slot": spec["slot_name"]})
                    continue
                lite_uri = _norm_controlled_uri(props.get(key))
                entry["checked"] += 1
                if gml_uri != lite_uri:
                    entry["mismatch"].append({
                        "id": gml_id, "identifier": uri, "slot": spec["slot_name"],
                        "gml": gml_uri or config.NIL_URI,
                        "lite": lite_uri or config.NIL_URI,
                    })
            else:
                key = spec["lite_term_key"]
                if key not in props:
                    entry["missing_lite_slot"].append(
                        {"id": gml_id, "identifier": uri, "slot": spec["slot_name"]})
                    continue
                gml_term = _norm_controlled_term(gml_uri)
                lite_term = _norm_controlled_term(props.get(key))
                entry["checked"] += 1
                if gml_term != lite_term:
                    entry["mismatch"].append({
                        "id": gml_id, "identifier": uri, "slot": spec["slot_name"],
                        "gml": gml_term or config.NIL_URI,
                        "lite": lite_term or config.NIL_URI,
                    })
        for uri in lite_by_uri:
            if uri not in gml_by_uri:
                entry["missing_gml_feature"].append({
                    "id": uri.rsplit("/", 1)[-1], "identifier": uri,
                    "slot": spec["slot_name"]})
    return report


def controlled_issue_count(report: dict) -> int:
    """受控槽核验报告中的缺失/重复/错配总数。"""
    return sum(
        len(entry.get(kind) or [])
        for entry in (report or {}).values()
        for kind in _CONTROLLED_ISSUE_KINDS
    )


def format_controlled_issues(report: dict, limit: int = 3) -> list[str]:
    """将受控槽核验问题格式化为带稳定 gml:id 的断言样例。"""
    samples: list[str] = []
    for domain, entry in (report or {}).items():
        slot = entry.get("slot", "")
        for view in entry.get("missing_view") or []:
            samples.append(f"{domain}: Lite视图缺失 {view}")
        for gid in entry.get("missing_identifier") or []:
            samples.append(f"{domain}:{gid}: 缺 gml:identifier")
        for dup in entry.get("duplicate_id") or []:
            samples.append(f"{domain}:{dup}: 重复标识")
        for kind, label in (("missing_gml_slot", "缺GML槽"),
                            ("missing_lite_feature", "缺Lite要素"),
                            ("missing_lite_slot", "缺Lite受控槽"),
                            ("missing_gml_feature", "缺GML要素")):
            for item in entry.get(kind) or []:
                samples.append(f"{item['id']}: {label} {slot}")
        for item in entry.get("mismatch") or []:
            samples.append(
                f"{item['id']}: {slot} GML={item['gml']} != Lite={item['lite']}")
    return samples[:limit] if limit else samples


def contact_semantic_issues(doc, lite_dir: str | Path) -> dict[str, list]:
    """Return GML/Lite product-semantic contradictions, never broad-label guesses."""
    path = Path(lite_dir) / "contact_view.geojson"
    features = json.loads(path.read_text(encoding="utf-8")).get("features") or [] if path.is_file() else []
    gml_desc = {}
    for contact in doc.findall(f".//{GSMLB}Contact"):
        key = contact.get(f"{GML}id", "")
        desc = contact.find(f"{GML}description")
        gml_desc[key] = desc.text or "" if desc is not None else ""
    structural = {
        "conformable contact": ("整合接触",),
        "disconformable contact": ("平行不整合",),
        "angular unconformable contact": ("角度不整合",),
        "unconformable contact": ("不整合接触", "不整合或平行不整合"),
    }
    issues = {"name_symbolizer": [], "structural_type": [], "gml_lite": []}
    for feature in features:
        props = feature.get("properties") or {}
        name = str(props.get("name") or "")
        symbolizer = str(props.get("genericSymbolizer") or "")
        ident = str((props.get("identifier") or {}).get("value") or "")
        key = ident.rsplit("/", 1)[-1]
        if name != symbolizer:
            issues["name_symbolizer"].append(key)
        contact_type = str(props.get("contactType") or "")
        # codebook/图幅裁定可有意保留不同的段级描述标签；只有本次权威梯
        # 解析改变了语义（description 带“标定原标签”）时，结构性类型才必须
        # 与新产品标签一致。否则会把合法的裁定-描述差异误报为产品缺陷。
        resolved_override = "标定原标签：" in str(props.get("description") or "")
        if (resolved_override and contact_type in structural
                and not name.startswith(structural[contact_type])):
            issues["structural_type"].append((key, name, contact_type))
        desc = gml_desc.get(f"c.{key}")
        if desc is None or not desc.startswith(name + "（"):
            issues["gml_lite"].append(key)
    # F03：GML contactType 必须与同标识 Lite contactType_uri 逐要素一致——
    # 原实现只读 description，篡改受控词而保留描述可逃逸。问题并入既有
    # gml_lite 账（保持返回键集合不变），nil/码本回退由规范化比对自然放行。
    controlled = controlled_slot_issues(doc, lite_dir, domains=("Contact",))["Contact"]
    extra: list[tuple[str, str]] = []
    for view in controlled["missing_view"]:
        extra.append(("", f"Contact: Lite视图缺失 {view}"))
    for item in controlled["mismatch"]:
        extra.append((item["id"],
                      f"{item['id']}: contactType GML={item['gml']} != Lite={item['lite']}"))
    for kind, label in (("missing_gml_slot", "缺GML contactType槽"),
                        ("missing_lite_feature", "缺Lite Contact要素"),
                        ("missing_lite_slot", "缺Lite contactType_uri")):
        if kind == "missing_lite_feature" and controlled["missing_view"]:
            continue
        for item in controlled[kind]:
            extra.append((item["id"], f"{item['id']}: {label}"))
    for gid in controlled["missing_identifier"] + controlled["duplicate_id"]:
        extra.append((gid, f"{gid}: Contact标识缺失或重复"))
    seen = set(issues["gml_lite"])
    for gid, msg in extra:
        short = gid[2:] if gid.startswith("c.") else gid
        if (gid and gid in seen) or (short and short in seen):
            continue
        issues["gml_lite"].append(msg)
        if gid:
            seen.add(gid)
    return issues


def audit_triplet_rulings(ruling_path, triplet_path, sheet_key: str):
    """Return (accepted_count, issues) for independent adjudication examples.

    Examples evaluate entity, b, the unordered a-member set and form after
    production assembly.  They never inject combinations into auxchain and do
    not prescribe a movement verdict.  A mismatch reports model regression;
    the shared direction guard must also pass.
    """
    try:
        doc = json.loads(Path(ruling_path).read_text(encoding="utf-8"))
        triplets = pd.read_csv(triplet_path, dtype=str).fillna("")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return 0, [f"读取失败: {exc}"]
    issues = []
    if doc.get("schema") != "geosciml4china/fault-triplet-adjudication-examples/v1":
        issues.append("schema 不受支持")
    if str(doc.get("sheet") or sheet_key) != str(sheet_key):
        issues.append(f"图幅不符: {doc.get('sheet')} != {sheet_key}")
    rulings = [r for r in doc.get("rulings", [])
               if r.get("adjudication_status") == "accepted"]
    seen_b = set()
    for ruling in rulings:
        try:
            b_id = int(ruling["b"])
            a_ids = [int(x) for x in ruling["a"]]
        except (KeyError, TypeError, ValueError) as exc:
            issues.append(f"非法裁定记录: {ruling} ({exc})")
            continue
        label = f"{ruling.get('fault_id', '?')}/b{b_id}"
        if b_id in seen_b:
            issues.append(f"{label}: 同一 b 有重复人工裁定")
            continue
        seen_b.add(b_id)
        if len(set(a_ids)) != len(a_ids) or not a_ids:
            issues.append(f"{label}: a 成员为空或重复")
            continue
        hits = triplets[pd.to_numeric(triplets.get("a1894"), errors="coerce") == b_id]
        if len(hits) != 1:
            issues.append(f"{label}: 当前组合记录数={len(hits)}，应为1")
            continue
        row = hits.iloc[0]
        if str(row.get("fault_id", "")) != str(ruling.get("fault_id", "")):
            issues.append(f"{label}: fault_id={row.get('fault_id', '')}")
        try:
            actual_a = [int(float(x)) for x in str(row.get("a1281", "")).split("/") if x]
        except ValueError:
            actual_a = []
        if len(actual_a) != len(set(actual_a)) or set(actual_a) != set(a_ids):
            issues.append(f"{label}: a={row.get('a1281', '')}，裁定={a_ids}")
        expected_form = "a-b-a" if len(a_ids) == 2 else "a-b"
        if str(ruling.get("form") or expected_form) != expected_form:
            issues.append(f"{label}: 裁定 form 与 a 数量不符")
        if str(row.get("form", "")) != expected_form:
            issues.append(f"{label}: form={row.get('form', '')}，应为 {expected_form}")
        if str(row.get("direction_check", "")) != "通过":
            issues.append(f"{label}: direction_check={row.get('direction_check', '')}")
    return len(rulings), issues


results: List[Tuple[str, str, str]] = []  # (id, level, message)


def check(cid: str, ok: bool, message: str, level: str = "FAIL") -> bool:
    results.append((cid, "PASS" if ok else level, message))
    return ok


def _text(el, path: str) -> Optional[str]:
    found = el.find(path)
    return found.text if found is not None else None


def conditional_fallback_provenance_issues(family, fid, product, conditional) -> list[str]:
    """Validate a unit-pair conditional fallback against its donor registry."""
    issues = []
    if not conditional:
        return [f"{family}#{fid}:missing conditional unit-pair registry"]
    semantic = str(conditional.get("semantic") or "")
    sample_n = int(conditional.get("sample_n") or 0)
    donor_ids = list(conditional.get("donor_feature_ids") or [])
    donor_hashes = list(conditional.get("donor_decision_hashes") or [])
    if semantic not in ("角度不整合", "平行不整合"):
        issues.append(f"{family}#{fid}:invalid conditional semantic")
    if sample_n <= 0 or sample_n != len(donor_ids) or sample_n != len(donor_hashes):
        issues.append(f"{family}#{fid}:conditional donor count mismatch")
    if not conditional.get("donor_evidence_refs"):
        issues.append(f"{family}#{fid}:missing conditional donor evidence")
    expected = {
        "semantic": semantic,
        "codebook_semantic": semantic,
        "codebook_sample_n": sample_n,
        "codebook_top_share": float(conditional.get("top_share") or 0.0),
        "unit_pair": conditional.get("unit_pair") or "",
        "unit_pair_donor_feature_ids": donor_ids,
        "unit_pair_donor_decision_hashes": donor_hashes,
        "unit_pair_donor_evidence_refs": list(conditional.get("donor_evidence_refs") or []),
        "unit_pair_thin_evidence": sample_n < 10,
        "inheritance_conflict": True,
    }
    for field, value in expected.items():
        if product.get(field) != value:
            issues.append(f"{family}#{fid}:{field} mismatch")
    if product.get("fallback_source") != "unit_pair_conditional_visual":
        issues.append(f"{family}#{fid}:conditional fallback source mismatch")
    if sample_n < 10 and "薄证据" not in str(product.get("codebook_confidence") or ""):
        issues.append(f"{family}#{fid}:missing thin-evidence label")
    return issues


def main() -> int:
    # 同一进程重复 verify 时不得累积上一轮断言；每轮报告独立成纪元。
    results.clear()
    from geosciml4china.semantics.profile import get_profile
    # GBK 控制台容忍（2026-10-02 重渲崩溃案）：✓/⚠ 标记在 cp936 stdout
    # 下 UnicodeEncodeError 中止 verify——统一降级 replace，报告文件不受影响
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--gml", default=None)
    ap.add_argument("--lite-dir", default=None)
    ap.add_argument("--report", default=None)
    ap.add_argument("--sheet", choices=[s.key for s in list_sheets()],
                    default="kurgan")
    ap.add_argument("--write-portrait", action="store_true",
                    help="实测值回填 EXPECT 画像块（报告+控制台+画像文件）")
    ap.add_argument("--accept-portrait", action="store_true",
                    help="首次画像接受：无画像文件时落盘并 exit 0（消除 re-run）")
    ap.add_argument("--allow-legacy-missing-decision-store", action="store_true",
                    help="显式允许无DecisionStore的旧项目兼容核验")
    args = ap.parse_args()

    config.init_sheet(args.sheet)
    # Validate the same explicit DecisionStore/codebook gate as pipeline/build.
    from .decisions import require_store as _require_decision_snapshot
    try:
        _decision_snapshot = _require_decision_snapshot(
            config.SHEET_ROOT, args.sheet,
            allow_legacy_missing=args.allow_legacy_missing_decision_store)
    except (FileNotFoundError, ValueError) as exc:
        print(f"!! DecisionStore/codebook 快照门中止：{exc}")
        return 2
    if _decision_snapshot is None:
        print("!! 显式旧项目兼容：DecisionStore整库缺席；仅在显式开关下继续")
    EXP = dict(EXPECT.get(args.sheet, {}))  # 新幅无包级画像→空基线，
    # 首跑 --accept-portrait 落盘画像文件自证（2026-10-09 新疆115 泛化）    # 图幅画像文件优先（2026-10-05 消除 re-run：首跑 --accept-portrait 落盘，
    # 二跑起按画像严格核验——画像回填从手工两步变首跑自证）。
    # 按 key 分域（2026-10-05 修复：同一 root 多键接入时画像互不覆盖）
    _portrait_p = Path(config.SHEET_ROOT) / f"verify_portrait_{args.sheet}.json"
    _had_portrait = _portrait_p.exists()
    if _had_portrait:
        EXP.update(json.load(open(_portrait_p, encoding="utf-8")))
        # JSON round-trip 类型复原（2026-10-07 A22 案）：six_mode 等 tuple
        # 型画像字段经 json.dumps 落盘为 list，读回须归 tuple——
        # 否则 got6(tuple) == EXP(list) 恒假（元素全等也 FAIL）
        for _tk in ("six_mode",):
            if isinstance(EXP.get(_tk), list):
                EXP[_tk] = tuple(EXP[_tk])
    if not EXP and not _had_portrait:
        # 首接无画像（2026-10-09 新疆115）：包级 EXPECT 无条目且无画像文件
        # ——缺失键一律得 ∅ 占位：比较恒 False 记 FAIL（供 --accept-portrait
        # 画像回填），实测值照常打印落盘，不做语义判定
        class _ExpFC(dict):
            def __missing__(self, k):
                return _NO_PORTRAIT
        EXP = _ExpFC()
        print("首接无画像（EXPECT 无条目且无画像文件）——实测记 FAIL 仅供"
              "画像回填，下轮起严格核验")
    gml_path = Path(args.gml or str(config.GML_OUT))
    lite_dir = Path(args.lite_dir or str(config.LITE_OUT))
    args.report = args.report or str(config.REPORT_OUT)

    # codebook 陈旧提示（2026-10-06 三接口结构）：codebook 编辑后未重建
    # 产品时提醒——仅控制台提示，不进 WARN 计数（正常接口二流程
    # codebook 先于 GML 落盘，恒不触发）
    _cb_p = Path(config.SHEET_ROOT) / f"codebook_{config.SHEET_KEY}.json"
    if _cb_p.exists() and gml_path.exists() \
            and _cb_p.stat().st_mtime > gml_path.stat().st_mtime + 5:
        print(f"ℹ codebook_{config.SHEET_KEY}.json 新于 GML——"
              f"codebook 编辑后请重跑 g4c convert --sheet {config.SHEET_KEY}")

    # --- XSD validation -------------------------------------------------------
    ok, err_log = validate.validate(gml_path)
    check("XSD", ok, f"full document validates against geoSciMLExtension.xsd ({len(err_log)} errors)")  # noqa: E501
    if not ok:
        for e in list(err_log)[:10]:
            print("  XSD-ERR:", str(e)[:200])

    doc = etree.parse(str(gml_path))
    root = doc.getroot()
    members = root.findall(f"{GSMLB}member")
    units_el = doc.findall(f".//{GSMLB}GeologicUnit")
    mf_el = doc.findall(f".//{GSMLB}MappedFeature")
    contacts_el = doc.findall(f".//{GSMLB}Contact")
    sds_el = doc.findall(f".//{GSMLB}ShearDisplacementStructure")
    fol_el = doc.findall(f".//{GSMLB}Foliation")
    attitude_el = fol_el + doc.findall(f".//{GSMLE}Lineation")
    fold_el = doc.findall(f".//{GSMLB}Fold")

    unit_records = unit_mod.build_units()

    # --- A01: units + global unique ids --------------------------------------
    ids = [el.get(f"{GML}id") for el in members[0].iter() if el.get(f"{GML}id")]
    dup = [i for i, n in Counter(ids).items() if n > 1 and i]
    check("A01", len(units_el) == EXP["units"] and not dup,
          f"{EXP['units']} GeologicUnit (got {len(units_el)}); duplicate gml:id: {dup[:5]}")

    # --- A02: events have an age representation (5 dykes exempt) -------------
    from urllib.parse import unquote

    def _unit_norm(u) -> str:
        """单元 norm 真值：从 gml:identifier URI 反编码（gml:id 已 NCName 化，
        不能直接切——英吉沙 ∈/+ 码教训）。"""
        ident = u.find(f"{GML}identifier")
        if ident is not None and ident.text:
            return unquote(ident.text.rstrip("/").rsplit("/", 1)[-1])
        return u.get(f"{GML}id", "")[3:]

    dyke_pending = {"δ", "υ", "τα", "βμ", "γρ"}
    bad_events = []
    for u in units_el:
        norm = _unit_norm(u)
        for ev in u.findall(f"{GSMLB}geologicHistory/{GSMLB}GeologicEvent"):
            named = ev.findall(f"{GSMLB}olderNamedAge") or ev.findall(f"{GSMLB}youngerNamedAge")
            numeric = ev.findall(f"{GSMLB}numericAge")
            if not named and not numeric and norm not in dyke_pending:
                bad_events.append(norm)
    check("A02", not bad_events, f"events lacking any age (non-exempt): {sorted(set(bad_events))}")

    # --- A03: regional dual-track（库尔干 3 单元；英吉沙无此约定） -------------
    regional_bad = []
    regional_norms = tuple(EXP.get("regional_norms", ()))
    for norm in regional_norms:
        u = next((x for x in units_el if _unit_norm(x) == norm), None)
        if u is None:
            regional_bad.append(f"{norm} missing")
            continue
        named = u.findall(f".//{GSMLB}olderNamedAge")
        numeric = u.findall(f".//{GSMLB}numericAge")
        rec = unit_records.get(norm)
        if not named or not numeric:
            regional_bad.append(f"{norm} dual-track incomplete")
        elif rec and rec.event.numeric_pair and rec.event.numeric_pair[0] <= rec.event.numeric_pair[1]:
            regional_bad.append(f"{norm} numeric order wrong")
    check("A03", not regional_bad, f"regional dual-track issues: {regional_bad}")

    # --- A04: eventProcess matches layer class -------------------------------
    ep_bad = []
    # 官方图层名对齐（2026-09-29）：新名生效，旧名兼容期保留
    expect = {"沉积岩建造": "deposition", "火山岩性岩相": "deposition",
              "侵入岩": "intrusion", "变质岩建造": "metamorphic_process",
              # 火山岩性岩相→deposition：用户词表定值（火山层按沉积建造处理）
              "正式沉积地层": "deposition", "补充沉积地层": "deposition",
              "变质岩": "metamorphic_process"}
    for u in units_el:
        norm = _unit_norm(u)
        want = expect.get(unit_records.get(norm).layer_role if unit_records.get(norm) else None)
        got = u.find(f".//{GSMLB}eventProcess")
        if got is None or not str(got.get(f"{XLINK}href", "")).endswith(f"/{want}"):
            ep_bad.append(f"{norm}: want {want}, got {got.get(f'{XLINK}href') if got is not None else None}")  # noqa: E501
    check("A04", not ep_bad, f"eventProcess mismatches: {ep_bad[:5]}")

    # --- A05: composition count and lithology URIs valid ---------------------
    with open(config.SIMPLE_LITHOLOGY, encoding="utf-8") as f:
        lith_uris = {e["uri"] for e in json.load(f).values()}
    comp_units = [u for u in units_el if u.findall(f"{GSMLB}composition")]
    lith_hrefs = [h for u in units_el for h in
                  (x.get(f"{XLINK}href") for x in u.findall(f".//{GSMLB}lithology"))]
    bad_lith = [h for h in lith_hrefs if h not in lith_uris]
    decided_n = sum(1 for u in unit_records.values() if u.compositions)
    check("A05", len(comp_units) == decided_n and not bad_lith,
          f"composition units: {len(comp_units)} (mapping expects {decided_n}); bad lithology URIs: {bad_lith[:3]}")  # noqa: E501

    # --- A06: 713 MFs resolve; no orphan units/features ----------------------
    unit_uris = {rec.uri for rec in unit_records.values()}
    spec_hrefs = [el.get(f"{XLINK}href") for el in doc.findall(f".//{GSMLB}MappedFeature/{GSMLB}specification")]  # noqa: E501
    unresolved = [h for h in spec_hrefs if h and h not in unit_uris and not h.startswith(config.BASE_URI + "contact/")
                  and not h.startswith(config.BASE_URI + "fault/") and not h.startswith(config.BASE_URI + "foliation/")
                  and not h.startswith(config.BASE_URI + "lineation/")
                  and not h.startswith(config.BASE_URI + "fold/")]
    poly_mfs = [h for h in spec_hrefs if h in unit_uris]
    used_units = {h for h in poly_mfs}
    orphans = unit_uris - used_units
    orphan_fail = bool(orphans) and EXP.get("orphan_tolerance", False) is False
    check("A06", len(poly_mfs) == EXP["poly_mfs"] and not unresolved and not orphan_fail,
          f"polygon MFs: {len(poly_mfs)}/{EXP['poly_mfs']}; unresolved: {len(unresolved)}; orphan units: {len(orphans)} {sorted(orphans)[:5]}")

    # --- A07: contacts count and pending nils --------------------------------
    # MapGIS缺陷/未决是质量发现，不自动等于管线FAIL。只有无决策记录的
    # 异常nil或产品—决策不一致才记结构性FAIL；显式未决记WARN。
    from .decisions import load_store
    _decision_store = load_store(config.SHEET_ROOT, config.SHEET_KEY)
    _contact_ids = semantic_ids.contact_ids(sources.read_theme("boundaries"))
    _cid_to_src = {cid: idx for idx, cid in _contact_ids.items()}
    nil_contacts = [c for c in contacts_el
                    if (c.find(f"{GSMLB}contactType") is not None
                        and c.find(f"{GSMLB}contactType").get(f"{XLINK}href") == config.NIL_URI)]
    pending_nil, unexpected_nil = [], []
    for c in nil_contacts:
        cid = str(c.get(f"{GML}id") or "").removeprefix("c.")
        record = (_decision_store.get("GZBD", _cid_to_src.get(cid, -1))
                  if _decision_store is not None else None)
        if explicit_contact_pending(record):
            pending_nil.append(cid)
        else:
            unexpected_nil.append(cid)
    if unexpected_nil or (not pending_nil and len(nil_contacts) != EXP["contact_nil"]):
        _a07_ok, _a07_level = False, "FAIL"
    elif pending_nil:
        _a07_ok, _a07_level = False, "WARN"
    else:
        _a07_ok, _a07_level = True, "PASS"
    check("A07", _a07_ok and len(contacts_el) == EXP["contacts"],
          f"contacts: {len(contacts_el)}/{EXP['contacts']}; nil contactType: {len(nil_contacts)}/{EXP['contact_nil']}; "
          f"显式未决: {len(pending_nil)}; 异常nil: {unexpected_nil[:3]}",
          level=_a07_level)

    # --- A08: SDS count, faulttype terms（pending 码 nil 容忍按幅核定） --------
    sds_bad = []
    n_nil_ft = 0
    for s in sds_el:
        ft = s.find(f"{GSMLB}faultType")
        href = ft.get(f"{XLINK}href", "") if ft is not None else ""
        if href == config.NIL_URI:
            n_nil_ft += 1
        elif ft is None or not href.startswith(config.CGI_CLASSIFIER + "/faulttype/"):
            sds_bad.append("faultType not CGI/nil")
    # F03：前缀合法不等于逐段正确——按稳定标识核对 GML faultType == Lite faultType_uri
    _sds_controlled = controlled_slot_issues(doc, lite_dir, domains=("ShearDisplacementStructure",))
    _sds_ctrl_bad = controlled_issue_count(_sds_controlled)
    sds_bad.extend(format_controlled_issues(_sds_controlled, limit=3))
    check("A08", len(sds_el) == EXP["sds"] and not sds_bad
          and n_nil_ft == EXP["sds_nil_faulttype"],
          f"SDS: {len(sds_el)}/{EXP['sds']}; nil faultType: {n_nil_ft}/{EXP['sds_nil_faulttype']}"
          f"（pending 码）; 受控槽不一致/缺失: {_sds_ctrl_bad}; issues: {sds_bad[:3]}")

    # --- A09: plane-bearing stStructureDescription count and ranges ------------
    # 2026-09-26 v2：该槽 0..* 混装 ShearDisplacementStructureDescription（93 产状块）
    # 与 DisplacementValue（93 b 块+4 走滑钩块）——计数按 planeOrientation 载体过滤
    stsd = doc.findall(f".//{GSMLB}stStructureDescription")
    plane_blocks = [b for b in stsd if b.find(f".//{GSMLE}planeOrientation") is not None]
    azimuths = [float(x.text) for x in doc.findall(f".//{GSMLB}GSML_PlanarOrientation/{GSMLB}azimuth//{GSMLB}lowerValue")
                if x.text]
    dips = [float(x.text) for x in doc.findall(f".//{GSMLB}GSML_PlanarOrientation/{GSMLB}dip//{GSMLB}lowerValue")
            if x.text]
    dips += [float(x.text) for x in doc.findall(f".//{GSMLB}GSML_PlanarOrientation/{GSMLB}dip//{GSMLB}upperValue")
             if x.text]
    az_bad = [a for a in azimuths if not (0 <= a < 360)]
    dip_bad = [d for d in dips if not (0 <= d <= 90)]
    check("A09", len(plane_blocks) == EXP["planes"] and not az_bad and not dip_bad,
          f"产状块: {len(plane_blocks)}/{EXP['planes']}（stSD 总 {len(stsd)}）; azimuth out of range: {az_bad[:3]}; dip: {dip_bad[:3]}")

    # --- A10: polarity only on 202004 ----------------------------------------
    pol = doc.findall(f".//{GSMLB}polarity")
    fol_bad = len(pol) != EXP["polarity"]
    check("A10", not fol_bad, f"polarity occurrences: {len(pol)} (expect {EXP['polarity']}, 202004 only)")

    # --- A11: fold profile URIs（pending 码 nil 容忍按幅核定） ------------------
    prof_hrefs = [x.get(f"{XLINK}href") for x in doc.findall(f".//{GSMLB}profileType")]
    n_nil_prof = sum(1 for h in prof_hrefs if h == config.NIL_URI)
    prof_bad = [h for h in prof_hrefs
                if h != config.NIL_URI
                and not (h or "").startswith("http://inspire.ec.europa.eu/codelist/FoldProfileTypeValue/")]
    # F03：逐褶皱核对 GML profileType 与 Lite fold_view.profile 词项一致
    _fold_controlled = controlled_slot_issues(doc, lite_dir, domains=("Fold",))
    _fold_ctrl_bad = controlled_issue_count(_fold_controlled)
    check("A11", len(fold_el) == EXP["folds"] and not prof_bad
          and n_nil_prof == EXP["fold_nil"] and _fold_ctrl_bad == 0,
          f"folds: {len(fold_el)}/{EXP['folds']}; nil profileType: {n_nil_prof}/{EXP['fold_nil']}; "
          f"bad URIs: {prof_bad}; 受控槽不一致/缺失: {_fold_ctrl_bad} "
          f"{format_controlled_issues(_fold_controlled, limit=3)}")

    # --- A12: axis order round-trip -------------------------------------------
    # Read one polygon MF posList and compare flipped coords against L1 source
    def _sample_axis_check() -> Tuple[bool, str]:
        polys = sources.read_theme("polygons")
        first = polys.iloc[0]
        src = first.geometry.__geo_interface__
        # 语义 id 重算（2026-10-02 裁定）：mf.{safe_norm}.{ord}——与 build 同源
        poly_ids = semantic_ids.polygon_mf_ids(polys, unit_mod.raw_to_norm_map())
        _safe = model._safe_ncname(poly_ids[0].split(".")[0])
        _ord = poly_ids[0].split(".")[1]
        target_id = f"{_safe}.{_ord}"
        mf = next((el for el in mf_el if el.get(f"{GML}id") == f"mf.{target_id}"), None)
        if mf is None:
            return False, f"MF {target_id} not found"
        pos = mf.find(f".//{GML}posList")
        if pos is None or not pos.text:
            return False, "no posList in first MF"
        nums = [float(v) for v in pos.text.split()]
        pairs = list(zip(nums[0::2], nums[1::2]))  # (lat, lon)
        coords = src["coordinates"]
        src_ring = coords[0] if src["type"] == "Polygon" else coords[0][0]
        src_ring = src_ring[: len(pairs)]
        mism = sum(1 for (la, lo), (x, y) in zip(pairs, src_ring) if abs(la - y) > 0 or abs(lo - x) > 0)
        return mism == 0, f"axis flip mismatches: {mism}"

    ok12, msg12 = _sample_axis_check()
    check("A12", ok12, f"axis round-trip (GML flipped == L1 source): {msg12}")

    lite_axis_ok = True
    lite_msg = ""
    try:
        with open(lite_dir / "geologic_unit_view.geojson", encoding="utf-8") as f:
            lite = json.load(f)
        f0 = lite["features"][0]
        polys = sources.read_theme("polygons")
        src = polys.iloc[0].geometry.__geo_interface__
        src_ring = [list(pt) for pt in (src["coordinates"][0] if src["type"] == "Polygon" else src["coordinates"][0][0])]
        lite_ring = [list(pt) for pt in (f0["geometry"]["coordinates"][0] if f0["geometry"]["type"] == "Polygon" else f0["geometry"]["coordinates"][0][0])]
        lite_axis_ok = src_ring == lite_ring
        lite_msg = f"lite first ring == source: {lite_axis_ok}"
    except Exception as exc:
        lite_axis_ok, lite_msg = False, f"lite axis check failed: {exc}"
    check("A12b", lite_axis_ok, f"Lite axis passthrough (unflipped): {lite_msg}")

    # --- A13: URI legality + internal byRef resolvable ------------------------
    hrefs = [el.get(f"{XLINK}href") for el in root.iter() if el.get(f"{XLINK}href")]
    illegal = [h for h in hrefs if h and not h.startswith("http")]
    internal = [h for h in hrefs if h and h.startswith(config.BASE_URI)]
    unresolved_internal = [
        h for h in internal
        if not (h in unit_uris or h.startswith(config.BASE_URI + "contact/")
                or h.startswith(config.BASE_URI + "fault/")
                or h.startswith(config.BASE_URI + "foliation/")
                or h.startswith(config.BASE_URI + "lineation/")
                or h.startswith(config.BASE_URI + "fold/")
                or h.startswith(config.BASE_URI + "mappedfeature/"))
    ]
    check("A13", not illegal and not unresolved_internal,
          f"illegal URIs: {illegal[:3]}; unresolved internal: {unresolved_internal[:3]}")

    # --- A14: quantity ranges -------------------------------------------------
    qr_bad = []
    for qr in doc.findall(f".//{GSMLB}GSML_QuantityRange"):
        lo = qr.find(f"{GSMLB}lowerValue")
        hi = qr.find(f"{GSMLB}upperValue")
        val = qr.find("{http://www.opengis.net/swe/2.0}value")
        uom = qr.find("{http://www.opengis.net/swe/2.0}uom")
        if lo is None or hi is None or uom is None:
            qr_bad.append("missing lo/hi/uom")
            continue
        if float(lo.text) > float(hi.text):
            qr_bad.append(f"lower>upper: {lo.text}>{hi.text}")
        if lo.text == hi.text and val is not None and val.text != f"{lo.text} {lo.text}":
            qr_bad.append(f"single value not doubled: {val.text}")
    check("A14", not qr_bad, f"QuantityRange issues: {qr_bad[:4]}")

    # --- A15: no empty elements ----------------------------------------------
    empties = []
    for tag in ("occurrence", "relatedFeature", "classifier"):
        for el in doc.findall(f".//{GSMLB}{tag}"):
            if len(el) == 0 and not el.get(f"{XLINK}href") and not (el.text or "").strip():
                empties.append(tag)
    check("A15", not empties, f"empty elements found: {empties[:4]}")

    # --- A16: member count -----------------------------------------------------
    check("A16", len(members) == EXP["members"], f"members: {len(members)}/{EXP['members']}")

    # --- A17: Lite views --------------------------------------------------------
    lite_bad = []
    expected_views = {
        "geologic_unit_view.geojson": ("Polygon", EXP["lite_counts"]["geologic_unit_view"]),
        "contact_view.geojson": ("LineString", EXP["lite_counts"]["contact_view"]),
        "shear_displacement_structure_view.geojson": ("LineString", EXP["lite_counts"]["shear_displacement_structure_view"]),
        "site_observation_view.geojson": ("Point", EXP["lite_counts"]["site_observation_view"]),
    }
    lite_ids: List[str] = []
    for fname, (gtype, count) in expected_views.items():
        path = lite_dir / fname
        if not path.exists():
            lite_bad.append(f"{fname} missing")
            continue
        with open(path, encoding="utf-8") as f:
            coll = json.load(f)
        feats = coll.get("features", [])
        if len(feats) != count:
            lite_bad.append(f"{fname}: {len(feats)}/{count}")
        gtypes = {ft["geometry"]["type"] for ft in feats}
        expected_g = {gtype} if gtype != "Polygon" else {"Polygon", "MultiPolygon"}
        if not gtypes <= expected_g:
            lite_bad.append(f"{fname}: geometry types {gtypes}")
        if fname == "contact_view.geojson":
            missing_ct = sum(1 for ft in feats if not ft["properties"].get("contactType_uri"))
            if missing_ct:
                lite_bad.append(f"contact_view: {missing_ct} missing contactType_uri")
        if fname == "site_observation_view.geojson":
            bad_rot = [ft["properties"].get("symbolRotation") for ft in feats
                       if not isinstance(ft["properties"].get("symbolRotation"), int)
                       or not (0 <= ft["properties"]["symbolRotation"] <= 359)]
            if bad_rot:
                lite_bad.append(f"site_observation: bad symbolRotation {bad_rot[:3]}")
        lite_ids.extend(str(ft.get("id") or ft["properties"].get("identifier", {}).get("value")) for ft in feats)
    dup_lite = [i for i, n in Counter(lite_ids).items() if n > 1]
    if dup_lite:
        lite_bad.append(f"duplicate lite identifiers: {dup_lite[:3]}")
    check("A17", not lite_bad, f"Lite issues: {lite_bad[:5]}")

    # --- A18: load-time composition + key alignment ----------------------------
    a18_msg = []
    polys = sources.read_theme("polygons")
    dist = polys["_src_file"].value_counts().to_dict()
    if (config.EXPECTED_POLYGON_DIST is not None
            and dist != config.EXPECTED_POLYGON_DIST):
        a18_msg.append(f"polygon composition {dist} != {config.EXPECTED_POLYGON_DIST}")
    check("A18", not a18_msg, f"load-time drift: {a18_msg}")

    # --- A19: namespace placeholder gate --------------------------------------
    text = gml_path.read_text(encoding="utf-8")
    has_placeholder = config.NAMESPACE_PLACEHOLDER in text
    gate_ok = has_placeholder if not config.NAMESPACE_FINAL else not has_placeholder
    check("A19", gate_ok,
          f"placeholder present={has_placeholder}, NAMESPACE_FINAL={config.NAMESPACE_FINAL}",
          level="WARN" if config.NAMESPACE_FINAL else "PASS")

    # --- A20: semantic spot checks（库尔干专属样例；英吉沙走 pending 检查） ------
    warn = []
    if args.sheet == "kurgan":
        f48 = [s for s in sds_el if "F48" in (s.find(f"{GML}name").text if s.find(f"{GML}name") is not None else "")]
        if not f48:
            warn.append("no SDS named F48 found")
        c43 = [c for c in contacts_el
               if c.find(f"{GSMLB}contactType") is not None
               and (c.find(f"{GSMLB}contactType").get(f"{XLINK}href") or "").endswith(
                   "/igneous_phase_contact")]
        if len(c43) != 4:  # 43×2 + 60×2（2026-09-26 裁定后）
            warn.append(f"igneous_phase_contact contacts: {len(c43)} (expect 4)")
    elif args.sheet == "yingjisha":
        pend_text = config.PENDING_OUT.read_text(encoding="utf-8") if config.PENDING_OUT.exists() else ""
        if "P-YJS-GZEEB-03" not in pend_text:
            warn.append("P-YJS-GZEEB-03 pending 未在册")
        n_nil_ft = sum(1 for s in sds_el
                       if (s.find(f"{GSMLB}faultType") is not None
                           and s.find(f"{GSMLB}faultType").get(f"{XLINK}href") == config.NIL_URI))
        if n_nil_ft == 0:
            warn.append("英吉沙应有 pending 码 nil faultType（03/37/35）但未发现")
    else:
        # 新幅通用抽查：pending 裁定单存在且非空（登记制在册）
        if not (config.PENDING_OUT.exists()
                and config.PENDING_OUT.stat().st_size > 0):
            warn.append("pending_review.md 缺失或为空")
    # A20同时核对当前冻结队列的内容哈希；固定JSON尾块不再使非空检查恒真。
    from . import pending as _pending_mod
    _pend_text = (config.PENDING_OUT.read_text(encoding="utf-8")
                  if config.PENDING_OUT.exists() else "")
    _queue = _pending_mod.decision_queue_document(config.SHEET_ROOT, args.sheet)
    if f"decision-queue-sha256:{_queue['sha256']}" not in _pend_text:
        warn.append("pending_review.md 与当前DecisionRecord/继承冲突队列不一致")
    results.append(("A20", "WARN" if warn else "PASS", f"spot checks: {'; '.join(warn) if warn else 'ok'}"))

    # --- A21: 共享 b 配对（库尔干 3 例已消解；英吉沙 1:1 原生合规） -------------
    gml_text = etree.tostring(doc, encoding="unicode")
    n_contested = gml_text.count("注释配对二义")
    pend_text = config.PENDING_OUT.read_text(encoding="utf-8") if config.PENDING_OUT.exists() else ""
    check("A21", n_contested == 0 and "P-PAIR" not in pend_text,
          f"配对待裁定标记: {n_contested}/0; pending 无 P-PAIR 残留: {'P-PAIR' not in pend_text}")

    # --- A22: 六类模式标签分区 = 各幅普查定版 --------------------------------
    # 计数域限定 SDS gml:description（测量点 MF 描述也带模式标签，全文档计数会翻倍）
    sds_desc_text = "".join((s.find(f"{GML}description").text or "") for s in sds_el
                            if s.find(f"{GML}description") is not None)
    n_aba_ni = sds_desc_text.count("a-b-a·逆断层产状点")
    n_aba_zh = sds_desc_text.count("a-b-a·正断层产状点")
    n_ab_ni = sds_desc_text.count("a-b·逆断层产状点")
    n_ab_zh = sds_desc_text.count("a-b·正断层产状点")
    n_full = sds_desc_text.count("倾向-倾角产状点")
    n_only = sds_desc_text.count("倾向产状点（仅倾向")
    got6 = (n_aba_ni, n_aba_zh, n_ab_ni, n_ab_zh, n_full, n_only)
    check("A22", got6 == EXP["six_mode"],
          f"六类标签: {got6} vs 期望 {EXP['six_mode']}（合计 {sum(got6)}/{EXP['planes']}）")

    # --- A23: 编图矛盾横幅（段级登记—产品一致；pending与confirmed可分账） ----
    n_banner = gml_text.count("【编图矛盾登记】")
    _conflict_status = sources.read_fault_conflict_statuses()
    _n_pending = sum(s == "pending_review" for s in _conflict_status.values())
    _n_confirmed = sum(s == "confirmed_cartographic_contradiction"
                       for s in _conflict_status.values())
    _confirmed_path = (Path(config.SHEET_ROOT) / "data"
                       / f"fault_conflict_adjudications_{config.SHEET_KEY}.json")
    _confirmed_mode = _confirmed_path.exists()
    _expected_confirmed = 0
    if _confirmed_mode:
        _ruling_doc = json.loads(_confirmed_path.read_text(encoding="utf-8"))
        _expected_confirmed = sum(
            str(entry.get("status") or "") == "confirmed_cartographic_contradiction"
            for entry in (_ruling_doc.get("entries") or []))
    _a23_ok = (n_banner == EXP["banners"]
               and n_banner == len(_conflict_status)
               and _a23_confirmed_matches(_conflict_status, _expected_confirmed))
    _segment_match = True
    if _confirmed_mode:
        _sds_lite_path = lite_dir / "shear_displacement_structure_view.geojson"
        _sds_lite = json.loads(_sds_lite_path.read_text(encoding="utf-8-sig"))["features"]
        _actual_keys = set()
        for _i, _feature in enumerate(_sds_lite):
            if "【编图矛盾登记】" not in str(_feature["properties"].get("description", "")):
                continue
            _ident = _feature["properties"]["identifier"]["value"].rsplit("/", 1)[-1]
            _actual_keys.add((_ident.split(".")[0], _i))
        _segment_match = _actual_keys == set(_conflict_status)
        _a23_ok = _a23_ok and _segment_match
    check("A23", _a23_ok,
          f"矛盾横幅 SDS 数: {n_banner}/{EXP['banners']}；已核实 {_n_confirmed}；"
          f"待裁 {_n_pending}；登记-产品逐段一致={_segment_match}")

    # --- A24: DisplacementValue 块（辅助点非实体原则 v2，2026-09-26） -----------
    dv_el = doc.findall(f".//{GSMLE}DisplacementValue")
    ms_hrefs = [e.get(f"{XLINK}href", "") for e in doc.findall(f".//{GSMLE}movementSense")]
    ms_dist = Counter(h.rsplit("/", 1)[-1] for h in ms_hrefs)
    hwd = doc.findall(f".//{GSMLE}hangingWallDirection//{GSMLB}trend//{GSMLB}lowerValue")
    hwd_vals = [float(x.text) for x in hwd if x.text]
    hwd_bad = [v for v in hwd_vals if not (0 <= v < 360)]
    check("A24", len(dv_el) == EXP["dv_blocks"] and ms_dist == EXP["ms_dist"]
          and len(hwd_vals) == EXP["hwd"] and not hwd_bad,
          f"DisplacementValue: {len(dv_el)}/{EXP['dv_blocks']}; "
          f"movementSense 分布 {dict(ms_dist)} vs {EXP['ms_dist']}; "
          f"hangingWallDirection trend: {len(hwd_vals)}/{EXP['hwd']} 越界 {hwd_bad[:3]}")

    # --- A25: 单元对接地关系 GeologicFeatureRelation（v2.1） --------------------
    rel_el = doc.findall(f".//{GSMLE}GeologicFeatureRelation")
    rel_targets = [r.find(f"{GSMLB}relatedFeature").get(f"{XLINK}href", "")
                   for r in rel_el if r.find(f"{GSMLB}relatedFeature") is not None]
    rel_terms = [r.find(f"{GSMLE}relationship").get(f"{XLINK}href", "")
                 for r in rel_el if r.find(f"{GSMLE}relationship") is not None]
    ct_prefix = config.CGI_CLASSIFIER + "/contacttype/"
    tgt_bad = [h for h in rel_targets if not h.startswith(config.BASE_URI + "geologicunit/")]
    term_bad = [h for h in rel_terms if not h.startswith(ct_prefix)]
    self_rel = [r.get(f"{GML}id") for r in rel_el
                if r.get(f"{GML}id", "").split(".")[-2] == r.get(f"{GML}id", "").split(".")[-1]]
    # 关系集合与专家画像差异是验收/复核状态，不是结构性管线失败；
    # 非法target、非contactType和自指仍保持FAIL。存在精确裁定册时，
    # accepted缺失/ rejected仍在场是装配FAIL，并对旧集合做逐ID哈希核验。
    _a25_structural_bad = bool(tgt_bad or term_bad or self_rel)
    from .relation_rulings import load_relation_ruling, assess_relation_ruling
    _a25_ruling = load_relation_ruling(Path(config.SHEET_ROOT), config.SHEET_KEY)
    if _a25_ruling is not None:
        _a25_assess = assess_relation_ruling(
            [r.get(f"{GML}id", "") for r in rel_el], _a25_ruling)
        _a25_structural_bad = _a25_structural_bad or _a25_assess["structural_bad"]
        _a25_portrait_diff = _a25_assess["portrait_diff"]
        _a25_detail = (
            f"GeologicFeatureRelation: {len(rel_el)}/{_a25_assess['expected']}"
            f"（旧画像{_a25_assess['base_expected']}+accepted {_a25_assess['accepted']}）；"
            f"旧集合逐ID一致={_a25_assess['base_match']}；"
            f"accepted缺失={_a25_assess['missing_accepted']}；"
            f"rejected在场={_a25_assess['present_rejected']}；")
    else:
        _a25_portrait_diff = len(rel_el) != EXP["relations"]
        _a25_detail = f"GeologicFeatureRelation: {len(rel_el)}/{EXP['relations']}（画像差异=质量复核）; "
    check("A25", not _a25_structural_bad and not _a25_portrait_diff,
          _a25_detail +
          f"非法 target: {len(tgt_bad)}; 非 contacttype relationship: {len(term_bad)}; 自指: {self_rel[:3]}",
          level="FAIL" if _a25_structural_bad else "WARN")

    # --- A26: 断层产状测量点 MF（垂足锚定，09-27 用户裁定） ---------------------
    fp_mfs = [m for m in mf_el if (m.get(f"{GML}id") or "").startswith("mf.fp.")]
    sds_uris = {s.find(f"{GML}identifier").text for s in sds_el
                if s.find(f"{GML}identifier") is not None}
    fp_bad = []
    for m in fp_mfs:
        spec = m.find(f"{GSMLB}specification")
        href = spec.get(f"{XLINK}href", "") if spec is not None else ""
        if href not in sds_uris:
            fp_bad.append(f"specification 未解析: {href}")
    # 垂足硬校验：从源数据独立重算——b 点(L1 fault_aux)到归属段(L1 faults)的投影
    import geopandas as _gpd
    from shapely.geometry import Point as _Pt
    l1_fl = _gpd.read_file(config.GEOJSON_L1 / "faults.geojson")
    _fa_path = config.GEOJSON_L1 / "fault_aux.geojson"
    # 2026-10-09 新疆115 泛化（I43C001003）：本幅无断层辅助点时 fault_aux
    # 为 0 要素空表（无列）——垂足校验族整体空对空跳过，不崩
    l1_fa = (_gpd.read_file(_fa_path)
             if _fa_path.exists() else _gpd.GeoDataFrame())
    _fa_ok = bool(len(l1_fa)) and \
        {"_src_id", "kind", "sub_no", "status"} <= set(l1_fa.columns)
    if _fa_ok:
        l1_fa["_src_id"] = l1_fa["_src_id"].astype(int)
        b_sub = l1_fa[(l1_fa["kind"] == "symbol")
                      & (l1_fa["sub_no"].astype(str).str.replace(".0", "", regex=False) == "1894")
                      & (l1_fa["status"].astype(str) == "normal")]
    else:
        b_sub = l1_fa.iloc[0:0]
    # 语义 id 集合比对（2026-10-02 裁定）：mf.fp.{fault_id}.{序}——与 build 同源
    _auxchain_csv = config.SHEET_ROOT / f"fault_aux_{config.SHEET_KEY}.csv"
    _auxchain_df = __import__("pandas").read_csv(_auxchain_csv, dtype=str)         if _auxchain_csv.exists() else None
    mp_of = semantic_ids.measure_point_ids(l1_fa, _auxchain_df, l1_fl) \
        if _fa_ok else {}
    expect_mp_ids = {f"mf.{v['mp_id']}" for v in mp_of.values()}
    got_mp_ids = {m.get(f"{GML}id") for m in fp_mfs}
    mp_id_bad = sorted(got_mp_ids ^ expect_mp_ids)
    # 垂足硬校验（坐标多重集比对——语义 id 下不复用 aux_idx 解析）
    gml_fp_pos = Counter()
    for m in fp_mfs:
        pos = m.find(f".//{GML}pos")
        if pos is not None and pos.text:
            lat, lon = (float(v) for v in pos.text.split()[:2])
            gml_fp_pos[(round(lon, 9), round(lat, 9))] += 1  # GML 轴序 lat,lon → 还原 lon,lat
    offseg = offband = mismatch = clamps = 0
    _char_profile = get_profile(args.sheet).char_dists.get("b")
    _char_expected = EXP["char_dist_b"]
    char = float(_char_profile or (
        0.0 if isinstance(_char_expected, _NoPortrait) else _char_expected))
    for _, r in b_sub.iterrows():
        aux_idx = int(r["_src_id"])
        seg = int(r["seg_idx"])
        seg_geom = l1_fl.geometry.iloc[seg]
        expect_pt = seg_geom.interpolate(seg_geom.project(r.geometry))
        got_key = (round(expect_pt.x, 9), round(expect_pt.y, 9))
        if gml_fp_pos[got_key] <= 0:
            mismatch += 1
            continue
        gml_fp_pos[got_key] -= 1
        got = got_key
        d_pt = ((got[0] - expect_pt.x) ** 2 + (got[1] - expect_pt.y) ** 2) ** 0.5
        if d_pt > 1e-9:
            mismatch += 1
            continue
        # on-seg：垂足到段距离应为 0；摆放距应在特征距离带 [0.5,3]×char
        if seg_geom.distance(_Pt(got)) > 1e-9:
            offseg += 1
        proj_m = seg_geom.project(r.geometry)
        if proj_m <= 1e-9 or proj_m >= seg_geom.length - 1e-9:
            clamps += 1
        # 摆放距（米制，度→米换算按纬度缩放经度）
        import math as _math
        lat0 = (expect_pt.y + r.geometry.y) / 2.0
        d_b_foot = _math.hypot((got[0] - r.geometry.x) * 111320.0 * _math.cos(_math.radians(lat0)),
                               (got[1] - r.geometry.y) * 111320.0)
        if not (0.5 * char <= d_b_foot <= 3.0 * char):
            offband += 1
    check("A26", len(fp_mfs) == EXP["measure_points"] and not fp_bad
          and not mp_id_bad
          and mismatch == 0 and offseg == 0,
          f"测量点 MF: {len(fp_mfs)}/{EXP['measure_points']}; specification 未解析: {len(fp_bad)}; "
          f"垂足错位/缺失: {mismatch}; 离线: {offseg}; 出特征带: {offband}; 端点钳制: {clamps}")

    # --- A27: 化石/泥火山标本视图（2026-09-28 转入，lite 第六视图） -------------
    import json as _json27
    sp_path = config.LITE_OUT / "fossil_specimen_view.geojson"
    sp_bad = []
    sp_n = sp_viol = 0
    if not sp_path.exists():
        sp_bad.append("fossil_specimen_view.geojson 缺失")
    else:
        sp_doc = _json27.loads(sp_path.read_text(encoding="utf-8"))
        sp_feats = sp_doc.get("features", [])
        sp_n = len(sp_feats)
        for ft in sp_feats:
            pr = ft.get("properties", {})
            ident = str((pr.get("identifier") or {}).get("value", ""))
            if "/specimen/" not in ident:
                sp_bad.append(f"identifier 形态: {ident[:60]}")
            if not pr.get("specimenType"):
                sp_bad.append(f"specimenType 空: {ident[-30:]}")
            if not str(pr.get("genericSymbolizer", "")).isdigit():
                sp_bad.append(f"genericSymbolizer 非码: {pr.get('genericSymbolizer')}")
            if (ft.get("geometry") or {}).get("type") != "Point":
                sp_bad.append(f"geometry 非点: {ident[-30:]}")
            if "违反（待裁定）" in str(pr.get("description", "")):
                sp_viol += 1
    exp_viol = int(EXP.get("fossil_violations", 0))  # 画像驱动（库尔干
    # idx2009 违反化石 1 处；2026-10-02 泛化：jws 副本同 1）
    check("A27", sp_n == EXP["lite_counts"]["fossil_specimen_view"]
          and not sp_bad and sp_viol == exp_viol,
          f"标本视图: {sp_n}/{EXP['lite_counts']['fossil_specimen_view']}; "
          f"结构违规: {len(sp_bad)}{sp_bad[:3]}; 违反标记: {sp_viol}/{exp_viol}")

    # --- A28: GML/Lite 产品语义一致（结构性接触类型 + 展示标签 + 受控词槽） -----
    semantic_issues = contact_semantic_issues(doc, lite_dir)
    _fol_controlled = controlled_slot_issues(doc, lite_dir, domains=("Foliation",))
    _fol_ctrl_bad = controlled_issue_count(_fol_controlled)
    resolved_suggestions = resolved_suggestion_issues(_decision_snapshot)
    _cb_doc = json.loads(_cb_p.read_text(encoding="utf-8")) if _cb_p.is_file() else None
    review_products = review_product_issues(_cb_doc)
    n_semantic_bad = sum(len(v) for v in semantic_issues.values()) \
        + len(resolved_suggestions) + len(review_products) + _fol_ctrl_bad
    check("A28", n_semantic_bad == 0,
          "GML/Lite 产品语义一致: "
          f"name/symbolizer={len(semantic_issues['name_symbolizer'])}; "
          f"结构性 contactType={len(semantic_issues['structural_type'])}; "
          f"GML/Lite 标签与contactType={len(semantic_issues['gml_lite'])}; "
          f"foliationType不一致/缺失={_fol_ctrl_bad}; "
          f"resolved建议型产品={len(resolved_suggestions)}; "
          f"review具体产品={len(review_products)}; "
          f"样例={semantic_issues['structural_type'][:3] or semantic_issues['gml_lite'][:3] or format_controlled_issues(_fol_controlled, limit=3) or resolved_suggestions[:3] or review_products[:3]}")

    # --- A29: 辅助点图形身份与双短线—断层夹角 -------------------------------
    # 角度越界、SLIB在场却未执行身份评价=装配FAIL；近平行与字形—注册冲突
    # 属MapGIS源质量候选=WARN，不把源数据矛盾称为管线FAIL。
    _aux_verify_path = Path(config.SHEET_ROOT) / f"fault_aux_{config.SHEET_KEY}.csv"
    if _aux_verify_path.exists():
        _aux_verify = pd.read_csv(_aux_verify_path, dtype=str)
        _has_a29 = ("tick_fault_angle_deg" in _aux_verify.columns
                    or "glyph_identity" in _aux_verify.columns)
        if _has_a29:
            _angles = pd.to_numeric(_aux_verify.get("tick_fault_angle_deg"),
                                    errors="coerce").dropna()
            _bad_parallel = _angles[_angles < 45.0]
            _bad_angles = _angles[(~np.isfinite(_angles)) | (_angles > 90.0)]
            _identity = _aux_verify.get(
                "glyph_identity", pd.Series("", index=_aux_verify.index))
            _glyph_bad = _aux_verify[_identity.isin(["mismatch", "decode_failed"])]
            _glyph_uneval = _aux_verify[_identity == "not_evaluated"]
            _slib_present = (Path(config.SHEET_ROOT) / "SLIB" / "Subgraph.lib").exists()
            _assembly_bad = len(_bad_angles) > 0 or (_slib_present and len(_glyph_uneval) > 0)
            _source_review = (len(_bad_parallel) + len(_glyph_bad)
                              + (0 if _slib_present else len(_glyph_uneval)))
            check("A29", not _assembly_bad and _source_review == 0,
                  f"双短线夹角: {len(_angles)} 个；近平行 {len(_bad_parallel)}；"
                  f"越界 {len(_bad_angles)}；字形身份异常 {len(_glyph_bad)}；"
                  f"身份未评价 {len(_glyph_uneval)}；"
                  f"70°以下复核 {int((_angles < 70.0).sum())}",
                  level="FAIL" if _assembly_bad else "WARN")

    # --- A30: 独立人工裁定样本回归 --------------------------------------------
    # 样本只由 verify 读取，auxchain 不得读取；用于评价优化后的规则是否复现
    # 专家样本，不向生产装配注入 ID 白名单。不一致表示模型回归，而非自动改组。
    _triplet_ruling_path = (Path(config.SHEET_ROOT) / "data"
                            / f"fault_triplet_adjudication_examples_{config.SHEET_KEY}.json")
    if _triplet_ruling_path.exists():
        _triplet_verify_path = (Path(config.SHEET_ROOT)
                                / f"_fault_triplets_{config.SHEET_KEY}.csv")
        _n_ruled, _ruling_issues = audit_triplet_rulings(
            _triplet_ruling_path, _triplet_verify_path, config.SHEET_KEY)
        check("A30", not _ruling_issues,
              f"裁定样本回归: {_n_ruled} 组；不符 {len(_ruling_issues)}；"
              f"范围=成员/form；问题={_ruling_issues[:5]}")

    # --- A31: codebook product provenance and inheritance-conflict accounting ---
    _prov_counts = Counter()
    _prov_issues = []
    _conflict_inherited = 0
    if isinstance(_cb_doc, dict):
        for _family in ("GZBD", "GZEEB"):
            for _fid, _product in ((_cb_doc.get("decision_products") or {})
                                   .get(_family) or {}).items():
                _basis = str(_product.get("product_basis") or "")
                _prov_counts[f"{_family}:{_basis or 'missing'}"] += 1
                if _basis == "codebook_fallback":
                    _code = str(_product.get("native_code") or "")
                    _code_entry = (((_cb_doc.get("codes") or {}).get(_family) or {})
                                   .get(_code) or {})
                    if not _product.get("semantic"):
                        _prov_issues.append(f"{_family}#{_fid}:empty inherited semantic")
                    if _product.get("specific_semantic"):
                        _prov_issues.append(f"{_family}#{_fid}:fallback has specific semantic")
                    if _product.get("evidence_status") not in ("unresolved", "review"):
                        _prov_issues.append(f"{_family}#{_fid}:invalid fallback evidence status")
                    if _product.get("fallback_source") == "unit_pair_conditional_visual":
                        _conditional = ((_cb_doc.get("conditional_unit_pair_products") or {})
                                        .get(str(_fid)) or {})
                        _prov_issues.extend(conditional_fallback_provenance_issues(
                            _family, _fid, _product, _conditional))
                    else:
                        if int(_product.get("codebook_sample_n") or 0) != int(_code_entry.get("segs") or 0):
                            _prov_issues.append(f"{_family}#{_fid}:codebook sample mismatch")
                        if _product.get("codebook_semantic") != _code_entry.get("semantic"):
                            _prov_issues.append(f"{_family}#{_fid}:codebook semantic mismatch")
                    if _product.get("inheritance_conflict"):
                        _conflict_inherited += 1
                        if not _product.get("inheritance_conflict_reason"):
                            _prov_issues.append(f"{_family}#{_fid}:missing conflict reason")
                elif _basis == "generic_fallback":
                    if _family != "GZEEB" or _product.get("semantic") != "断层泛称":
                        _prov_issues.append(f"{_family}#{_fid}:invalid generic fallback")
                elif _basis not in ("segment_evidence", "unresolved"):
                    _prov_issues.append(f"{_family}#{_fid}:unknown product basis {_basis}")
    _exclusion_path = Path(config.GML_OUT).parent / "codebook_product_exclusions.json"
    _product_exclusions = []
    if _exclusion_path.exists():
        _product_exclusions = json.loads(_exclusion_path.read_text(
            encoding="utf-8")).get("exclusions") or []
    check("A31", not _prov_issues,
          f"产品溯源: {dict(sorted(_prov_counts.items()))}；"
          f"冲突继承={_conflict_inherited}；显式码本排除={len(_product_exclusions)}；"
          f"问题={_prov_issues[:5]}")

    # --- Report ----------------------------------------------------------------
    fails = [r for r in results if r[1] == "FAIL"]
    warns = [r for r in results if r[1] == "WARN"]
    lines = [
        f"# GeoSciML 转换对账报告（{config.SHEET_TITLE}）",
        "",
        f"生成: {__import__('datetime').date.today().isoformat()} · GML: `{gml_path.name}` · Lite: `{lite_dir}`",
        "",
        "## 断言汇总",
        "",
        f"PASS {sum(1 for r in results if r[1]=='PASS')} / WARN {len(warns)} / FAIL {len(fails)}",
        "",
        "| ID | 级别 | 内容 |",
        "|---|---|---|",
    ]
    for cid, level, msg in results:
        lines.append(f"| {cid} | {level} | {msg} |")
    lines += [
        "",
        "## 源-目标计数",
        "",
        "| 主题 | 源(L1) | 目标 | 说明 |",
        "|---|---|---|---|",
        f"| 单元 GeologicUnit | {EXP['units']} | {len(units_el)} | 概念对象 |",
        f"| 图斑 MappedFeature | {EXP['poly_mfs']} | {len(poly_mfs)} | {config.EXPECTED_POLYGON_DIST} |",
        f"| 界线 Contact | — | {len(contacts_el)} | 剔 GZBD=10/81 后为 {EXP['contacts']} |",
        f"| 断层 SDS | {EXP['sds']} | {len(sds_el)} | |",
        f"| 断层产状描述 stStructureDescription | {EXP['planes']} 箭头 | {len(stsd)} | 含 DisplacementValue 块 |",
        f"| 产状 Foliation/Lineation | {EXP['lite_counts']['site_observation_view']} | {len(attitude_el)} | |",
        f"| 褶皱 Fold | {EXP['folds']} | {len(fold_el)} | Lite 不出 |",
        f"| member 总数 | — | {len(members)} | 期望 {EXP['members']} |",
        "",
        "## pending 状态",
        "",
        f"映射文件 pending 节: {len(mapping.pending())} 项 → `{config.PENDING_OUT}`",
        f"nil contactType: {len(nil_contacts)}（期望 {EXP['contact_nil']}）",
    ]
    # --write-portrait：实测值回填 EXPECT 块（2026-10-05 泛化提速——画像
    # 回填从手工编辑变一条命令；不可从 GML 重算的字段继承现行 EXPECT）
    if (getattr(args, "write_portrait", False)
            or getattr(args, "accept_portrait", False)):
        _exp0 = dict(EXP)
        _lite_counts = {}
        for _v in ("geologic_unit_view", "contact_view",
                   "shear_displacement_structure_view", "site_observation_view",
                   "fault_attitude_point_view", "fossil_specimen_view"):
            _vp = lite_dir / f"{_v}.geojson"
            if _vp.exists():
                _lite_counts[_v] = len(json.load(open(_vp, encoding="utf-8"))
                                       .get("features", []))
        _block = {
            "units": len(units_el),
            "poly_mfs": len(poly_mfs),
            "contacts": len(contacts_el),
            "contact_nil": len(nil_contacts),
            "sds": len(sds_el),
            "sds_nil_faulttype": n_nil_ft,
            "planes": len(plane_blocks),
            "polarity": len(pol),
            "folds": len(fold_el),
            "fold_nil": n_nil_prof,
            "members": len(members),
            "compositions": _exp0.get("compositions", 0),
            "six_mode": got6,
            "orphan_tolerance": _exp0.get("orphan_tolerance", False),
            "fossil_violations": sp_viol,
            "banners": n_banner,
            "dv_blocks": len(dv_el),
            "ms_dist": dict(ms_dist),
            "hwd": len(hwd_vals),
            "relations": len(rel_el),
            "measure_points": len(fp_mfs),
            "char_dist_b": _exp0.get("char_dist_b", 0.0),
            "lite_counts": _lite_counts,
        }
        if "regional_norms" in _exp0:
            _block["regional_norms"] = _exp0["regional_norms"]
        _portrait = json.dumps(_block, ensure_ascii=False, indent=2)
        lines += ["", "## EXPECT 画像（--write-portrait 实测回填）", "",
                  "```python", f'"{config.SHEET_KEY}": {_portrait},', "```"]
        print("\n=== EXPECT 画像（实测回填，粘贴至 verify.py EXPECT）===")
        print(_portrait)
        _portrait_p.write_text(_portrait, encoding="utf-8")
        print(f"画像已落盘: {_portrait_p}")
    _accept = (getattr(args, "accept_portrait", False)
               and not _had_portrait and (fails or warns))
    Path(args.report).parent.mkdir(parents=True, exist_ok=True)
    Path(args.report).write_text("\n".join(lines), encoding="utf-8")

    for cid, level, msg in results:
        mark = {"PASS": "✓", "WARN": "⚠", "FAIL": "✗"}[level]
        print(f"  {mark} {cid}: {msg}")
    print(f"\nreport: {args.report}")
    print(f"PASS {sum(1 for r in results if r[1]=='PASS')} / WARN {len(warns)} / FAIL {len(fails)}")
    if _accept:
        print("首次画像接受（--accept-portrait，画像已落盘）——下轮起严格核验")
        return 0
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
