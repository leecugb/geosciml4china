"""Target CRS and output-scale contract for geosciml4china rendering.

``RenderFrame`` separates the stored Lite CRS, the render target CRS, the
source-sheet scale and the explicitly confirmed output scale.  Reprojection is
performed in memory only and never changes GML/Lite products.

No output scale is inferred from the source sheet.  A denominator and its
confirmation flag are co-required.  The legacy 1:250000 value is only a labelled
preview anchor, matching the historical figure-size formula.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Mapping, Optional

import pyproj

LEGACY_PREVIEW_SCALE_DENOM = 250000.0
FORMULA_VERSION = "render-frame-v1"


class ScaleNotConfirmedError(ValueError):
    """Raised when a certified output is requested without a confirmed scale."""


def _crs_text(crs: pyproj.CRS) -> str:
    code = crs.to_epsg()
    return f"EPSG:{code}" if code is not None else crs.to_wkt("WKT2_2019")


def _finite_positive(value: Any, name: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be positive and finite") from exc
    if not math.isfinite(number) or number <= 0:
        raise ValueError(f"{name} must be positive and finite")
    return number


def _source_crs_from_manifest(root: str | Path | None) -> tuple[str, str]:
    """Restore native MapGIS CRS WKT when available, else the Lite 4326 label."""
    if root is None:
        return "EPSG:4326", "lite_label_fallback"
    path = Path(root) / "geojson" / "manifest" / "l0_manifest.json"
    if not path.exists():
        return "EPSG:4326", "lite_label_fallback"
    doc = json.loads(path.read_text(encoding="utf-8"))
    wkts = []
    for info in (doc.get("files") or {}).values():
        wkt = str((info or {}).get("mapgis_crs_wkt") or "").strip()
        if wkt:
            wkts.append(wkt)
    if not wkts:
        return "EPSG:4326", "lite_label_fallback"
    # A sheet has one datum/projection family.  Preserve the first complete WKT
    # but reject mixed native source datums instead of choosing one silently.
    from pymapgis.render_projection import _datum_clause
    signatures = {_datum_clause(pyproj.CRS.from_wkt(wkt)) for wkt in wkts}
    if len(signatures) != 1:
        raise ValueError("Mixed native MapGIS datums require an explicit source_crs")
    return wkts[0], "l0_manifest"


@dataclass(frozen=True)
class RenderFrame:
    """Immutable target-CRS/scale state and its derived physical dimensions."""

    source_crs: str
    source_crs_origin: str
    target_crs: Optional[pyproj.CRS]
    source_scale_denominator: float
    output_scale_denominator: Optional[float]
    scale_confirmed: bool
    scale_status: str
    anchor_scale_denominator: float
    is_identity: bool
    zone_width: int = 6
    # identity / explicit / auto.  Auto remains unresolved until layer bounds
    # are available; None alone continues to mean the legacy identity path.
    target_crs_mode: str = "identity"
    bbox: Optional[tuple[float, float, float, float]] = None
    dpi: int = 200
    figsize: Optional[tuple[float, float]] = None
    metres_per_unit_x: Optional[float] = None
    metres_per_unit_y: Optional[float] = None
    map_units_per_mm: Optional[float] = None
    meters_per_px: Optional[float] = None
    effective_scale_denominator: Optional[float] = None
    projection_report: Mapping[str, Any] = field(default_factory=dict)

    @classmethod
    def resolve(
        cls,
        *,
        target_crs: Any = None,
        source_crs: Any = None,
        source_root: str | Path | None = None,
        source_scale_denominator: float = LEGACY_PREVIEW_SCALE_DENOM,
        output_scale_denominator: Any = None,
        scale_confirmed: bool = False,
        zone_width: int = 6,
    ) -> "RenderFrame":
        """Validate CRS/scale semantics without projecting any layers yet."""
        if zone_width not in (3, 6):
            raise ValueError("zone_width must be 6 or 3")
        if (output_scale_denominator is None) == bool(scale_confirmed):
            raise ValueError(
                "output_scale_denominator and scale_confirmed are co-required; "
                "confirm the output scale explicitly or leave both unset"
            )
        output = (_finite_positive(output_scale_denominator, "output_scale_denominator")
                  if output_scale_denominator is not None else None)
        source_scale = _finite_positive(
            source_scale_denominator, "source_scale_denominator")
        if source_crs is None:
            source_text, origin = _source_crs_from_manifest(source_root)
        else:
            source_text, origin = str(source_crs), "explicit"
        try:
            pyproj.CRS.from_user_input(source_text)
            automatic = (isinstance(target_crs, str)
                         and target_crs.strip().lower() == "auto")
            identity = target_crs is None
            target = (None if identity or automatic
                      else pyproj.CRS.from_user_input(target_crs))
        except pyproj.exceptions.CRSError as exc:
            raise ValueError(f"Invalid CRS declaration: {exc}") from exc
        if target is not None and target.is_geographic:
            raise ValueError(
                "A non-identity geographic target CRS is not valid for a physical "
                "output scale; choose a projected CRS or leave target_crs unset"
            )
        confirmed = bool(scale_confirmed)
        status = "explicit-confirmed" if confirmed else "legacy-default-preview"
        anchor = output if output is not None else LEGACY_PREVIEW_SCALE_DENOM
        return cls(
            source_crs=source_text,
            source_crs_origin=origin,
            target_crs=target,
            source_scale_denominator=source_scale,
            output_scale_denominator=output,
            scale_confirmed=confirmed,
            scale_status=status,
            anchor_scale_denominator=anchor,
            is_identity=identity,
            zone_width=zone_width,
            target_crs_mode=("auto" if automatic else
                             "identity" if identity else "explicit"),
            projection_report=({"target_source": "auto_pending_layer_bounds",
                                "zone_width": zone_width} if automatic else {}),
        )

    @property
    def target_crs_text(self) -> str:
        if self.target_crs is not None:
            return _crs_text(self.target_crs)
        return "auto" if self.target_crs_mode == "auto" else self.source_crs

    @property
    def unit_scale_xy(self) -> tuple[float, float]:
        if self.metres_per_unit_x is None or self.metres_per_unit_y is None:
            raise ValueError(
                "Map-unit conversion is unresolved; call with_extent() before "
                "requesting unit_scale_xy"
            )
        return (float(self.metres_per_unit_x), float(self.metres_per_unit_y))

    def project_layers(self, layers):
        """Restore native source CRS and project every non-empty layer once."""
        layers = list(layers)
        if self.is_identity:
            return layers
        prepared = []
        native = pyproj.CRS.from_user_input(self.source_crs)
        for layer in layers:
            current = getattr(layer, "crs", None)
            if current is None:
                layer = layer.set_crs(native, allow_override=True)
            else:
                current_crs = pyproj.CRS.from_user_input(current)
                if current_crs.to_epsg() == 4326:
                    layer = layer.set_crs(native, allow_override=True)
                elif current_crs != native:
                    raise ValueError(
                        "Layer CRS differs from the declared source CRS; refusing "
                        "to apply a second implicit projection"
                    )
            prepared.append(layer)
        from pymapgis.render_projection import prepare_render_layers
        projected, target, metadata = prepare_render_layers(
            prepared,
            # In auto mode None deliberately invokes mean-longitude
            # Gauss-Kruger inference; the explicit target is used otherwise.
            target_crs=(None if self.target_crs_mode == "auto"
                        else self.target_crs),
            zone_width=self.zone_width,
        )
        if any(not all(math.isfinite(v) for v in layer.total_bounds)
               for layer in projected if len(layer)):
            raise ValueError("Projected layer bounds contain non-finite coordinates")
        return projected, target, metadata

    def transform_xy(self, x, y):
        """Project point coordinates using the same frame as all other layers."""
        if self.is_identity:
            return x, y
        if self.target_crs is None:
            raise ValueError(
                "Automatic target CRS is unresolved; project layers and call "
                "with_extent() before transforming overlay coordinates"
            )
        transformer = pyproj.Transformer.from_crs(
            pyproj.CRS.from_user_input(self.source_crs),
            self.target_crs,
            always_xy=True,
        )
        return transformer.transform(x, y)

    def with_extent(
        self,
        bbox: tuple[float, float, float, float],
        *,
        dpi: int = 200,
        figsize: tuple[float, float] | None = None,
        map_units_per_mm: Any = None,
        projection_report: Optional[Mapping[str, Any]] = None,
        target_crs: Optional[pyproj.CRS] = None,
    ) -> "RenderFrame":
        """Derive page size and map-unit conversion after target-unit clipping."""
        if len(bbox) != 4 or not all(math.isfinite(float(v)) for v in bbox):
            raise ValueError("Render bbox must contain four finite values")
        minx, miny, maxx, maxy = (float(v) for v in bbox)
        if maxx <= minx or maxy <= miny:
            raise ValueError("Render bbox must have positive width and height")
        dpi = int(_finite_positive(dpi, "dpi"))
        target = target_crs or self.target_crs
        if self.is_identity:
            lat0 = (miny + maxy) / 2.0
            factor_x = 111320.0 * math.cos(math.radians(lat0))
            factor_y = 111320.0
        else:
            if target is None:
                raise ValueError("A projected target CRS is required for extent sizing")
            axis = target.axis_info
            factors = [float(axis.unit_conversion_factor) for axis in axis
                       if axis.unit_conversion_factor is not None]
            if len(factors) < 2 or any(v <= 0 or not math.isfinite(v) for v in factors):
                raise ValueError("Cannot infer map units from CRS; set map_units_per_mm")
            factor_x, factor_y = factors[0], factors[1]
        if map_units_per_mm is not None:
            mm_per_unit = _finite_positive(map_units_per_mm, "map_units_per_mm")
        else:
            mm_per_unit = self.anchor_scale_denominator * 0.001 / factor_x
        ground_w = (maxx - minx) * factor_x
        derived_size = ((maxx - minx) / (mm_per_unit * 25.4),
                        (maxy - miny) / (mm_per_unit * 25.4))
        size = tuple(figsize) if figsize is not None else derived_size
        if any(not math.isfinite(float(v)) or float(v) <= 0 for v in size):
            raise ValueError("figsize must contain two positive finite values")
        status = "figsize-override" if figsize is not None else self.scale_status
        effective = ground_w / (float(size[0]) * 0.0254)
        mpp = mm_per_unit * factor_x * 25.4 / dpi
        return replace(
            self,
            target_crs=target,
            bbox=(minx, miny, maxx, maxy),
            dpi=dpi,
            figsize=size,
            metres_per_unit_x=factor_x,
            metres_per_unit_y=factor_y,
            map_units_per_mm=mm_per_unit,
            meters_per_px=mpp,
            effective_scale_denominator=effective,
            scale_status=status,
            projection_report=dict(projection_report or self.projection_report),
        )

    def require_confirmed_scale(self) -> None:
        """Fail closed for certified output; preview APIs may use labelled legacy."""
        if not self.scale_confirmed or self.output_scale_denominator is None:
            raise ScaleNotConfirmedError(
                "Output scale is not confirmed. Provide an explicit denominator "
                "and confirmation; the source-sheet scale is only a candidate"
            )

    def provenance(self) -> dict[str, Any]:
        """JSON-safe audit metadata; no geometry is written back to GML/Lite."""
        def clean(value):
            if isinstance(value, pyproj.CRS):
                return _crs_text(value)
            if isinstance(value, Mapping):
                return {str(k): clean(v) for k, v in value.items()}
            if isinstance(value, (list, tuple)):
                return [clean(v) for v in value]
            return value
        return clean({
            "formula_version": FORMULA_VERSION,
            "source_crs": self.source_crs,
            "source_crs_origin": self.source_crs_origin,
            "target_crs": self.target_crs_text,
            "target_crs_mode": self.target_crs_mode,
            "is_identity": self.is_identity,
            "source_scale_denominator": self.source_scale_denominator,
            "output_scale_denominator": self.output_scale_denominator,
            "scale_confirmed": self.scale_confirmed,
            "scale_status": self.scale_status,
            "anchor_scale_denominator": self.anchor_scale_denominator,
            "bbox_target": self.bbox,
            "dpi": self.dpi,
            "figsize_in": self.figsize,
            "metres_per_unit_x": self.metres_per_unit_x,
            "metres_per_unit_y": self.metres_per_unit_y,
            "map_units_per_mm": self.map_units_per_mm,
            "meters_per_px": self.meters_per_px,
            "effective_scale_denominator": self.effective_scale_denominator,
            "projection_report": self.projection_report,
        })


__all__ = [
    "FORMULA_VERSION", "LEGACY_PREVIEW_SCALE_DENOM", "RenderFrame",
    "ScaleNotConfirmedError",
]
