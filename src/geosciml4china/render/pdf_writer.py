"""PDF 输出引擎：将 Map IR 渲染为 PDF。

负责将渲染中间表示（IR）中的图层和规则，
结合 geological_unit_color_mapping_final.json 和 fault_rendering_styles.json，
输出为符合 DZ/T 0179 标准的地质图 PDF。
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import matplotlib
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.colors import to_rgba
import numpy as np

from geosciml4china import temporal as _temporal
from geosciml4china.render.adapters import classify_dip_value
from geosciml4china.render.ir import Layer, Map, Rule
from geosciml4china.render.symbol_engine import (
    draw_attitude,
    draw_dip_only,
    draw_double_ticks,
    draw_fault_line,
    draw_geological_boundary,
    draw_fossil_symbol,
    draw_mud_volcano,
    draw_normal_fault_ticks,
    draw_reverse_fault_teeth,
    draw_short_arrows_normal,
    draw_thrust_fault_barbs,
    draw_strike_slip_arrows,
    draw_shear_zone_hatching,
    draw_anticlinal_axis,
    draw_synclinal_axis,
)
from geosciml4china.render.aux_logic import (
    pair_strike_slip_hooks,
    strike_slip_hook_geometry,
)
from geosciml4china.render.pattern_engine import apply_pattern_to_geometries
from geosciml4china.render.pattern_engine import apply_svg_tile_pattern


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------

def _rgb(rgb: tuple[int, int, int]) -> tuple[float, float, float]:
    return (rgb[0] / 255, rgb[1] / 255, rgb[2] / 255)


# 参考纬度（米/度换算基准）：默认 39.5°N（库尔干），
# render_map_to_pdf 按图幅中心纬度自动设置（2026-09-08，支持其他图幅）
_LAT_REF_DEG = 39.5
_UNIT_SCALE: tuple[float, float] | None = None


def set_geo_latitude(lat_deg: float) -> None:
    """设置米/度换算的参考纬度（图幅中心纬度）。"""
    global _LAT_REF_DEG
    _LAT_REF_DEG = lat_deg


def set_unit_scale(unit_scale_xy: tuple[float, float] | None) -> None:
    """Set optional map-unit→metre factors for projected rendering.

    ``None`` restores the legacy geographic degree conversion.  RenderFrame
    supplies (1.0, 1.0) for projected metric targets; no native data is changed.
    """
    global _UNIT_SCALE
    if unit_scale_xy is not None:
        values = tuple(float(v) for v in unit_scale_xy)
        if len(values) != 2 or any(not math.isfinite(v) or v <= 0 for v in values):
            raise ValueError("unit_scale_xy must contain two positive finite factors")
        _UNIT_SCALE = values
    else:
        _UNIT_SCALE = None


def _geo_scale() -> tuple[float, float]:
    """返回 (X/Y map-unit→metre 因子；缺省为经纬度每度米数）。"""
    if _UNIT_SCALE is not None:
        return _UNIT_SCALE
    return 111320.0 * math.cos(math.radians(_LAT_REF_DEG)), 111320.0


def _normalize_mgis_code(code: str) -> str:
    """归一化 MapGIS 控制字符代号。"""
    if not code:
        return ""
    c = str(code)
    for ch in ["→", "↓", "↑", " ", "\x00", "\x01", "\x02", "\x03"]:
        c = c.replace(ch, "")
    # 处理 #- #= #+ 等下标上标标记
    c = c.replace("#-", "").replace("#=", "").replace("#+", "")
    c = c.replace(".", "")
    return c.strip()


# MapGIS 字号控制码：→ 正常字 / ↓ 下角标 / ↑ 上角标
# 希腊字母转 mathtext 命令（{} 结尾防止与后续字母粘连，如 \gamma{}o）
_GREEK_MT = {
    "α": r"\alpha{}", "β": r"\beta{}", "γ": r"\gamma{}", "δ": r"\delta{}",
    "ε": r"\epsilon{}", "η": r"\eta{}", "θ": r"\theta{}", "ι": r"\iota{}",
    "κ": r"\kappa{}", "λ": r"\lambda{}", "μ": r"\mu{}", "ν": r"\nu{}",
    "ξ": r"\xi{}", "ο": "o", "π": r"\pi{}", "ρ": r"\rho{}",
    "σ": r"\sigma{}", "τ": r"\tau{}", "υ": r"\upsilon{}", "φ": r"\phi{}",
    "χ": r"\chi{}", "ψ": r"\psi{}", "ω": r"\omega{}",
}


def _code_to_mathtext(code: str) -> str:
    """把含 →/↓/↑ 控制码的 MapGIS 代号转换为 mathtext（上下角标）。

    无控制码时返回纯文本（同 _normalize_mgis_code）。
    例：'→D↓3→kz↑2' → '$\\\\mathrm{D_{3}kz^{2}}$'（图面显示为 D₃kz²）。
    """
    if not code:
        return ""
    c = str(code)
    for ch in ["\x00", "\x01", "\x02", "\x03", " ", "."]:
        c = c.replace(ch, "")
    # Normalize source-form # controls into the native arrow grammar instead of
    # deleting them: #- subscript, #= normal text, #+ superscript.
    c = c.replace("#-", "↓").replace("#=", "→").replace("#+", "↑")
    c = c.strip()
    if not c:
        return ""
    if not any(m in c for m in ("→", "↓", "↑")):
        return c

    def _esc(text: str) -> str:
        return "".join(_GREEK_MT.get(ch, ch) for ch in text)

    groups: list[tuple[str, str]] = []
    mode = "n"
    buf = ""
    for ch in c:
        if ch in "→↓↑":
            if buf:
                groups.append((mode, buf))
                buf = ""
            mode = {"→": "n", "↓": "sub", "↑": "sup"}[ch]
        else:
            buf += ch
    if buf:
        groups.append((mode, buf))

    segs: list[str] = []
    has_greek = any(ch in _GREEK_MT for _, t in groups for ch in t)
    if has_greek:
        # 含希腊字母：Unicode 正文（宋体含希腊字形）+ mathtext 角标岛，
        # 避免 \gamma\delta 命令的数学间距（2026-09-08 用户：字体间距过大）
        for m, text in groups:
            if m == "sub":
                segs.append(f"$_{{{_esc(text)}}}$")
            elif m == "sup":
                segs.append(f"$^{{{_esc(text)}}}$")
            else:
                segs.append(text)
        return "".join(segs)

    for m, text in groups:
        esc = _esc(text)
        if not esc:
            continue
        if m in ("sub", "sup"):
            _p = "_" if m == "sub" else "^"
            if segs and segs[-1][:1] == _p:
                # 同型角标连排=嵌套角标（MapGIS ↑↑ 语义）：X^{a}^{b} 非法
                # mathtext → X^{{a}^{b}}（2026-10-23 巴什库尔干
                # Qp→3↑pl+Qh↑eol 实害：双重上标 ParseFatalException）
                segs[-1] = _p + "{" + segs[-1][1:] + f"{_p}{{{esc}}}" + "}"
            else:
                segs.append(f"{_p}{{{esc}}}")
        else:
            segs.append(esc)
    if not segs:
        return ""
    return "$\\mathrm{" + "".join(segs) + "}$"


# ---------------------------------------------------------------------------
# 代号标注重构（修复碎片化）
# ---------------------------------------------------------------------------

def _parse_code_fragment(frag: str) -> tuple[str, str, str]:
    """解析单个代号片段。

    Returns
    -------
    (主代号, 组名后缀, 上标) 三个部分，未出现的部分为空字符串。

    规则：
      - 'X#-N'  → 主代号 X 带下标 N（如 'C#-1' → 'C1'）
      - '#=xxx' → 组名 xxx
      - '#+xxx' → 上标 xxx
      - 纯小写字母 → 组名后缀
      - 大写字母开头 → 主代号
    """
    frag = str(frag).strip()
    if not frag:
        return "", "", ""

    # 以 # 开头的连接片段
    if frag.startswith("#="):
        return "", frag[2:], ""
    if frag.startswith("#+"):
        return "", "", frag[2:]

    # 含 # 的主代号（带下标），如 'C#-1'、'Qp#-3'、'C#-2#=P#-1'
    if "#" in frag:
        base = frag.split("#")[0]
        main, group, sup = base, "", ""
        for token in frag.split("#")[1:]:
            if token.startswith("-"):
                # A subscript belongs to the currently open main/group segment.
                if group:
                    group += token[1:]
                else:
                    main += token[1:]
            elif token.startswith("="):
                group += token[1:]
            elif token.startswith("+"):
                sup += token[1:]
            else:
                # Unknown control/text is opaque rather than silently discarded.
                return frag, "", ""
        return main, group, sup

    # 纯组名后缀（小写字母）
    if frag.islower() or (len(frag) >= 1 and frag[0].islower() and not frag[0].isupper()):
        return "", frag, ""

    # 大写字母开头 → 主代号
    return frag, "", ""


def _merge_fragment_codes(codes: list[str]) -> str:
    """将同一标注的多个片段合并为完整代号。"""
    main, sub, sup = "", "", ""
    sup_seen = set()
    for code in codes:
        m, s, u = _parse_code_fragment(code)
        if m and not main:
            main = m
        elif m and main and len(m) > len(main):
            main = m
        if s and not sub:
            sub = s
        if u and u not in sup_seen:
            sup += u
            sup_seen.add(u)

    return main + sub + sup


def _cluster_and_merge_labels(
    gdf: Any,
    eps: float = 0.006,
) -> Any:
    """将碎片化的代号标注点合并为完整标注。

    采用并查集空间聚类：将距离小于 eps 的代号片段归为一簇，
    每簇合并为一个完整代号标注，返回合并后的 GeoDataFrame。
    """
    import numpy as np

    labels = gdf[gdf["CHFCEC"] == "代号"].copy()
    other = gdf[gdf["CHFCEC"] != "代号"].copy()

    if len(labels) == 0:
        return gdf

    coords = np.array([[p.x, p.y] for p in labels.geometry])

    # 并查集
    n = len(labels)
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    # 空间聚类（O(n^2)，对 1362 点可接受）
    eps2 = eps * eps
    for i in range(n):
        xi, yi = coords[i]
        for j in range(i + 1, n):
            dx = coords[j][0] - xi
            dy = coords[j][1] - yi
            if dx * dx + dy * dy <= eps2:
                union(i, j)

    # 按簇分组
    from collections import defaultdict
    clusters = defaultdict(list)
    for idx in range(n):
        clusters[find(idx)].append(idx)

    # 合并每个簇
    merged_rows = []
    for members in clusters.values():
        codes = [labels.iloc[m]["CHFCED"] for m in members]
        merged_code = _merge_fragment_codes(codes)
        if not merged_code:
            continue
        cx = np.mean([coords[m][0] for m in members])
        cy = np.mean([coords[m][1] for m in members])
        from shapely.geometry import Point
        merged_rows.append({
            "geometry": Point(cx, cy),
            "CHFCEC": "代号",
            "CHFCED": merged_code,
        })

    import geopandas as gpd
    merged = gpd.GeoDataFrame(merged_rows, crs=gdf.crs)
    result = gpd.pd.concat([merged, other], ignore_index=True)
    return result


# ---------------------------------------------------------------------------
# 颜色映射加载
# ---------------------------------------------------------------------------

def load_color_mapping(path: str | Path = "data/geological_unit_color_mapping_final.json") -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_fault_styles(path: str | Path = "data/fault_rendering_styles.json") -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


_GZBD_OVERRIDES_PATH: str | Path = "data/gzbd_overrides.json"


def set_gzbd_overrides_path(path: str | Path) -> None:
    """切换 GZBD 裁定库路径（2026-09-15：支持跨项目渲染，
    如英吉沙幅使用其项目目录下的 gzbd_overrides.json）。"""
    global _GZBD_OVERRIDES_PATH
    _GZBD_OVERRIDES_PATH = path


def load_gzbd_overrides(path: str | Path = "") -> dict:
    """加载 GZBD 类型裁定覆盖表（段索引→修正类型，2026-09-08 用户裁定）。"""
    p = Path(path) if path else Path(_GZBD_OVERRIDES_PATH)
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except OSError:
        return {"overrides": {}, "side_overrides": {}}


# ---------------------------------------------------------------------------
# 面元归属裁定覆盖（2026-09-20 用户定：自支持判别逻辑扩展应用——修复地质数据
# 本体的编码缺陷（面元归属错误）。改正落裁定库、管线自动应用，原始 WP 永不改写；
# status=proposed 仅为推演建议（不生效），adjudicated=用户确认（生效）。
# ---------------------------------------------------------------------------
_POLYGON_OVERRIDES_PATH: str | Path = "data/polygon_attribution_overrides.json"


def set_polygon_overrides_path(path: str | Path) -> None:
    """切换面元归属裁定库路径（跨项目渲染，同 GZBD 裁定机制）。"""
    global _POLYGON_OVERRIDES_PATH
    _POLYGON_OVERRIDES_PATH = path


def load_polygon_overrides(path: str | Path = "") -> dict:
    """加载面元归属裁定覆盖表（"文件名#行号" → 改正记录）。"""
    p = Path(path) if path else Path(_POLYGON_OVERRIDES_PATH)
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except OSError:
        return {"overrides": {}}


def _norm_poly_code(c: str) -> str:
    import re as _re
    return _re.sub(r"[→↓↑.]", "", str(c)).strip()


def corrected_polygon_code(filename: str, idx: int, raw_code: str,
                           overrides: dict) -> str:
    """面元归属裁定：命中（status=adjudicated 且现状码与登记 expect 一致）时
    返回改正码，否则返回原码。expect 校验防索引漂移误改。"""
    e = (overrides.get("overrides") or {}).get(f"{filename}#{idx}")
    if not e or e.get("status") != "adjudicated":
        return raw_code
    expect = e.get("expect_code")
    if expect and _norm_poly_code(expect) != _norm_poly_code(raw_code):
        return raw_code
    return e.get("correct_code", raw_code)


def lookup_polygon_color(
    mapping: dict, filename: str, raw_code: str
) -> tuple[list[int], str, str | None] | None:
    """查询多边形图层中代号对应的颜色。

    Returns (rgb, name, pattern_name) 或 None
    """
    layer_info = mapping.get("polygon_layers", {}).get(filename)
    if not layer_info:
        return None
    units = layer_info.get("units", {})
    if raw_code in units:
        entry = units[raw_code]
        return entry["rgb"], entry.get("name", raw_code), entry.get("pattern")
    return None


def lookup_polygon_pattern_color(
    mapping: dict, filename: str, raw_code: str
) -> list[int] | None:
    """查询代号花纹颜色（配置 pattern_color，缺省 None）。"""
    layer_info = mapping.get("polygon_layers", {}).get(filename)
    if not layer_info:
        return None
    entry = layer_info.get("units", {}).get(raw_code)
    if entry:
        return entry.get("pattern_color")
    return None


def lookup_polygon_pattern_ref(
    mapping: dict, filename: str, raw_code: str
) -> dict | None:
    """查询代号 SVG 花纹引用（pattern_ref = {"family","code","color"?}，缺省 None）。"""
    layer_info = mapping.get("polygon_layers", {}).get(filename)
    if not layer_info:
        return None
    entry = layer_info.get("units", {}).get(raw_code)
    if entry:
        return entry.get("pattern_ref")
    return None


# ---------------------------------------------------------------------------
# 渲染核心
# ---------------------------------------------------------------------------

def render_polygon_layer(
    ax: Any,
    gdf: Any,
    mapping: dict,
    filename: str,
    zorder: int = 2,
    draw_labels: bool = True,
    label_field: str = "QDUECC",
    label_fontsize: float = 4.5,
) -> None:
    """渲染面状地质图层（沉积地层、侵入岩、变质岩等）。

    面要素一律不绘制边界（等效线宽 0）：地质界线由 LDZOFBA002 线图层、
    断层由断层线图层、非地层区边界由 LDZOFBB009/010 的描边负责。
    """
    layer_info = mapping.get("polygon_layers", {}).get(filename) \
        if filename is not None else None
    if filename is not None and not layer_info:
        return

    # 直接填充样式的背景图层（无单元配色表）：深部断裂/构造岩浆岩带/冰雪面
    if layer_info is not None:
        direct_fill = layer_info.get("fill")
        if direct_fill is not None and not layer_info.get("units"):
            fill_c = _rgb(direct_fill)
            alpha = layer_info.get("fill_alpha", 1.0)
            stroke = layer_info.get("stroke")
            stroke_c = _rgb(stroke) if stroke else "black"
            stroke_w = layer_info.get("stroke_width", 0.3)
            stroke_style = layer_info.get("stroke_style", "solid")
            ls = {"solid": "-", "dashed": "--", "dashdot": "-.", "dotted": ":"}.get(
                stroke_style, "-"
            )
            gdf.plot(
                ax=ax, facecolor=fill_c, edgecolor=stroke_c,
                linewidth=stroke_w, linestyle=ls, zorder=zorder, alpha=alpha,
            )
            return

    # 语义模式（2026-09-23 架构，filename=None）：逐行按 _src_file 查配色、
    # QDUECC_eff 已含覆盖裁定（覆盖库不进渲染路径）
    semantic = filename is None and "_src_file" in gdf.columns
    code_field = (layer_info or {}).get("code_field", "QDUECC")
    units = (layer_info or {}).get("units", {})
    poly_ov = None if semantic else load_polygon_overrides()

    for _, row in gdf.iterrows():
        geom = row.geometry
        if geom is None or geom.is_empty:
            continue

        fn = filename
        li = layer_info
        if semantic:
            fn = row.get("_src_file")
            li = mapping.get("polygon_layers", {}).get(fn)
            if not li:
                continue
            code_field = li.get("code_field", "QDUECC")
        raw_code = str(row.get(code_field, ""))
        if semantic:
            eff = row.get("QDUECC_eff")
            if eff is not None and eff == eff and str(eff):
                raw_code = str(eff)
        else:
            # 面元归属裁定（修复数据本体编码缺陷，2026-09-20）
            raw_code = corrected_polygon_code(fn, _idx(row, gdf), raw_code, poly_ov)
        result = lookup_polygon_color(mapping, fn, raw_code)

        if result:
            rgb, name, pattern = result
            fill_c = _rgb(rgb)
        else:
            fill_c = (0.85, 0.85, 0.85)
            pattern = None
            name = ""

        # 填充（面要素一律不描边，界线由线图层负责）
        pattern_ref = lookup_polygon_pattern_ref(mapping, fn, raw_code)
        if pattern_ref:
            # SVG 瓦片花纹（DZ/T 0179 报批稿花纹库单源，2026-09-19 用户定）
            apply_svg_tile_pattern(
                ax, geom, fill_c, pattern_ref,
                alpha=0.9, zorder=zorder,
            )
        elif pattern:
            # 花纹颜色：配置 pattern_color 优先，缺省深灰
            pcol = lookup_polygon_pattern_color(mapping, fn, raw_code)
            hatch_c = _rgb(pcol) if pcol else (0.3, 0.3, 0.3)
            apply_pattern_to_geometries(
                ax, [geom], fill_c, pattern,
                hatch_color=hatch_c,
                alpha=0.9, zorder=zorder,
                linewidth=0.0,
            )
        else:
            # 直接 PathPatch，禁止逐行 geopandas.plot()（2026-10-25 profile：
            # geopandas plot_series 每行 draw_idle 一次，整幅已有图元随之
            # 重画——柯坪 354 次 canvas draw/118s，PDF+PNG 本身仅 4.6s）。
            # 与原异常回退同路径，几何/颜色/alpha/zorder 不变。
            from shapely.geometry import Polygon, MultiPolygon

            from geosciml4china.render.pattern_engine import _polygon_path_patch

            def _draw(poly):
                p = _polygon_path_patch(
                    poly,
                    facecolor=fill_c, edgecolor="none",
                    linewidth=0.0, alpha=0.9, zorder=zorder,
                )
                ax.add_patch(p)

            if isinstance(geom, MultiPolygon):
                for g in geom.geoms:
                    _draw(g)
            elif isinstance(geom, Polygon):
                _draw(geom)
            # 保留 geopandas plot_series(aspect="auto", autolim=True) 的
            # 坐标轴语义，但不继承 draw_idle：地理 CRS 按该面中心纬度
            # 设置纵横比并即时 autoscale（后续符号尺寸依赖当前轴限）。
            _crs = getattr(gdf, "crs", None)
            if _crs and _crs.is_geographic:
                _y0 = (geom.bounds[1] + geom.bounds[3]) / 2.0
                ax.set_aspect(1.0 / math.cos(math.radians(_y0)))
            else:
                ax.set_aspect("equal")
            ax.autoscale_view()

        # 标注（代号含希腊字母时用 Times New Roman——比例希腊字形紧凑，
        # 避免宋体全宽希腊字形的间距问题，2026-09-08 用户：侵入岩字体间距偏大）
        if draw_labels and raw_code:
            label = _code_to_mathtext(raw_code)
            if label:
                rep = geom.representative_point()
                has_greek = any("Ͱ" <= ch <= "Ͽ" for ch in label)
                ax.text(
                    rep.x, rep.y, label,
                    fontsize=label_fontsize, ha="center", va="center",
                    fontfamily="Times New Roman" if has_greek else None,
                    zorder=zorder + 10,
                    bbox=dict(boxstyle="round,pad=0.05",
                              fc="white", ec="none", alpha=0.5),
                )


def _idx(row, gdf):
    """安全获取行的整数索引。"""
    try:
        return gdf.index.get_loc(row.name)
    except (KeyError, TypeError):
        return 0


# ---------------------------------------------------------------------------
# 不整合界线双线渲染（实线 + 年轻侧平行线）
# ---------------------------------------------------------------------------

# Compatibility exports for existing calibrate/semantics imports.  Parsing and
# interval ordering have one implementation in semantics.temporal.
_ERA_TOKENS = _temporal._ERA_TOKENS


def _unit_age_rank(code: str) -> float | None:
    return _temporal.unit_age_rank(code)


def _legacy_degrees_to_map_units(value: float) -> float:
    """Convert a legacy degree-calibrated distance to current map units."""
    if _UNIT_SCALE is None:
        return float(value)  # exact legacy identity behavior, including float repr
    return float(value) * 111320.0 / _geo_scale()[1]


def _younger_side(
    coords: list,
    poly_gdf: Any,
    probe_dist: float | None = None,
    n_samples: int = 7,
) -> str:
    """Return a younger side only when every paired probe strictly entails it.

    No-data, degenerate geometry, Quaternary-only cover, overlapping polygons,
    parent/child ages (C versus C2), equal ages and mixed directions all return
    ``""``.  Scalar medians and the historical default ``left`` are forbidden.
    """
    if probe_dist is None:
        probe_dist = _legacy_degrees_to_map_units(0.0012)
    from shapely.geometry import Point

    pts = np.array(coords, dtype=float)
    if len(pts) < 2:
        return ""
    diffs = np.diff(pts, axis=0)
    seg_lens = np.sqrt((diffs ** 2).sum(axis=1))
    cum = np.concatenate([[0], np.cumsum(seg_lens)])
    total = cum[-1]
    if total < 1e-10:
        return ""

    sindex = poly_gdf.sindex
    geoms = poly_gdf.geometry.values
    ages = poly_gdf["_age"].values
    import re as _re
    codes = (poly_gdf["QDUECC"].astype(str).map(
        lambda c: _re.sub(r"[→↓↑]", "", c)).values
        if "QDUECC" in poly_gdf.columns else np.array([""] * len(poly_gdf)))
    is_bed = np.array([(a is not None and float(a) < 1300) or c == "Qp1X"
                       for a, c in zip(ages, codes)])

    def _span_at(x: float, y: float):
        point = Point(x, y)
        spans = set()
        for idx in sindex.query(point, predicate="intersects"):
            geom = geoms[idx]
            if not (geom.contains(point) or geom.touches(point)) or not is_bed[idx]:
                continue
            span = _temporal.age_span_from_code(str(codes[idx]))
            if span is not None:
                spans.add(tuple(span))
        # Multiple overlapping host polygons are not a unique observation.
        return next(iter(spans)) if len(spans) == 1 else None

    relations = set()
    for i in range(n_samples):
        distance = total * (i + 0.5) / n_samples
        segment = int(np.searchsorted(cum, distance)) - 1
        segment = max(0, min(segment, len(pts) - 2))
        segment_length = seg_lens[segment]
        if segment_length < 1e-10:
            return ""
        fraction = (distance - cum[segment]) / segment_length
        point = pts[segment] * (1 - fraction) + pts[segment + 1] * fraction
        tangent = (pts[segment + 1] - pts[segment]) / segment_length
        normal = np.array([-tangent[1], tangent[0]])
        left = _span_at(point[0] + normal[0] * probe_dist,
                        point[1] + normal[1] * probe_dist)
        right = _span_at(point[0] - normal[0] * probe_dist,
                         point[1] - normal[1] * probe_dist)
        relation = _temporal.compare_interval_sets([left], [right])
        if relation not in (_temporal.IntervalOrder.LEFT_YOUNGER,
                            _temporal.IntervalOrder.RIGHT_YOUNGER):
            return ""
        relations.add(relation)
    if len(relations) != 1:
        return ""
    return "left" if relations == {_temporal.IntervalOrder.LEFT_YOUNGER} else "right"


def _unconformity_offset_map_units() -> float:
    """Legacy 0.001-degree unconformity offset in current map units.

    Identity rendering remains exactly 0.001 degrees.  A metric projected frame
    receives 111.32 m instead of 0.001 m, which would collapse the secondary
    dotted/dashed line onto the solid contact.
    """
    return _legacy_degrees_to_map_units(0.001)


def _draw_parallel_offset(
    ax: Any,
    coords: list,
    side: str,
    style: str,
    rgb: list,
    width: float,
    offset_dist: float = 0.004,
    dash_pattern: tuple[float, ...] | None = None,
    capstyle: str = "butt",
    zorder: int = 10,
) -> None:
    """在指定一侧绘制平行偏移线（style: dotted/dashed）。

    dash_pattern 给出时覆盖 style（(on, off)，单位为线宽倍数）。
    """
    if side not in ("left", "right"):
        return
    from shapely.geometry import LineString, MultiLineString

    line = LineString(coords)
    d = offset_dist if side == "left" else -offset_dist
    try:
        off = line.offset_curve(d)
    except (AttributeError, TypeError):
        off = line.parallel_offset(abs(d), "left" if d > 0 else "right")

    if dash_pattern:
        ls = (0, tuple(dash_pattern))
    else:
        ls = {"solid": "-", "dashed": "--", "dashdot": "-.", "dotted": ":"}.get(style, ":")
    c = _rgb(rgb)

    def _plot(geom):
        xs = [p[0] for p in geom.coords]
        ys = [p[1] for p in geom.coords]
        ax.plot(xs, ys, color=c, linewidth=width, linestyle=ls, zorder=zorder,
                solid_capstyle=capstyle, dash_capstyle=capstyle)

    if isinstance(off, MultiLineString):
        for g in off.geoms:
            _plot(g)
    elif not off.is_empty:
        _plot(off)


def _norm_contact_sem(v) -> str:
    """接触语义规范化（2026-10-03 渲染基于地质语义）：剥「（先验建议→xx）」
    后缀，变体名（「角度不整合界线」）归规范键——line_styles 语义键查表。"""
    if not isinstance(v, str) or not v:
        return ""
    v = v.split("（先验建议")[0].strip()
    if "；" in v:  # 复合建议标签（「整合接触;断层接触」）取首语义
        v = v.split("；", 1)[0].strip()
    if ";" in v:
        v = v.split(";", 1)[0].strip()
    return {"角度不整合界线": "角度不整合",
            "平行不整合界线": "平行不整合",
            "侵入接触界线": "侵入接触",
            # 双建议规范形（「不整合或平行不整合（先验建议→04/24）」剥后缀
            # 后的归并键）——176 案 4 段无样式隐形缺陷修复
            "不整合或平行不整合": "不整合接触",
            # 岩相接触（2026-10-15 用户裁定：组内连续段间/同单元、码非整合
            # 的接触）渲染样式参照岩性渐变接触——别名归并到渐变键
            "岩相接触": "岩性过渡渐变界线"}.get(v, v)


# CGI contactType（接口二继承语义，codebook 转换产物）→ 样式键
# （2026-10-07 用户裁定：第三接口渲染按第二接口继承的地质语义进行——
# 176 按整合接触渲染；depositional/nil 等宽义类回退 sem_label 精化）
_CONTACTTYPE_TO_SEM = {
    "conformable_contact": "整合接触",
    "disconformable_contact": "平行不整合",
    "angular_unconformable_contact": "角度不整合",
    "unconformable_contact": "不整合接触",
}


def _boundary_type_key(row, default: str = "") -> str:
    """界线样式键解析：接口二继承语义（contactType）优先——结构性不整合类
    （整合/平行不整合/角度不整合/不整合接触）直接命中；宽义或缺失时回退
    sem_label 归一（实测/第四系/侵入/推测/冰雪等精化键）。
    2026-10-15 岩相接触案：contactType=conformable（整合域宽义词）会吞掉
    段级细分——sem_label 归一到「岩性过渡渐变界线」等细分键时优先于宽义
    contactType（GML 词粗化不反向抹平渲染细分）。"""
    _sl = _norm_contact_sem(row.get("sem_label"))
    if _sl in ("岩性过渡渐变界线",):
        return _sl
    ct = str(row.get("contactType") or "").strip().replace(" ", "_")
    if ct and ct in _CONTACTTYPE_TO_SEM:
        return _CONTACTTYPE_TO_SEM[ct]
    return _sl


def render_line_layer(
    ax: Any,
    gdf: Any,
    mapping: dict,
    filename: str,
    zorder: int = 10,
    context_polygons: Any = None,
    render_evidence: dict | None = None,
) -> None:
    """渲染线状图层（地质界线、水系等）。"""
    layer_info = mapping.get("line_layers", {}).get(filename)
    if not layer_info:
        # 未知线图层，默认灰色
        for geom in gdf.geometry:
            if geom is None or geom.is_empty:
                continue
            coords = list(geom.coords)
            ax.plot([c[0] for c in coords], [c[1] for c in coords],
                    color="gray", linewidth=0.2, zorder=zorder)
        return

    role = layer_info.get("role", "")
    type_field = layer_info.get("type_field")
    line_styles = layer_info.get("line_styles", {})

    if type_field and line_styles:
        # 语义模式（2026-09-23 架构）：GZBD_eff/younger_side 已在 L1 落定，
        # 覆盖库不进渲染路径；status==excluded ↔ cartographic_errors 剔除
        # 2026-10-03 渲染完全基于地质语义：sem_label 在场即语义查表——
        # 变体名（「角度不整合界线」）与「（先验建议→xx）」后缀规范化后查
        use_eff = "sem_label" in gdf.columns or "GZBD_eff" in gdf.columns
        if "sem_label" in gdf.columns:
            gzbd_overrides, side_overrides, carto_errors = {}, {}, {}
        elif use_eff:
            gzbd_overrides, side_overrides, carto_errors = {}, {}, {}
        else:
            gzbd_ov = load_gzbd_overrides()
            gzbd_overrides = gzbd_ov.get("overrides", {})
            side_overrides = gzbd_ov.get("side_overrides", {})
            # 制图误差段（用户裁定，2026-09-13）：不参与标定与渲染语义，整段剔除
            carto_errors = gzbd_ov.get("cartographic_errors", {})
        for idx, row in gdf.iterrows():
            geom = row.geometry
            if geom is None or geom.is_empty:
                continue
            if use_eff:
                if str(row.get("status")) == "excluded":
                    continue
                if "sem_label" in gdf.columns:
                    # 接口三按接口二继承语义渲染（2026-10-07 用户裁定）：
                    # contactType 优先，sem_label 归一回退
                    type_val = _boundary_type_key(row)
                    side_eff = row.get("younger_side")
                else:
                    _eff = row.get("GZBD_eff")
                    type_val = (str(_eff) if (isinstance(_eff, str) and _eff)
                                else str(row.get(type_field, "")))
                    side_eff = row.get("younger_side")
            else:
                if str(idx) in carto_errors:
                    continue
                type_val = str(row.get(type_field, ""))
                # 用户裁定覆盖（年代连续性复核，2026-09-08）
                type_val = gzbd_overrides.get(str(idx), type_val)
                side_eff = None
            if isinstance(type_val, dict):
                type_val = type_val.get("correct", type_val.get("gzbd", type_val))
            style = line_styles.get(type_val)
            if not style:
                is_unresolved_contact = (
                    filename == "LDZOFBA002.WL"
                    and str(row.get("contactType") or "").strip().lower()
                    in ("unknown", "pending")
                )
                if is_unresolved_contact:
                    # Preserve unresolved geometry without assigning a geological
                    # line-style meaning. A neutral solid grey line is deliberately
                    # distinct from inferred, lithofacies and unconformity symbols.
                    neutral_rgb = [110, 110, 110]
                    coords = list(geom.coords)
                    draw_geological_boundary(
                        ax, coords, color=neutral_rgb, width=0.25, style="solid",
                        zorder=zorder,
                    )
                    if render_evidence is not None:
                        render_evidence.setdefault("unresolved_contacts", []).append({
                            "feature_id": str(row.get("contact_id") or idx),
                            "display_label": str(type_val or ""),
                            "semantic": "",
                            "render_mode": "neutral_unresolved",
                            "rgb": neutral_rgb,
                            "width": 0.25,
                            "linestyle": "solid",
                        })
                elif render_evidence is not None:
                    # A decided semantic with no style is an explicit render gap,
                    # not an unresolved contact and not a licence to guess styling.
                    render_evidence.setdefault("missing_semantic_styles", []).append({
                        "feature_id": str(row.get("contact_id") or idx),
                        "semantic": str(type_val or ""),
                        "contactType": str(row.get("contactType") or ""),
                        "render_mode": "missing_style_not_drawn",
                    })
                continue
            coords = list(geom.coords)
            rgb = style.get("rgb", [100, 100, 100])
            width = style.get("width", 0.3)
            ls = style.get("style", "solid")

            # LDZOFBA002 不整合界线：实线 + 年轻侧平行线（角度不整合点线 /
            # 平行不整合断线；2026-10-03 语义键替代原 04/24 码键）
            if (
                filename == "LDZOFBA002.WL"
                and type_val in ("角度不整合", "平行不整合", "04", "24")
                and context_polygons is not None
            ):
                offset_map_units = _unconformity_offset_map_units()
                artists_before = len(ax.lines)
                draw_geological_boundary(
                    ax, coords, color=rgb, width=width, style="solid", zorder=zorder,
                )
                if side_eff in ("left", "right"):
                    side, direction_source = side_eff, "product_younger_side"
                elif side_overrides.get(str(idx)) in ("left", "right"):
                    side, direction_source = side_overrides[str(idx)], "explicit_side_override"
                else:
                    side = _younger_side(coords, context_polygons)
                    direction_source = "strict_age_intervals" if side else ""
                if side in ("left", "right"):
                    if type_val in ("角度不整合", "04"):
                        # 角度不整合：圆点线（点径 ×1.5、点距 ×2）
                        _draw_parallel_offset(
                            ax, coords, side, "dotted", rgb,
                            max(width - 0.15, 0.25) * 1.5,
                            offset_dist=offset_map_units,
                            dash_pattern=(0.01, 3.3), capstyle="round", zorder=zorder,
                        )
                    else:
                        # 平行不整合：断线（断长 ×2、间距 ×1.5）
                        _draw_parallel_offset(
                            ax, coords, side, "dashed", rgb,
                            max(width - 0.15, 0.25),
                            offset_dist=offset_map_units,
                            dash_pattern=(7.4, 2.4), zorder=zorder,
                        )
                secondary_artists = max(0, len(ax.lines) - artists_before - 1)
                if render_evidence is not None:
                    render_evidence.setdefault("unconformities", []).append({
                        "feature_id": str(row.get("contact_id") or idx),
                        "semantic": type_val,
                        "younger_side": side,
                        "direction_source": direction_source,
                        "render_status": ("rendered" if side and secondary_artists >= 1
                                          else "unresolved_direction"),
                        "offset_map_units": offset_map_units,
                        "secondary_artists": secondary_artists,
                    })
                continue

            # 特殊处理褶皱
            if role == "褶皱":
                if type_val == "02":
                    draw_anticlinal_axis(ax, coords, color=rgb, width=width)
                elif type_val == "03":
                    draw_synclinal_axis(ax, coords, color=rgb, width=width)
                else:
                    draw_geological_boundary(ax, coords, color=rgb, width=width, style=ls, zorder=zorder)
            else:
                draw_geological_boundary(
                    ax, coords, color=rgb, width=width, style=ls, zorder=zorder,
                    dash_pattern=style.get("dash_pattern"),
                    capstyle=style.get("capstyle", "butt"),
                )
    else:
        # 无类型分类的线图层
        rgb = layer_info.get("rgb", [100, 100, 100])
        width = layer_info.get("width", 0.3)
        ls = layer_info.get("style", "solid")
        for geom in gdf.geometry:
            if geom is None or geom.is_empty:
                continue
            coords = list(geom.coords)
            draw_geological_boundary(ax, coords, color=rgb, width=width, style=ls, zorder=zorder)


# 断层类型逐段裁定覆盖库（2026-09-25 用户定）：fault_type_overrides[_yingjisha].json，
# 原始码不改写；status=adjudicated + original 现码一致（expect 防漂移）→ effective 生效
_FAULT_TYPE_OVERRIDES_PATH: str | Path = ""
_fault_type_overrides: dict = {}


def set_fault_type_overrides_path(path: str | Path) -> None:
    global _FAULT_TYPE_OVERRIDES_PATH, _fault_type_overrides
    _FAULT_TYPE_OVERRIDES_PATH = str(path) if path else ""
    try:
        with open(_FAULT_TYPE_OVERRIDES_PATH, encoding="utf-8") as f:
            _fault_type_overrides = json.load(f).get("overrides", {})
    except OSError:
        _fault_type_overrides = {}


def render_fault_layer(
    ax: Any,
    gdf: Any,
    fault_styles: dict,
    type_field: str = "GZEEB",
    zorder: int = 15,
    draw_dip_labels: bool = True,
    context_polygons: Any = None,
    label_seg_ids: bool = False,
    render_evidence: dict | None = None,
) -> None:
    """渲染断层图层（带装饰）。

    渲染逻辑（2026-09-04 定）：
    - 线宽按 GZEEE（规模级别）：fault_styles["width_by_gzeee"]；
    - 线型按 GZEEB（断层类型）：fault_types[...].line / decoration；
    - 侧向装饰：仅使用显式side；时代区间不用于推断断层盘侧或倾向。
    """
    fault_types = fault_styles.get("fault_types", {})
    # 语义样式表（2026-10-03 渲染按地质语义进行）：标定 structural_type →
    # 样式优先，码级 fault_types 回退
    semantic_types = fault_styles.get("semantic_types", {})
    # CGI faultType（lite SDS 标准字段，空格形标签）→ 语义样式表键
    # （GeoSciML 原生样式通道，2026-10-06）
    _FAULTTYPE_TO_SEM = {
        "fault": "断层泛称",
        "reverse fault": "逆断层",
        "normal fault": "正断层",
        "thrust fault": "推覆体边界",
        "strike slip fault": "走滑断层",
        "dextral strike slip fault": "右型走滑断层",
        "sinistral strike slip fault": "左型走滑断层",
    }
    dip_label_cfg = fault_styles.get("dip_label", {})
    # enabled=false 时整层关闭倾角注记（2026-09-05 用户定：kurgan_faults_bare 不画 GZECE 倾角）
    if not dip_label_cfg.get("enabled", True):
        draw_dip_labels = False
    dip_field = dip_label_cfg.get("field", "GZECE")
    dip_skip_zero = dip_label_cfg.get("skip_zero", True)
    dip_fontsize = dip_label_cfg.get("fontsize", 4.5)
    dip_color = dip_label_cfg.get("color", [180, 0, 0])

    width_cfg = fault_styles.get("width_by_gzeee", {})
    width_field = width_cfg.get("field", "GZEEE")
    width_map = width_cfg.get("widths", {})
    width_default = width_cfg.get("default")

    # 断层名称注记：每条命名断层只在最长分段上标注一次
    name_best: dict[str, tuple[float, Any]] = {}
    if "GZEAB" in gdf.columns:
        for idx, row in gdf.iterrows():
            nv = str(row.get("GZEAB") or "").strip()
            if nv and row.geometry is not None and not row.geometry.is_empty:
                seg_len = row.geometry.length
                if nv not in name_best or seg_len > name_best[nv][0]:
                    name_best[nv] = (seg_len, idx)
    name_label_rows = {v[1] for v in name_best.values()}

    for idx, row in gdf.iterrows():
        geom = row.geometry
        if geom is None or geom.is_empty:
            continue
        coords = list(geom.coords)

        type_val = str(row.get(type_field, ""))
        # 断层类型逐段裁定覆盖（2026-09-25 用户裁定，原始码不改写）：
        # status=adjudicated 且 original 与现码一致（expect 防漂移）时以 effective 生效。
        # **二维分层语义（2026-09-25 用户定，并行不冲突）**：
        # 证据级别层（实测/推测）→ 虚线 [4,2]；结构类型层（正/逆/推覆/走滑…）
        # → 颜色与装饰——evidence_class=推测 时虚线化，structural_type 给定时
        # 以结构类型取色/装饰（未定则回落原码/04 样式）
        _ov = _fault_type_overrides.get(str(_idx(row, gdf)))
        # 2026-10-03 用户裁定：严格按标定结构语义渲染——证据层不覆盖结构
        # 线型（原 evidence_class=推测 全局虚线叠加致推覆体边界 71 段/
        # 活动断层 10 段/逆断层 2 段线型失格）；推测断层语义自带虚线
        # 样式 [4,2]，证据层不再重复编码。覆盖库逐段裁定仍可叠加覆盖
        _evidence_dash = None
        if _ov and _ov.get("status") == "adjudicated" \
                and str(_ov.get("original")) == type_val:
            type_val = str(_ov.get("effective", type_val))
            if _ov.get("evidence_class") == "推测":
                _evidence_dash = [4, 2]
            if _ov.get("structural_type"):
                type_val = str(_ov["structural_type"])  # 结构类型层优先生效
        # 语义优先：标定 structural_type 命中语义样式表即用；否则回落码级样式
        _sem = str(row.get("structural_type") or "")
        ftype = semantic_types.get(_sem) if _sem else None
        if not ftype:
            # GeoSciML 原生通道（2026-10-06 用户裁定「渲染引擎基于 GeoSciML」）：
            # lite SDS 视图标准字段 faultType/observationMethod（CGI 词表，
            # 任意纪元 GML 均在）→ 语义样式——structural_type 桥接列缺席的
            # 旧 GML（如 2026-09 版 kurgan_geosciml_full.gml）据此正确渲染
            _ftv = str(row.get("faultType") or "").strip().lower()
            if _ftv == "fault":
                # generic fault：description 结构语义优先（复活/活动等不属
                # CGI faultType 的结构语义经 gml:description 出站——
                # 「K2Y,EK；复活断层」→ 复活断层样式），其后才落泛称
                _sem2 = ""
                _desc = str(row.get("description") or "")
                for _mk in ("复活断层", "活动断层"):
                    if _mk in _desc:
                        _sem2 = _mk
                        break
                if not _sem2:
                    _sem2 = "断层泛称"
            else:
                _sem2 = _FAULTTYPE_TO_SEM.get(_ftv, "")
            if _sem2:
                ftype = semantic_types.get(_sem2)
            if not ftype and _ftv and _ftv != "fault":
                # 语义样式表无该条目时按词表默认（VOCAB 键形：thrust_fault 等）
                ftype = fault_types.get(_ftv.replace(" ", "_"))
            # 证据层虚线（CGI observationMethod：indirect method = 推测）
            if _evidence_dash is None:
                _om = str(row.get("observationMethod") or "").strip().lower()
                if _om == "indirect method":
                    _evidence_dash = [4, 2]
        if not ftype:
            ftype = fault_types.get(type_val)
        if not ftype:
            # 默认断层样式
            draw_fault_line(ax, coords, color=(220, 20, 20), width=0.5, style="solid", zorder=zorder)
            continue

        line_cfg = ftype.get("line", {})
        rgb = line_cfg.get("rgb", [220, 20, 20])
        width = line_cfg.get("width", 0.6)
        # 2026-10-02 geosciml 渲染优化：GZEEE 为制图性规模字段，GeoSciML
        # SDS 帧无此列——列缺失时保留样式裁定线宽（07→0.7、28/41→0.8，
        # 用户裁定 0.7 规格）；legacy MapGIS 层 GZEEE 在场 → 原缩放路径不变
        if width_map and width_field in gdf.columns:
            width = width_map.get(
                str(row.get(width_field, "")),
                width_default if width_default is not None else width,
            )
        style = line_cfg.get("style", "solid")

        draw_fault_line(
            ax, coords, color=rgb, width=width, style=style, zorder=zorder,
            dash_pattern=(_evidence_dash if _evidence_dash is not None
                          else line_cfg.get("dash_pattern")),
        )

        # 装饰
        decoration = ftype.get("decoration")
        if decoration and isinstance(decoration, dict):
            dtype = decoration.get("type", "")

            # Side-dependent decorations require an explicit cartographic side.
            # Age order alone cannot prove hanging wall/footwall or dip direction.
            side_dependent = dtype in (
                "reverse_fault_marks", "thrust_teeth", "short_ticks",
                "reverse_fault_teeth")
            hang = foot = None
            if side_dependent:
                explicit_side = decoration.get("side")
                if explicit_side not in ("left", "right"):
                    if render_evidence is not None:
                        render_evidence.setdefault("fault_decorations", []).append({
                            "feature_id": str(row.get("fault_id") or row.get("contact_id") or idx),
                            "semantic": str(type_val or ""),
                            "decoration_type": dtype,
                            "side": "",
                            "render_status": "suppressed_unresolved_side",
                            "reason": "side-dependent symbol requires explicit side; age rank is not dip evidence",
                        })
                    continue  # The neutral/base fault line is already drawn.
                hang = explicit_side
                foot = "right" if explicit_side == "left" else "left"

            if dtype == "normal_fault_ticks":
                draw_normal_fault_ticks(
                    ax, coords,
                    side=decoration.get("side", "left"),
                    color=decoration.get("rgb", rgb),
                )
            elif dtype == "reverse_fault_teeth":
                # 逆断层/推覆体边界：尖三角齿（正三角形、底边接线上边界）。
                # side 配置优先（固定侧，相对线数字化方向的 left/right）；
                # 未配置时用盘侧判定（上盘=老地层一侧）。
                draw_reverse_fault_teeth(
                    ax, coords,
                    side=decoration.get("side") or hang,
                    color=decoration.get("rgb", rgb),
                    filled=decoration.get("filled", True),
                    tooth_length_frac=decoration.get("tooth_length_frac", 0.004),
                    spacing_frac=decoration.get("spacing_frac", 0.008),
                    line_lw_pt=width,
                )
            elif dtype == "reverse_fault_marks":
                # 逆断层：双短线（下盘侧）+ 短箭头（上盘侧）
                draw_double_ticks(
                    ax, coords, side=foot,
                    color=decoration.get("rgb", rgb),
                )
                draw_short_arrows_normal(
                    ax, coords, side=hang,
                    color=decoration.get("rgb", rgb),
                )
            elif dtype == "short_ticks":
                # 复活断层：实线+一侧短线（side 配置优先，否则老地层一侧）
                draw_normal_fault_ticks(
                    ax, coords,
                    side=decoration.get("side") or hang,
                    color=decoration.get("rgb", rgb),
                    tick_length_frac=decoration.get("tick_length_frac", 0.003),
                    spacing_frac=decoration.get("spacing_frac", 0.008),
                )
            elif dtype == "thrust_teeth":
                draw_thrust_fault_barbs(
                    ax, coords,
                    side=hang,
                    color=decoration.get("rgb", rgb),
                    barb_count=decoration.get("barb_count", 2),
                )
            elif dtype == "strike_slip_arrows":
                draw_strike_slip_arrows(
                    ax, coords,
                    sense=decoration.get("sense"),
                    color=decoration.get("rgb", rgb),
                )
            elif dtype == "shear_zone_hatching":
                draw_shear_zone_hatching(
                    ax, coords,
                    color=decoration.get("rgb", rgb),
                )

        # 倾角标注
        if draw_dip_labels and dip_field in row:
            dip_val = row[dip_field]
            try:
                dip = float(dip_val) if dip_val is not None else 0
            except (ValueError, TypeError):
                dip = 0
            if dip > 0 or not dip_skip_zero:
                # 取断层中点标注
                mid_idx = len(coords) // 2
                mx, my = coords[mid_idx]
                draw_dip_only(ax, mx, my, dip, color=dip_color, fontsize=dip_fontsize)

        # 断层名称注记（F9/F48/F50，每条断层仅最长分段标注一次）
        if idx in name_label_rows:
            mid_idx = len(coords) // 2
            mx, my = coords[mid_idx]
            ax.text(
                mx, my, str(row["GZEAB"]).strip(),
                fontsize=5.0, color=_rgb(dip_color),
                ha="center", va="bottom", zorder=zorder + 2,
                fontweight="bold",
                bbox=dict(boxstyle="round,pad=0.1", fc="white", ec="none", alpha=0.6),
            )

        # 段 id 标注（检核定位用，临时开关）
        if label_seg_ids:
            mid_idx = len(coords) // 2
            mx, my = coords[mid_idx]
            ax.text(
                mx, my, str(idx),
                fontsize=3.0, color=(0.35, 0.35, 0.7),
                ha="left", va="bottom", zorder=zorder + 3,
            )


_FAULT_AUX_ASSOC_PATH: str | Path = "fault_aux_point_association.csv"


def set_fault_aux_assoc_path(path: str | Path) -> None:
    """切换断层辅助点归属表路径（2026-09-15：支持跨项目渲染，
    如英吉沙幅使用其项目目录下的 fault_aux_yingjisha.csv）。"""
    global _FAULT_AUX_ASSOC_PATH
    _FAULT_AUX_ASSOC_PATH = path


def render_fault_aux_layer(
    ax: Any,
    faults_gdf: Any,
    aux_gdf: Any,
    assoc_path: str | Path = "",
    zorder: int = 16,
    color: tuple[int, int, int] = (180, 0, 0),
    dip_fontsize: float = 3.5,
    pair_gap_m: float = 120.0,
    arrow_len_px: float = 16.0,
    pair_len_px: float = 8.0,
    barb_len_px: float = 7.0,
    meters_per_px: float | None = None,
    label_ids: Any = None,
    label_1281_ids: bool = False,
    assoc_from: str = "csv",
) -> None:
    """渲染断层辅助点（用户 2026-09-05 定稿逻辑 v4）。

    数据来源：LDZOFBB099.WT 断层辅助点 + fault_aux_point_association.csv
    （角度约束最近段法归属表，aux_idx → seg_idx）。

    - 注释点（带倾角数字）：**仅标注倾角**（不画箭头）；
    - 1894 号子图点（2026-09-06 新逻辑）：旋转角 θ 从 y 轴逆时针量取，
      符号方向 u=(-sinθ,cosθ)；自子图点沿 -u 反向延伸与所属断层相交，
      从交点沿 +u 拉**带燕尾箭头的线**，总长 arrow_len_px 像素（默认 20）；
    - 1281 号子图点（2026-09-21 用户定稿）：固定「=」符号——垂直于所属
      断层、自断层引出、指向双短线符号点；锚点 = 反向射线与所属断层的
      交点（无交点改正向，再退足点），方向 = Q 处图面法线（指向子图点侧）；
    - 238/239 走滑钩（2026-09-25 用户定渲染规格，程序化几何）：自钩点向
      断层引垂线，垂足=对应断层端点；钩线自钩点引出，**平行于垂足处断层
      走向**（局部切向），**背向对侧钩垂足**（a 指向 d→c、b 指向 c→d——
      一对钩线背向而指，方向经用户指正定版）；端部钩刺**背向断层**。
      钩对由 pair_strike_slip_hooks 同段异侧最近配对；无配对/退化时退回
      2026-09-07 角度画法（子图角逆时针、238/239 折刺分侧）；

    所有连接线在连接点处**严格与断层垂直**（按足点切向的法线定向，
    指向子图点一侧）。长度按图面像素定义，经米制换算（区分经/纬度
    每度米数），不随缩放与经纬比例失真。
    """
    import pandas as pd

    if faults_gdf is None or aux_gdf is None or len(aux_gdf) == 0:
        return
    if assoc_from == "properties":
        # 语义 GeoJSON 模式（2026-09-23 架构）：归属语义已在要素属性中
        # （_src_id=aux_idx/seg_idx 原行号锚），不再读 assoc CSV
        assoc = pd.DataFrame(aux_gdf.drop(columns="geometry"))
        assoc["aux_idx"] = aux_gdf["_src_id"].astype(int)
        assoc = assoc[assoc["kind"].notna()]
    else:
        try:
            assoc = pd.read_csv(assoc_path if assoc_path else _FAULT_AUX_ASSOC_PATH)
        except OSError:
            return
    label_ids = {int(v) for v in (label_ids or ())}

    c = _rgb(color)
    if assoc_from == "properties" and "_src_id" in faults_gdf.columns:
        # 语义模式：seg_idx=原行号锚——按 _src_id 排序并校验连续 0..N-1
        _fs = faults_gdf.assign(_o=faults_gdf["_src_id"].astype(int)
                                ).sort_values("_o")
        fgeoms = _fs.geometry.values
        if list(_fs["_o"]) != list(range(len(_fs))):
            raise ValueError("faults._src_id 非连续 0..N-1，seg_idx 定位不安全")
    else:
        fgeoms = faults_gdf.geometry.values
    n_seg = len(fgeoms)
    # 米/度换算（图幅纬度 ~39.5°N）
    LAT_M = _geo_scale()[1]
    LON_M = _geo_scale()[0]
    gap = pair_gap_m / LON_M

    # 像素长度 → 地面米：优先用调用方按最终图幅几何算好的 meters_per_px
    # （渲染时 xlim/轴宽尚未定稿，运行时估计会失真）
    if meters_per_px is None:
        x0, x1 = ax.get_xlim()
        try:
            w_px = ax.get_window_extent().width
        except Exception:
            w_px = 0
        if not w_px:
            w_px = ax.figure.get_size_inches()[0] * ax.figure.dpi
        meters_per_px = (x1 - x0) * LON_M / w_px if w_px else 30.0

    arrow_len_m = arrow_len_px * meters_per_px
    pair_len_m = pair_len_px * meters_per_px
    barb_len_m = barb_len_px * meters_per_px

    def _display_tan_norm(coords, qx, qy, px=None, py=None):
        """图面切向/法线。

        **视觉硬不变量（2026-09-21 用户定）：断层上盘运动方向指示双短线与
        所属断层垂直，是可视化视觉必须满足的要求，与坐标系无关**——垂直性以
        最终显示图面（屏幕/纸面）为准，故定向须在显示坐标空间构造（本管线
        显示空间 = 度制等比图面，aspect="equal"；若改投影坐标系或非等比
        显示，构造空间须随之切换，不变量不变）。
        （2026-09-20 用户核验：米制方向经经纬不等比投影后，对角走向断层上
        符号与断层的图面夹角失真至 ~80°。）
        返回 (t_m, n_m)：米制向量，经 /LON_M /LAT_M 投影后分别与图面切向、
        图面法线同向；给定点 (px,py) 时 n_m 指向该侧。"""
        # 2026-09-21 用户核验修正：切向须取 Q 的**实际落段**（投影定位）——
        # 原「最近折点起算段」在 Q 靠近段末折点时错取下一折线段（差一折点），
        # 密折弧形断层上致双短线斜交（58/164，最大 76.6°）
        import numpy as _np
        from shapely.geometry import LineString as _LSt, Point as _Pt
        _line = _LSt(coords)
        _s = _line.project(_Pt(qx, qy))
        _c = _np.array(coords, dtype=float)
        _seglen = _np.sqrt(((_np.diff(_c, axis=0)) ** 2).sum(axis=1))
        _cum = _np.concatenate([[0], _np.cumsum(_seglen)])
        k = int(_np.searchsorted(_cum, _s)) - 1
        k = max(0, min(k, len(coords) - 2))
        j1, j2 = k, k + 1
        dx = coords[j2][0] - coords[j1][0]
        dy = coords[j2][1] - coords[j1][1]
        # 图面切向 ↔ 真米制切向（投影回度制即 (dx,dy) 本身）
        tx_m, ty_m = dx * LON_M, dy * LAT_M
        tn = math.hypot(tx_m, ty_m)
        if tn < 1e-9:
            dx, dy, tx_m, ty_m, tn = 1.0, 0.0, LON_M, 0.0, LON_M
        t_m = (tx_m / tn, ty_m / tn)
        # 图面法线 (-dy,dx) ↔ 米制向量 (-dy*LON_M, dx*LAT_M)（投影回度制恰为 (-dy,dx)）
        nx_m, ny_m = -dy * LON_M, dx * LAT_M
        nn = math.hypot(nx_m, ny_m)
        n_m = (nx_m / nn, ny_m / nn)
        if px is not None and (-dy) * (px - qx) + dx * (py - qy) < 0:
            n_m = (-n_m[0], -n_m[1])
        return t_m, n_m

    if assoc_from == "properties":
        # 语义模式：aux_idx=原 BB099 行号 ≠ 过滤后图层位置——建 _src_id→位置映射
        _aux_pos = {int(v): i for i, v in enumerate(aux_gdf["_src_id"])}

        def _aux_row(idx):
            p = _aux_pos.get(int(idx))
            return aux_gdf.iloc[p] if p is not None else None
    else:
        def _aux_row(idx):
            try:
                return aux_gdf.loc[idx]
            except KeyError:
                if 0 <= idx < len(aux_gdf):
                    return aux_gdf.iloc[idx]
                return None

    # 预计算全部 1894 的箭头（交点 Q、方向 u、点坐标），
    # 供注释点在"配套 1894 箭头线右侧"统一标注（2026-09-07 用户定）
    from shapely.geometry import LineString as _LS0
    arrow1894 = {}
    for _, b in assoc.iterrows():
        if int(b.get("sub_no") or 0) != 1894:
            continue
        row_b = _aux_row(int(b["aux_idx"]))
        if row_b is None:
            continue
        g_b = row_b.geometry
        _seg_fb = b["seg_idx"]
        if pd.isna(_seg_fb):
            continue
        seg_b = int(_seg_fb)
        if g_b is None or g_b.is_empty or seg_b >= n_seg:
            continue
        line_b = fgeoms[seg_b]
        if line_b is None or line_b.is_empty:
            continue
        th_b = math.radians(float(b.get("angle") or 0.0))
        ux_b, uy_b = -math.sin(th_b), math.cos(th_b)
        x0m_b, y0m_b = g_b.x * LON_M, g_b.y * LAT_M
        # 2026-09-15：归属表预计算交点优先（英吉沙 1851 正向射线等
        # 非默认射线方向的符号——交点由归属阶段按各自射线方向算好）
        _qx_pre = b.get("q_x") if "q_x" in b.index else None
        _qy_pre = b.get("q_y") if "q_y" in b.index else None
        if _qx_pre is not None and _qx_pre == _qx_pre and _qy_pre == _qy_pre:
            qb = None
            qbx, qby = float(_qx_pre), float(_qy_pre)
            # 2026-09-20：注记定位随箭头新定向（图面法线、指向点侧）
            _, (ux_b, uy_b) = _display_tan_norm(
                list(line_b.coords), qbx, qby, g_b.x, g_b.y)
            arrow1894[int(b["aux_idx"])] = (qbx, qby, ux_b, uy_b, g_b.x, g_b.y)
            continue
        seg_mb = _LS0([(cc[0] * LON_M, cc[1] * LAT_M) for cc in line_b.coords])
        qb = None
        for sgn_b in (-1.0, 1.0):
            ray_b = _LS0([(x0m_b, y0m_b),
                          (x0m_b + sgn_b * ux_b * 2000.0, y0m_b + sgn_b * uy_b * 2000.0)])
            inter_b = ray_b.intersection(seg_mb)
            if inter_b.is_empty:
                continue
            cand_b = []
            if inter_b.geom_type == "Point":
                cand_b = [inter_b]
            elif inter_b.geom_type in ("MultiPoint", "GeometryCollection"):
                cand_b = [gg for gg in inter_b.geoms if gg.geom_type == "Point"]
            if cand_b:
                qb = min(cand_b, key=lambda q: (q.x - x0m_b) ** 2 + (q.y - y0m_b) ** 2)
                break
        if qb is None:
            foot_b = line_b.interpolate(line_b.project(g_b))
            qbx, qby = foot_b.x, foot_b.y
        else:
            qbx, qby = qb.x / LON_M, qb.y / LAT_M
        # 2026-09-20：注记定位随箭头新定向（图面法线、指向点侧），不再用符号角
        _, (ux_b, uy_b) = _display_tan_norm(
            list(line_b.coords), qbx, qby, g_b.x, g_b.y)
        arrow1894[int(b["aux_idx"])] = (qbx, qby, ux_b, uy_b, g_b.x, g_b.y)

    # 走滑钩对配对（2026-09-25 用户定渲染规格配套）：同段 238/239 钩
    # 异侧最近成对，供钩线几何程序化导出（垂足=对应端点、背向对侧垂足、
    # 钩刺背向断层）；无配对者不入表，渲染退回 2026-09-07 角度画法
    _hooks_by_seg: dict[int, list] = {}
    for _, h in assoc.iterrows():
        if int(h.get("sub_no") or 0) in (238, 239) and not pd.isna(h["seg_idx"]):
            _hooks_by_seg.setdefault(int(h["seg_idx"]), []).append(
                int(h["aux_idx"]))
    hook_pairs: dict[int, int] = {}
    for _seg_h, _hids in _hooks_by_seg.items():
        if _seg_h >= n_seg:
            continue
        _line_h = fgeoms[_seg_h]
        if _line_h is None or _line_h.is_empty:
            continue
        _pts = []
        for _hid in _hids:
            _rh = _aux_row(_hid)
            if _rh is not None and _rh.geometry is not None \
                    and not _rh.geometry.is_empty:
                _pts.append((_hid, _rh.geometry.x, _rh.geometry.y))
        hook_pairs.update(
            pair_strike_slip_hooks(_line_h, _pts, LON_M, LAT_M))

    for _, a in assoc.iterrows():
        _seg_f = a["seg_idx"]
        if pd.isna(_seg_f):
            continue  # 未归属点跳过（如英吉沙 175 待定点）
        seg_i = int(_seg_f)
        if seg_i >= n_seg:
            continue
        row = _aux_row(int(a["aux_idx"]))
        if row is None:
            continue
        geom = row.geometry
        line = fgeoms[seg_i]
        if geom is None or geom.is_empty or line is None or line.is_empty:
            continue

        # 指定点的 id 标注（定位核验用）；相邻点反向偏移避免重叠
        if int(a["aux_idx"]) in label_ids:
            dx_pt, dy_pt = (14.0, 9.0) if int(a["aux_idx"]) % 2 == 0 else (-14.0, -9.0)
            ax.annotate(
                f"#{int(a['aux_idx'])}", (geom.x, geom.y),
                xytext=(dx_pt, dy_pt), textcoords="offset points",
                fontsize=3.5, color=(0.6, 0, 0.6), fontweight="bold",
                ha="center", va="center", zorder=zorder + 3,
                arrowprops=dict(arrowstyle="-", color=(0.6, 0, 0.6),
                                lw=0.3, alpha=0.6),
                bbox=dict(boxstyle="round,pad=0.08", fc="white",
                          ec=(0.6, 0, 0.6), lw=0.3, alpha=0.85),
            )

        # 足点（点在断层线上的投影）
        foot = line.interpolate(line.project(geom))
        dx, dy = geom.x - foot.x, geom.y - foot.y
        dist = math.hypot(dx, dy)
        if dist < 1e-12:
            continue
        ux, uy = dx / dist, dy / dist  # 度制单位向量（数字偏移用）

        # 足点处切向 → 米制单位切向；法线 = 严格垂直于断层
        coords = list(line.coords)
        j = min(range(len(coords)),
                key=lambda k: (coords[k][0] - foot.x) ** 2 + (coords[k][1] - foot.y) ** 2)
        j2 = min(j + 1, len(coords) - 1)
        j1 = max(j2 - 1, 0)
        tx_m = (coords[j2][0] - coords[j1][0]) * LON_M
        ty_m = (coords[j2][1] - coords[j1][1]) * LAT_M
        tn = math.hypot(tx_m, ty_m)
        if tn < 1e-9:
            tx_m, ty_m = -dy * LAT_M, dx * LON_M
            tn = math.hypot(tx_m, ty_m)
        tx_m, ty_m = tx_m / tn, ty_m / tn
        nx_m, ny_m = -ty_m, tx_m
        if nx_m * dx * LON_M + ny_m * dy * LAT_M < 0:
            nx_m, ny_m = -nx_m, -ny_m

        if str(a.get("kind", "")) == "number":
            # 注释点：倾角数字统一置于配套 1894 箭头线右侧；
            # 配套箭头优先取归属表 paired_b（倾向-倾角语义对：注释隶属于 b，
            # 2026-09-22 用户裁定；含 ADJUDICATED_PAIRS 改判），缺省退回最近箭头
            dip = a.get("dip")
            if dip is not None and dip == dip and float(dip) > 0:
                best = None
                _pb = a.get("paired_b") if "paired_b" in a.index else None
                if _pb is not None and _pb == _pb and int(_pb) in arrow1894:
                    qbx, qby, ux_b, uy_b, _, _ = arrow1894[int(_pb)]
                    best = (0.0, qbx, qby, ux_b, uy_b)
                if best is None:
                    for m_id, (qbx, qby, ux_b, uy_b, gx_b, gy_b) in arrow1894.items():
                        d2 = (gx_b - geom.x) ** 2 + (gy_b - geom.y) ** 2
                        if best is None or d2 < best[0]:
                            best = (d2, qbx, qby, ux_b, uy_b)
                if best is not None:
                    _, qbx, qby, ux_b, uy_b = best
                    rx_b, ry_b = uy_b, -ux_b          # 箭头线右侧法线
                    # 智能位置（2026-09-07）：注记区域随箭头旋转、统一在右侧；
                    # 偏移量 = 安全边距 + 文字盒半宽/半高在右法线上的投影，
                    # 保证水平文字盒整体不压线；沿箭头取中点。
                    txt = str(int(float(dip)))
                    w_m = max(len(txt), 1) * 180.0    # 3.5pt 数字宽 ≈180m/字
                    h_m = 310.0                       # 3.5pt 字高 ≈310m
                    margin_m = 100.0
                    off_m = (margin_m + (w_m / 2) * abs(rx_b)
                             + (h_m / 2) * abs(ry_b))
                    t_m = arrow_len_m / 2.0
                    tx = qbx + (ux_b * t_m + rx_b * off_m) / LON_M
                    ty = qby + (uy_b * t_m + ry_b * off_m) / LAT_M
                    ax.text(
                        tx, ty, txt,
                        fontsize=dip_fontsize, color=c,
                        ha="center", va="center", zorder=zorder + 1,
                    )
                else:
                    # 无配套 1894（不应出现）：退回点旁标注
                    tx, ty = geom.x + ux * gap * 0.8, geom.y + uy * gap * 0.8
                    ax.text(
                        tx, ty, str(int(float(dip))),
                        fontsize=dip_fontsize, color=c,
                        ha="left" if ux >= 0 else "right", va="center",
                        zorder=zorder + 1,
                    )
        elif int(a.get("sub_no") or 0) == 1894:
            # 1894 号子图点（2026-09-06 用户定新逻辑）：
            # 旋转角 θ 从竖直方向（y 轴）逆时针量取，符号方向 u=(-sinθ, cosθ)；
            # 自子图点沿 -u 反向延伸与所属断层相交于 Q，
            # 从 Q 沿 +u（旋转角方向）拉出带燕尾箭头的线（arrow_len_px）。
            th = math.radians(float(a.get("angle") or 0.0))
            ux_m, uy_m = -math.sin(th), math.cos(th)
            # 2026-09-15：归属表预计算交点优先（同 arrow1894 预计算段）
            _qx_pre = a.get("q_x") if "q_x" in a.index else None
            _qy_pre = a.get("q_y") if "q_y" in a.index else None
            if _qx_pre is not None and _qx_pre == _qx_pre and _qy_pre == _qy_pre:
                qx, qy = float(_qx_pre), float(_qy_pre)
                qm = "precomputed"
            else:
                x0m, y0m = geom.x * LON_M, geom.y * LAT_M
                from shapely.geometry import LineString as _LS
                ray = _LS([(x0m, y0m), (x0m - ux_m * 2000.0, y0m - uy_m * 2000.0)])
                seg_m = _LS([(cc[0] * LON_M, cc[1] * LAT_M) for cc in coords])
                inter = ray.intersection(seg_m)
                qm = None
                if not inter.is_empty:
                    cand = []
                    if inter.geom_type == "Point":
                        cand = [inter]
                    elif inter.geom_type in ("MultiPoint", "GeometryCollection"):
                        cand = [g for g in inter.geoms if g.geom_type == "Point"]
                    if cand:
                        qm = min(cand, key=lambda q: (q.x - x0m) ** 2 + (q.y - y0m) ** 2)
            if qm is None:
                # 反向射线未命中所属段（个别几何偏差）：退回垂直足点
                qx, qy = foot.x, foot.y
            elif qm == "precomputed":
                pass  # qx, qy 已由归属表预计算交点赋值
            else:
                qx, qy = qm.x / LON_M, qm.y / LAT_M
            # 2026-09-20 用户核验（v2 图面夹角偏小 ~80°）：箭头方向不再沿
            # 原始符号角（digitizing 误差 ~4° + 米制方向投影失真 ~6°），
            # 改取 Q 处图面法线（度制空间构造、图面严格垂直于断层），
            # 指向子图点（倾向）一侧；燕尾随向。
            _, (ux_m, uy_m) = _display_tan_norm(coords, qx, qy, geom.x, geom.y)
            arrow_end_x = qx + ux_m * arrow_len_m / LON_M
            arrow_end_y = qy + uy_m * arrow_len_m / LAT_M
            ax.plot([qx, arrow_end_x], [qy, arrow_end_y],
                    color=c, linewidth=0.4, zorder=zorder, solid_capstyle="butt")
            # 折线箭头（燕尾两笔，自端点向后 ±30°）
            for ang in (math.radians(150), math.radians(-150)):
                ca, sa = math.cos(ang), math.sin(ang)
                bx_m = ux_m * ca - uy_m * sa
                by_m = ux_m * sa + uy_m * ca
                ax.plot(
                    [arrow_end_x, arrow_end_x + bx_m * barb_len_m / LON_M],
                    [arrow_end_y, arrow_end_y + by_m * barb_len_m / LAT_M],
                    color=c, linewidth=0.4, zorder=zorder, solid_capstyle="butt",
                )
        elif int(a.get("sub_no") or 0) in (238, 239):
            # 238/239 走滑钩线（2026-09-25 用户定渲染规格，程序化几何）：
            # 自钩点引垂线，垂足=对应断层端点；钩线自钩点引出，平行于垂足
            # 处断层走向（局部切向），背向对侧钩垂足（一对钩线背向而指）；
            # 端部钩刺背向断层。无配对/退化时退回 2026-09-07 角度画法。
            _hg = None
            _partner = hook_pairs.get(int(a["aux_idx"]))
            if _partner is not None:
                _rp = _aux_row(_partner)
                if _rp is not None and _rp.geometry is not None \
                        and not _rp.geometry.is_empty:
                    _hg = strike_slip_hook_geometry(
                        line, (geom.x, geom.y),
                        (_rp.geometry.x, _rp.geometry.y), LON_M, LAT_M)
            if _hg is not None:
                (ux_m, uy_m), (awx_m, awy_m) = _hg
                # 主线与钩线长度沿用 2026-09-07 约定（1894 全长/折刺长）
                ex = geom.x + ux_m * arrow_len_m / LON_M
                ey = geom.y + uy_m * arrow_len_m / LAT_M
                ax.plot([geom.x, ex], [geom.y, ey],
                        color=c, linewidth=0.4, zorder=zorder,
                        solid_capstyle="butt")
                # 钩刺：端点向后 ±150° 两候选中取背断层（与 away 点积大）者
                bx1, by1 = 0.0, 0.0
                bx2, by2 = 0.0, 0.0
                for _k, _ang in enumerate((math.radians(150),
                                           math.radians(-150))):
                    ca, sa = math.cos(_ang), math.sin(_ang)
                    _bx = ux_m * ca - uy_m * sa
                    _by = ux_m * sa + uy_m * ca
                    if _k == 0:
                        bx1, by1 = _bx, _by
                    else:
                        bx2, by2 = _bx, _by
                if bx1 * awx_m + by1 * awy_m >= bx2 * awx_m + by2 * awy_m:
                    bx_m, by_m = bx1, by1
                else:
                    bx_m, by_m = bx2, by2
                ax.plot(
                    [ex, ex + bx_m * barb_len_m / LON_M],
                    [ey, ey + by_m * barb_len_m / LAT_M],
                    color=c, linewidth=0.4, zorder=zorder,
                    solid_capstyle="butt",
                )
                continue
            # 退回 2026-09-07 角度画法：1894 符号中央对折后的勾状要素
            # （半长线 + 端部单侧短折）；锚点 = 子图点真实坐标；
            # 238 从水平方向逆时针旋转，239 相反（折刺反向）。
            th = math.radians(float(a.get("angle") or 0.0))
            sub_no = int(a["sub_no"])
            if sub_no == 238:
                ux_m, uy_m = math.cos(th), math.sin(th)    # 从水平轴逆时针
                barb_ang = math.radians(150)               # 钩刺在上方
            else:
                ux_m, uy_m = math.cos(th), math.sin(th)    # 239 同逆时针
                barb_ang = math.radians(-150)              # 钩刺在下方
            # 238/239 主线与钩线均取 1894 全长（2026-09-07 用户定）
            half_len_m = arrow_len_m
            half_barb_m = barb_len_m
            ex = geom.x + ux_m * half_len_m / LON_M
            ey = geom.y + uy_m * half_len_m / LAT_M
            ax.plot([geom.x, ex], [geom.y, ey],
                    color=c, linewidth=0.4, zorder=zorder, solid_capstyle="butt")
            ca, sa = math.cos(barb_ang), math.sin(barb_ang)
            bx_m = ux_m * ca - uy_m * sa
            by_m = ux_m * sa + uy_m * ca
            ax.plot(
                [ex, ex + bx_m * half_barb_m / LON_M],
                [ey, ey + by_m * half_barb_m / LAT_M],
                color=c, linewidth=0.4, zorder=zorder, solid_capstyle="butt",
            )
        else:
            # 1281 上盘运动方向指示（2026-09-21 用户定稿）：固定「=」符号——
            # 垂直于所属断层、自断层引出、指向双短线符号点。
            # 锚点 Q = 反向射线与所属断层的交点（无交点改正向射线兼容，
            # 再退回垂直足点）；方向 = Q 处图面法线（指向子图点一侧）。
            th = math.radians(float(a.get("angle") or 0.0))
            ux_m, uy_m = -math.sin(th), math.cos(th)
            x0m, y0m = geom.x * LON_M, geom.y * LAT_M
            from shapely.geometry import LineString as _LS
            seg_m = _LS([(cc[0] * LON_M, cc[1] * LAT_M) for cc in coords])

            def _ray_hit(sgn):
                ray = _LS([(x0m, y0m),
                           (x0m + sgn * ux_m * 2000.0, y0m + sgn * uy_m * 2000.0)])
                inter = ray.intersection(seg_m)
                if inter.is_empty:
                    return None
                cand = []
                if inter.geom_type == "Point":
                    cand = [inter]
                elif inter.geom_type in ("MultiPoint", "GeometryCollection"):
                    cand = [g for g in inter.geoms if g.geom_type == "Point"]
                if not cand:
                    return None
                return min(cand, key=lambda q: (q.x - x0m) ** 2 + (q.y - y0m) ** 2)

            qm = _ray_hit(-1.0) or _ray_hit(1.0)
            if qm is not None:
                qx, qy = qm.x / LON_M, qm.y / LAT_M
            else:
                qx, qy = foot.x, foot.y
            # Q 处图面切向/法向（度制空间构造，图面严格垂直于断层，
            # 法线指向子图点一侧）
            (_, _), (nx_m, ny_m) = _display_tan_norm(
                coords, qx, qy, geom.x, geom.y)
            # 固定「=」符号：两笔由字体保证绝对平行、固定尺寸；
            # rotation=图面法线角（= 笔画方向垂直断层、沿法线自 Q 引出），
            # rotation_mode="anchor" + ha="left" 使字形自 Q 向子图点侧延展
            _ang_eq = math.degrees(math.atan2(ny_m / LAT_M, nx_m / LON_M))
            ax.text(
                qx, qy, "=", fontsize=6, color=c,
                rotation=_ang_eq, rotation_mode="anchor",
                ha="left", va="center", zorder=zorder,
            )
            # 小字体标注 1281 id（纠错定位用，临时）
            if label_1281_ids and int(a.get("sub_no") or 0) == 1281:
                ax.text(
                    geom.x, geom.y, str(int(a["aux_idx"])),
                    fontsize=3.0, color=(0.6, 0, 0.6),
                    ha="left", va="bottom", zorder=zorder + 2,
                )


def render_fossil_layer(
    ax: Any,
    gdf: Any,
    zorder: int = 17,
    color: tuple[int, int, int] = (220, 20, 20),
    meters_per_px: float | None = None,
) -> None:
    """渲染化石点（LDZOFBB099.WT 中 CHFCEC=="化石"）。

    符号（2026-09-08 定稿）：红色细线（0.35）。
    - 1445 动物化石：对数螺旋（向外整 2 圈）+ 末端点向中心单射线止首交点，
      整体**逆时针旋转 87°**；
    - 1415 植物化石：长椭圆窄叶（中竖直、两侧水平）+ 反 S 形叶柄；
    - 3021 孢粉化石（2026-09-26 用户定三类体系：植物 1415/动物 1445/
      孢粉 3021；英吉沙独有码，角 ~179° 与 1445 反相）：暂定画法——
      外环 + 中心点（真字形待图式核验）。
    尺寸按图形参数 height（mm）经 meters_per_px 换算。
    （1445/1415 与动/植物的对应为暂定，可互换；真字形需 SLIB。）
    """
    import numpy as np

    if gdf is None or len(gdf) == 0:
        return
    if meters_per_px is None:
        meters_per_px = 35.0
    c = _rgb(color)
    px_per_mm = 200.0 / 25.4          # 200dpi 下每毫米像素
    LON_M = _geo_scale()[0]
    LAT_M = _geo_scale()[1]

    def _nautilus(r_m, rot):
        # 动物化石（2026-09-08 按 _fossil_symbol_87.png 定稿）：
        # 螺旋向外整 2 圈（b=0.25），半径连续增大；线形不填充；
        # 自螺旋末端点向中心拉一条直线，止于首个交点
        from shapely.geometry import LineString
        t = np.linspace(0, 2.0 * 2 * math.pi, 160)
        b = 0.25
        rr = np.exp(b * t)
        rr = rr / rr.max() * r_m
        xs, ys = rr * np.cos(t), rr * np.sin(t)
        xs, ys = xs - xs.mean(), ys - ys.mean()
        ca, sa = math.cos(rot), math.sin(rot)
        shell = np.stack([xs * ca - ys * sa, xs * sa + ys * ca], axis=1)
        parts = [shell]
        shell_ls = LineString(shell)
        # 自螺旋末端点向中心发出射线（仅一条），止于首个交点
        px, py = shell[-1]
        cx, cy = shell[:-1].mean(axis=0)
        ang = math.atan2(cy - py, cx - px)
        vx, vy = math.cos(ang), math.sin(ang)
        ray = LineString([(px, py), (px + vx * r_m, py + vy * r_m)])
        inter = ray.intersection(shell_ls)
        end = None
        if not inter.is_empty:
            pts_i = []
            if inter.geom_type == "Point":
                pts_i = [inter]
            elif inter.geom_type in ("MultiPoint", "GeometryCollection"):
                pts_i = [q for q in inter.geoms if q.geom_type == "Point"]
            cands = [q for q in pts_i
                     if math.hypot(q.x - px, q.y - py) > 0.05 * r_m]
            if cands:
                end = min(cands, key=lambda q: (q.x - px) ** 2 + (q.y - py) ** 2)
        if end is not None:
            parts.append(np.array([(px, py), (end.x, end.y)]))
        else:
            parts.append(np.array([(px, py), (px + vx * 0.45 * r_m,
                                              py + vy * 0.45 * r_m)]))
        return parts

    def _clover(r_m, rot):
        # 植物化石（2026-09-08 用户定）：长椭圆窄叶——中间一片竖直、
        # 两边两片水平；叶柄反 S 形
        tt = np.linspace(0, 2 * math.pi, 28)
        a_l, b_l = 0.62 * r_m, 0.14 * r_m   # 长轴/窄短轴
        parts = []
        # 中间竖直叶（长轴竖直）
        ex = b_l * np.cos(tt)
        ey = a_l * np.sin(tt)
        parts.append(np.stack([ex, 0.55 * r_m + ey], axis=1))
        # 左右水平叶（长轴水平）
        ex2 = a_l * np.cos(tt)
        ey2 = b_l * np.sin(tt)
        parts.append(np.stack([-0.55 * r_m + ex2, ey2], axis=1))
        parts.append(np.stack([0.55 * r_m + ex2, ey2], axis=1))
        # 反 S 形叶柄（自中心向下，S 形反弯）
        ts = np.linspace(0, 1, 24)
        xs_s = 0.22 * r_m * np.sin(2.2 * math.pi * ts)
        ys_s = -1.25 * r_m * ts
        parts.append(np.stack([xs_s, ys_s], axis=1))
        ca, sa = math.cos(rot), math.sin(rot)
        return [(p[:, 0] * ca - p[:, 1] * sa,
                 p[:, 0] * sa + p[:, 1] * ca) for p in parts]

    for _, row in gdf.iterrows():
        geom = row.geometry
        if geom is None or geom.is_empty:
            continue
        h_mm = float(row.get("height") or 2.0)
        r_m = (h_mm / 2.0) * px_per_mm * meters_per_px
        rot = math.radians(float(row.get("angle") or 0.0))
        sub = int(row.get("symbol_no") or 0)
        if sub == 1415:
            # 植物化石：叶形
            for xs, ys in _clover(r_m, rot):
                ax.plot(geom.x + xs / LON_M, geom.y + ys / LAT_M,
                        color=c, linewidth=0.35, zorder=zorder,
                        solid_capstyle="round")
        elif sub == 3021:
            # 孢粉化石（2026-09-28 用户定画法）：正圆 + 圈内三角形
            # （内接等边三角形、顶点朝上；红色细线与全层一致）
            tt = np.linspace(0, 2.0 * math.pi, 48)
            rr = 0.55 * r_m
            ax.plot(geom.x + rr * np.cos(tt) / LON_M,
                    geom.y + rr * np.sin(tt) / LAT_M,
                    color=c, linewidth=0.35, zorder=zorder)
            c30 = math.cos(math.radians(30.0))
            s30 = math.sin(math.radians(30.0))
            tri_x = [geom.x + 0.0, geom.x - rr * c30, geom.x + rr * c30]
            tri_y = [geom.y + rr, geom.y - rr * s30, geom.y - rr * s30]
            ax.plot(tri_x + tri_x[:1], tri_y + tri_y[:1],
                    color=c, linewidth=0.35, zorder=zorder,
                    solid_capstyle="round")
        else:
            # 动物化石（1445）：整体逆时针旋转 87°（用户定）
            for part in _nautilus(r_m, rot + math.radians(87.0)):
                ax.plot(geom.x + part[:, 0] / LON_M,
                        geom.y + part[:, 1] / LAT_M,
                        color=c, linewidth=0.35, zorder=zorder,
                        solid_capstyle="round")


def _is_blank_dip_value(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, float):
        return math.isnan(value)
    return str(value).strip().lower() in ("", "nan", "none", "null", "<na>")


def _resolve_attitude_dip(row) -> dict:
    """Resolve one attitude row's dip into a fail-closed render contract.

    Adapted Lite frames carry ``dip``/``dip_hi``/``dip_raw``/``dip_label``/
    ``dip_kind``/``dip_status``; legacy L1/MapGIS frames carry raw ``GZBBAD``.
    Legal 0°, decimals and true intervals render their exact normalized label;
    missing/invalid values never become 0 and never drop the symbol geometry.
    """
    if any(c in row for c in ("dip_status", "dip_label", "dip", "dip_hi")):
        raw_v = row.get("dip_raw")
        raw_txt = "" if _is_blank_dip_value(raw_v) else str(raw_v)
        status_v = row.get("dip_status")
        status = "" if _is_blank_dip_value(status_v) else str(status_v)
        if status and status != "valid":
            return {
                "status": "invalid_dip" if status == "invalid" else "missing_dip",
                "label": "", "lower": None, "upper": None,
                "raw": raw_txt, "kind": "",
            }
        measurement, _ = classify_dip_value(row.get("dip"))
        if measurement is None and raw_txt:
            measurement, _ = classify_dip_value(raw_txt)
        if measurement is None:
            _, raw_cls = classify_dip_value(raw_txt)
            final = ("invalid" if (status == "invalid" or raw_cls == "invalid")
                     else "missing")
            return {"status": f"{final}_dip", "label": "", "lower": None,
                    "upper": None, "raw": raw_txt, "kind": ""}
        lower = float(measurement.lower)
        upper = None
        hi_v = row.get("dip_hi")
        if not _is_blank_dip_value(hi_v):
            hi_m, _ = classify_dip_value(hi_v)
            if hi_m is None or hi_m.is_range or hi_m.lower < lower:
                return {"status": "invalid_dip", "label": "", "lower": None,
                        "upper": None, "raw": raw_txt or str(hi_v), "kind": ""}
            if hi_m.lower != lower:
                upper = float(hi_m.lower)
        label = f"{lower:g}–{upper:g}" if upper is not None else f"{lower:g}"
        kind = "range" if upper is not None else "single"
        return {"status": "rendered", "label": label, "lower": lower,
                "upper": upper, "raw": raw_txt or measurement.raw, "kind": kind}

    raw_v = row.get("GZBBAD")
    raw_txt = "" if _is_blank_dip_value(raw_v) else str(raw_v)
    measurement, cls = classify_dip_value(raw_v)
    if measurement is None:
        return {"status": f"{cls}_dip", "label": "", "lower": None,
                "upper": None, "raw": raw_txt, "kind": ""}
    return {"status": "rendered", "label": measurement.normalized,
            "lower": float(measurement.lower),
            "upper": (float(measurement.upper)
                      if measurement.upper is not None else None),
            "raw": measurement.raw, "kind": measurement.kind}


def _render_evidence_summary(render_evidence: dict) -> dict:
    """Single-source summary block for *.render-evidence.json sidecars."""
    attitudes = list(render_evidence.get("attitudes") or [])
    return {
        "unresolved_contacts": len(render_evidence.get("unresolved_contacts") or []),
        "missing_semantic_styles": len(render_evidence.get("missing_semantic_styles") or []),
        "folds": len(render_evidence.get("folds") or []),
        "unconformities": len(render_evidence.get("unconformities") or []),
        "unconformity_direction_unresolved": sum(
            r.get("render_status") == "unresolved_direction"
            for r in (render_evidence.get("unconformities") or [])),
        "fault_decorations_suppressed": sum(
            r.get("render_status") == "suppressed_unresolved_side"
            for r in (render_evidence.get("fault_decorations") or [])),
        "attitudes": len(attitudes),
        "attitude_dip_rendered": sum(
            r.get("status") == "rendered" for r in attitudes),
        "attitude_dip_missing": sum(
            r.get("status") == "missing_dip" for r in attitudes),
        "attitude_dip_invalid": sum(
            r.get("status") == "invalid_dip" for r in attitudes),
    }


def render_attitude_layer(
    ax: Any,
    gdf: Any,
    zorder: int = 18,
    color: tuple[int, int, int] = (40, 40, 40),
    strike_len_px: float = 32.0,
    tick_len_px: float = 8.0,
    dip_fontsize: float = 3.5,
    meters_per_px: float | None = None,
    type_colors: dict | None = None,
    render_evidence: dict | None = None,
) -> None:
    """分类别渲染产状符号（LDZOFBA016.WT，2026-09-07）。

    类型（含义经用户核定）：
    - 202001 地层产状（239）：T 形——走向线过点 + 倾向刺自中点 + 倾角数字；
    - 202005 片理产状（63）：走向线为**双平行线**，其余同 T 形；
    - 202004 倒转地层产状（2）：T 形 + 倾向刺端部小圆圈（倒转标记）；
    - 202011 面理产状（1）：暂同 T 形。
    角度为方位角（自北顺时针）：走向 GZBBAB ⊥ 倾向 GZBBAC（数据已核验）。
    米制几何保证走向线与倾向刺在图面严格垂直。
    """
    import numpy as np

    if gdf is None or len(gdf) == 0:
        return
    if meters_per_px is None:
        x0, x1 = ax.get_xlim()
        w_px = ax.figure.get_size_inches()[0] * ax.figure.dpi
        meters_per_px = (x1 - x0) * _geo_scale()[0] / w_px
    c = _rgb(color)
    LON_M = _geo_scale()[0]
    LAT_M = _geo_scale()[1]
    strike_m = strike_len_px * meters_per_px
    tick_m = tick_len_px * meters_per_px
    hs = strike_m / 2.0

    for idx, row in gdf.iterrows():
        geom = row.geometry
        if geom is None or geom.is_empty:
            continue
        dip_info = _resolve_attitude_dip(row)
        fid = str(row.get("obs_id") or row.get("FEATUREID") or idx)
        try:
            # 2026-10-03 语义契约字段（strike_az/dip_az/dip）优先，
            # 旧名 GZBBAB/GZBBAC/GZBBAD 回退（遗留 MapGIS 层）
            strike_v = row.get("strike_az", row.get("GZBBAB"))
            dipdir_v = row.get("dip_az", row.get("GZBBAC"))
            dipdir = math.radians(float(dipdir_v))
            # 走向缺失时按 倾向−90° 派生（L1 产状紧凑模式舍弃走向列，
            # 数据已核验 ⊥ 偏差 0.00°）
            strike = (math.radians(float(strike_v))
                      if strike_v is not None and strike_v == strike_v
                      else dipdir - math.pi / 2.0)
        except (ValueError, TypeError):
            if render_evidence is not None:
                render_evidence.setdefault("attitudes", []).append({
                    "feature_id": fid,
                    "status": "skipped_invalid_orientation",
                    "dip_status": dip_info["status"],
                    "dip_label": dip_info["label"],
                    "dip_kind": dip_info["kind"],
                    "dip_lower": dip_info["lower"],
                    "dip_upper": dip_info["upper"],
                    "dip_raw": dip_info["raw"],
                    "symbol_drawn": False,
                    "dip_text_drawn": False,
                })
            continue
        # 倾角文本与产状几何分账：缺测/非法只省略数字，绝不补 0 或丢符号
        txt = dip_info["label"] if dip_info["status"] == "rendered" else ""
        if render_evidence is not None:
            render_evidence.setdefault("attitudes", []).append({
                "feature_id": fid,
                "status": dip_info["status"],
                "dip_label": txt,
                "dip_kind": dip_info["kind"],
                "dip_lower": dip_info["lower"],
                "dip_upper": dip_info["upper"],
                "dip_raw": dip_info["raw"],
                "symbol_drawn": True,
                "dip_text_drawn": bool(txt),
            })
        gtype = str(row.get("GZBBGA") or "")
        _st_eff = row.get("sem_type")
        if isinstance(_st_eff, str) and _st_eff and _st_eff != "None":
            gtype = _st_eff  # 语义模式：有效类型优先（宿主约束标定，原始码不改写）
        # 类型核验配色（临时；type_colors 提供时按类型着色）
        c = _rgb(type_colors.get(gtype, color)) if type_colors else _rgb(color)
        # 走向/倾向单位向量（方位角自北顺时针，米制）
        sx_m, sy_m = math.sin(strike), math.cos(strike)
        dx_m, dy_m = math.sin(dipdir), math.cos(dipdir)
        if gtype == "褶皱枢纽产状":
            # Linear fold-hinge attitude: long axis + open arc + open triangular
            # arrow.  The semantic trend points along the arrow; no planar dip
            # tick or strike line is invented.
            px_m, py_m = dy_m, -dx_m

            def hinge_pt(along_m, normal_m=0.0):
                return (geom.x + (dx_m * along_m + px_m * normal_m) / LON_M,
                        geom.y + (dy_m * along_m + py_m * normal_m) / LAT_M)

            back, front = hinge_pt(-hs), hinge_pt(hs)
            ax.plot([back[0], front[0]], [back[1], front[1]], color=c,
                    linewidth=0.5, zorder=zorder, solid_capstyle="butt")
            arrow_tip = hinge_pt(hs + 2.0 * meters_per_px)
            arrow_half = 2.0 * meters_per_px
            left = hinge_pt(hs - 4.0 * meters_per_px, arrow_half)
            right = hinge_pt(hs - 4.0 * meters_per_px, -arrow_half)
            ax.plot([left[0], arrow_tip[0], right[0], left[0]],
                    [left[1], arrow_tip[1], right[1], left[1]],
                    color=c, linewidth=0.5, zorder=zorder, solid_capstyle="butt")
            radius = 0.55 * hs
            centre_along = -0.15 * hs
            angles = np.linspace(math.radians(-110), math.radians(110), 32)
            arc = [hinge_pt(centre_along + radius * math.cos(t),
                            radius * math.sin(t)) for t in angles]
            ax.plot([p[0] for p in arc], [p[1] for p in arc], color=c,
                    linewidth=0.5, zorder=zorder, solid_capstyle="round")
            if txt:
                label_pt = hinge_pt(0.0, tick_m + 2.0 * meters_per_px)
                ax.text(label_pt[0], label_pt[1], txt,
                        fontsize=dip_fontsize, color=c, ha="center", va="center",
                        zorder=zorder + 1)
            continue
        x1 = geom.x - sx_m * hs / LON_M
        x2 = geom.x + sx_m * hs / LON_M
        y1 = geom.y - sy_m * hs / LAT_M
        y2 = geom.y + sy_m * hs / LAT_M

        if gtype == "片麻理产状":
            # 片麻理产状（2026-09-24 用户规格）：走向长线 = 拉伸的 S 形曲线
            # （波长=走向全长、只有一个周期，振幅=走向长 1/32 扁平化低曲率），
            # 短轴与长轴整体垂直（显示空间法线构造，见下方专属分支）
            import numpy as _np
            n_pt = 40
            ts = _np.linspace(-hs, hs, n_pt)
            lat = (hs / 16.0) * _np.sin(2.0 * math.pi * ts / (2.0 * hs))
            xs = geom.x + (ts * sx_m + lat * dx_m) / LON_M
            ys = geom.y + (ts * sy_m + lat * dy_m) / LAT_M
            ax.plot(xs, ys, color=c, linewidth=0.5, zorder=zorder,
                    solid_capstyle="butt")
        elif gtype in ("202005", "片理产状"):
            # 片理产状：双平行走向线（长轴与地层产状一致 32px，间距 ±2px）
            off = 2.0 * meters_per_px
            for sgn in (-1.0, 1.0):
                ax.plot(
                    [x1 + sgn * dx_m * off / LON_M, x2 + sgn * dx_m * off / LON_M],
                    [y1 + sgn * dy_m * off / LAT_M, y2 + sgn * dy_m * off / LAT_M],
                    color=c, linewidth=0.5, zorder=zorder, solid_capstyle="butt",
                )
        else:
            ax.plot([x1, x2], [y1, y2],
                    color=c, linewidth=0.5, zorder=zorder, solid_capstyle="butt")

        # 倾向刺（自走向线中点沿倾向）；
        # 片理产状：短轴与第一条长轴（倾向侧）相接但不交叉——自 +off 线起画；
        # 面理产状（202011/202007——2026-09-24 用户裁定 202007 归面理产状）：
        # 短轴用三角面代替（底边在走向线上、顶点指向倾向）；
        # 倒转地层产状：短轴用 U 形扣代替（无直刺，见下方 202004 分支）
        if gtype in ("202011", "202007", "面理产状"):
            # 面理产状：正三角形面（边长 2.4px，高=边长×√3/2）；
            # 底边界与长轴上边界相接——整体沿倾向偏移半线宽
            base_half = 1.2 * meters_per_px
            tri_h = base_half * math.sqrt(3.0)   # 正三角形高 = 半边×√3
            lw_off = 0.7 * meters_per_px          # 走向线半线宽（0.5pt≈1.4px）
            bx = geom.x + dx_m * lw_off / LON_M
            by = geom.y + dy_m * lw_off / LAT_M
            import numpy as _np
            tri = _np.array([
                [bx - sx_m * base_half / LON_M, by - sy_m * base_half / LAT_M],
                [bx + dx_m * tri_h / LON_M, by + dy_m * tri_h / LAT_M],
                [bx + sx_m * base_half / LON_M, by + sy_m * base_half / LAT_M],
            ])
            ax.fill(tri[:, 0], tri[:, 1], color=c, zorder=zorder)
            tx = geom.x + dx_m * tick_m / LON_M
            ty = geom.y + dy_m * tick_m / LAT_M
        elif gtype in ("202004", "倒转层理"):
            # U 形扣替代短轴，无直刺（tx/ty 仅供倾角注记定位）
            tx = geom.x + dx_m * tick_m / LON_M
            ty = geom.y + dy_m * tick_m / LAT_M
        elif gtype == "片麻理产状":
            # 片麻理产状短轴（2026-09-24 用户规格）：与长轴整体垂直——
            # 以走向弦线的**显示空间法线**构造（度制图面严格 90°）、
            # 指向倾向侧、米制长度 tick_m
            cx_d, cy_d = sx_m / LON_M, sy_m / LAT_M   # 走向弦线（显示空间）
            nx_d, ny_d = -cy_d, cx_d                  # 显示空间法线（⊥弦线）
            nd = math.hypot(nx_d, ny_d)
            nx_d, ny_d = nx_d / nd, ny_d / nd
            if nx_d * LON_M * dx_m + ny_d * LAT_M * dy_m < 0:
                nx_d, ny_d = -nx_d, -ny_d             # 指向倾向侧
            mm = math.hypot(nx_d * LON_M, ny_d * LAT_M)
            tx = geom.x + nx_d * tick_m / mm
            ty = geom.y + ny_d * tick_m / mm
            ax.plot([geom.x, tx], [geom.y, ty],
                    color=c, linewidth=0.5, zorder=zorder, solid_capstyle="butt")
        else:
            if gtype in ("202005", "片理产状"):
                bx = geom.x + dx_m * off / LON_M
                by = geom.y + dy_m * off / LAT_M
            else:
                bx, by = geom.x, geom.y
            tx = geom.x + dx_m * tick_m / LON_M
            ty = geom.y + dy_m * tick_m / LAT_M
            ax.plot([bx, tx], [by, ty],
                    color=c, linewidth=0.5, zorder=zorder, solid_capstyle="butt")

        # 倒转地层产状（202004，2026-09-08 用户定 A2a）：
        # U 形扣在长轴上——底深 1.5px、半径 2px、非箭头臂截于长轴，
        # 箭头臂过长轴伸出 5px（指向倾向）
        if gtype in ("202004", "倒转层理"):
            r_m = 3.0 * meters_per_px    # U 形半径（加宽）
            d_m = 1.5 * meters_per_px
            al_m = 8.0 * meters_per_px   # 箭头臂长（加长）

            def _pt(xs_m, ys_m):
                # 局部坐标（x=走向、y=倾向，米）→ 度
                return (geom.x + (sx_m * xs_m + dx_m * ys_m) / LON_M,
                        geom.y + (sy_m * xs_m + dy_m * ys_m) / LAT_M)

            # 非箭头臂（走向 -r 侧）：长轴 → U 底
            a0 = _pt(-r_m, 0.0)
            a1 = _pt(-r_m, -d_m)
            ax.plot([a0[0], a1[0]], [a0[1], a1[1]],
                    color=c, linewidth=0.5, zorder=zorder, solid_capstyle="butt")
            # U 底半圆（圆心 (0,-d)，自 (-r,-d) 经 (0,-d-r) 至 (+r,-d)）
            tt = np.linspace(math.pi, 2 * math.pi, 20)
            arc = [_pt(r_m * math.cos(t), -d_m + r_m * math.sin(t)) for t in tt]
            ax.plot([p[0] for p in arc], [p[1] for p in arc],
                    color=c, linewidth=0.5, zorder=zorder, solid_capstyle="round")
            # 箭头臂（走向 +r 侧）：U 底 → 过长轴 +5px
            b0 = _pt(r_m, -d_m)
            b1 = _pt(r_m, al_m)
            ax.plot([b0[0], b1[0]], [b0[1], b1[1]],
                    color=c, linewidth=0.5, zorder=zorder, solid_capstyle="butt")
            # 端部燕尾双折（指向倾向，±150°）
            for ang in (math.radians(150), math.radians(-150)):
                ca, sa = math.cos(ang), math.sin(ang)
                bx_m = dx_m * ca - dy_m * sa
                by_m = dx_m * sa + dy_m * ca
                barb = 3.0 * meters_per_px
                ax.plot([b1[0], b1[0] + (sx_m * 0 + bx_m * barb) / LON_M],
                        [b1[1], b1[1] + (sy_m * 0 + by_m * barb) / LAT_M],
                        color=c, linewidth=0.5, zorder=zorder,
                        solid_capstyle="butt")

        # 倾角数字：标注区域位于短轴（倾向刺）右侧，随符号旋转而旋转，
        # 字体不旋转；偏移 = 安全边距 + 文字盒半宽/半高在右法线上的投影（不压刺）
        # 合法 0°、小数与区间（如 35–40）按规范化原文标注；缺测/非法不注记
        if txt:
            w_m = max(len(txt), 1) * 180.0    # 3.5pt 数字宽 ≈180m/字
            h_m = 310.0                       # 3.5pt 字高 ≈310m
            margin_m = 60.0
            rx_m, ry_m = dy_m, -dx_m          # 倾向刺右侧法线（米制）
            off_m = (margin_m + (w_m / 2) * abs(rx_m) + (h_m / 2) * abs(ry_m))
            nx_ = geom.x + (dx_m * tick_m + rx_m * off_m) / LON_M
            ny_ = geom.y + (dy_m * tick_m + ry_m * off_m) / LAT_M
            ax.text(nx_, ny_, txt, fontsize=dip_fontsize, color=c,
                    ha="center", va="center", zorder=zorder + 1)


def render_attitude_id_layer(
    ax: Any,
    gdf: Any,
    zorder: int = 18,
    fontsize: float = 3.0,
    color: tuple[int, int, int] = (90, 90, 90),
) -> None:
    """标注产状点（LDZOFBA016.WT）索引 id（定位核验用，临时）。"""
    if gdf is None or len(gdf) == 0:
        return
    c = _rgb(color)
    for idx, row in gdf.iterrows():
        geom = row.geometry
        if geom is None or geom.is_empty:
            continue
        ax.text(geom.x, geom.y, str(idx), fontsize=fontsize, color=c,
                ha="left", va="bottom", zorder=zorder)


def render_mudvolcano_layer(
    ax: Any,
    gdf: Any,
    zorder: int = 17,
    color: tuple[int, int, int] = (220, 20, 20),
    meters_per_px: float | None = None,
) -> None:
    """渲染泥火山点（LDZOFBB099.WT 中 CHFCEC=="泥火山"，子图 1304）。

    符号（2026-09-07 用户定）：红色圆圈 + 圈外五条放射短线，
    短线长度 = 半径的 1/3；五条自正上方起 72° 均布。
    半径按图形参数 height/2（mm）经 meters_per_px 换算。
    """
    import numpy as np

    if gdf is None or len(gdf) == 0:
        return
    if meters_per_px is None:
        meters_per_px = 35.0
    c = _rgb(color)
    px_per_mm = 200.0 / 25.4
    LON_M = _geo_scale()[0]
    LAT_M = _geo_scale()[1]
    tt = np.linspace(0, 2 * math.pi, 48)
    for _, row in gdf.iterrows():
        geom = row.geometry
        if geom is None or geom.is_empty:
            continue
        h_mm = float(row.get("height") or 2.0)
        # 半径缩小至 0.5 倍；按米制坐标画正圆（等比例图面不畸变）
        r_m = (h_mm / 2.0) * px_per_mm * meters_per_px * 0.5
        ax.plot(geom.x + (r_m * np.cos(tt)) / LON_M,
                geom.y + (r_m * np.sin(tt)) / LAT_M,
                color=c, linewidth=0.6, zorder=zorder, solid_capstyle="round")
        for k in range(5):
            ang = math.radians(90.0 + k * 72.0)
            dx, dy = math.cos(ang), math.sin(ang)
            # 放射线加长：长度 = 半径（自圆边向外）
            ax.plot(
                [geom.x + dx * r_m / LON_M, geom.x + dx * (r_m * 2.0) / LON_M],
                [geom.y + dy * r_m / LAT_M, geom.y + dy * (r_m * 2.0) / LAT_M],
                color=c, linewidth=0.6, zorder=zorder, solid_capstyle="butt",
            )


def render_fold_layer(
    ax: Any,
    gdf: Any,
    zorder: int = 14,
    color: tuple[int, int, int] = (40, 40, 40),
    w_max_m: float = 100.0,
    syncline_codes: frozenset = frozenset({"01", "03"}),
    render_evidence: dict | None = None,
) -> None:
    """渲染褶皱轴线（LDZOFBA005.WL，2026-09-08 用户定；2026-09-29 向斜类扩码）。

    仅已决、开放的背斜/向斜轴线进入纺锤透镜符号分支：
    - 背斜类（02 背斜/04 复背斜）：黑色实线透镜（整体填充）+ 背向箭头；
    - 向斜类（syncline_codes，默认 {01 向斜, 03 复向斜}）：黑色断线透镜
      （均分长短相间区段）+ 对向箭头。
    01=向斜的码义证据（2026-09-29 名称自证裁定）：英吉沙 01×2（博勒库孜
    达坂-卡音向斜、恰看特勒克复式向斜）+ 奥依亚依拉克 01×44 名称全为
    向斜系、零反例；此前 `gzce!="03"` 二分把 01 误画为背斜（英吉沙 2 条、
    奥依亚依拉克 44 条）。库尔干无 01 码→本修正对该幅输出恒等。
    半宽剖面 w(s) = w_max_m × sin(π·s/L)。
    列覆盖：gdf 含 fold_class 列（geosciml4china 适配器词表驱动）时使用
    语义单源；pending 不得回落原生码或默认背斜。闭合几何（如穹隆图形）
    与 pending 均只画原生中性线，不生成开放轴透镜或方向箭头；穹隆形态
    与 anticline/syncline profile 分轴，不能由闭合或名称自动反推 profile。
    """
    if gdf is None or len(gdf) == 0:
        return
    import numpy as np

    LON_M = _geo_scale()[0]
    LAT_M = _geo_scale()[1]
    c = _rgb(color)

    def _lens(pts_m, w_max, s_vals=None):
        """由米制折线点 + 半宽剖面构造透镜多边形（度坐标）。
        s_vals 给定各点的全局弧长比例时按全局 sin 剖面取宽。"""
        n = len(pts_m)
        if n < 2:
            return None
        left, right = [], []
        for i, (x, y) in enumerate(pts_m):
            j1, j2 = max(0, i - 1), min(n - 1, i + 1)
            tx, ty = pts_m[j2][0] - pts_m[j1][0], pts_m[j2][1] - pts_m[j1][1]
            tn = math.hypot(tx, ty)
            if tn < 1e-9:
                tx, ty = 1.0, 0.0
                tn = 1.0
            nx, ny = -ty / tn, tx / tn
            s = (i / (n - 1)) if s_vals is None else s_vals[i]
            w = w_max * math.sin(math.pi * s)
            left.append((x + nx * w, y + ny * w))
            right.append((x - nx * w, y - ny * w))
        ring = left + right[::-1]
        return ([p[0] / LON_M for p in ring], [p[1] / LAT_M for p in ring])

    def _resample(coords, s0, s1, n=60):
        """按弧长比例 [s0,s1] 重采样折线（米制坐标）。"""
        pts = np.array(coords)
        diffs = np.diff(pts, axis=0)
        seg = np.sqrt((diffs ** 2).sum(axis=1))
        cum = np.concatenate([[0], np.cumsum(seg)])
        total = cum[-1]
        if total < 1e-9:
            return None
        out = []
        for d in np.linspace(cum[0] + s0 * total, cum[0] + s1 * total, n):
            j = int(np.searchsorted(cum, d)) - 1
            j = max(0, min(j, len(seg) - 1))
            if seg[j] < 1e-10:
                continue
            t = (d - cum[j]) / seg[j]
            p = pts[j] * (1 - t) + pts[j + 1] * t
            out.append((p[0] * LON_M, p[1] * LAT_M))
        return out

    def _fold_arrow(cm, nx, ny, outward, length_m=600.0, barb_m=300.0):
        """轴中点垂直轴向的表征箭头：outward=True 背斜（背向），False 向斜（对向）。"""
        cx0, cy0 = cm
        for sgn in (-1.0, 1.0):
            if outward:
                # 自轴心向外拉，箭头在外端
                x0, y0 = cx0, cy0
                x1 = cx0 + sgn * nx * length_m
                y1 = cy0 + sgn * ny * length_m
                dx, dy = sgn * nx, sgn * ny
            else:
                # 自外侧向轴心拉，箭头在轴心端
                x0 = cx0 + sgn * nx * length_m
                y0 = cy0 + sgn * ny * length_m
                x1, y1 = cx0, cy0
                dx, dy = -sgn * nx, -sgn * ny
            ax.plot([x0 / LON_M, x1 / LON_M], [y0 / LAT_M, y1 / LAT_M],
                    color=c, linewidth=0.6, zorder=zorder + 1,
                    solid_capstyle="butt")
            for ang in (math.radians(150), math.radians(-150)):
                ca, sa = math.cos(ang), math.sin(ang)
                bx = dx * ca - dy * sa
                by = dx * sa + dy * ca
                ax.plot([x1 / LON_M, (x1 + bx * barb_m) / LON_M],
                        [y1 / LAT_M, (y1 + by * barb_m) / LAT_M],
                        color=c, linewidth=0.6, zorder=zorder + 1,
                        solid_capstyle="butt")

    semantic_mode = "fold_class" in gdf.columns

    def _record(row, idx, gzce, profile, closed, mode, patches, arrow_lines):
        if render_evidence is not None:
            render_evidence.setdefault("folds", []).append({
                "feature_id": str(row.get("feature_id") or idx),
                "name": str(row.get("name") or row.get("GZCAB") or ""),
                "native_code": str(gzce or ""),
                "profile": profile,
                "geometry_closure": "closed" if closed else "open",
                "render_mode": mode,
                "lens_patches": int(patches),
                "directional_arrow_lines": int(arrow_lines),
            })

    for idx, row in gdf.iterrows():
        geom = row.geometry
        if geom is None or geom.is_empty:
            continue
        gzce = str(row.get("GZCE", ""))
        _fc = str(row.get("fold_class", "") or "")  # 词表语义列（优先）
        if semantic_mode:
            # GeoSciML/Lite 的 pending 是显式终态之一，禁止回落 GZCE 或
            # 借“非向斜”进入背斜。L1 镜像无 fold_class 时才使用旧码列，
            # 且同样只承认已注册的背斜/向斜码，其余保持 pending。
            profile = _fc if _fc in ("syncline", "anticline") else "pending"
        elif gzce in syncline_codes:
            profile = "syncline"
        elif gzce in {"02", "04"}:
            profile = "anticline"
        else:
            profile = "pending"
        is_syn = profile == "syncline"
        for g in ([geom] if geom.geom_type == "LineString" else geom.geoms):
            coords = list(g.coords)
            closed = bool(getattr(g, "is_ring", False)) or (
                len(coords) >= 4 and coords[0] == coords[-1])
            if closed or profile == "pending":
                # 开放轴透镜与方向箭头没有适用于闭合/未决图形的证据。
                # 保留原生几何作中性表达，不以虚线暗示“推测”，也不赋穹隆
                # 或背斜等新语义。K45 CHFCAC=000008 的穹隆闭合环属此通用闸。
                ax.plot([p[0] for p in coords], [p[1] for p in coords],
                        color=c, linewidth=0.6, zorder=zorder,
                        solid_capstyle="butt", solid_joinstyle="round")
                _record(row, idx, gzce, profile, closed,
                        "neutral_closed" if closed else "neutral_pending",
                        0, 0)
                continue
            patches_before = len(ax.patches)
            arrows_before = len(ax.lines)
            if is_syn:
                # 向斜类：整体极狭长椭圆（全局 sin 剖面），分 11 区段长短
                # 相间（长:短=3:2），中间 5 个短区段不渲染（2026-09-08 用户定）
                long_u, short_u = 3.0, 2.0
                total_u = 6 * long_u + 5 * short_u
                pos = 0.0
                for i in range(11):
                    u = long_u if i % 2 == 0 else short_u
                    s0, s1 = pos / total_u, (pos + u) / total_u
                    pos += u
                    if i % 2 == 1:
                        continue          # 短区段：透明（不渲染）
                    pts_m = _resample(coords, s0, s1, n=40)
                    if not pts_m:
                        continue
                    s_vals = [s0 + (s1 - s0) * j / (len(pts_m) - 1)
                              for j in range(len(pts_m))]
                    lens = _lens(pts_m, w_max_m, s_vals=s_vals)
                    if lens:
                        ax.fill(lens[0], lens[1], color=c, linewidth=0,
                                zorder=zorder)
            else:
                # 实线：整体一个透镜
                pts_m = _resample(coords, 0.0, 1.0, n=80)
                if not pts_m:
                    continue
                lens = _lens(pts_m, w_max_m)
                if lens:
                    ax.fill(lens[0], lens[1], color=c, linewidth=0,
                            zorder=zorder)
            # 轴中间部位表征箭头（2026-09-08 用户定）：
            # 背斜类（02/04）背向拉出、向斜类（03）对向拉出；
            # 03 锚点移至实线显示区段——中间长段（i=6，[15/28,18/28]）中点
            s_arrow = 16.5 / 28 if is_syn else 0.5
            cm = _resample(coords, s_arrow, s_arrow, n=2)
            tm = _resample(coords, max(0.0, s_arrow - 0.005),
                           min(1.0, s_arrow + 0.005), n=3)
            if cm and tm and len(tm) >= 2:
                tx, ty = tm[-1][0] - tm[0][0], tm[-1][1] - tm[0][1]
                tn = math.hypot(tx, ty)
                if tn > 1e-9:
                    nx, ny = -ty / tn, tx / tn
                    _fold_arrow(cm[0], nx, ny, outward=not is_syn)
            _record(row, idx, gzce, profile, False,
                    "syncline_open_axis" if is_syn else "anticline_open_axis",
                    len(ax.patches) - patches_before,
                    len(ax.lines) - arrows_before)


def render_water_layer(
    ax: Any,
    gdf: Any,
    zorder: int = 9,
    label_names: bool = True,
    name_color: tuple[int, int, int] = (30, 100, 180),
    name_fontsize: float = 4.5,
) -> None:
    """渲染水系线图层（LDLYAAE001.WL，按 GB 分型）。

    - 21010 常年河：蓝色实线；
    - 21021 时令河：蓝色断线 [3,2]；
    - 73020 冰雪区（用户 2026-09-08 核定）：浅蓝实线。
    - 名称沿水系线展布（2026-09-08 用户定）：同名段取最长者，
      逐字沿切向布设，走向朝左时整串翻转保持正读。
    """
    if gdf is None or len(gdf) == 0:
        return
    styles = {
        "21010": dict(color=(30, 120, 200), width=0.35, dashes=None),
        "21021": dict(color=(30, 120, 200), width=0.3, dashes=[3, 2]),
        "73020": dict(color=(100, 160, 220), width=0.3, dashes=None),
    }
    default = dict(color=(30, 120, 200), width=0.25, dashes=None)
    for _, row in gdf.iterrows():
        geom = row.geometry
        if geom is None or geom.is_empty:
            continue
        st = styles.get(str(row.get("GB", "")), default)
        c = _rgb(st["color"])
        for g in ([geom] if geom.geom_type == "LineString" else geom.geoms):
            coords = list(g.coords)
            draw_geological_boundary(
                ax, coords, color=[int(v * 255) for v in c],
                width=st["width"], zorder=zorder,
                dash_pattern=st["dashes"],
            )

    # 水系名称沿线展布
    if not label_names or "NAME" not in gdf.columns:
        return
    import numpy as np
    import matplotlib.patheffects as pe

    LAT_M = _geo_scale()[1]
    LON_M = _geo_scale()[0]
    step_m = name_fontsize * 220.0         # 字距（米，加大后≈2.4×字号）
    nc = _rgb(name_color)

    names = gdf["NAME"].astype(str).str.strip()
    named = gdf[(names != "") & (names != "None") & (names != "nan")]
    for nm, sub in named.groupby(named["NAME"].astype(str).str.strip()):
        # 同名取最长段
        geom = max((g for g in sub.geometry if g is not None and not g.is_empty),
                   key=lambda g: g.length, default=None)
        if geom is None:
            continue
        coords = np.array(geom.coords)
        diffs = np.diff(coords, axis=0)
        seg = np.sqrt((diffs ** 2).sum(axis=1))
        cum = np.concatenate([[0], np.cumsum(seg)])
        total = cum[-1]
        n = len(nm)
        if total < 1e-9 or n == 0:
            continue
        step = min(step_m / LON_M, total / max(n, 1) * 0.9)
        # 整体走向：朝左（|角度|>90）则整串翻转
        dxm = (coords[-1][0] - coords[0][0]) * LON_M
        dym = (coords[-1][1] - coords[0][1]) * LAT_M
        overall = math.degrees(math.atan2(dym, dxm))
        flip = overall > 90 or overall < -90
        text = nm[::-1] if flip else nm
        mid = total / 2
        for i, ch in enumerate(text):
            d = mid + (i - (n - 1) / 2) * step
            d = max(0.0, min(d, total))
            j = int(np.searchsorted(cum, d)) - 1
            j = max(0, min(j, len(seg) - 1))
            if seg[j] < 1e-10:
                continue
            t = (d - cum[j]) / seg[j]
            p = coords[j] * (1 - t) + coords[j + 1] * t
            ang = math.degrees(math.atan2(
                (coords[j + 1][1] - coords[j][1]) * LAT_M,
                (coords[j + 1][0] - coords[j][0]) * LON_M))
            if flip:
                ang += 180
            ax.text(
                p[0], p[1], ch, fontsize=name_fontsize, color=nc,
                rotation=ang, rotation_mode="anchor",
                ha="center", va="center", zorder=zorder + 1,
                path_effects=[pe.withStroke(linewidth=1.0,
                                            foreground="white", alpha=0.6)],
            )


def render_water_polygon_layer(
    ax: Any,
    gdf: Any,
    zorder: int = 5,
) -> None:
    """渲染水系面图层（LDLYAAE002.WP，GB=73020 冰雪区，用户 2026-09-08 核定）。

    雪区：**白色填充 + 浅蓝小点阵（菱形交错）** + 青蓝边界。
    点阵用网格散点实现（直径可调，比 matplotlib hatch 点径可控）。
    """
    if gdf is None or len(gdf) == 0:
        return
    import math

    import numpy as np
    from shapely.geometry import MultiPolygon, Polygon

    from geosciml4china.render.pattern_engine import _polygon_path_patch

    LON_M = _geo_scale()[0]
    LAT_M = _geo_scale()[1]
    dot_c = _rgb((150, 190, 225))
    edge_c = _rgb((100, 160, 220))
    spacing_m = 250.0      # 点间距（1.0mm）
    dot_size = 0.5         # 点径（pt^2 面积，≈0.25mm 直径，缩小后）

    for geom in gdf.geometry:
        if geom is None or geom.is_empty:
            continue
        for poly in ([geom] if isinstance(geom, Polygon) else geom.geoms):
            patch = _polygon_path_patch(
                poly, facecolor=(1.0, 1.0, 1.0), edgecolor="none",
                linewidth=0.0, alpha=1.0, zorder=zorder,
            )
            ax.add_patch(patch)
            minx, miny, maxx, maxy = poly.bounds
            xs_g, ys_g = [], []
            row = 0
            ym = spacing_m / 2
            while ym < (maxy - miny) * LAT_M:
                # 菱形（交错）排列：奇数行错开半间距
                xm = spacing_m / 2 + (row % 2) * spacing_m / 2
                while xm < (maxx - minx) * LON_M:
                    xs_g.append(minx + xm / LON_M)
                    ys_g.append(miny + ym / LAT_M)
                    xm += spacing_m
                ym += spacing_m
                row += 1
            sc = ax.scatter(
                xs_g, ys_g, s=dot_size, c=[dot_c], marker="o",
                linewidths=0, zorder=zorder,
            )
            sc.set_clip_path(patch)
            xs, ys = poly.exterior.xy
            ax.plot(xs, ys, color=edge_c, linewidth=0.3, zorder=zorder)


def render_waterbody_layer(
    ax: Any,
    gdf: Any,
    zorder: int = 5,
) -> None:
    """渲染水体面图层（六安 LDLYAAE002.WP，用户 2026-09-08 核定=水体）。

    蓝色水面填充 + 蓝色边界（与库尔干 73020 冰雪区白点阵相互独立）。
    """
    if gdf is None or len(gdf) == 0:
        return
    from shapely.geometry import MultiPolygon, Polygon

    from geosciml4china.render.pattern_engine import _polygon_path_patch

    fill_c = _rgb((170, 210, 240))
    edge_c = _rgb((60, 130, 200))
    for geom in gdf.geometry:
        if geom is None or geom.is_empty:
            continue
        for poly in ([geom] if isinstance(geom, Polygon) else geom.geoms):
            patch = _polygon_path_patch(
                poly, facecolor=fill_c, edgecolor="none",
                linewidth=0.0, alpha=0.95, zorder=zorder,
            )
            ax.add_patch(patch)
            xs, ys = poly.exterior.xy
            ax.plot(xs, ys, color=edge_c, linewidth=0.3, zorder=zorder)


def render_point_layer(
    gdf: Any,
    mapping: dict,
    filename: str,
    zorder: int = 20,
) -> None:
    """渲染点状图层（产状符号、代号标注等）。"""
    layer_info = mapping.get("point_layers", {}).get(filename)
    if not layer_info:
        return

    # 产状点专层（LDZOFBA016.WT）：GZBBAB 走向 / GZBBAD 倾角，真实方位
    if "GZBBAB" in gdf.columns:
        for _, row in gdf.iterrows():
            geom = row.geometry
            if geom is None:
                continue
            try:
                strike = float(row.get("GZBBAB") or 0)
                dip = float(row.get("GZBBAD") or 0)
            except (ValueError, TypeError):
                continue
            draw_attitude(ax, geom.x, geom.y, strike, dip)
        return

    role = layer_info.get("role", "")
    type_field = layer_info.get("type_field", "CHFCEC")
    code_field = layer_info.get("code_field", "CHFCED")
    point_styles = layer_info.get("point_styles", {})

    # 对代号标注点做碎片合并（仅针对含"代号"类型的图层）
    if type_field in gdf.columns and "代号" in set(gdf[type_field].astype(str)):
        gdf = _cluster_and_merge_labels(gdf, eps=0.012)

    for _, row in gdf.iterrows():
        geom = row.geometry
        if geom is None:
            continue
        x, y = geom.x, geom.y

        ptype = str(row.get(type_field, ""))

        if ptype == "产状":
            # 产状符号
            try:
                dip = float(row.get(code_field, 0) or 0)
            except (ValueError, TypeError):
                dip = 0
            # 走向从邻近字段获取，若无则默认0
            strike = 0
            for sf in ["GZECE", "走向", "STRIKE"]:
                if sf in row:
                    try:
                        strike = float(row[sf] or 0)
                        break
                    except (ValueError, TypeError):
                        pass
            draw_attitude(ax, x, y, strike, dip)

        elif ptype == "断层辅助点":
            # 断层产状点
            try:
                dip = float(row.get(code_field, 0) or 0)
            except (ValueError, TypeError):
                dip = 0
            if dip > 0:
                draw_dip_only(ax, x, y, dip, color=(220, 20, 20))

        elif ptype == "代号":
            # 地层代号标注（→/↓/↑ 控制码转为上下角标）
            label = _code_to_mathtext(str(row.get(code_field, "")))
            if label:
                ax.text(x, y, label, fontsize=4.5, ha="center", va="center",
                        zorder=zorder,
                        bbox=dict(boxstyle="round,pad=0.05",
                                  fc="white", ec="none", alpha=0.5))

        elif ptype == "化石":
            draw_fossil_symbol(ax, x, y)

        elif ptype == "泥火山":
            draw_mud_volcano(ax, x, y)

        elif ptype == "褶皱辅助点":
            ax.plot(x, y, marker="s", markersize=2, color=_rgb((80, 80, 80)), zorder=zorder)

        else:
            # 默认小点
            ax.plot(x, y, ".", markersize=1, color="black", zorder=zorder)


# ---------------------------------------------------------------------------
# 图例与装饰
# ---------------------------------------------------------------------------

def _draw_scale_bar(ax: Any, bbox: tuple[float, float, float, float]) -> None:
    """绘制比例尺（自动识别经纬度/投影米坐标）。"""
    width = bbox[2] - bbox[0]
    height = bbox[3] - bbox[1]
    mid_lat = (bbox[1] + bbox[3]) / 2

    # 启发式：bbox 宽度 < 20 视为经纬度（度），换算为公里
    if width < 20:
        km_per_deg = 111.32 * math.cos(math.radians(mid_lat))
        width_km = width * km_per_deg
        is_degrees = True
    else:
        width_km = width / 1000.0
        is_degrees = False

    scale_km = width_km / 5
    # 取整到整公里数
    for step in [1, 2, 5, 10, 20, 30, 50, 100, 200]:
        if scale_km <= step:
            scale_km = step
            break
    else:
        scale_km = 200

    # 换算回地图单位
    if is_degrees:
        scale_len = scale_km / km_per_deg
    else:
        scale_len = scale_km * 1000.0

    x0 = bbox[0] + width * 0.03
    y0 = bbox[1] + height * 0.02
    ax.plot([x0, x0 + scale_len], [y0, y0], "k-", linewidth=2, zorder=30)
    ax.plot([x0, x0], [y0 - height * 0.005, y0 + height * 0.005], "k-", linewidth=1, zorder=30)
    ax.plot([x0 + scale_len, x0 + scale_len], [y0 - height * 0.005, y0 + height * 0.005],
            "k-", linewidth=1, zorder=30)
    ax.text(x0 + scale_len / 2, y0 + height * 0.015, f"{scale_km:g} km",
            fontsize=7, ha="center", va="bottom", zorder=30)


def _draw_legend(
    ax: Any,
    mapping: dict,
    fault_styles: dict | None = None,
    sections: tuple[str, ...] = ("units", "faults", "lines"),
    rendered_files: set[str] | None = None,
) -> None:
    """绘制图例（图廓右侧）：地层单元 + 断层类型 + 地质界线与水系。

    sections 控制绘制哪些部分："units" 地层、"faults" 断层、"lines" 界线水系。
    rendered_files 为实际参与渲染的文件名集合，图例只列出这些文件的条目。
    """
    import matplotlib.lines as mlines

    _LS = {"solid": "-", "dashed": "--", "dashdot": "-.", "dotted": ":"}

    def _shown(fname: str) -> bool:
        return rendered_files is None or fname in rendered_files

    # ---- 1) 地层图例（全部单元，不截断） ----
    handles_units: list = []
    seen: set = set()
    for filename, layer_info in mapping.get("polygon_layers", {}).items():
        if not _shown(filename):
            continue
        units = layer_info.get("units", {})
        for raw_code, entry in units.items():
            norm = _normalize_mgis_code(raw_code)
            if norm in seen:
                continue
            seen.add(norm)
            rgb = entry.get("rgb", [200, 200, 200])
            name = entry.get("name", norm)
            pattern = entry.get("pattern")
            hatch = None
            if pattern:
                from geosciml4china.render.pattern_engine import get_hatch
                hatch = get_hatch(pattern)
            handles_units.append(mpatches.Patch(
                facecolor=_rgb(rgb), edgecolor="black", linewidth=0.3,
                label=f"{_code_to_mathtext(raw_code)} {name}", hatch=hatch,
            ))

    if handles_units and "units" in sections:
        leg1 = ax.legend(
            handles=handles_units, loc="upper left",
            bbox_to_anchor=(1.01, 1.0),
            fontsize=5.5, framealpha=0.95, ncol=2,
            title="地层与岩体", title_fontsize=7,
            borderpad=0.4, labelspacing=0.25,
            columnspacing=0.6, handletextpad=0.4,
        )
        ax.add_artist(leg1)

    # ---- 2) 断层类型图例（GZEEB 定稿） ----
    handles_faults: list = []
    if fault_styles and "faults" in sections:
        for code, info in sorted(fault_styles.get("fault_types", {}).items()):
            if not info.get("count", 0):
                continue
            line = info.get("line", {})
            rgb = line.get("rgb", [220, 20, 20])
            width = max(line.get("width", 0.6), 1.0)
            ls = _LS.get(line.get("style", "solid"), "-")
            handles_faults.append(mlines.Line2D(
                [], [], color=_rgb(rgb), linewidth=width, linestyle=ls,
                label=f"{code} {info.get('name', '')}",
            ))

    if handles_faults:
        leg2 = ax.legend(
            handles=handles_faults, loc="upper left",
            bbox_to_anchor=(1.01, 0.47),
            fontsize=5.5, framealpha=0.95,
            title="断层类型（GZEEB）", title_fontsize=7,
            borderpad=0.4, labelspacing=0.3, handletextpad=0.5,
        )
        ax.add_artist(leg2)

    # ---- 3) 地质界线与水系图例 ----
    handles_lines: list = []
    line_layers = mapping.get("line_layers", {})
    if "lines" in sections:
        for fname in ["LDZOFBA002.WL", "LDLYAAE001.WL"]:
            if not _shown(fname):
                continue
            info = line_layers.get(fname, {})
            for code, st in sorted(info.get("line_styles", {}).items()):
                rgb = st.get("rgb", [51, 51, 51])
                width = max(st.get("width", 0.4), 0.9)
                dp = st.get("dash_pattern")
                ls = (0, tuple(dp)) if dp else _LS.get(st.get("style", "solid"), "-")
                handles_lines.append(mlines.Line2D(
                    [], [], color=_rgb(rgb), linewidth=width, linestyle=ls,
                    label=f"{code} {st.get('name', '')}",
                ))

    if handles_lines:
        leg3 = ax.legend(
            handles=handles_lines, loc="upper left",
            bbox_to_anchor=(1.01, 0.26),
            fontsize=5.5, framealpha=0.95,
            title="地质界线与水系（GZBD/GB）", title_fontsize=7,
            borderpad=0.4, labelspacing=0.3, handletextpad=0.5,
        )
        ax.add_artist(leg3)


def _draw_north_arrow(ax: Any, bbox: tuple[float, float, float, float]) -> None:
    """绘制指北针。"""
    width = bbox[2] - bbox[0]
    height = bbox[3] - bbox[1]
    x = bbox[2] - width * 0.05
    y = bbox[3] - height * 0.08

    ax.annotate(
        "N", xy=(x, y + height * 0.04), xytext=(x, y),
        fontsize=8, ha="center", va="bottom",
        arrowprops=dict(arrowstyle="->", color="black", lw=1.5),
        zorder=30,
    )


# ---------------------------------------------------------------------------
# 主渲染入口
# ---------------------------------------------------------------------------

def draw_map_layers(
    ax: Any,
    map_ir: Map,
    mapping: dict,
    fault_styles: dict,
    *,
    bare: bool = False,
    aux_label_ids: Any = None,
    aux_label_1281_ids: bool = False,
    fault_seg_ids: bool = False,
    render_evidence: dict | None = None,
) -> None:
    """在既有 ax 上绘制 Map IR 的全部图层（唯一派发循环，2026-09-28 单源化）。

    render_map_to_pdf 与 geosciml_render.render_map_with_overlays 共用本函数——
    新增图层角色只改这里（此前两份派发循环漂移致 overlay 缺 fossil/mudvol/fold
    三层的教训，2026-09-28）。
    """
    # RenderFrame 显式单位因子优先；缺省保持原纬度参考换算。
    _frame_unit_scale = getattr(map_ir, "unit_scale_xy", None)
    set_unit_scale(_frame_unit_scale)
    if _frame_unit_scale is None and map_ir.bbox:
        set_geo_latitude((map_ir.bbox[1] + map_ir.bbox[3]) / 2.0)

    # 供不整合界线"年轻侧"判定的上下文多边形（预计算时代级别）
    context_polygons = None
    poly_frames = []
    for layer in map_ir.layers:
        lgdf = layer.geodataframe
        _is_poly = (getattr(layer, "role", None) == "polygon") if getattr(
            layer, "role", None) is not None else layer.name.lower().startswith("polygon|")
        if (
            _is_poly
            and lgdf is not None
            and len(lgdf) > 0
            and "QDUECC" in lgdf.columns
        ):
            poly_frames.append(lgdf[["QDUECC", "geometry"]])
    if poly_frames:
        import pandas as pd
        context_polygons = pd.concat(poly_frames, ignore_index=True)
        context_polygons["_age"] = context_polygons["QDUECC"].map(_unit_age_rank)

    # 断层线图层引用（供 faultaux 辅助点图层做投影归属）
    fault_gdf = None
    for layer in map_ir.layers:
        _is_fault = (getattr(layer, "role", None) == "fault") if getattr(
            layer, "role", None) is not None else (
            "fault" in layer.name.lower() and "deep" not in layer.name.lower())
        if _is_fault:
            lgdf = layer.geodataframe
            if lgdf is not None and len(lgdf) > 0:
                fault_gdf = lgdf
                break

    # 逐图层派发
    for layer in map_ir.layers:
        if not layer.visible:
            continue
        gdf = layer.geodataframe
        if gdf is None or len(gdf) == 0:
            continue

        # 通过 layer.role（语义模式，2026-09-23 架构）或 layer.name 判断渲染方式
        name = layer.name.lower()
        role = getattr(layer, "role", None)

        def _is(r: str, *names: str) -> bool:
            if role is not None:
                return role == r
            return any(n in name for n in names)

        if _is("fault_aux", "faultaux"):
            # 断层辅助点图层（垂直箭头注倾角 / 垂直平行双短线）
            # 按最终图幅几何预计算 米/像素（bare=整幅；非 bare=轴区宽）
            mpp = None
            if map_ir.bbox:
                span_m = (map_ir.bbox[2] - map_ir.bbox[0]) * (
                    _geo_scale()[0]
                )
                frac = 1.0 if bare else (0.80 - 0.04)
                axes_px = map_ir.figsize[0] * map_ir.dpi * frac
                mpp = (map_ir.meters_per_px if map_ir.meters_per_px is not None
                           else span_m / axes_px)
            render_fault_aux_layer(
                ax, fault_gdf, gdf, zorder=layer.zorder,
                meters_per_px=mpp, label_ids=aux_label_ids,
                label_1281_ids=aux_label_1281_ids,
                assoc_from="properties" if role == "fault_aux" else "csv")
        elif _is("fossil", "fossil"):
            # 化石点（2026-09-28 孢粉 3021=正圆+圈内三角形，用户定）
            mpp = None
            if map_ir.bbox:
                span_m = (map_ir.bbox[2] - map_ir.bbox[0]) * (
                    _geo_scale()[0]
                )
                mpp = (map_ir.meters_per_px if map_ir.meters_per_px is not None
                           else span_m / (map_ir.figsize[0] * map_ir.dpi))
            render_fossil_layer(ax, gdf, zorder=layer.zorder, meters_per_px=mpp)
        elif _is("mudvolcano", "mudvol"):
            # 泥火山点（红圈 + 五条放射短线）
            mpp = None
            if map_ir.bbox:
                span_m = (map_ir.bbox[2] - map_ir.bbox[0]) * (
                    _geo_scale()[0]
                )
                mpp = (map_ir.meters_per_px if map_ir.meters_per_px is not None
                           else span_m / (map_ir.figsize[0] * map_ir.dpi))
            render_mudvolcano_layer(ax, gdf, zorder=layer.zorder, meters_per_px=mpp)
        elif _is("waterline", "waterline"):
            # 水系线（GB 分型）
            render_water_layer(ax, gdf, zorder=layer.zorder)
        elif _is("waterpoly", "waterpoly"):
            # 水系面（GB=73020 浅蓝填充）
            render_water_polygon_layer(ax, gdf, zorder=layer.zorder)
        elif role is None and "waterbody" in name:
            # 水体面（六安 LDLYAAE002，蓝色水面）
            render_waterbody_layer(ax, gdf, zorder=layer.zorder)
        elif _is("fold", "fold"):
            # 已决开放轴才绘制褶皱透镜；pending/闭合图形保留中性原生线。
            render_fold_layer(ax, gdf, zorder=layer.zorder,
                              render_evidence=render_evidence)
        elif _is("attitude", "attitude"):
            # 产状符号（分类别 T 形/双线/线理箭头）；类型配色为临时核验用
            mpp = None
            if map_ir.bbox:
                span_m = (map_ir.bbox[2] - map_ir.bbox[0]) * (
                    _geo_scale()[0]
                )
                mpp = (map_ir.meters_per_px if map_ir.meters_per_px is not None
                           else span_m / (map_ir.figsize[0] * map_ir.dpi))
            render_attitude_layer(
                ax, gdf, zorder=layer.zorder, meters_per_px=mpp,
                type_colors={
                    "202001": (40, 40, 40),    # 地层产状：黑
                    "202005": (40, 40, 40),    # 片理产状：黑（用户定）
                    "202004": (0, 150, 0),     # 倒转地层产状：绿
                    "202011": (220, 0, 0),     # 面理产状：红
                    "202007": (220, 0, 0),     # 面理产状（2026-09-24 用户裁定）：红
                    "面理产状": (220, 0, 0),   # 面理产状（sem_type 有效类型）：红
                    "片麻理产状": (150, 20, 160),  # 片麻理产状（S 形曲线符号）：紫
                },
                render_evidence=render_evidence,
            )
        elif (role == "fault") if role is not None else (
                "fault" in name and "deep" not in name):
            # 断层图层
            type_field = "GZEEB" if "GZEEB" in gdf.columns else "GZBD"
            render_fault_layer(ax, gdf, fault_styles, type_field=type_field,
                               zorder=layer.zorder, context_polygons=context_polygons,
                               label_seg_ids=fault_seg_ids,
                               render_evidence=render_evidence)
        elif _is("polygon", "polygon", "strata", "intrusive", "metamorphic"):
            # 面状地质图层（语义模式 filename=None → 按要素 _src_file 查配色）
            filename = None if role == "polygon" else (
                layer.name.split("|")[-1].strip() if "|" in layer.name else layer.name)
            render_polygon_layer(
                ax, gdf, mapping, filename, zorder=layer.zorder,
            )
        elif _is("boundary", "line", "boundary", "water"):
            filename = layer.name.split("|")[-1].strip() if "|" in layer.name else layer.name
            render_line_layer(
                ax, gdf, mapping, filename,
                zorder=layer.zorder, context_polygons=context_polygons,
                render_evidence=render_evidence,
            )
        elif "point" in name or "label" in name or "attitude" in name:
            filename = layer.name.split("|")[-1].strip() if "|" in layer.name else layer.name
            render_point_layer(ax, gdf, mapping, filename, zorder=layer.zorder)
        else:
            # 回退：通用渲染
            _render_generic(ax, gdf, layer.zorder)


def render_map_to_pdf(
    map_ir: Map,
    output_path: str | Path,
    color_mapping_path: str | Path = "data/geological_unit_color_mapping_final.json",
    fault_styles_path: str | Path = "data/fault_rendering_styles.json",
    legend_sections: tuple[str, ...] = ("units", "faults", "lines"),
    bare: bool = False,
    aux_label_ids: Any = None,
    aux_label_1281_ids: bool = False,
    fault_seg_ids: bool = False,
) -> Path:
    """将 Map IR 渲染为 PDF 文件（同时输出同名 PNG）。

    legend_sections 控制图例内容："units" 地层、"faults" 断层、"lines" 界线水系。
    bare=True 时只画图层内容：无标题、坐标轴、比例尺、指北针、图例，
    图面充满整个图幅，便于调整渲染策略。
    """
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)

    # RenderFrame 显式单位因子优先；缺省保持原纬度参考换算。
    _frame_unit_scale = getattr(map_ir, "unit_scale_xy", None)
    set_unit_scale(_frame_unit_scale)
    if _frame_unit_scale is None and map_ir.bbox:
        set_geo_latitude((map_ir.bbox[1] + map_ir.bbox[3]) / 2.0)

    mapping = load_color_mapping(color_mapping_path)
    fault_styles = load_fault_styles(fault_styles_path)

    # Headless setup and the established CJK font chain are applied only when
    # rendering is requested, never as a module-import side effect.
    from .certified import _configure_matplotlib
    _configure_matplotlib()

    fig, ax = plt.subplots(1, 1, figsize=map_ir.figsize)
    ax.set_aspect("equal")
    ax.set_facecolor("white")

    # 全部图层经唯一派发循环绘制（2026-09-28 单源化）
    render_evidence = {}
    draw_map_layers(
        ax, map_ir, mapping, fault_styles,
        bare=bare, aux_label_ids=aux_label_ids,
        aux_label_1281_ids=aux_label_1281_ids, fault_seg_ids=fault_seg_ids,
        render_evidence=render_evidence,
    )

    # 设置范围
    if map_ir.bbox:
        ax.set_xlim(map_ir.bbox[0], map_ir.bbox[2])
        ax.set_ylim(map_ir.bbox[1], map_ir.bbox[3])
        if not bare:
            _draw_scale_bar(ax, map_ir.bbox)
            _draw_north_arrow(ax, map_ir.bbox)
    else:
        ax.autoscale()

    if bare:
        # 裸图模式：去掉一切整饰，图面充满图幅
        ax.set_xticks([])
        ax.set_yticks([])
        for spine in ax.spines.values():
            spine.set_visible(False)
        fig.subplots_adjust(left=0, right=1, top=1, bottom=0)
    else:
        ax.set_title(map_ir.title, fontsize=14, fontweight="bold")
        ax.set_xlabel("经度 (°E)", fontsize=8)
        ax.set_ylabel("纬度 (°N)", fontsize=8)
        ax.tick_params(labelsize=7)

        # 图例（右侧图廓外，需预留右边距）；仅列出实际渲染的文件
        rendered_files: set[str] = set()
        for layer in map_ir.layers:
            if "|" in layer.name:
                rendered_files.add(layer.name.split("|")[-1].strip())
            else:
                rendered_files.add(layer.name)
        _draw_legend(
            ax, mapping, fault_styles,
            sections=legend_sections, rendered_files=rendered_files,
        )

        fig.subplots_adjust(left=0.04, right=0.80, top=0.96, bottom=0.05)

    with PdfPages(str(output)) as pdf:
        pdf.savefig(fig, dpi=map_ir.dpi)

    # 同步输出 PNG 便于快速查看
    png_path = output.with_suffix(".png")
    fig.savefig(png_path, dpi=map_ir.dpi)
    plt.close(fig)
    evidence_payload = dict(render_evidence)
    evidence_payload["summary"] = _render_evidence_summary(render_evidence)
    output.with_suffix(".render-evidence.json").write_text(
        json.dumps(evidence_payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    if evidence_payload["summary"]["attitude_dip_invalid"]:
        print(f"!! 产状倾角非法/超域 {evidence_payload['summary']['attitude_dip_invalid']} 点："
              "保留产状符号、不绘制倾角数字，详见 .render-evidence.json")
    if evidence_payload["summary"]["missing_semantic_styles"]:
        print(f"!! 已决语义缺样式 {evidence_payload['summary']['missing_semantic_styles']} 条："
              "未猜测线形、未绘制，详见 .render-evidence.json")
    return output


def _render_generic(ax: Any, gdf: Any, zorder: int) -> None:
    """通用图层渲染（回退方案）。"""
    geom_types = set(gdf.geometry.geom_type.dropna().unique())

    if geom_types & {"Polygon", "MultiPolygon"}:
        gdf.plot(ax=ax, facecolor="lightgray", edgecolor="black",
                 linewidth=0.2, zorder=zorder, alpha=0.5)
    elif geom_types & {"LineString", "MultiLineString"}:
        gdf.plot(ax=ax, edgecolor="gray", linewidth=0.3, zorder=zorder)
    elif geom_types & {"Point", "MultiPoint"}:
        gdf.plot(ax=ax, markersize=2, color="black", zorder=zorder)
