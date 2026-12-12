"""GeoSciML semantic rendering with lightweight, lazy public exports.

Native graphic parsing remains in mapgis2shp. This package owns geological IR,
semantic styles, rendering rules, formal scale checks and production PDFs.
"""
from __future__ import annotations

from importlib import import_module

from .ir import Layer, Map, Rule, SymbolRef

_EXPORTS = {
    "DZT0179Palette": (".palette", "DZT0179Palette"),
    "load_palette": (".palette", "load_palette"),
    "render_map_to_pdf": (".pdf_writer", "render_map_to_pdf"),
    "load_color_mapping": (".pdf_writer", "load_color_mapping"),
    "load_fault_styles": (".pdf_writer", "load_fault_styles"),
    "render_polygon_layer": (".pdf_writer", "render_polygon_layer"),
    "render_line_layer": (".pdf_writer", "render_line_layer"),
    "render_fault_layer": (".pdf_writer", "render_fault_layer"),
    "render_point_layer": (".pdf_writer", "render_point_layer"),
    "CHAR_DIST_DEFAULT": (".aux_logic", "CHAR_DIST_DEFAULT"),
    "associate_by_ray": (".aux_logic", "associate_by_ray"),
    "pick_by_char_dist": (".aux_logic", "pick_by_char_dist"),
    "ray_first": (".aux_logic", "ray_first"),
    "ray_hits_all": (".aux_logic", "ray_hits_all"),
    "get_hatch": (".pattern_engine", "get_hatch"),
    "apply_pattern_to_geometries": (".pattern_engine", "apply_pattern_to_geometries"),
    "LEGACY_PREVIEW_SCALE_DENOM": (".frame", "LEGACY_PREVIEW_SCALE_DENOM"),
    "RenderFrame": (".frame", "RenderFrame"),
    "ScaleNotConfirmedError": (".frame", "ScaleNotConfirmedError"),
    "build_geosciml_map": (".map_builder", "build_geosciml_map"),
    "check_consistency": (".mirror", "check_consistency"),
}


def __getattr__(name: str):
    try:
        module_name, attribute = _EXPORTS[name]
    except KeyError as exc:
        raise AttributeError(name) from exc
    value = getattr(import_module(module_name, __name__), attribute)
    globals()[name] = value
    return value


__all__ = [
    "DZT0179Palette", "Layer", "Map", "Rule", "SymbolRef", "load_palette",
    "load_color_mapping", "load_fault_styles", "render_map_to_pdf",
    "render_polygon_layer", "render_line_layer", "render_fault_layer",
    "render_point_layer", "get_hatch", "apply_pattern_to_geometries",
    "CHAR_DIST_DEFAULT", "associate_by_ray", "pick_by_char_dist", "ray_first",
    "ray_hits_all", "build_geosciml_map", "check_consistency", "RenderFrame",
    "ScaleNotConfirmedError", "LEGACY_PREVIEW_SCALE_DENOM",
]
