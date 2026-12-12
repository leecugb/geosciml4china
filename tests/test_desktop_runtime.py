# -*- coding: utf-8 -*-
"""Desktop runner honesty, bridge and local-resource contracts."""
import json

import geopandas as gpd
from shapely.geometry import Point

from pymapgis import Writer
from geosciml4china.desktop.project import PROJECT_DIR, create_project
from geosciml4china.desktop.resources import validate_web_assets, web_root
from geosciml4china.desktop.runner import run


def _project(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    frame = gpd.GeoDataFrame(
        {"ID": [1], "point_type": [1]}, geometry=[Point(500000, 4000000)], crs=32650
    )
    Writer(frame, map_scale=1000, preserve_utm=True).to_file(source / "points.WT")
    return create_project(source, tmp_path / "project", code="RUNNER-TEST")


def test_runner_refuses_unregistered_semantic_profile(tmp_path):
    project = _project(tmp_path)
    assert run(project.root, 0, validate_only=True) == 1
    receipt = json.loads((project.root / PROJECT_DIR / "last-run.json").read_text(encoding="utf-8"))
    assert receipt["status"] == "failed"
    assert "语义剖面" in receipt["error"]


def test_runner_validate_only_checks_revision_and_hashes(tmp_path, monkeypatch):
    project = _project(tmp_path)
    from geosciml4china.semantics.profile import PROFILES
    monkeypatch.setitem(PROFILES, project.sheet_key, object())
    assert run(project.root, 0, validate_only=True) == 0
    receipt = json.loads((project.root / PROJECT_DIR / "last-run.json").read_text(encoding="utf-8"))
    assert receipt["status"] == "validated"
    assert run(project.root, 1, validate_only=True) == 1


def test_runner_pins_hostile_environment_root_to_project(tmp_path, monkeypatch):
    project = _project(tmp_path)
    foreign = tmp_path / "foreign-root"
    foreign.mkdir()
    monkeypatch.setenv(f"G4C_ROOT_{project.sheet_key.upper()}", str(foreign))
    from geosciml4china.semantics.profile import PROFILES
    monkeypatch.setitem(PROFILES, project.sheet_key, object())
    import geosciml4china.pipeline as pipeline
    from geosciml4china.sheets import get_sheet
    roots = []

    def fake_prepare(key):
        roots.append(get_sheet(key).root.resolve())
        return 0

    def fake_convert(key):
        roots.append(get_sheet(key).root.resolve())
        return 0

    monkeypatch.setattr(pipeline, "prepare", fake_prepare)
    monkeypatch.setattr(pipeline, "convert", fake_convert)
    assert run(project.root, 0) == 0
    assert roots == [project.root, project.root]
    assert list(foreign.iterdir()) == []
    receipt = json.loads((project.root / PROJECT_DIR / "last-run.json").read_text(encoding="utf-8"))
    assert receipt["status"] == "current"


def test_empty_bridge_fails_without_attribute_error():
    from geosciml4china.desktop.bridge import DesktopBridge
    bridge = DesktopBridge()
    assert json.loads(bridge.undo(0))["error"] == "尚未打开工程"
    assert json.loads(bridge.applyGeometry("L", "F", 0, "{}"))["error"] == "尚未打开工程"


def test_bridge_lock_is_enforced_above_ui(tmp_path):
    from geosciml4china.desktop.bridge import DesktopBridge
    from geosciml4china.desktop.document import ProjectDocument
    bridge = DesktopBridge(ProjectDocument(_project(tmp_path)))
    bridge.locked = True
    result = json.loads(bridge.undo(0))
    assert not result["ok"]
    assert "锁定" in result["error"]


def test_bundled_maplibre_assets_match_hashes_and_avoid_remote_urls():
    index = validate_web_assets()
    manifest = json.loads((index.parent / "vendor" / "assets.json").read_text(encoding="utf-8"))
    assert manifest["version"] == "6.20.0"
    assert "maplibre-gl-worker.mjs" in manifest["files"]
    sources = (web_root() / "bootstrap.mjs").read_text(encoding="utf-8") + (web_root() / "app.js").read_text(encoding="utf-8")
    assert "https://" not in sources
    assert "http://" not in sources
    assert "setWorkerUrl" in sources
