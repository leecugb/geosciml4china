"""图案填充引擎：地质图花纹填充（侵入岩花纹、变质岩花纹等）。

使用 matplotlib hatch 作为主要填充方式（高性能），
对于复杂花纹保留逐点绘制回退方案。

基于 DZ/T 0179 表 16-21 的花纹图案规范。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np


def _polygon_path(poly: Any):
    """构建含空洞的 matplotlib Path（外环 + 内环，非零环绕规则下洞不填充）。"""
    from matplotlib.path import Path
    from shapely.geometry.polygon import orient

    # 统一绕向：外环 CCW、内环 CW（解析环可能相反，归一后非零规则稳定镂空）
    poly = orient(poly, sign=1.0)
    verts, codes = [], []
    rings = [poly.exterior] + list(poly.interiors)
    for ring in rings:
        cs = list(ring.coords)
        verts.extend(cs)
        codes.extend([Path.MOVETO] + [Path.LINETO] * (len(cs) - 2) + [Path.CLOSEPOLY])
    return Path(verts, codes)


def _polygon_path_patch(poly: Any, **kwargs: Any) -> Any:
    """含空洞的 PathPatch。"""
    from matplotlib.patches import PathPatch

    return PathPatch(_polygon_path(poly), **kwargs)


# 花纹图案 → matplotlib hatch 字符串
HATCH_MAP = {
    "igneous_dots": "..",       # 侵入岩点状花纹
    "igneous_v": "vv",          # 侵入岩V形花纹
    "gneiss_dashes": "--",      # 片麻岩短线花纹
    "schist_wavy": "////",      # 片岩斜线花纹
    "marble_crosses": "xx",     # 大理岩十字花纹
    "quartzite_triangles": "\\\\\\",  # 石英岩三角花纹
    "phyllite_dashes": "--",    # 千枚岩
    "hornfels_dots": "..",      # 角岩
}

# 自定义瓦片花纹（程序化绘制，非 matplotlib hatch）
CUSTOM_PATTERNS = ("cross_bold_h", "cross_diag_eq", "cross_up_tack",
                   "n_up_tack", "dots3_up_tack", "up_tack", "dashdash_lt",
                   "x_marks")


def apply_tile_pattern(
    ax: Any,
    geometry: Any,
    fill_color: tuple[float, float, float],
    pattern_name: str,
    pattern_color: tuple[float, float, float] = (0.3, 0.3, 0.3),
    alpha: float = 1.0,
    zorder: int = 5,
) -> None:
    """自定义瓦片花纹填充（2026-09-08 用户定）。

    - cross_bold_h：十字花纹，横轴加粗（γπ 花岗斑岩）；
    - cross_diag_eq：十字与斜等号（//）棋盘交错（二长花岗岩）；
    - cross_up_tack：十字与丄形（⊥，横线上竖）棋盘交错（γδ 花岗闪长岩）；
    - n_up_tack：N 字形与丄形棋盘交错（γο 斜长花岗岩）；
    - dots3_up_tack：三点（品字形）与丄形棋盘交错（δo 石英闪长岩）；
    - up_tack：全丄形（δ 闪长岩）。
    尺寸按 1:25 万图面毫米换算（1mm = 250m）：十字臂半长 150m、
    网格间距 600m、斜等号笔长 130m、双笔间距 60m、点径 30m。
    """
    import math

    from matplotlib.lines import Line2D
    from matplotlib.patches import Polygon as MplPolygon
    from shapely.geometry import MultiPolygon, Polygon

    from . import pdf_writer as _pw
    LON_M = _pw._geo_scale()[0]
    LAT_M = _pw._geo_scale()[1]
    ARM = 150.0
    GAP = 600.0
    EQ_ARM = 130.0
    EQ_OFF = 60.0

    def _draw(poly: Polygon):
        patch = _polygon_path_patch(
            poly,
            facecolor=fill_color, edgecolor="none", linewidth=0.0,
            alpha=alpha, zorder=zorder,
        )
        ax.add_patch(patch)
        minx, miny, maxx, maxy = poly.bounds
        # Absolute metre-based grid, matching the SVG tile engine below.
        # Adjacent polygons and MultiPolygon parts therefore share both motif
        # positions and checkerboard parity instead of restarting at minx/miny.
        kx0 = math.floor(minx * LON_M / GAP) - 1
        kx1 = math.ceil(maxx * LON_M / GAP) + 1
        ky0 = math.floor(miny * LAT_M / GAP) - 1
        ky1 = math.ceil(maxy * LAT_M / GAP) + 1
        items = []  # (xs_m, ys_m, lw)
        dots = []   # (x_m, y_m)
        for iy in range(ky0, ky1):
            ym = iy * GAP
            for ix in range(kx0, kx1):
                xm = ix * GAP
                if pattern_name == "cross_bold_h":
                    items.append(((xm - ARM, xm + ARM), (ym, ym), 0.8))
                    items.append(((xm, xm), (ym - ARM, ym + ARM), 0.3))
                elif pattern_name == "x_marks":
                    # × 形（ν 辉长岩）：两对角交叉
                    items.append(((xm - ARM, xm + ARM),
                                  (ym - ARM, ym + ARM), 0.3))
                    items.append(((xm - ARM, xm + ARM),
                                  (ym + ARM, ym - ARM), 0.3))
                elif pattern_name == "dashdash_lt":
                    # "--<"：两短横 + 左尖角（οφ 角闪石岩）
                    items.append(((xm - ARM, xm - ARM * 0.35), (ym, ym), 0.3))
                    items.append(((xm - ARM * 0.05, xm + ARM * 0.6),
                                  (ym, ym), 0.3))
                    items.append(((xm + ARM, xm + ARM * 0.55),
                                  (ym + ARM * 0.45, ym), 0.3))
                    items.append(((xm + ARM * 0.55, xm + ARM),
                                  (ym, ym - ARM * 0.45), 0.3))
                elif pattern_name == "up_tack":
                    # 丄形（⊥）：横线 + 中点上竖
                    items.append(((xm - ARM, xm + ARM), (ym, ym), 0.3))
                    items.append(((xm, xm), (ym, ym + ARM), 0.3))
                elif pattern_name == "cross_up_tack":
                    if (ix + iy) % 2 == 0:
                        # 十字
                        items.append(((xm - ARM, xm + ARM), (ym, ym), 0.3))
                        items.append(((xm, xm), (ym - ARM, ym + ARM), 0.3))
                    else:
                        # 丄形（⊥）：横线 + 中点上竖
                        items.append(((xm - ARM, xm + ARM), (ym, ym), 0.3))
                        items.append(((xm, xm), (ym, ym + ARM), 0.3))
                elif pattern_name == "n_up_tack":
                    if (ix + iy) % 2 == 0:
                        # N 字形：左竖 + 对角 + 右竖
                        items.append(((xm - ARM, xm - ARM),
                                      (ym - ARM, ym + ARM), 0.3))
                        items.append(((xm - ARM, xm + ARM),
                                      (ym + ARM, ym - ARM), 0.3))
                        items.append(((xm + ARM, xm + ARM),
                                      (ym - ARM, ym + ARM), 0.3))
                    else:
                        items.append(((xm - ARM, xm + ARM), (ym, ym), 0.3))
                        items.append(((xm, xm), (ym, ym + ARM), 0.3))
                elif pattern_name == "dots3_up_tack":
                    if (ix + iy) % 2 == 0:
                        # 三点（品字形：上一下二）
                        dots.append((xm, ym + ARM * 0.6))
                        dots.append((xm - ARM * 0.7, ym - ARM * 0.5))
                        dots.append((xm + ARM * 0.7, ym - ARM * 0.5))
                    else:
                        items.append(((xm - ARM, xm + ARM), (ym, ym), 0.3))
                        items.append(((xm, xm), (ym, ym + ARM), 0.3))
                elif pattern_name == "cross_diag_eq":
                    if (ix + iy) % 2 == 0:
                        items.append(((xm - ARM, xm + ARM), (ym, ym), 0.3))
                        items.append(((xm, xm), (ym - ARM, ym + ARM), 0.3))
                    else:
                        for sgn in (-1.0, 1.0):
                            cx0 = xm - EQ_OFF * sgn * 0.7071
                            cy0 = ym + EQ_OFF * sgn * 0.7071
                            items.append(((cx0 - EQ_ARM, cx0 + EQ_ARM),
                                          (cy0 - EQ_ARM, cy0 + EQ_ARM), 0.3))
                else:
                    import warnings

                    warnings.warn(
                        f"Unknown tile pattern {pattern_name!r}; using solid fill without a pattern",
                        UserWarning,
                        stacklevel=3,
                    )
                    return
        # 线段合并为 LineCollection（单 artist 提速，2026-09-08 优化）
        from matplotlib.collections import LineCollection

        by_lw: dict[float, list] = {}
        for xs, ys, lw in items:
            seg = ([v / LON_M for v in xs],
                   [v / LAT_M for v in ys])
            by_lw.setdefault(lw, []).append(list(zip(*seg)))
        for lw, segs in by_lw.items():
            lc = LineCollection(
                segs, colors=[pattern_color], linewidths=lw,
                zorder=zorder + 1, capstyle="butt",
            )
            ax.add_collection(lc)
            lc.set_clip_path(patch)
        # 点阵（品字形三点等）：合并为一个 LineCollection
        import numpy as _np

        tt = _np.linspace(0, 2 * math.pi, 10)
        dot_segs = [
            list(zip((dx + 30.0 * _np.cos(tt)) / LON_M,
                     (dy + 30.0 * _np.sin(tt)) / LAT_M))
            for dx, dy in dots
        ]
        if dot_segs:
            lc = LineCollection(
                dot_segs, colors=[pattern_color], linewidths=0.5,
                zorder=zorder + 1, capstyle="round",
            )
            ax.add_collection(lc)
            lc.set_clip_path(patch)

    if isinstance(geometry, MultiPolygon):
        for g in geometry.geoms:
            _draw(g)
    elif isinstance(geometry, Polygon):
        _draw(geometry)


def get_hatch(pattern_name: str) -> str | None:
    """获取 matplotlib hatch 字符串。"""
    return HATCH_MAP.get(pattern_name)


def apply_hatch_to_polygon(
    ax: Any,
    polygon: Any,
    fill_color: tuple[float, float, float],
    hatch_pattern: str,
    hatch_color: tuple[float, float, float] = (0.3, 0.3, 0.3),
    alpha: float = 1.0,
    zorder: int = 5,
    linewidth: float = 0.2,
) -> None:
    """对单个多边形应用 hatch 花纹填充。

    Parameters
    ----------
    polygon : shapely Polygon
    linewidth : 多边形描边宽度；0 时只画花纹不画边线
    """
    from matplotlib.patches import Polygon as MplPolygon
    from shapely.geometry import Polygon, MultiPolygon

    def _draw(poly: Polygon):
        patch = _polygon_path_patch(
            poly,
            facecolor=fill_color,
            edgecolor=hatch_color,
            linewidth=linewidth,
            hatch=hatch_pattern,
            alpha=alpha,
            zorder=zorder,
        )
        ax.add_patch(patch)

    if isinstance(polygon, MultiPolygon):
        for geom in polygon.geoms:
            _draw(geom)
    elif isinstance(polygon, Polygon):
        _draw(polygon)


def apply_pattern_to_geometries(
    ax: Any,
    geometries: Any,
    fill_color: tuple[float, float, float],
    pattern_name: str,
    hatch_color: tuple[float, float, float] = (0.3, 0.3, 0.3),
    alpha: float = 1.0,
    zorder: int = 5,
    linewidth: float = 0.0,
) -> None:
    """对 GeoSeries 或几何列表应用花纹填充。"""
    for geom in geometries:
        if geom is None or geom.is_empty:
            continue
        if pattern_name in CUSTOM_PATTERNS:
            apply_tile_pattern(
                ax, geom, fill_color, pattern_name, hatch_color,
                alpha, zorder,
            )
            continue
        hatch = get_hatch(pattern_name)
        if hatch is None:
            import warnings

            warnings.warn(
                f"Unknown pattern {pattern_name!r}; using solid fill without a pattern",
                UserWarning,
                stacklevel=2,
            )
            _fill_polygon(ax, geom, fill_color, alpha, zorder, linewidth=linewidth)
            continue
        apply_hatch_to_polygon(
            ax, geom, fill_color, hatch, hatch_color, alpha, zorder,
            linewidth=linewidth,
        )


def _fill_polygon(
    ax: Any,
    polygon: Any,
    color: tuple[float, float, float],
    alpha: float,
    zorder: int,
    linewidth: float = 0.0,
) -> None:
    """无花纹纯色填充。"""
    from shapely.geometry import Polygon, MultiPolygon

    def _draw(poly: Polygon):
        patch = _polygon_path_patch(
            poly,
            facecolor=color,
            edgecolor="black" if linewidth > 0 else "none",
            linewidth=linewidth,
            alpha=alpha,
            zorder=zorder,
        )
        ax.add_patch(patch)

    if polygon is None or polygon.is_empty:
        return
    if isinstance(polygon, MultiPolygon):
        for geom in polygon.geoms:
            _draw(geom)
    elif isinstance(polygon, Polygon):
        _draw(polygon)


# ---------------------------------------------------------------------------
# SVG 瓦片花纹填充（DZ/T 0179 报批稿花纹库单源渲染，2026-09-19 用户定）
#
# 色库/配色映射以 pattern_ref = {"family", "code", "color"?} 引用
# data/dzt0179_patterns/patterns.json 注册的 SVG 瓦片；本模块解析瓦片图元
# （line/polyline/circle/ellipse/text，跳过满幅背景 rect），按 1:25 万
# 图面毫米换算平铺、按面要素裁切，PDF 输出保持矢量。
# ---------------------------------------------------------------------------
def _geo_lat() -> float:
    """图幅中心纬度单源（pdf_writer.set_geo_latitude 按渲染 bbox 设置）。"""
    from . import pdf_writer as _pw
    return _pw._LAT_REF_DEG


# 泛化（2026-10-02 审计）：默认仅作 cwd 相对惯例路径（legacy 脚本
# 自 项目根目录 运行解析到项目 data/）——geosciml4china 渲染入口一律经
# set_svg_pattern_registry_path 显式注入绝对路径（包数据/图幅裁定层）
_SVG_REGISTRY_PATH: Path | None = Path("data") / "dzt0179_patterns" / "patterns.json"

# 花纹填充总开关（2026-10-03 业务流优化：禁花纹加速通道——渲染/管线
# --no-pattern 置 False，apply_svg_tile_pattern 全域直通纯色平铺）
_PATTERN_ENABLED: bool = True


def set_pattern_enabled(enabled: bool) -> None:
    global _PATTERN_ENABLED
    _PATTERN_ENABLED = bool(enabled)
_SVG_REGISTRY: dict | None = None
_SVG_TILE_CACHE: dict[str, dict] = {}

# 瓦片 px → 地面米 换算（1:25 万锚定，1mm = 250m）：
# - t05_quat 默认 37.5：冲积 al 母元间距 30px = 4.5mm = 1125m（表5 params 5×5—4×4）；
# - t05_quat.fl/lfl 10.0：沼积竖线带间距 100px = 4mm = 1000m（表5 params 4×3—3×3）；
# - t15/custom 12.0：元素列距 50px = 2.4mm = 600m（与原程序化 GAP=600m 同密度）。
SVG_TILE_SCALE = {
    "t05_quat": 37.5,
    "t05_quat.fl": 10.0,
    "t05_quat.lfl": 10.0,
    "t15_intrusive": 12.0,
    "t16_volcanic": 12.0,
    "t17_volcanic_cz": 12.0,
    "t24_net": 12.0,
    "custom": 12.0,
}
_M_PER_PT = 250.0 * 0.3528  # 1pt = 0.3528mm → 1:25万下图面 1pt ≈ 88.2m


def set_svg_pattern_registry_path(path: str | Path) -> None:
    """切换花纹注册表路径；默认使用项目相对的 data/dzt0179_patterns/patterns.json。"""
    global _SVG_REGISTRY_PATH, _SVG_REGISTRY, _SVG_TILE_CACHE
    _SVG_REGISTRY_PATH = Path(path)
    _SVG_REGISTRY = None
    _SVG_TILE_CACHE = {}
    _TILE_TEMPLATE_CACHE.clear()


def load_svg_pattern_registry() -> dict:
    global _SVG_REGISTRY
    if _SVG_REGISTRY is None:
        _SVG_REGISTRY = __import__("json").loads(
            _SVG_REGISTRY_PATH.read_text(encoding="utf-8"))
    return _SVG_REGISTRY


def resolve_pattern_ref(ref: dict) -> dict | None:
    """pattern_ref → 注册表条目（svg 绝对路径/tile_size/status）。"""
    reg = load_svg_pattern_registry()
    ent = (reg.get("families", {}).get(ref.get("family"), {})
           .get("patterns", {}).get(ref.get("code")))
    if not ent:
        return None
    svg = ent.get("svg")
    return {
        "svg": str(_SVG_REGISTRY_PATH.parent / svg) if svg else None,
        "tile_size": ent.get("tile_size"),
        "status": ent.get("status"),
        "note": ent.get("note"),
    }


def _svg_color(s: Any):
    """SVG 颜色字符串 → (r,g,b) 0-1 元组；none/空 → None。"""
    if s is None:
        return None
    s = str(s).strip()
    if s in ("", "none"):
        return None
    named = {"white": (1, 1, 1), "black": (0, 0, 0), "red": (1, 0, 0),
             "green": (0, 0.5, 0), "blue": (0, 0, 1)}
    if s in named:
        return named[s]
    if s.startswith("rgb"):
        nums = [float(v) for v in s[s.index("(") + 1:s.index(")")].split(",")]
        return tuple(v / 255.0 for v in nums[:3])
    if s.startswith("#") and len(s) >= 7:
        return tuple(int(s[i:i + 2], 16) / 255.0 for i in (1, 3, 5))
    return None


def parse_svg_tile(path: str | Path) -> dict:
    """解析 SVG 瓦片为图元列表（SVG 坐标系，y 向下；绘制时翻转）。

    返回 {"w", "h", "elems": [...]}；图元类型：
      line/ring/dot/ellipse/ellfill/polyline/text。
    满幅背景 rect（图例块底色）跳过——地图上以单元填充色为底。
    """
    import math as _m
    import xml.etree.ElementTree as ET

    path = str(path)
    if path in _SVG_TILE_CACHE:
        return _SVG_TILE_CACHE[path]
    root = ET.parse(path).getroot()
    W, H = float(root.get("width")), float(root.get("height"))
    elems: list = []
    unknown: set = set()
    # 结构性标签（不携带花纹图元，静默跳过）
    _STRUCTURAL = {"svg", "g", "defs", "clipPath", "title", "desc",
                   "metadata", "pattern"}

    def _walk(el, st):
        tag = el.tag.split("}")[-1]
        cur = dict(st)
        for a in ("stroke", "stroke-width", "fill", "font-family",
                  "font-size", "font-weight"):
            if el.get(a) is not None:
                cur[a] = el.get(a)
        stroke = _svg_color(cur.get("stroke"))
        fill = _svg_color(cur.get("fill"))
        lw = float(cur.get("stroke-width", 1))
        f = lambda k: float(el.get(k))
        if tag == "line":
            elems.append(("line", (f("x1"), f("y1"), f("x2"), f("y2")), stroke, lw))
        elif tag == "polyline":
            pts = [tuple(float(v) for v in p.split(","))
                   for p in el.get("points", "").split()]
            elems.append(("polyline", pts, stroke, lw))
        elif tag == "circle":
            if fill is not None:
                elems.append(("dot", (f("cx"), f("cy"), f("r")), fill, None))
            else:
                elems.append(("ring", (f("cx"), f("cy"), f("r")), stroke, lw))
        elif tag == "ellipse":
            ang = 0.0
            tr = el.get("transform", "")
            if "rotate" in tr:
                ang = float(tr[tr.index("rotate(") + 7:].split()[0].rstrip(")"))
            rec = (f("cx"), f("cy"), f("rx"), f("ry"), ang)
            if fill is not None:
                elems.append(("ellfill", rec, fill, None))
            else:
                elems.append(("ellipse", rec, stroke, lw))
        elif tag == "rect":
            rw_s, rh_s = el.get("width", "0"), el.get("height", "0")
            try:
                rw = W if str(rw_s).endswith("%") else float(rw_s)
                rh = H if str(rh_s).endswith("%") else float(rh_s)
            except ValueError:
                rw = rh = 0.0
            if abs(rw - W) < 1e-6 and abs(rh - H) < 1e-6:
                pass  # 满幅背景色块：跳过（地图底色用单元填充色）
            else:
                unknown.add("rect(局部)")
        elif tag == "text":
            size = float(cur.get("font-size", 10))
            fam = cur.get("font-family", "sans-serif")
            content = (el.text or "").strip()
            if content:
                elems.append(("text", (f("x"), f("y"), size, fam, content),
                              fill if fill is not None else stroke, None))
        elif tag not in _STRUCTURAL:
            # 管线不变量（2026-09-19）：图元类型必须可裁切（collection
            # clip_path）或显式锚点过滤（text），未知标签不得静默漏绘——
            # 记录进 unknown_tags，渲染时告警、预检审计拦截
            unknown.add(tag)
        for ch in el:
            _walk(ch, cur)

    _walk(root, {})
    if unknown:
        print(f"!! SVG 瓦片 {path} 含未支持图元 {sorted(unknown)}（将被忽略）")
    tile = {"w": W, "h": H, "elems": elems, "unknown_tags": sorted(unknown)}
    _SVG_TILE_CACHE[path] = tile
    return tile


# 瓦片模板缓存（2026-10-22 P1-3 性能优化）：按 (svg 路径, mpp) 缓存
# 「图元局部米坐标」numpy 数组——环/椭圆 13/17 点参数圆与 y 翻转只算一次，
# 多边形内、瓦片间仅以 numpy 平移/缩放复用（全局相位米坐标网格保证同构）。
_TILE_TEMPLATE_CACHE: dict[tuple, dict] = {}


def _tile_template(svg_path: str, mpp: float) -> dict:
    """SVG 瓦片 → 模板：segs [(base_col, lw_pt, Nx2 局部米)] /
    polys [(base_col, Nx2)] / texts [(x_m, y_m, size_pt, fam, content, base_col)]。

    base_col 保留瓦片原色；pattern_ref["color"] 覆盖在发射时施加（override
    or base_col，None 跳过）——与原逐点实现逐条等价。
    参数圆逐点经 math.cos/sin 生成（与原逐点实现逐比特一致，非 np.cos）。
    """
    import math

    key = (str(svg_path), mpp)
    t = _TILE_TEMPLATE_CACHE.get(key)
    if t is not None:
        return t
    tile = parse_svg_tile(svg_path)
    H = tile["h"]
    segs: list = []
    polys: list = []
    texts: list = []
    for kind, dat, col, lw in tile["elems"]:
        if kind == "line":
            x1, y1, x2, y2 = dat
            arr = np.array([[x1 * mpp, (H - y1) * mpp],
                            [x2 * mpp, (H - y2) * mpp]], dtype=float)
            segs.append((col, lw * mpp / _M_PER_PT, arr))
        elif kind == "polyline":
            arr = np.array([(px * mpp, (H - py) * mpp)
                            for px, py in dat], dtype=float)
            segs.append((col, lw * mpp / _M_PER_PT, arr))
        elif kind in ("ring", "dot"):
            cx, cy, r = dat
            tt = np.linspace(0, 2 * math.pi, 13)
            arr = np.array([((cx + r * math.cos(t_)) * mpp,
                             (H - (cy + r * math.sin(t_))) * mpp)
                            for t_ in tt], dtype=float)
            if kind == "ring":
                segs.append((col, lw * mpp / _M_PER_PT, arr))
            else:
                polys.append((col, arr))
        elif kind in ("ellipse", "ellfill"):
            cx, cy, rx, ry, ang = dat
            a = math.radians(ang)  # SVG 旋转（y 向下系内施加）
            tt = np.linspace(0, 2 * math.pi, 17)
            pts = []
            for t_ in tt:
                ex, ey = rx * math.cos(t_), ry * math.sin(t_)
                px = cx + ex * math.cos(a) - ey * math.sin(a)
                py = cy + ex * math.sin(a) + ey * math.cos(a)
                pts.append((px * mpp, (H - py) * mpp))
            arr = np.array(pts, dtype=float)
            if kind == "ellipse":
                segs.append((col, lw * mpp / _M_PER_PT, arr))
            else:
                polys.append((col, arr))
        elif kind == "text":
            x, y, size, fam, content = dat
            texts.append((x * mpp, (H - y) * mpp, size * mpp / _M_PER_PT,
                          fam, content, col))
    t = {"segs": segs, "polys": polys, "texts": texts,
         "tw_m": tile["w"] * mpp, "th_m": H * mpp}
    _TILE_TEMPLATE_CACHE[key] = t
    return t


def apply_native_fillgrph_pattern(
    ax: Any,
    geometry: Any,
    fill_color: tuple[float, float, float],
    pattern_ref: dict,
    alpha: float = 1.0,
    zorder: int = 5,
) -> str:
    """Draw native Fillgrph geometry through the public decoder only.

    ``pattern_ref`` carries the native code, SLIB directory, native tile
    width/height and pattern colour. The vector tiling and pen-width rules
    below mirror mapgis2shp's public rendering behaviour without importing
    its private ``pymapgis.graphic`` implementation.
    """
    import math

    import numpy as np
    from matplotlib.collections import LineCollection, PolyCollection
    from pymapgis import GraphicLibraries, pattern_geometry

    slib = pattern_ref.get("slib")
    if not slib:
        raise ValueError("mapgis_fillgrph pattern_ref requires slib")
    code = int(pattern_ref.get("code"))
    if code <= 0:
        return "unresolved"
    libraries = GraphicLibraries.from_directory(slib)
    native = pattern_geometry(libraries.fillgrph, code)
    if native is None:
        return "unresolved"
    color = pattern_ref.get("color", fill_color)
    if pattern_ref.get("color_space") == "rgb255" or max(color) > 1.0:
        color = tuple(value / 255.0 for value in color)
    width = float(pattern_ref.get("width", 250.0))
    height = float(pattern_ref.get("height", 250.0))
    if width <= 0 or height <= 0:
        raise ValueError("native pattern width and height must be positive")

    def stroke_width(native_width):
        # Native public rendering rule: 0.25 pt base pen; native width classes
        # are quarters of that pen, with 65535 denoting a hairline.
        if native_width == 65535:
            return 0.25 * 0.125
        if native_width > 0:
            return 0.25 * native_width / 4.0
        return 0.25

    def draw_polygon(polygon):
        # The native renderer paints the WP base fill before its pattern.
        base = _polygon_path_patch(
            polygon, facecolor=fill_color, edgecolor="none", linewidth=0.0,
            alpha=1.0, zorder=zorder)
        ax.add_patch(base)
        minx, miny, maxx, maxy = polygon.bounds
        x0 = math.floor(minx / width) * width
        y0 = math.floor(miny / height) * height
        nx = max(1, int(math.ceil((maxx - x0) / width)))
        ny = max(1, int(math.ceil((maxy - y0) / height)))
        tile_count = nx * ny
        if tile_count > 40000:
            return "too_large"
        primitive_count = (
            len(native["fill_polygons"])
            + sum(max(0, len(line) - 1) for line in native["polylines"])
            + len(native["circles"])
            + 12 * len(native["arcs"])
        )
        if tile_count * primitive_count > 2000000:
            return "too_large"
        if primitive_count == 0:
            return "rendered"
        polygons = []
        segments = []
        widths = []
        polyline_widths = native.get("polyline_widths", [])
        arc_widths = native.get("arc_widths", [])
        for iy in range(ny):
            ty = y0 + iy * height
            for ix in range(nx):
                tx = x0 + ix * width

                def transform(points):
                    return np.asarray([
                        (tx + point[0] * width, ty + point[1] * height)
                        for point in points
                    ], dtype=float)

                for ring in native["fill_polygons"]:
                    if len(ring) >= 3:
                        polygons.append(transform(ring))
                for index, points in enumerate(native["polylines"]):
                    native_width = polyline_widths[index] if index < len(polyline_widths) else 4
                    line_width = stroke_width(native_width)
                    for start, end in zip(points, points[1:]):
                        if start != end:
                            segments.append(transform((start, end)))
                            widths.append(line_width)
                for cx, cy, radius in native["circles"]:
                    angles = np.linspace(0.0, 2.0 * math.pi, 17)
                    ring = [(cx + radius * math.cos(angle), cy + radius * math.sin(angle))
                            for angle in angles]
                    polygons.append(transform(ring))
                for index, (cx, cy, radius, a0, a1) in enumerate(native["arcs"]):
                    native_width = arc_widths[index] if index < len(arc_widths) else 4
                    line_width = stroke_width(native_width)
                    sweep = (a1 - a0) % 360.0
                    angles = [math.radians(a0 + sweep * i / 12.0) for i in range(13)]
                    points = [(cx + radius * math.cos(angle), cy + radius * math.sin(angle))
                              for angle in angles]
                    for start, end in zip(points, points[1:]):
                        segments.append(transform((start, end)))
                        widths.append(line_width)
        clip = _polygon_path_patch(polygon, facecolor="none", edgecolor="none")
        ax.add_patch(clip)
        if polygons:
            collection = PolyCollection(polygons, facecolors=[color], edgecolors="none", zorder=zorder + 1)
            ax.add_collection(collection)
            collection.set_clip_path(clip)
        if segments:
            collection = LineCollection(segments, colors=[color], linewidths=widths,
                                        capstyle="round", zorder=zorder + 1)
            ax.add_collection(collection)
            collection.set_clip_path(clip)
        return "rendered"

    polygons = list(geometry.geoms) if geometry.geom_type == "MultiPolygon" else [geometry]
    outcomes = [draw_polygon(polygon) for polygon in polygons]
    if "rendered" in outcomes:
        return "rendered"
    if "too_large" in outcomes:
        return "too_large"
    return "unresolved"


def apply_svg_tile_pattern(
    ax: Any,
    geometry: Any,
    fill_color: tuple[float, float, float],
    pattern_ref: dict,
    alpha: float = 1.0,
    zorder: int = 5,
) -> None:
    """按 pattern_ref 平铺 SVG 瓦片花纹并裁切到面要素（矢量输出）。

    总开关 _PATTERN_ENABLED=False 时直接返回（禁花纹加速通道——
    面元已由 fill_color 纯色平铺，花纹绘制是 200dpi 全幅渲染的
    主要耗时项；2026-10-03 业务流优化）。瓦片四边落在空隙的设计
    保证跨瓦片无缝；网格相位取绝对米坐标，
    相邻多边形花纹连续。颜色取瓦片烘焙色（表5/表15 标准色）；
    pattern_ref["color"] 可整体覆盖（表24 网纹等）。

    2026-10-22 P1-3 性能优化保留瓦片模板缓存：图元局部米坐标
    （含环/椭圆参数圆）只计算一次，发射变换保持原结合序。
    不再按整片瓦片 bbox 剔除：部分线/环会伸出所属瓦片，整片剔除会
    删除落在面内的越界部分。所有图元仍由 patch clip_path 精确裁剪，
    文本锚点继续使用 prepared.contains 防止页外泄漏。
    """
    if not _PATTERN_ENABLED:
        return
    import math

    from matplotlib.collections import LineCollection, PolyCollection
    from shapely.geometry import MultiPolygon, Polygon
    from shapely.geometry import Point as _Pt
    from shapely.prepared import prep as _prep

    if pattern_ref.get("family") == "mapgis_fillgrph":
        return apply_native_fillgrph_pattern(
            ax, geometry, fill_color, pattern_ref, alpha=alpha, zorder=zorder)
    ent = resolve_pattern_ref(pattern_ref)
    if not ent or not ent.get("svg"):
        import warnings

        warnings.warn(
            f"Unresolvable pattern_ref {pattern_ref!r}; using solid fill without a pattern",
            UserWarning,
            stacklevel=2,
        )
        _fill_polygon(ax, geometry, fill_color, alpha, zorder, linewidth=0.0)
        return
    fam, code = pattern_ref.get("family"), pattern_ref.get("code")
    mpp = SVG_TILE_SCALE.get(f"{fam}.{code}", SVG_TILE_SCALE.get(fam, 12.0))
    tmpl = _tile_template(ent["svg"], mpp)
    tw_m, th_m = tmpl["tw_m"], tmpl["th_m"]
    override = _svg_color(pattern_ref.get("color"))

    from . import pdf_writer as _pw
    LON_M = _pw._geo_scale()[0]
    LAT_M = _pw._geo_scale()[1]

    def _draw(poly: Polygon):
        patch = _polygon_path_patch(
            poly, facecolor=fill_color, edgecolor="none", linewidth=0.0,
            alpha=alpha, zorder=zorder,
        )
        ax.add_patch(patch)
        minx, miny, maxx, maxy = poly.bounds
        x0m, y0m = minx * LON_M, miny * LAT_M
        kx0 = math.floor(x0m / tw_m) - 1
        ky0 = math.floor(y0m / th_m) - 1
        kx1 = math.ceil((maxx * LON_M) / tw_m) + 1
        ky1 = math.ceil((maxy * LAT_M) / th_m) + 1

        segs: dict = {}    # (color, lw_pt) → [seg]
        polys: dict = {}   # color → [closed_pts]
        texts: list = []
        # 文本图元锚点过滤：matplotlib Text 不按 clip_path 逐像素裁切，
        # 仅以锚点落内判定（2026-09-19 泄漏修复——N/K 字母曾整幅溢出）
        prepared = _prep(poly)
        _contains = prepared.contains

        for kx in range(kx0, kx1):
            ox_m = kx * tw_m
            for ky in range(ky0, ky1):
                oy_m = ky * th_m
                for base_col, lw_pt, arr in tmpl["segs"]:
                    col = override or base_col
                    if col is None:
                        continue
                    out = np.empty_like(arr)
                    out[:, 0] = minx + ((ox_m + arr[:, 0]) - x0m) / LON_M
                    out[:, 1] = miny + ((oy_m + arr[:, 1]) - y0m) / LAT_M
                    segs.setdefault((col, lw_pt), []).append(out)
                for base_col, arr in tmpl["polys"]:
                    col = override or base_col
                    if col is None:
                        continue
                    out = np.empty_like(arr)
                    out[:, 0] = minx + ((ox_m + arr[:, 0]) - x0m) / LON_M
                    out[:, 1] = miny + ((oy_m + arr[:, 1]) - y0m) / LAT_M
                    polys.setdefault(col, []).append(out)
                for x_m, y_m, size_pt, fam, content, base_col in tmpl["texts"]:
                    col = override or base_col
                    if col is None:
                        continue
                    ptx = minx + ((ox_m + x_m) - x0m) / LON_M
                    pty = miny + ((oy_m + y_m) - y0m) / LAT_M
                    if not _contains(_Pt(ptx, pty)):
                        continue
                    texts.append(((ptx, pty), size_pt, fam, content, col))

        for (col, lw_pt), ss in segs.items():
            lc = LineCollection(ss, colors=[col], linewidths=max(lw_pt, 0.1),
                                zorder=zorder + 1, capstyle="butt")
            ax.add_collection(lc)
            lc.set_clip_path(patch)
        for col, ps in polys.items():
            pc = PolyCollection(ps, facecolors=[col], edgecolors="none",
                                zorder=zorder + 1)
            ax.add_collection(pc)
            pc.set_clip_path(patch)
        for (x, y), size_pt, fam, content, col in texts:
            t = ax.text(x, y, content, fontsize=size_pt, fontfamily=fam,
                        color=col, ha="left", va="baseline", zorder=zorder + 1)
            t.set_clip_path(patch)

    if isinstance(geometry, MultiPolygon):
        for g in geometry.geoms:
            _draw(g)
    elif isinstance(geometry, Polygon):
        _draw(geometry)
