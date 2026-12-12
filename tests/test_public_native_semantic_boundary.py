# -*- coding: utf-8 -*-
"""Integration tests at the public native-graphic/GeoSciML semantic boundary.

These tests deliberately do not import pymapgis.semantics or pymapgis.rendering.
They exercise only mapgis2shp's public native-library parsing and the
geosciml4china semantic products that legitimately consume that evidence.
"""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys


def test_mapgis_public_api_exposes_the_three_native_boundary_functions():
    import pymapgis
    required = {
        "Reader", "Writer", "LinestyLib", "SubgraphLib", "FillgrphLib",
        "ColorLib", "PcolorLib", "GraphicLibraries", "GraphicRenderer",
        "render_graphic_map",
    }
    assert required <= set(pymapgis.__all__)
    assert "geological" in pymapgis.__doc__.lower()
    assert "outside" in pymapgis.__doc__.lower()


def test_public_native_library_to_geosciml_semantic_boundary():
    from pymapgis.testing import slib_path
    from geosciml4china.calibrate.graphics import (
        GraphicConfig, GraphicSemanticResolver)
    from geosciml4china.convert.mapping import faulttype_by_semantics

    resolver = GraphicSemanticResolver.from_config(
        GraphicConfig(slib_dir=str(slib_path()), visual_semantics=True))
    cases = [
        (2, 0, "04", "推测断层", "fault"),
        (38, 2, "07", "推覆体边界", "thrust_fault"),
        (18, 0, "31", "复活断层", "fault"),
    ]
    for linetype, aux, host, semantic, term in cases:
        evidence = resolver.fault(linetype, aux, {}, host_code=host, width=0.3)
        assert evidence.status == "resolved"
        assert evidence.semantic == semantic
        assert evidence.guard == "visual_form"
        assert evidence.visual_level == "一级"
        assert faulttype_by_semantics(evidence.semantic) == term


def test_semantic_core_imports_without_legacy_semantic_or_rendering_stack():
    """The semantic core must not require the legacy full-stack namespaces."""
    script = r'''
import importlib.abc
import sys
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.startswith(("pymapgis.semantics", "pymapgis.rendering")):
            raise ModuleNotFoundError(fullname)
        return None
sys.meta_path.insert(0, Block())
import geosciml4china.calibrate.decisions
import geosciml4china.calibrate.visual_semantics
import geosciml4china.convert.mapping
print("semantic core independent")
'''
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    import geosciml4china
    import pymapgis
    source_paths = [str(Path(geosciml4china.__file__).resolve().parents[1]),
                    str(Path(pymapgis.__file__).resolve().parents[1])]
    if env.get("PYTHONPATH"):
        source_paths.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(source_paths)
    result = subprocess.run([sys.executable, "-c", script], env=env,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "semantic core independent" in result.stdout
