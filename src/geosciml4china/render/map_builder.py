"""Map IR 装配（geosciml_render）。

层名纪律：boundary|LDZOFBA002.WL / fault|LDZOFBA003.WL 派发从 layer.name
切 "|" 尾段（pdf_writer.py:2737-2742），命名不可改（R8）。
"""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from geosciml4china.render import Map

# pymapgis 完整地质栈导入懒化（2026-10-04 CI 泛化：PyPI mapgis2shp 仅含
# 极简读取器——rendering/semantics 子包未发布；模块级导入移入函数体，
# 使本包在 PyPI-minimal 环境 import 安全；注解经 future 懒求值不受影响）
from . import adapters, sources
from .codemap import DEFAULT_COLOR_MAPPING, build_reverse_unit_map, zorder_table
from .frame import RenderFrame

_LAYER_TABLE = [
    ("waterpoly_view", "waterpoly|LDLYAAE002.WP", "waterpoly", 5),
    ("waterline_view", "waterline|LDLYAAE001.WL", "waterline", 9),
    ("geologic_unit_view", "polygon|merged", "polygon", 2),
    ("contact_view", "boundary|LDZOFBA002.WL", "boundary", 10),
    ("shear_displacement_structure_view", "fault|LDZOFBA003.WL", "fault", 15),
    ("site_observation_view", "attitude|LDZOFBA016.WT", "attitude", 18),
    # 2026-09-28 接入（参照 pymapgis 管线）：
    # 化石/泥火山=第六视图拆两帧（role fossil/mudvol 各自分派）；褶皱=第七视图
    ("fossil_specimen_view", "fossil|specimen", "fossil", 17),
    ("fold_view", "fold|LDZOFBA005.WL", "fold", 14),
]


# 历史预览锚（不是默认出图比例尺）：仅用于未确认比例尺的预览与基线兼容。
_MAP_SCALE_DENOM = 250000.0


def _scale_anchored_figsize(bbox: tuple[float, float, float, float],
                            dpi: int) -> tuple[float, float]:
    """Legacy identity wrapper; physical size is independent of DPI."""
    return RenderFrame.resolve(
        output_scale_denominator=_MAP_SCALE_DENOM,
        scale_confirmed=True,
    ).with_extent(bbox, dpi=dpi).figsize


def build_geosciml_map(
    lite_dir: str | Path,
    *,
    bbox: tuple[float, float, float, float] | None = None,
    bbox_margin_frac: float = 0.05,
    crop_outliers: bool = True,
    figsize: tuple[float, float] | None = None,
    dpi: int = 200,
    color_mapping_path: str | Path | None = DEFAULT_COLOR_MAPPING,
    title: str | None = None,
    zorder_tbl: dict | None = None,
    frame: RenderFrame | None = None,
    target_crs: object = None,
    source_crs: object = None,
    source_root: str | Path | None = None,
    source_scale_denominator: float = _MAP_SCALE_DENOM,
    output_scale_denominator: object = None,
    scale_confirmed: bool = False,
    zone_width: int = 6,
    map_units_per_mm: object = None,
) -> tuple[Map, dict]:
    """GeoSciML Lite 各语义/制图视图 → (Map IR, 适配报告)。"""
    from geosciml4china.render import Layer, Map
    if not color_mapping_path:
        raise ValueError("color_mapping_path 必须显式传入（泛化 2026-10-02：无库尔干默认）")
    rmap = build_reverse_unit_map(color_mapping_path)
    ztbl = zorder_tbl or zorder_table()
    # 泛化（2026-10-02 审计）：标题经参数传入（注册表 SHEET_TITLE）
    m = Map(title=title or "GeoSciML (Lite)",
            figsize=figsize if figsize is not None else (24.0, 16.0), dpi=dpi)
    frame = frame or RenderFrame.resolve(
        target_crs=target_crs,
        source_crs=source_crs,
        source_root=source_root,
        source_scale_denominator=source_scale_denominator,
        output_scale_denominator=output_scale_denominator,
        scale_confirmed=scale_confirmed,
        zone_width=zone_width,
    )
    report: dict = {"layers": {}}
    for view, lname, role, z in _LAYER_TABLE:
        feats = sources.load_lite_features(lite_dir, view)
        if view == "geologic_unit_view":
            gdf, rep = adapters.adapt_geologic_units(feats, rmap, ztbl)
        elif view == "contact_view":
            gdf, rep = adapters.adapt_contacts(feats)
        elif view == "shear_displacement_structure_view":
            gdf, rep = adapters.adapt_shear_structures(feats)
        elif view == "fossil_specimen_view":
            gdf, gdf_m, rep = adapters.adapt_specimens(feats)
            rep["loaded"] = len(feats)
            report["layers"][view] = rep
            if len(feats):
                m.add_layer(Layer(name="fossil|specimen", geodataframe=gdf,
                                  zorder=17, role="fossil"))
                if len(gdf_m):
                    m.add_layer(Layer(name="mudvolcano|specimen",
                                      geodataframe=gdf_m,
                                      zorder=17, role="mudvolcano"))
            # 投影完成后统一计算包络
            continue
        elif view == "fold_view":
            gdf, rep = adapters.adapt_folds(feats)
        elif view in ("waterline_view", "waterpoly_view"):
            gdf, rep = adapters.adapt_water(feats)
        else:
            gdf, rep = adapters.adapt_site_observations(feats)
        rep["loaded"] = len(feats)
        report["layers"][view] = rep
        if not len(feats):
            continue  # 空层（本幅无该水系主题）——不入图不参 bbox
        m.add_layer(Layer(name=lname, geodataframe=gdf, zorder=z, role=role))
    _target = frame.target_crs
    _projection_report = {}
    if not frame.is_identity:
        projected, _target, _projection_report = frame.project_layers(
            [layer.geodataframe for layer in m.layers])
        for layer, gdf in zip(m.layers, projected):
            layer.geodataframe = gdf
    bounds = [layer.geodataframe.total_bounds for layer in m.layers
              if layer.geodataframe is not None and len(layer.geodataframe)]
    B = np.array(bounds)
    if bbox is None:
        # 分位数裁剪（2026-10-05 用户裁定 A 方案）：孤立远点（切块/编图
        # 残迹，如 testdata 的 2 个远西要素）不撑图框——按全要素 bounds
        # 的 1-99 分位取有效范围；crop_outliers=False 时保持全要素包络
        if crop_outliers and len(m.layers):
            _lo_x, _lo_y, _hi_x, _hi_y = [], [], [], []
            for _layer in m.layers:
                if _layer.geodataframe is None or not len(_layer.geodataframe):
                    continue
                _b = _layer.geodataframe.geometry.bounds
                _lo_x += _b["minx"].tolist()
                _lo_y += _b["miny"].tolist()
                _hi_x += _b["maxx"].tolist()
                _hi_y += _b["maxy"].tolist()
            if _lo_x:
                minx = float(np.percentile(_lo_x, 1))
                miny = float(np.percentile(_lo_y, 1))
                maxx = float(np.percentile(_hi_x, 99))
                maxy = float(np.percentile(_hi_y, 99))
            else:
                minx, miny, maxx, maxy = (
                    B[:, 0].min(), B[:, 1].min(), B[:, 2].max(), B[:, 3].max())
        else:
            minx, miny = B[:, 0].min(), B[:, 1].min()
            maxx, maxy = B[:, 2].max(), B[:, 3].max()
        dx = (maxx - minx) * bbox_margin_frac
        dy = (maxy - miny) * bbox_margin_frac
        bbox = (minx - dx, miny - dy, maxx + dx, maxy + dy)
    frame = frame.with_extent(
        bbox,
        dpi=dpi,
        figsize=figsize,
        map_units_per_mm=map_units_per_mm,
        projection_report=_projection_report,
        target_crs=_target,
    )
    m.figsize = frame.figsize
    m.crs = frame.target_crs_text
    m.target_crs = frame.target_crs
    m.unit_scale_xy = frame.unit_scale_xy
    m.meters_per_px = frame.meters_per_px
    m.scale_denominator = frame.output_scale_denominator
    m.scale_status = frame.scale_status
    m.projection = frame.provenance()
    m.render_frame = frame
    m.bbox = bbox
    report["frame"] = frame.provenance()
    return m, report
