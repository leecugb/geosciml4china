# -*- coding: utf-8 -*-
"""Native-CRS desktop document and safe-save contracts."""
import json
import shutil
from pathlib import Path

import geopandas as gpd
import pytest
from shapely.geometry import LineString, Point, Polygon

from pymapgis import Reader, Writer
from geosciml4china.desktop.display import geometry_to_native, layer_display
from geosciml4china.desktop.document import ProjectDocument
from geosciml4china.desktop.errors import EditError, RevisionConflict, SaveError
from geosciml4china.desktop.project import (
    PROJECT_DIR, PROJECT_FILE, TRANSACTION_FILE, create_project, open_project,
    sha256_file,
)
from geosciml4china.desktop.style import build_style


def _source(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    points = gpd.GeoDataFrame({
        "ID": [1, 2], "name": ["alpha", "beta"],
        "point_type": [1, 1], "symbol_no": [1245, 1245],
        "height": [2.0, 2.0], "width": [2.0, 2.0],
        "angle": [0.0, 30.0], "color": [1, 1],
    }, geometry=[Point(500000, 4000000), Point(501000, 4001000)], crs=32650)
    lines = gpd.GeoDataFrame({
        "ID": [1], "name": ["contact"], "linetype": [1],
        "aux_linetype": [0], "color": [2], "width": [0.3],
        "x_coef": [1.0], "y_coef": [1.0],
    }, geometry=[LineString([(500000, 4000000), (501000, 4001000), (502000, 4001000)])], crs=32650)
    polygons = gpd.GeoDataFrame({
        "ID": [1], "name": ["unit"], "fill_color": [602],
        "pattern": [0], "pattern_color": [0],
    }, geometry=[Polygon([(500000, 4000000), (502000, 4000000), (502000, 4002000), (500000, 4002000)])], crs=32650)
    for frame, name in (
        (points, "points.WT"), (lines, "lines.WL"), (polygons, "polygons.WP")
    ):
        Writer(frame, map_scale=1000, preserve_utm=True).to_file(source / name)
    return source


def _project(tmp_path):
    return create_project(_source(tmp_path), tmp_path / "project", code="TEST")


def _layer(document, suffix):
    return next(layer for layer in document.layers.values() if layer.name.endswith(suffix))


def test_multi_file_import_uses_same_native_working_copy_contract(tmp_path):
    source = _source(tmp_path)
    selected = [source / "points.WT", source / "lines.WL"]
    project = create_project(selected, tmp_path / "multi-project", code="MULTI")
    assert sorted(project.metadata["layers"]) == ["lines.WL", "points.WT"]
    assert not (project.root / "polygons.WP").exists()
    assert (project.root / "points.WT").read_bytes() == selected[0].read_bytes()


def test_import_is_read_only_and_display_reprojects(tmp_path):
    source = _source(tmp_path)
    before = {path.name: sha256_file(path) for path in source.iterdir()}
    project = create_project(source, tmp_path / "project", code="TEST")
    document = ProjectDocument(project)
    layer = _layer(document, ".WT")
    native = layer.gdf.geometry.iloc[0]
    display = layer_display(layer)
    lon, lat = display["geojson"]["features"][0]["geometry"]["coordinates"]
    assert (round(lon, 6), round(lat, 6)) == (117.0, 36.144718)
    assert abs(lon - native.x) > 100
    restored = geometry_to_native(
        {"type": "Point", "coordinates": [lon, lat]}, layer.crs
    )
    assert restored.equals_exact(native, 1e-7)
    assert {path.name: sha256_file(path) for path in source.iterdir()} == before
    assert not document.dirty
    assert document.products_stale


def test_edit_undo_redo_save_reopen_and_export(tmp_path):
    project = _project(tmp_path)
    document = ProjectDocument(project)
    layer = _layer(document, ".WT")
    feature_id = layer.feature_ids[0]
    original = layer.gdf.geometry.iloc[0]
    display = layer_display(layer)
    lon, lat = display["geojson"]["features"][0]["geometry"]["coordinates"]
    assert document.update_geometry(
        layer.key, feature_id,
        {"type": "Point", "coordinates": [lon + 0.001, lat + 0.0005]},
        document.revision,
    )
    assert document.update_properties(
        layer.key, feature_id, {"name": "测试点", "angle": "45"},
        document.revision,
    )
    assert document.dirty and document.revision == 2
    assert document.undo(document.revision)
    assert document.feature_record(layer.key, feature_id)["fields"][1]["value"] == "alpha"
    assert document.redo(document.revision)
    document.save()
    assert not document.dirty
    assert sha256_file(project.root / layer.name) == project.metadata["layers"][layer.name]["working_sha256"]

    reopened = ProjectDocument.open(project.root)
    reopened_layer = _layer(reopened, ".WT")
    assert reopened_layer.feature_ids == layer.feature_ids
    assert not reopened_layer.gdf.geometry.iloc[0].equals_exact(original, 1e-7)
    record = reopened.feature_record(reopened_layer.key, feature_id)
    values = {field["name"]: field["value"] for field in record["fields"]}
    assert values["name"] == "测试点"
    assert values["angle"] == 45

    exported = reopened.export_mapgis(tmp_path / "export")
    assert (exported / layer.name).is_file()
    manifest = json.loads((exported / "g4c_export_manifest.json").read_text(encoding="utf-8"))
    assert manifest["native_application_acceptance"] == "not_tested"
    with pytest.raises(SaveError, match="必须为空"):
        reopened.export_mapgis(exported)


def test_line_edit_and_stale_revision(tmp_path):
    document = ProjectDocument(_project(tmp_path))
    layer = _layer(document, ".WL")
    feature_id = layer.feature_ids[0]
    feature = layer_display(layer)["geojson"]["features"][0]
    coordinates = [list(item) for item in feature["geometry"]["coordinates"]]
    coordinates[1][0] += 0.001
    assert document.update_geometry(
        layer.key, feature_id,
        {"type": "LineString", "coordinates": coordinates}, document.revision,
    )
    with pytest.raises(RevisionConflict):
        document.update_properties(layer.key, feature_id, {"name": "bad"}, 0)
    with pytest.raises(EditError, match="内部只读"):
        document.update_properties(
            layer.key, feature_id, {"G4C_ID": "replacement"}, document.revision
        )
    document.save()
    reopened = ProjectDocument.open(project_root := document.project.root)
    assert reopened.revision == 1
    assert reopened.project.root == project_root


def test_geometry_type_and_empty_edits_fail_closed(tmp_path):
    document = ProjectDocument(_project(tmp_path))
    layer = _layer(document, ".WP")
    feature_id = layer.feature_ids[0]
    with pytest.raises(EditError, match="几何类型"):
        document.update_geometry(
            layer.key, feature_id,
            {"type": "LineString", "coordinates": [[117, 36], [117.1, 36.1]]},
            document.revision,
        )
    with pytest.raises(EditError, match="范围"):
        document.update_geometry(
            layer.key, feature_id,
            {"type": "Polygon", "coordinates": [[[500, 36], [117.1, 36], [117.1, 36.1], [500, 36]]]},
            document.revision,
        )


def test_recovery_restores_last_complete_manifest(tmp_path):
    project = _project(tmp_path)
    target = project.root / "points.WT"
    backup = project.root / PROJECT_DIR / "backups" / "transaction"
    backup.mkdir(parents=True)
    shutil.copy2(target, backup / target.name)
    shutil.copy2(project.root / PROJECT_DIR / PROJECT_FILE, backup / PROJECT_FILE)
    target.write_bytes(b"partial native data")
    journal = {
        "state": "committing", "backup_dir": str(backup.relative_to(project.root)),
        "layers": [target.name], "temporary": [],
    }
    (project.root / PROJECT_DIR / TRANSACTION_FILE).write_text(json.dumps(journal), encoding="utf-8")
    recovered = open_project(project.root)
    assert sha256_file(recovered.root / target.name) == recovered.metadata["layers"][target.name]["working_sha256"]
    assert not (project.root / PROJECT_DIR / TRANSACTION_FILE).exists()


def test_native_gbk_field_length_is_checked_before_save(tmp_path):
    document = ProjectDocument(_project(tmp_path))
    layer = _layer(document, ".WT")
    feature_id = layer.feature_ids[0]
    metadata = layer.gdf.attrs["mapgis_field_meta"]
    field = next(item for item in metadata["fields"] if item["name"] == "name")
    field["length"] = 2
    with pytest.raises(EditError, match="超过原生字段上限"):
        document.update_properties(
            layer.key, feature_id, {"name": "测试"}, document.revision
        )
    assert document.update_properties(
        layer.key, feature_id, {"name": "测"}, document.revision
    )


def test_transaction_journal_rejects_unsafe_backup_directory(tmp_path):
    from geosciml4china.desktop.errors import ProjectError
    project = _project(tmp_path)
    journal_path = project.root / PROJECT_DIR / TRANSACTION_FILE
    journal_path.write_text(json.dumps({
        "state": "committed", "backup_dir": ".g4c", "temporary": [], "layers": [],
    }), encoding="utf-8")
    with pytest.raises(ProjectError, match="备份目录"):
        open_project(project.root)
    assert (project.root / PROJECT_DIR / PROJECT_FILE).is_file()


def test_map_source_uses_numeric_ids_and_attribute_whitelist(tmp_path):
    document = ProjectDocument(_project(tmp_path))
    layer = _layer(document, ".WL")
    layer.gdf["长度"] = [-1e268]
    display = layer_display(layer)
    feature = display["geojson"]["features"][0]
    assert isinstance(feature["id"], int)
    assert feature["properties"]["G4C_ID"] == layer.feature_ids[0]
    assert "长度" not in feature["properties"]
    full_record = document.feature_record(layer.key, layer.feature_ids[0])
    assert any(field["name"] == "长度" for field in full_record["fields"])


def test_style_is_local_mapbox_spec_without_tokens(tmp_path):
    document = ProjectDocument(_project(tmp_path))
    snapshot = document.snapshot()
    style = build_style(snapshot["layers"])
    assert style["version"] == 8
    assert style["metadata"]["g4c:preview"] is True
    assert len(style["sources"]) == 3
    encoded = json.dumps(style)
    assert "mapbox://" not in encoded
    assert "access_token" not in encoded
    assert "glyphs" not in style


@pytest.mark.parametrize("bad_name", [
    "../outside.WT", "..\\outside.WT", "sub/points.WT", "points.TXT",
    "C:\\outside.WT",
])
def test_manifest_layer_paths_fail_before_hash_validation(tmp_path, bad_name):
    from geosciml4china.desktop.errors import ProjectError
    project = _project(tmp_path)
    metadata_path = project.root / PROJECT_DIR / PROJECT_FILE
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata["layers"][bad_name] = metadata["layers"].pop("points.WT")
    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
    with pytest.raises(ProjectError):
        open_project(project.root, validate_hashes=False)
    assert not (tmp_path / "outside.WT").exists()


def test_manifest_absolute_layer_path_and_symlink_are_rejected(tmp_path, monkeypatch):
    from geosciml4china.desktop.errors import ProjectError
    project = _project(tmp_path)
    metadata_path = project.root / PROJECT_DIR / PROJECT_FILE
    original = json.loads(metadata_path.read_text(encoding="utf-8"))
    for bad_name in (str(tmp_path / "absolute.WT"), "points.WT"):
        metadata = json.loads(json.dumps(original))
        if bad_name == "points.WT":
            monkeypatch.setattr(Path, "is_symlink", lambda path: path == project.root / bad_name)
        else:
            metadata["layers"][bad_name] = metadata["layers"].pop("points.WT")
        metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
        with pytest.raises(ProjectError):
            open_project(project.root, validate_hashes=False)


def test_recovery_rejects_external_layer_before_writing(tmp_path):
    from geosciml4china.desktop.errors import ProjectError
    project = _project(tmp_path)
    backup = project.root / PROJECT_DIR / "backups" / "transaction"
    backup.mkdir(parents=True)
    (project.root / PROJECT_DIR / TRANSACTION_FILE).write_text(json.dumps({
        "state": "committing", "backup_dir": str(backup.relative_to(project.root)),
        "layers": ["../outside.WT"], "temporary": [],
    }), encoding="utf-8")
    with pytest.raises(ProjectError):
        open_project(project.root)
    assert not (tmp_path / "outside.WT").exists()


def test_export_rejects_nested_native_and_project_destinations(tmp_path):
    document = ProjectDocument(_project(tmp_path))
    source_root = Path(document.project.metadata["source_root"])
    for destination in (source_root / "nested-export", document.project.root / "nested-export"):
        with pytest.raises(SaveError, match="隔离约束"):
            document.export_mapgis(destination)
        assert not destination.exists()
