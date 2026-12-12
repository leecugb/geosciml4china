# -*- coding: utf-8 -*-
"""包边界静态闸（2026-11-16 图形证据集成配套；设计 §test_matrix）。

两条红线（审计 integration_requirements / 设计 invariants）：

1. **地质裁定表不从 pymapgis 导入。** ``pymapgis.linesty_adjudicated``
   及其访问器 ``pair_semantics`` / ``contact_semantics`` 是线型库的
   人工裁定语义表，被 mapgis2shp 的 pyproject 排除在发布 wheel/sdist
   之外——全栈 editable 检出可导入、PyPI 极简栈不可导入。地质语义裁定
   只能发生在 geosciml4china（图幅注册表 / codebook user_semantic /
   人工 overrides）；若证据通道消费该表，同一 SLIB 在两种安装模式下会
   产出不同 evidence CSV（审计 G4C-FORM-8），跨环境不可复现。
2. **图形库消费只走公开解码 API。** 允许名单：
   ``pymapgis.slib`` → ``SubgraphLib`` / ``symbol_geometries``；
   ``pymapgis.linesty`` → ``LinestyLib`` / ``compose_feature_style`` /
   ``classify_form``（``LineStyle`` / ``SubLine`` 仅经实例公开属性消费，
   不导入私名）；``pymapgis.reader`` → ``POINT_TYPE_SYMBOL``；
   包根 ``pymapgis`` → ``Reader`` / ``POINT_TYPE_SYMBOL``；可选桌面层另使用
   公开 ``Writer``，且只写独立 MapGIS 工作副本，不写原始导入源。
   渲染器内部（pymapgis.graphic）不重推样式——证据通道镜像渲染器的
   公开行为（冻结指纹配方），而不是 import 它。

本测试纯静态：ast 扫描 ``src/geosciml4china/**`` 的 import 语句，
不导入被测模块、不需要图幅数据、不依赖 pymapgis 是否安装，
在 PyPI 极简栈与全栈环境下均可运行。
"""
from __future__ import annotations

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "geosciml4china"

# 红线 1：地质裁定表模块与访问器（惰性加载；发布物中缺席）。
FORBIDDEN_MODULES = ("pymapgis.linesty_adjudicated", "pymapgis.graphic")
FORBIDDEN_NAMES = {"pair_semantics", "contact_semantics"}

# 地质语义与语义渲染已在0.2.0边界重构中内化；旧命名空间只允许出现在
# 负例测试中，不得重新进入正式源码。
LEGACY_STACK_NAMESPACES = ("pymapgis.semantics", "pymapgis.rendering")
ALLOWED_GRAPHIC_IMPORTS = {
    "pymapgis.slib": {"SubgraphLib", "symbol_geometries"},
    "pymapgis.linesty": {"LinestyLib", "LineStyle", "SubLine",
                         "compose_feature_style", "classify_form", "feature_rhythm"},
    "pymapgis.fillgrph": {"pattern_geometry"},
    "pymapgis.reader": {"POINT_TYPE_SYMBOL"},
    "pymapgis": {"Reader", "Writer", "POINT_TYPE_SYMBOL", "GraphicLibraries",
                 "pattern_geometry", "symbol_geometries"},
}


def _iter_pymapgis_imports():
    """产出 (path, lineno, module, name|None)；相对导入不涉包边界，跳过。"""
    for path in sorted(SRC.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"),
                         filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "pymapgis" or \
                            alias.name.startswith("pymapgis."):
                        yield path, node.lineno, alias.name, None
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    continue
                module = node.module or ""
                if module == "pymapgis" or module.startswith("pymapgis."):
                    for alias in node.names:
                        yield path, node.lineno, module, alias.name


def _fmt(hit) -> str:
    path, lineno, module, name = hit
    rel = path.relative_to(SRC.parents[1]) if SRC.parents[1] in path.parents \
        else path
    target = module if name is None else f"{module}.{name}"
    return f"{rel}:{lineno} → {target}"


def test_no_adjudicated_table_modules():
    """geosciml4china 不 import 任何 pymapgis 裁定表模块。"""
    bad = [hit for hit in _iter_pymapgis_imports()
           if hit[2] in FORBIDDEN_MODULES
           or any(hit[2].startswith(m + ".") for m in FORBIDDEN_MODULES)
           or "adjudicated" in hit[2].rsplit(".", 1)[-1]]
    assert not bad, "导入了 pymapgis 地质裁定表模块：\n" + \
        "\n".join(_fmt(h) for h in bad)


def test_no_legacy_semantic_or_rendering_imports():
    """正式源码不得重新依赖旧的地质语义/渲染命名空间。"""
    bad = []
    for hit in _iter_pymapgis_imports():
        module = hit[2]
        if any(module == ns or module.startswith(ns + ".")
               for ns in LEGACY_STACK_NAMESPACES):
            bad.append(hit)
    assert not bad, "旧地质语义/渲染命名空间回潮：\n" + \
        "\n".join(_fmt(h) for h in bad)


def test_no_developer_absolute_paths_in_formal_source():
    forbidden = ("D:\\JWD", "d:\\JWD", "d:/JWD", "D:/JWD", "e:\\AFH")
    bad = []
    for path in sorted(SRC.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        for token in forbidden:
            if token in text:
                bad.append(f"{path}:{token}")
    assert not bad, "开发机绝对路径：\n" + "\n".join(bad)


def test_no_adjudicated_table_accessors():
    """pair_semantics/contact_semantics（惰性裁定表访问器）零导入。"""
    bad = [hit for hit in _iter_pymapgis_imports()
           if hit[3] in FORBIDDEN_NAMES]
    assert not bad, "导入了惰性裁定表访问器：\n" + \
        "\n".join(_fmt(h) for h in bad)


def test_graphic_library_import_allowlist():
    """slib/linesty/reader 三模块的导入名全部落在公开 API 白名单内。"""
    bad = []
    for hit in _iter_pymapgis_imports():
        path, lineno, module, name = hit
        if module in ("pymapgis.slib", "pymapgis.linesty"):
            # 图形证据通道禁止私名（_aux_selects_subline 等内部结构解析
            # 由 geosciml4china 侧按公开行为镜像，不直接消费）。
            if name is not None and name.startswith("_"):
                bad.append(hit)
                continue
        if (module == "pymapgis" and name == "Writer"
                and not {"desktop", "testing"}.intersection(path.parts)):
            # Only the desktop working copy and explicit public test-fixture
            # generator may write native files; production conversion cannot.
            bad.append(hit)
            continue
        if module in ALLOWED_GRAPHIC_IMPORTS and name is not None:
            if name not in ALLOWED_GRAPHIC_IMPORTS[module]:
                bad.append(hit)
    assert not bad, "图形库消费超出公开 API 白名单：\n" + \
        "\n".join(_fmt(h) for h in bad)


def test_graphic_allowlist_gate_is_live():
    """闸自身 sanity：树内必须实际存在白名单内的图形库导入。

    防止扫描路径失效导致前三个测试空转（vacuous pass）。"""
    seen = {(m, n) for _, _, m, n in _iter_pymapgis_imports()
            if n is not None}
    assert ("pymapgis.slib", "SubgraphLib") in seen
    assert ("pymapgis.slib", "symbol_geometries") in seen
    assert ("pymapgis.linesty", "LinestyLib") in seen
