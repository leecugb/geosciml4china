"""语义标定子包（2026-09-23 架构重构：MapGIS→GeoJSON→语义标定→统一渲染）。

- convert：L0 转换（MapGIS→GeoJSON 保真 + 校验门 + 双源加载器）
- profile：图幅剖面注册表（统一驱动唯一图幅输入）
- materialize：L1 物化器（L0+正典/覆盖 → 语义 GeoJSON）
- calibrate：L1 编排器（阶段链 + 物化 + 核验 + 版本登记）
"""
from geosciml4china.semantics.calibrate import calibrate_semantics
from geosciml4china.semantics.confidence import (
    ConfBreakdown, band_of, check_classes, emit_columns, evaluate,
    fit_from_residual, independence_of)
from geosciml4china.semantics.convert import (
    convert_sheet, load_source_layer, validate_l0)
from geosciml4china.semantics.materialize import SEMANTICS_VERSION, materialize_sheet
from geosciml4china.semantics.profile import (
    PROFILES, SheetProfile, get_profile, read_profile, write_profile)

__all__ = [
    "convert_sheet", "load_source_layer", "validate_l0",
    "PROFILES", "SheetProfile", "get_profile", "read_profile", "write_profile",
    "SEMANTICS_VERSION", "materialize_sheet", "calibrate_semantics",
    "ConfBreakdown", "band_of", "check_classes", "emit_columns", "evaluate",
    "fit_from_residual", "independence_of",
]
