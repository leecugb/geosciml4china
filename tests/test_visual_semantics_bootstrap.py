"""Native visual-semantic bootstrap for clean sheet roots."""
from __future__ import annotations

import json
import shutil
from types import SimpleNamespace

from pymapgis import testing

from geosciml4china.calibrate.graphics import GraphicSemanticResolver
from geosciml4china.calibrate.visual_semantics import _triangle
from geosciml4china.probe import _bootstrap_visual_semantics


def test_triangle_accepts_repeated_apex_and_collinear_base_points():
    assert _triangle([
        (0.575, 0.0), (0.4997488856, -0.1897230446),
        (0.4997488856, -0.1897230446), (0.425, 0.0),
        (0.44921875, 0.0), (0.5517776608, 0.0), (0.575, 0.0),
    ])
    assert not _triangle([(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)])


def test_bootstrap_creates_hash_pinned_visual_config_and_resolves_nappe(tmp_path):
    root = tmp_path / "sheet"
    root.mkdir()
    shutil.copytree(testing.slib_path(), root / "SLIB")
    result = _bootstrap_visual_semantics(root, "TEST", "TEST")
    assert result["created"] is True
    config_path = root / "data/graphic_semantics_TEST.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    assert config["visual_semantics"] is True
    assert config["slib"] == "SLIB"
    assert set(config["slib_sha256"]) == {
        "Subgraph.lib", "LINESTY.lib", "Fillgrph.lib", "Colorlib.lib", "Pcolor.lib"}

    resolver = GraphicSemanticResolver.from_sheet(
        SimpleNamespace(root=root, key="TEST", code="TEST"))
    evidence = resolver.fault(595, 0, {})
    assert evidence.status == "resolved"
    assert evidence.semantic == "推覆体边界"
    assert evidence.visual_family == "实线+三角齿"
    assert evidence.guard == "visual_form"


def test_bootstrap_preserves_existing_registry_and_does_not_recreate(tmp_path):
    root = tmp_path / "sheet"
    root.mkdir()
    shutil.copytree(testing.slib_path(), root / "SLIB")
    path = root / "data/graphic_semantics_TEST.json"
    path.parent.mkdir()
    path.write_text(json.dumps({"slib": "SLIB", "visual_semantics": False}), encoding="utf-8")
    before = path.read_bytes()
    result = _bootstrap_visual_semantics(root, "TEST", "TEST")
    assert result["created"] is False
    assert result["reason"] == "existing_registry"
    assert path.read_bytes() == before


def test_bootstrap_preserves_root_level_legacy_registry(tmp_path):
    root = tmp_path / "sheet"
    root.mkdir()
    shutil.copytree(testing.slib_path(), root / "SLIB")
    path = root / "line_style_semantics_TEST.json"
    path.write_text("{}", encoding="utf-8")
    result = _bootstrap_visual_semantics(root, "TEST", "TEST")
    assert result["created"] is False
    assert result["reason"] == "existing_registry"
    assert not (root / "data/graphic_semantics_TEST.json").exists()


def test_bootstrap_does_not_create_config_without_slib(tmp_path):
    result = _bootstrap_visual_semantics(tmp_path, "TEST", "TEST")
    assert result["created"] is False
    assert result["reason"] == "missing_slib"
    assert not (tmp_path / "data/graphic_semantics_TEST.json").exists()
