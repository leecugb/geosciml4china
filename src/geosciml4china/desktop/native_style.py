"""Compile public MapGIS SLIB structures into MapLibre-friendly DTOs.

No JavaScript code parses SLIB and no private ``pymapgis.graphic`` renderer is
imported.  The result is an interactive screen preview with explicit fidelity
statuses, not a certified MapGIS/GeoPDF rendering.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from pymapgis import GraphicLibraries, pattern_geometry, symbol_geometries
from pymapgis.linesty import compose_feature_style, feature_rhythm

from .project import validate_slib_binding

PX_PER_MM = 96.0 / 25.4
MM_TO_PT = 72.0 / 25.4
SUPERSAMPLE = 2
PATTERN_PIXELS = 128
FALLBACK_FILL = "#d9d2c5"
FALLBACK_STROKE = "#333333"


def _int(value: Any, default: int = 0) -> int:
    try:
        if value is None or bool(np.isnan(value)):
            return default
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _float(value: Any, default: float = 0.0) -> float:
    try:
        result = float(value)
        return result if math.isfinite(result) else default
    except (TypeError, ValueError, OverflowError):
        return default


def _hex(rgb: tuple[float, float, float] | None, fallback: str) -> str:
    if rgb is None:
        return fallback
    channels = [max(0, min(255, int(round(float(value) * 255)))) for value in rgb]
    return "#{:02x}{:02x}{:02x}".format(*channels)


def _arc_points(cx: float, cy: float, radius: float, a0: float, a1: float, count=48):
    sweep = (a1 - a0) % 360.0
    return [
        (
            cx + radius * math.cos(math.radians(a0 + sweep * index / count)),
            cy + radius * math.sin(math.radians(a0 + sweep * index / count)),
        )
        for index in range(count + 1)
    ]


def _circle_points(cx: float, cy: float, radius: float):
    return _arc_points(cx, cy, radius, 0.0, 360.0)


def _figure_png(width_px: int, height_px: int, draw, *, dpi_scale=1) -> bytes:
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    dpi = 96 * dpi_scale
    figure = Figure(
        figsize=(width_px / dpi, height_px / dpi), dpi=dpi, facecolor="none"
    )
    FigureCanvasAgg(figure)
    axes = figure.add_axes([0, 0, 1, 1])
    axes.axis("off")
    axes.patch.set_alpha(0)
    draw(axes)
    figure.canvas.draw()
    stream = io.BytesIO()
    figure.canvas.print_png(stream)
    figure.clear()
    return stream.getvalue()


def _stroke_weight(native_width: int) -> float:
    if native_width == 65535:
        return 0.125
    if native_width > 0:
        return native_width / 4.0
    return 1.0


class NativeStyleService:
    """Stateful cache, stateless native feature-style DTO compiler."""

    def __init__(self, config: dict):
        validate_slib_binding(config)
        self.config = dict(config)
        self.root = Path(config["directory"]).resolve()
        self.channel_order = config.get("channel_order", "KCMY")
        self.libraries = GraphicLibraries.from_directory(
            self.root, channel_order=self.channel_order
        )
        fingerprint_material = {
            "files": config["files"], "channel_order": self.channel_order,
            "compiler": 1,
        }
        self.fingerprint = hashlib.sha256(
            json.dumps(fingerprint_material, sort_keys=True).encode("utf-8")
        ).hexdigest()
        self._cache: dict[tuple, tuple[str, dict]] = {}
        self.begin_snapshot()

    def begin_snapshot(self) -> None:
        self.images: dict[str, dict] = {}
        self.report = {
            "mode": "slib",
            "fidelity": "interactive_preview",
            "directory": str(self.root),
            "channel_order": self.channel_order,
            "fingerprint": self.fingerprint,
            "layers": {},
        }

    def finish_snapshot(self) -> tuple[dict[str, dict], dict]:
        self.report["image_count"] = len(self.images)
        return self.images, self.report

    def _layer_report(self, name: str) -> dict:
        if name not in self.report["layers"]:
            self.report["layers"][name] = {
                "total": 0, "exact": 0, "approx": 0,
                "unsupported": 0, "excluded": 0, "issues": {},
            }
        return self.report["layers"][name]

    def _issue(self, report: dict, reason: str) -> None:
        report["issues"][reason] = report["issues"].get(reason, 0) + 1

    def _status(self, layer: str, status: str) -> None:
        report = self._layer_report(layer)
        report["total"] += 1
        report[status] += 1

    def _rgb(self, number: Any, *, fill=False) -> tuple | None:
        no = _int(number)
        if fill and self.libraries.pcolor is not None:
            return self.libraries.pcolor.rgb01(no)
        return self.libraries.color.rgb01(no)

    def _register_image(self, key: tuple, factory) -> tuple[str, dict] | None:
        if key in self._cache:
            image_id, image = self._cache[key]
            self.images[image_id] = image
            return image_id, image
        produced = factory()
        if produced is None:
            return None
        png, metadata = produced
        digest = hashlib.sha256(png).hexdigest()
        image_id = f"native-{self.fingerprint[:12]}-{digest[:20]}"
        image = {
            "dataUrl": "data:image/png;base64," + base64.b64encode(png).decode("ascii"),
            "sha256": digest,
            **metadata,
        }
        self._cache[key] = (image_id, image)
        self.images[image_id] = image
        return image_id, image

    def feature_properties(self, layer, position: int) -> dict[str, Any]:
        row = layer.gdf.iloc[position]
        try:
            if layer.kind == "polygon":
                return self._polygon(layer.name, row)
            if layer.kind == "line":
                return self._line(layer.name, row)
            return self._point(layer.name, row)
        except Exception as exc:
            self._status(layer.name, "unsupported")
            self._issue(self._layer_report(layer.name), f"compile_error:{type(exc).__name__}")
            fallback = {
                "_native_visible": True, "_native_status": "unsupported",
                "_native_point_color": FALLBACK_STROKE,
                "_native_icon": "", "_native_icon_rotation": 0.0,
            }
            if layer.kind == "polygon":
                fallback.update({"_native_fill": FALLBACK_FILL, "_native_fill_pattern": ""})
            elif layer.kind == "line":
                fallback.update({
                    "_native_line_color": FALLBACK_STROKE, "_native_line_width": 1.0,
                    "_native_dash": "", "_native_has_aux": False,
                })
            return fallback

    def _polygon(self, name: str, row) -> dict:
        if _int(row.get("class"), 1) == 0:
            self._status(name, "excluded")
            return {"_native_visible": False, "_native_status": "excluded_class"}
        rgb = self._rgb(row.get("fill_color"), fill=True)
        status = "exact" if rgb is not None else "unsupported"
        if rgb is None:
            self._issue(self._layer_report(name), "fill_color_unresolved")
        result = {
            "_native_visible": True,
            "_native_fill": _hex(rgb, FALLBACK_FILL),
            "_native_fill_pattern": "",
        }
        pattern = _int(row.get("pattern"))
        height = _float(row.get("pattern_height"))
        width = _float(row.get("pattern_width"))
        if pattern > 0 and height > 0 and width > 0:
            pattern_rgb = self._rgb(row.get("pattern_color"))
            image = self._pattern_image(pattern, pattern_rgb)
            if image is None:
                status = "unsupported"
                self._issue(self._layer_report(name), f"pattern_unresolved:{pattern}")
            else:
                result["_native_fill_pattern"] = image[0]
                # Screen tiling, native pattern phase and physical dimensions are
                # intentionally marked approximate even when geometry decoded.
                if status == "exact":
                    status = "approx"
                self._issue(self._layer_report(name), "screen_pattern_approximation")
        self._status(name, status)
        result["_native_status"] = status
        return result

    def _pattern_image(self, number: int, rgb) -> tuple[str, dict] | None:
        key = ("pattern", number, rgb)

        def factory():
            geometry = pattern_geometry(self.libraries.fillgrph, number)
            if geometry is None or rgb is None:
                return None
            from matplotlib.patches import Circle, Polygon

            def draw(axes):
                axes.set_xlim(0, 1)
                axes.set_ylim(0, 1)
                for ring in geometry["fill_polygons"]:
                    axes.add_patch(Polygon(ring, closed=True, fc=rgb, ec="none"))
                widths = geometry.get("polyline_widths", [])
                for index, points in enumerate(geometry["polylines"]):
                    native_width = widths[index] if index < len(widths) else 4
                    axes.plot(
                        [point[0] for point in points],
                        [point[1] for point in points],
                        color=rgb,
                        lw=0.8 * 100.0 / PATTERN_PIXELS * _stroke_weight(native_width),
                        solid_capstyle="round",
                    )
                for cx, cy, radius in geometry["circles"]:
                    axes.add_patch(Circle((cx, cy), radius, fc=rgb, ec="none"))
                arc_widths = geometry.get("arc_widths", [])
                for index, (cx, cy, radius, a0, a1) in enumerate(geometry["arcs"]):
                    native_width = arc_widths[index] if index < len(arc_widths) else 4
                    points = _arc_points(cx, cy, radius, a0, a1, 12)
                    axes.plot(
                        [point[0] for point in points],
                        [point[1] for point in points], color=rgb,
                        lw=0.8 * 100.0 / PATTERN_PIXELS * _stroke_weight(native_width),
                        solid_capstyle="round",
                    )

            png = _figure_png(PATTERN_PIXELS, PATTERN_PIXELS, draw)
            return png, {
                "width": PATTERN_PIXELS, "height": PATTERN_PIXELS,
                "pixelRatio": 1, "kind": "fill_pattern",
                "native_pattern": number, "tile_origin": "normalized_0_1",
                "fidelity": "approx_screen_tile",
            }

        return self._register_image(key, factory)

    def _dash_key(self, rhythm: dict | None, x_coef: float, width_px: float) -> str:
        if not rhythm or rhythm.get("kind") == "solid_pen":
            return ""
        if rhythm.get("kind") not in {"inline_dash", "long_dash"}:
            return ""
        lines = rhythm.get("lines") or []
        period = _float(rhythm.get("period_mm"))
        if not lines or period <= 0 or width_px <= 0:
            return ""
        converted = []
        for line in lines:
            if len(line) > 2 and abs(_float(line[2])) > 1e-12:
                return ""
            converted.append((_float(line[0]), _float(line[1])))
        converted.sort()
        values_mm = [0.0, max(0.0, converted[0][0])]
        for index, (start, end) in enumerate(converted):
            if end <= start:
                return ""
            values_mm.extend((end - start, 0.0))
            next_start = converted[index + 1][0] if index + 1 < len(converted) else period
            gap = next_start - end
            if gap < -1e-9:
                return ""
            values_mm[-1] = max(0.0, gap)
        values_mm[-1] = max(0.0, period - converted[-1][1])
        if len(values_mm) % 2:
            values_mm.append(0.0)
        scale = abs(x_coef) * PX_PER_MM / width_px
        values = [round(max(0.0, value) * scale, 6) for value in values_mm]
        return ",".join(f"{value:g}" for value in values)

    def _line(self, name: str, row) -> dict:
        rgb = self._rgb(row.get("color"))
        status = "exact" if rgb is not None else "unsupported"
        if rgb is None:
            self._issue(self._layer_report(name), "line_color_unresolved")
        width_mm = max(abs(_float(row.get("width"), 0.1)), 0.01)
        width_px = max(width_mm * PX_PER_MM, 0.5)
        linetype = _int(row.get("linetype"))
        aux = _int(row.get("aux_linetype"))
        if _int(row.get("aux_flag")) != 0:
            aux = 0
        x_coef = _float(row.get("x_coef"), 1.0)
        main, independent_aux = compose_feature_style(self.libraries.linesty, linetype, aux)
        rhythm = feature_rhythm(main, aux)
        dash = self._dash_key(rhythm, x_coef, width_px)
        if rhythm is None or main is None:
            status = "approx" if status == "exact" else status
            self._issue(self._layer_report(name), f"main_fallback:{linetype}|{aux}")
        elif rhythm.get("kind") != "solid_pen" and not dash:
            status = "approx" if status == "exact" else status
            self._issue(self._layer_report(name), f"unsupported_rhythm:{rhythm.get('kind')}")
        result = {
            "_native_visible": True,
            "_native_line_color": _hex(rgb, FALLBACK_STROKE),
            "_native_line_width": width_px,
            "_native_dash": dash,
            "_native_has_aux": False,
            "_native_aux_color": _hex(rgb, FALLBACK_STROKE),
            "_native_aux_width": width_px,
            "_native_aux_dash": "",
        }
        if independent_aux is not None:
            aux_rgb = self._rgb(row.get("aux_color")) if _int(row.get("aux_color")) else rgb
            aux_rhythm = feature_rhythm(independent_aux, 0)
            aux_dash = self._dash_key(aux_rhythm, x_coef, width_px)
            if aux_rhythm is not None and (aux_dash or aux_rhythm.get("kind") == "solid_pen"):
                result.update({
                    "_native_has_aux": True,
                    "_native_aux_color": _hex(aux_rgb, FALLBACK_STROKE),
                    "_native_aux_dash": aux_dash,
                })
            else:
                status = "approx" if status == "exact" else status
                self._issue(self._layer_report(name), f"aux_fallback:{aux}")
        self._status(name, status)
        result["_native_status"] = status
        return result

    def _point(self, name: str, row) -> dict:
        rgb = self._rgb(row.get("color"))
        color = _hex(rgb, FALLBACK_STROKE)
        result = {
            "_native_visible": True,
            "_native_icon": "",
            "_native_icon_rotation": 0.0,
            "_native_point_color": color,
        }
        if _int(row.get("point_type")) != 1:
            self._status(name, "unsupported")
            self._issue(self._layer_report(name), "native_text_not_rendered")
            result["_native_status"] = "unsupported_text"
            return result
        number = _int(row.get("symbol_no"))
        height = abs(_float(row.get("height"), 1.0))
        width = abs(_float(row.get("width"), 1.0))
        pen_width = abs(_float(row.get("pen_width"), 0.0))
        image = self._symbol_image(number, rgb, width, height, pen_width)
        if image is None:
            self._status(name, "unsupported")
            self._issue(self._layer_report(name), f"symbol_unresolved:{number}")
            result["_native_status"] = "unsupported_symbol"
            return result
        result["_native_icon"] = image[0]
        result["_native_icon_rotation"] = (-_float(row.get("angle"), 0.0)) % 360.0
        self._status(name, "exact")
        result["_native_status"] = "exact"
        return result

    def _symbol_image(self, number: int, rgb, width: float, height: float, pen_width: float):
        key = ("symbol", number, rgb, width, height, pen_width)

        def factory():
            if rgb is None:
                return None
            geometry = symbol_geometries(self.libraries.subgraph, number)
            if geometry.get("error"):
                return None
            from matplotlib.patches import Polygon

            sampled = []
            for subpath in geometry["subpaths"]:
                if subpath.get("circle"):
                    points = _circle_points(*subpath["circle"])
                elif subpath.get("arc"):
                    points = _arc_points(*subpath["arc"])
                else:
                    points = [tuple(point) for point in subpath["points"]]
                    if subpath.get("closed") and points:
                        points.append(points[0])
                sampled.append(points)
            points = [point for part in sampled for point in part]
            if not points:
                return None
            dimensions = [value for value in (width, height) if value > 0]
            native_scale = min(dimensions) if dimensions else 1.0
            scale = native_scale * PX_PER_MM
            max_x = max(abs(point[0]) for point in points)
            max_y = max(abs(point[1]) for point in points)
            line_pt = pen_width * MM_TO_PT if pen_width > 0 else 0.25
            pad_css = max(2.0, line_pt / 72 * 96 / 2 + 1.0)
            half_x = math.ceil(max_x * scale + pad_css)
            half_y = math.ceil(max_y * scale + pad_css)
            if half_x > 96 or half_y > 96:
                return None
            image_width = 2 * half_x * SUPERSAMPLE + 1
            image_height = 2 * half_y * SUPERSAMPLE + 1

            def draw(axes):
                axes.set_xlim(-half_x / scale, half_x / scale)
                axes.set_ylim(-half_y / scale, half_y / scale)
                for element in geometry.get("elements", []):
                    fill = element.get("fill_kind")
                    if fill is None:
                        continue
                    fill_rgb = (0.0, 0.0, 0.0) if fill == -1 else self.libraries.color.rgb01(fill)
                    if fill_rgb is None:
                        continue
                    stop = min(len(sampled), element["sub_start"] + element["sub_count"])
                    for index in range(max(0, element["sub_start"]), stop):
                        ring = sampled[index]
                        if len(ring) >= 3:
                            axes.add_patch(Polygon(ring, closed=True, fc=fill_rgb, ec="none"))
                for part in sampled:
                    if not part:
                        continue
                    if len(part) == 1:
                        axes.plot([part[0][0]], [part[0][1]], ".", color=rgb, ms=2.0)
                    else:
                        axes.plot(
                            [point[0] for point in part], [point[1] for point in part],
                            color=rgb, lw=line_pt, solid_capstyle="round",
                        )

            png = _figure_png(
                image_width, image_height, draw, dpi_scale=SUPERSAMPLE
            )
            return png, {
                "width": image_width, "height": image_height,
                "pixelRatio": SUPERSAMPLE, "kind": "subgraph",
                "native_symbol": number,
                "anchor_px": [image_width // 2, image_height // 2],
                "anchor_mode": "native_origin_symmetric_transparent_bounds",
                "icon_offset": [0, 0], "fidelity": "exact_geometry_screen_raster",
            }

        return self._register_image(key, factory)
