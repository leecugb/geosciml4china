"""Certified GeoSciML rendering: fully vector, strict-scale ISO 32000 GeoPDF.

The semantic map and its overlays are assembled entirely from the GeoSciML
Lite-backed Map IR.  pymapgis supplies only the drawing primitives and the
generic GeoPDF writer; no native MapGIS vectors or graphic libraries are read.
Heavy optional rendering dependencies are imported lazily for PyPI-minimal use.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from .frame import ScaleNotConfirmedError


def _configure_matplotlib():
    """Shared headless/font setup for preview and certified render paths."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams["font.sans-serif"] = [
        "SimSun", "Microsoft YaHei", "SimHei", "Noto Sans CJK SC",
        "Noto Sans CJK JP", "Noto Serif CJK SC", "Noto Serif CJK JP",
        "AR PL UMing CN", "WenQuanYi Zen Hei", "sans-serif"]
    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["mathtext.fontset"] = "custom"
    plt.rcParams["mathtext.rm"] = "SimSun"
    plt.rcParams["mathtext.it"] = "SimSun:italic"
    plt.rcParams["mathtext.bf"] = "SimSun:bold"
    plt.rcParams["mathtext.default"] = "regular"
    return plt


def _actual_scales(info: dict) -> tuple[float, float]:
    transform = info["page_transform"]
    return (
        abs(transform[1]) * info["page_width_pt"] * info["metres_per_unit"]
        / (info["page_width_mm"] / 1000.0),
        abs(transform[5]) * info["page_height_pt"] * info["metres_per_unit"]
        / (info["page_height_mm"] / 1000.0),
    )


def _unconformity_symbol_evidence(m, evidence: dict) -> dict:
    """Prove that semantic unconformities produced separated secondary lines."""
    from geosciml4china.render.pdf_writer import _boundary_type_key

    expected = 0
    for layer in m.layers:
        if getattr(layer, "role", None) != "boundary":
            continue
        filename = layer.name.split("|")[-1].strip()
        if filename != "LDZOFBA002.WL":
            continue
        for _, row in layer.geodataframe.iterrows():
            if _boundary_type_key(row) in ("角度不整合", "平行不整合", "04", "24"):
                expected += 1
    records = list(evidence.get("unconformities") or [])
    required_offset = 0.001 * 111320.0 / m.unit_scale_xy[1]
    valid = (
        len(records) == expected
        and all(r.get("secondary_artists", 0) >= 1 for r in records)
        and all(r.get("younger_side") in ("left", "right") for r in records)
        and all(math.isclose(float(r.get("offset_map_units") or 0.0),
                             required_offset, rel_tol=1e-9, abs_tol=1e-9)
                for r in records)
    )
    if not valid:
        raise RuntimeError(
            "Unconformity symbol evidence failed: expected "
            f"{expected}, records={len(records)}, required_offset="
            f"{required_offset}, records_detail={records[:5]}")
    by_type = {}
    for record in records:
        key = record["semantic"]
        by_type[key] = by_type.get(key, 0) + 1
    offsets = [float(r["offset_map_units"]) for r in records]
    return {
        "expected": expected,
        "rendered": len(records),
        "by_type": by_type,
        "required_offset_map_units": required_offset,
        "offset_map_units_min": min(offsets) if offsets else None,
        "offset_map_units_max": max(offsets) if offsets else None,
        "paper_offset_mm": (required_offset * m.unit_scale_xy[1]
                            / m.render_frame.output_scale_denominator * 1000.0
                            if records else None),
        "all_secondary_lines_present": True,
    }


def render_certified_geopdf(
    m,
    out,
    color_mapping_path,
    fault_styles_path,
    *,
    overlay_fns=(),
    bare=True,
    epoch_info=None,
) -> dict:
    """Render a GeoSciML Map IR to a strict-scale, vector-only GeoPDF.

    The frame must have an explicitly confirmed scale and a resolved projected
    target CRS.  A figsize override is rejected because decoupling the physical
    canvas from the confirmed scale would invalidate symbol/paper sizing.
    PNG and SVG are emitted only as previews of the final, scale-sized figure.
    """
    frame = getattr(m, "render_frame", None)
    if frame is None:
        raise ScaleNotConfirmedError(
            "Certified GeoPDF requires a Map IR carrying a RenderFrame")
    frame.require_confirmed_scale()
    if frame.scale_status != "explicit-confirmed":
        raise ScaleNotConfirmedError(
            "Certified GeoPDF requires explicit-confirmed scale sizing; "
            "figsize overrides are not accepted")
    target = frame.target_crs
    if target is None or not target.is_projected:
        raise ValueError("Certified GeoPDF requires a resolved projected target CRS")
    if not bare:
        raise ValueError("Certified GeoPDF currently requires bare=True")
    if m.bbox is None or frame.figsize is None or m.figsize is None:
        raise ValueError("Certified GeoPDF requires a resolved map bbox and figsize")
    if (len(m.figsize) != 2
            or any(not math.isfinite(float(v)) or float(v) <= 0 for v in m.figsize)
            or any(not math.isclose(float(a), float(b), rel_tol=1e-12, abs_tol=1e-12)
                   for a, b in zip(m.figsize, frame.figsize))):
        raise ValueError("Map IR figsize differs from its RenderFrame")

    plt = _configure_matplotlib()
    # Editable vector text; both remain vector formats, never raster fallbacks.
    plt.rcParams["pdf.fonttype"] = 42
    plt.rcParams["svg.fonttype"] = "none"
    from geosciml4china.render.pdf_writer import (
        draw_map_layers, load_color_mapping, load_fault_styles)
    from pymapgis.geopdf import inspect_geopdf, write_vector_geopdf

    mapping = load_color_mapping(color_mapping_path)
    fault_styles = load_fault_styles(fault_styles_path)
    fig, ax = plt.subplots(1, 1, figsize=m.figsize)
    out = Path(out)
    try:
        ax.set_aspect("equal")
        ax.set_facecolor("white")
        render_evidence = {}
        draw_map_layers(ax, m, mapping, fault_styles, bare=True,
                        render_evidence=render_evidence)
        suppressed_fault_symbols = [
            r for r in render_evidence.get("fault_decorations", [])
            if r.get("render_status") == "suppressed_unresolved_side"
        ]
        if suppressed_fault_symbols:
            raise RuntimeError(
                "Unresolved fault-decoration side: certified GeoPDF refuses "
                f"{len(suppressed_fault_symbols)} age/default-side fallbacks")
        unconformity_summary = _unconformity_symbol_evidence(m, render_evidence)
        for fn in overlay_fns:
            fn(ax)
        ax.set_xlim(m.bbox[0], m.bbox[2])
        ax.set_ylim(m.bbox[1], m.bbox[3])
        ax.set_xticks([])
        ax.set_yticks([])
        for spine in ax.spines.values():
            spine.set_visible(False)
        fig.subplots_adjust(left=0, right=1, top=1, bottom=0)

        out.parent.mkdir(parents=True, exist_ok=True)
        # Certify a same-filesystem candidate first.  A rejected render never
        # appears at the certified output path, and an existing valid product
        # is replaced only after every structural/scale gate has passed.
        import tempfile
        with tempfile.TemporaryDirectory(prefix=".g4c-geopdf-", dir=out.parent) as directory:
            candidate = Path(directory) / out.name
            info = write_vector_geopdf(
                candidate, fig, ax, target,
                scale_denominator=frame.output_scale_denominator,
                title=m.title or "GeoSciML geological map",
            )
            actual_x, actual_y = _actual_scales(info)
            expected = frame.output_scale_denominator
            if not (math.isclose(actual_x, expected, rel_tol=1e-9, abs_tol=1e-6)
                    and math.isclose(actual_y, expected, rel_tol=1e-9, abs_tol=1e-6)):
                raise RuntimeError(
                    f"GeoPDF scale mismatch: X={actual_x}, Y={actual_y}, expected={expected}")
            expected_size_mm = tuple(v * 25.4 for v in frame.figsize)
            # PDF MediaBox coordinates are serialized/quantized in points; allow
            # sub-micrometre round-off but reject any physical canvas rescaling.
            if not (math.isclose(info["page_width_mm"], expected_size_mm[0],
                                 rel_tol=1e-7, abs_tol=1e-4)
                    and math.isclose(info["page_height_mm"], expected_size_mm[1],
                                     rel_tol=1e-7, abs_tol=1e-4)):
                raise RuntimeError(
                    "GeoPDF writer resized the confirmed bare canvas; refusing "
                    "because paper-scale symbol dimensions would change")
            readback = inspect_geopdf(candidate)
            if readback["image_count"] or readback["image_xobject_count"]:
                raise RuntimeError("GeoPDF contains raster image objects")
            if not readback["drawing_count"]:
                raise RuntimeError("GeoPDF contains no vector drawings")
            candidate.replace(out)
            info["output"] = str(out)

        info.update({
            "semantic_pipeline": "geosciml4china GeoSciML Lite + optional GML overlays",
            "epoch": epoch_info,
            "style_inputs": {
                "color_mapping": str(Path(color_mapping_path).resolve()),
                "fault_styles": str(Path(fault_styles_path).resolve()),
            },
            "actual_scale_x": actual_x,
            "actual_scale_y": actual_y,
            "unconformity_symbols": unconformity_summary,
            "readback": readback,
            "preview_formats": ["png", "svg"],
        })
        out.with_suffix(".render-frame.json").write_text(
            json.dumps(frame.provenance(), ensure_ascii=False, indent=2),
            encoding="utf-8")
        out.with_suffix(".geopdf-info.json").write_text(
            json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
        out.with_suffix(".symbol-evidence.json").write_text(
            json.dumps({"unconformities_summary": unconformity_summary,
                        "unconformities": render_evidence.get("unconformities", []),
                        "fault_decorations": render_evidence.get("fault_decorations", [])},
                       ensure_ascii=False, indent=2), encoding="utf-8")
        fig.savefig(out.with_suffix(".png"), format="png", dpi=m.dpi)
        fig.savefig(out.with_suffix(".svg"), format="svg")
        return info
    finally:
        plt.close(fig)


__all__ = ["render_certified_geopdf"]
