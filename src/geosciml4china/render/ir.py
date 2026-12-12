"""渲染中间表示（IR）：Layer / Rule / Map。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class SymbolRef:
    """符号引用，指向 symbol_engine 中的绘制函数。"""

    name: str  # 'attitude', 'fault_line', 'geological_boundary' 等
    params: dict[str, Any] = field(default_factory=dict)


@dataclass
class Rule:
    """单条渲染规则：将满足 filter 的要素用指定样式绘制。"""

    filter: str | None = None  # 属性过滤表达式（pandas query 语法）
    fill: tuple[int, int, int] | None = None  # RGB 填充
    fill_alpha: float = 1.0
    stroke: tuple[int, int, int] | None = None  # RGB 描边
    stroke_width: float = 0.3
    stroke_style: str = "solid"  # 'solid', 'dashed', 'dashdot'
    symbol: SymbolRef | None = None
    label_field: str | None = None  # 标注字段名
    label_fontsize: float = 6.0


@dataclass
class Layer:
    """一个渲染图层。"""

    name: str
    geodataframe: Any  # geopandas.GeoDataFrame
    rules: list[Rule] = field(default_factory=list)
    zorder: int = 0
    visible: bool = True
    role: str | None = None  # 语义角色（polygon/boundary/fault/fault_aux/…）；
    # 2026-09-23 语义 GeoJSON 架构：设置后 render_map_to_pdf 优先按 role 派发，
    # 为 None 时回落名称串匹配（旧路径不变）


@dataclass
class Map:
    """完整的地图渲染 IR。"""

    title: str = ""
    layers: list[Layer] = field(default_factory=list)
    crs: str = "EPSG:32643"  # 渲染投影
    bbox: tuple[float, float, float, float] | None = None  # (minx, miny, maxx, maxy)
    figsize: tuple[float, float] = (16.0, 12.0)
    dpi: int = 300
    # Optional target-CRS/scale metadata supplied by RenderFrame.  All fields
    # default to None so existing degree-space rendering remains unchanged.
    target_crs: Any = None
    unit_scale_xy: tuple[float, float] | None = None
    meters_per_px: float | None = None
    scale_denominator: float | None = None
    scale_status: str | None = None
    projection: dict[str, Any] | None = None
    render_frame: Any = None

    def add_layer(self, layer: Layer) -> None:
        self.layers.append(layer)
        self.layers.sort(key=lambda l: l.zorder)
