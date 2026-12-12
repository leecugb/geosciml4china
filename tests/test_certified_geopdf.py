# -*- coding: utf-8 -*-
"""Certified GeoSciML Lite + GML-overlay GeoPDF output tests."""
import json
import subprocess
import sys
from pathlib import Path

import geopandas as gpd
import pymupdf
import pytest
from geosciml4china.render.certified import render_certified_geopdf
from geosciml4china.render.frame import RenderFrame, ScaleNotConfirmedError
from shapely.geometry import Point
from geosciml4china.render.map_builder import build_geosciml_map


def _lite(tmp_path):
    line = {"type": "LineString", "coordinates": [[74.0, 39.5], [74.01, 39.51]]}
    poly = {"type": "Polygon", "coordinates": [[
        [74.0, 39.5], [74.01, 39.5], [74.01, 39.51], [74.0, 39.5],
    ]]}
    point = {"type": "Point", "coordinates": [74.0, 39.5]}
    views = {
        "waterpoly_view": (poly, {}),
        "waterline_view": (line, {}),
        "contact_view": (line, {
            "genericSymbolizer": "角度不整合",
            "contactType": "angular unconformable contact",
            "younger_side": "left",
        }),
        "shear_displacement_structure_view": (line, {}),
        "site_observation_view": (point, {"observedValue": "30", "symbolRotation": 45}),
        "fault_attitude_point_view": (point, {"observedValue": "30", "symbolRotation": 45}),
        "fossil_specimen_view": (point, {"specimenType": "化石"}),
        "fold_view": (line, {"profile": "anticline"}),
    }
    for view, (geometry, properties) in views.items():
        feature = {"type": "Feature", "properties": properties, "geometry": geometry}
        (tmp_path / f"{view}.geojson").write_text(
            json.dumps({"type": "FeatureCollection", "features": [feature]}),
            encoding="utf-8")
    feature = {
        "type": "Feature",
        "properties": {
            "specification_uri": "gu/TEST",
            "genericSymbolizer": "#112233",
            "identifier_value": "mf.TEST.1",
            "name": "synthetic",
        },
        "geometry": poly,
    }
    (tmp_path / "geologic_unit_view.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": [feature]}), encoding="utf-8")
    mapping = {
        "polygon_layers": {"LDZOFBB001.WP": {"units": {
            "TEST": {"norm": "TEST", "rgb": [17, 34, 51], "name": "synthetic"},
        }}},
        "line_layers": {"LDZOFBA002.WL": {
            "type_field": "sem_label",
            "line_styles": {"角度不整合": {
                "rgb": [51, 51, 51], "width": 0.5, "style": "solid"}},
        }},
    }
    (tmp_path / "colors.json").write_text(json.dumps(mapping), encoding="utf-8")
    (tmp_path / "fault.json").write_text("{}", encoding="utf-8")


def _map(tmp_path, *, confirmed=True, target="EPSG:32643", figsize=None):
    _lite(tmp_path)
    return build_geosciml_map(
        tmp_path, color_mapping_path=tmp_path / "colors.json",
        target_crs=target, source_crs="EPSG:4326",
        output_scale_denominator=100000 if confirmed else None,
        scale_confirmed=confirmed, figsize=figsize,
    )[0]


def test_certified_requires_confirmed_scale(tmp_path):
    m = _map(tmp_path, confirmed=False)
    with pytest.raises(ScaleNotConfirmedError):
        render_certified_geopdf(
            m, tmp_path / "bad.pdf", tmp_path / "colors.json", tmp_path / "fault.json")
    assert not (tmp_path / "bad.pdf").exists()


def test_certified_rejects_identity_and_figsize_override(tmp_path):
    identity = _map(tmp_path, target=None)
    with pytest.raises(ValueError, match="projected target CRS"):
        render_certified_geopdf(
            identity, tmp_path / "identity.pdf",
            tmp_path / "colors.json", tmp_path / "fault.json")
    resized = _map(tmp_path, figsize=(10.0, 8.0))
    with pytest.raises(ScaleNotConfirmedError, match="figsize overrides"):
        render_certified_geopdf(
            resized, tmp_path / "resized.pdf",
            tmp_path / "colors.json", tmp_path / "fault.json")


def test_certified_geopdf_structure_exact_scale_and_previews(tmp_path):
    m = _map(tmp_path)
    out = tmp_path / "synthetic.pdf"
    info = render_certified_geopdf(
        m, out, tmp_path / "colors.json", tmp_path / "fault.json",
        epoch_info={"epoch_id": "test-epoch", "status": "verified"})
    readback = info["readback"]
    assert readback["encoding"] == "ISO32000"
    assert "/Subtype /GEO" in readback["measure_object"]
    assert "/EPSG 32643" in readback["gcs_object"]
    assert readback["image_count"] == readback["image_xobject_count"] == 0
    assert readback["drawing_count"] > 0
    assert readback["text_character_count"] > 0
    assert info["actual_scale_x"] == pytest.approx(100000, rel=1e-9)
    assert info["actual_scale_y"] == pytest.approx(100000, rel=1e-9)
    assert info["page_width_mm"] == pytest.approx(m.render_frame.figsize[0] * 25.4)
    assert info["page_height_mm"] == pytest.approx(m.render_frame.figsize[1] * 25.4)
    pix = pymupdf.Pixmap(str(out.with_suffix(".png")))
    # Matplotlib truncates the floating-point canvas to integer pixels.
    assert abs(pix.width - m.render_frame.figsize[0] * m.dpi) <= 1
    assert abs(pix.height - m.render_frame.figsize[1] * m.dpi) <= 1
    assert out.with_suffix(".svg").stat().st_size > 0


    frame = json.loads(out.with_suffix(".render-frame.json").read_text(encoding="utf-8"))
    assert frame["scale_status"] == "explicit-confirmed"
    sidecar = json.loads(out.with_suffix(".geopdf-info.json").read_text(encoding="utf-8"))
    assert sidecar["semantic_pipeline"].startswith("geosciml4china GeoSciML Lite")
    assert sidecar["epoch"]["epoch_id"] == "test-epoch"
    assert sidecar["readback"]["image_xobject_count"] == 0
    assert info["unconformity_symbols"]["expected"] == 1
    assert info["unconformity_symbols"]["rendered"] == 1
    assert info["unconformity_symbols"]["paper_offset_mm"] == pytest.approx(
        111.32 / 100000 * 1000)
    symbols = json.loads(out.with_suffix(".symbol-evidence.json").read_text(encoding="utf-8"))
    assert symbols["unconformities"][0]["secondary_artists"] == 1


def test_failed_certification_never_leaves_a_formal_pdf(monkeypatch, tmp_path):
    m = _map(tmp_path)
    out = tmp_path / "rejected.pdf"
    import pymapgis.geopdf as geopdf
    real_inspect = geopdf.inspect_geopdf

    def fake_raster_readback(path):
        result = real_inspect(path)
        result["image_count"] = 1
        return result

    monkeypatch.setattr(geopdf, "inspect_geopdf", fake_raster_readback)
    with pytest.raises(RuntimeError, match="raster image objects"):
        render_certified_geopdf(
            m, out, tmp_path / "colors.json", tmp_path / "fault.json")
    assert not out.exists()
    assert not list(tmp_path.glob(".g4c-geopdf-*"))


def test_unresolved_unconformity_direction_fails_certification(monkeypatch, tmp_path):
    m = _map(tmp_path)
    from geosciml4china.render import pdf_writer as pw
    for layer in m.layers:
        if getattr(layer, "role", None) == "boundary":
            layer.geodataframe["younger_side"] = None
    monkeypatch.setattr(pw, "_younger_side", lambda *args, **kwargs: "")
    out = tmp_path / "unknown-direction.pdf"
    with pytest.raises(RuntimeError, match="Unconformity symbol evidence failed"):
        render_certified_geopdf(
            m, out, tmp_path / "colors.json", tmp_path / "fault.json")
    assert not out.exists()


def test_unresolved_fault_decoration_side_fails_certification(monkeypatch, tmp_path):
    m = _map(tmp_path)
    from geosciml4china.render import pdf_writer as pw
    real_draw = pw.draw_map_layers

    def inject_unresolved_fault(*args, **kwargs):
        kwargs["render_evidence"].setdefault("fault_decorations", []).append({
            "feature_id": "F-unresolved", "decoration_type": "reverse_fault_teeth",
            "render_status": "suppressed_unresolved_side",
        })
        return real_draw(*args, **kwargs)

    monkeypatch.setattr(pw, "draw_map_layers", inject_unresolved_fault)
    out = tmp_path / "unknown-fault-side.pdf"
    with pytest.raises(RuntimeError, match="Unresolved fault-decoration side"):
        render_certified_geopdf(
            m, out, tmp_path / "colors.json", tmp_path / "fault.json")
    assert not out.exists()


def test_missing_unconformity_secondary_line_fails_certification(monkeypatch, tmp_path):
    m = _map(tmp_path)
    from geosciml4china.render import pdf_writer as pw
    monkeypatch.setattr(pw, "_draw_parallel_offset", lambda *args, **kwargs: None)
    out = tmp_path / "missing-secondary.pdf"
    with pytest.raises(RuntimeError, match="Unconformity symbol evidence failed"):
        render_certified_geopdf(
            m, out, tmp_path / "colors.json", tmp_path / "fault.json")
    assert not out.exists()


def test_certified_rejects_map_frame_figsize_mismatch(tmp_path):
    m = _map(tmp_path)
    m.figsize = (m.figsize[0] * 1.5, m.figsize[1])
    with pytest.raises(ValueError, match="figsize differs"):
        render_certified_geopdf(
            m, tmp_path / "mismatch.pdf",
            tmp_path / "colors.json", tmp_path / "fault.json")
    assert not (tmp_path / "mismatch.pdf").exists()


def test_certified_vector_overlay_does_not_change_scale(tmp_path):
    m = _map(tmp_path)
    args = (tmp_path / "colors.json", tmp_path / "fault.json")
    plain = render_certified_geopdf(m, tmp_path / "plain.pdf", *args)
    xmin, ymin, xmax, ymax = m.bbox

    def overlay(ax):
        ax.plot([xmin, xmax], [ymin, ymax], color="red", linewidth=2.0)

    overlaid = render_certified_geopdf(
        m, tmp_path / "overlay.pdf", *args, overlay_fns=[overlay])
    assert overlaid["readback"]["drawing_count"] > plain["readback"]["drawing_count"]
    assert overlaid["actual_scale_x"] == pytest.approx(100000, rel=1e-9)
    assert overlaid["actual_scale_y"] == pytest.approx(100000, rel=1e-9)
    assert overlaid["readback"]["image_xobject_count"] == 0


def test_empty_optional_lite_view_is_skipped_without_blocking_map(tmp_path):
    _lite(tmp_path)
    (tmp_path / "fossil_specimen_view.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": []}), encoding="utf-8")
    m, report = build_geosciml_map(
        tmp_path, color_mapping_path=tmp_path / "colors.json",
        target_crs="EPSG:32643", source_crs="EPSG:4326",
        output_scale_denominator=100000, scale_confirmed=True)
    assert report["layers"]["fossil_specimen_view"]["loaded"] == 0
    assert not any(getattr(layer, "role", "") in ("fossil", "mudvolcano")
                   for layer in m.layers)
    assert m.layers  # Other themes still render normally.


def test_gml_overlay_projection_returns_one_geodataframe():
    from geosciml4china.render.render import _project_overlay_gdf
    source = gpd.GeoDataFrame(geometry=[Point(74.0, 39.5)], crs="EPSG:4326")
    frame = RenderFrame.resolve(target_crs="EPSG:32643", source_crs="EPSG:4326")
    projected = _project_overlay_gdf(frame, source)
    assert isinstance(projected, gpd.GeoDataFrame)
    assert projected.crs.to_epsg() == 32643
    assert len(projected) == 1
    identity = RenderFrame.resolve(source_crs="EPSG:4326")
    assert _project_overlay_gdf(identity, source) is source


def test_certified_module_imports_without_optional_render_stack():
    src = Path(__file__).resolve().parents[1] / "src"
    code = (
        "import sys; "
        f"sys.path.insert(0, {str(src)!r}); "
        "sys.modules['pymupdf']=None; sys.modules['pymapgis']=None; "
        "import geosciml4china.render.certified"
    )
    subprocess.run([sys.executable, "-c", code], check=True,
                   capture_output=True, text=True)


def test_pipeline_forwards_certified_and_readonly_style_flags(monkeypatch):
    from geosciml4china import pipeline
    from geosciml4china.render import render as render_module
    seen = {}

    def fake_main():
        seen["argv"] = list(sys.argv)
        return 0

    monkeypatch.setattr(render_module, "main", fake_main)
    assert pipeline.render_stage(
        "kurgan", target_crs="EPSG:32643", output_scale_denominator=250000,
        scale_confirmed=True, geopdf=True, skip_stylegen=True,
        epoch_manifest="epoch.json") == 0
    assert "--geopdf" in seen["argv"]
    assert "--skip-stylegen" in seen["argv"]
    assert "--scale-denominator" in seen["argv"]
    assert "--confirm-scale" in seen["argv"]
    assert "--epoch-manifest" in seen["argv"]


def test_cli_geopdf_requires_verified_epoch(monkeypatch, capsys):
    from geosciml4china.render.render import main
    monkeypatch.delenv("G4C_ROOT_KURGAN", raising=False)
    monkeypatch.setattr(sys, "argv", [
        "g4c", "render", "--sheet", "kurgan", "--target-crs", "EPSG:32643",
        "--scale-denominator", "250000", "--confirm-scale", "--geopdf",
        "--skip-stylegen", "--check-only",
    ])
    assert main() == 2
    assert "epoch" in capsys.readouterr().out


def test_failed_epoch_blocks_geopdf_before_style_regeneration(monkeypatch, tmp_path):
    from geosciml4china.sheets import Sheet, register_sheet
    from geosciml4china.convert import epoch
    from geosciml4china.render import render as render_module
    key = "certification-gate"
    register_sheet(Sheet(key=key, code="CERT", title="CERT", root=tmp_path,
                         render_target_crs="EPSG:32643"))
    called = []
    monkeypatch.setattr(render_module, "_regen_styles", lambda sheet: called.append(sheet))

    def reject(*args, **kwargs):
        raise ValueError("hash-verified but not certification-eligible")

    monkeypatch.setattr(epoch, "verify_epoch_for_certification", reject)
    monkeypatch.setattr(sys, "argv", [
        "g4c", "render", "--sheet", key, "--geopdf", "--scale-denominator",
        "250000", "--confirm-scale",
    ])
    assert render_module.main() == 2
    assert called == []


@pytest.mark.parametrize("flags", [
    ["--geopdf"],
    ["--geopdf", "--scale-denominator", "250000"],
    ["--geopdf", "--confirm-scale"],
    ["--geopdf", "--scale-denominator", "250000", "--confirm-scale", "--no-bare"],
])
def test_cli_geopdf_fail_closed(monkeypatch, flags):
    from geosciml4china.render.render import main
    monkeypatch.setattr(sys, "argv", ["g4c", "render", "--sheet", "kurgan", *flags])
    assert main() == 2
