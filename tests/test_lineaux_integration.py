"""Optional LDZOFBB098 line-auxiliary scope and canonical pipeline wiring."""
from __future__ import annotations

import os
import json
import pytest
from types import SimpleNamespace


def test_bb098_is_optional_scope_not_core():
    from geosciml4china import scope

    assert len(scope.BASE_SCOPE_FILES) == 11
    assert scope.FAULT_NATURE_LINE_FILE == "LDZOFBB098.WL"
    assert scope.FAULT_NATURE_LINE_FILE in scope.SCOPE_FILES
    assert scope.FAULT_NATURE_LINE_FILE in scope.OPTIONAL_SEMANTIC_FILES
    assert scope.FAULT_NATURE_LINE_FILE in scope.CONDITIONAL_FILES
    assert scope.FAULT_NATURE_LINE_FILE not in scope.CORE_FILES
    assert scope.THEME_SOURCES["fault_aux"] == (
        scope.ANNOTATION_FILE, scope.FAULT_NATURE_LINE_FILE)


def test_missing_optional_layer_removes_only_stale_lineaux_outputs(monkeypatch, tmp_path):
    from geosciml4china.calibrate import lineaux

    monkeypatch.setattr(lineaux, "get_sheet",
                        lambda key: SimpleNamespace(key=key, root=tmp_path))
    synth = tmp_path / "_line_aux_synth_K.csv"
    slip = tmp_path / "_line_aux_slip_K.csv"
    native = tmp_path / "LDZOFBB099.WT"
    synth.write_text("stale", encoding="utf-8")
    slip.write_text("stale", encoding="utf-8")
    native.write_bytes(b"native-must-survive")

    result = lineaux.calibrate_lineaux("K")

    assert result["note"] == "no_layer"
    assert set(result["stale_outputs_removed"]) == {synth.name, slip.name}
    assert not synth.exists() and not slip.exists()
    assert native.read_bytes() == b"native-must-survive"


def _write_empty_l0(root, name):
    path = root / "geojson" / "L0" / f"{name}.geojson"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"features": []}), encoding="utf-8")
    return path


def test_active_098_requires_profile_named_entity_table(monkeypatch, tmp_path):
    from geosciml4china.calibrate import lineaux

    _write_empty_l0(tmp_path, "LDZOFBB098.WL")
    monkeypatch.setattr(lineaux, "get_sheet",
                        lambda key: SimpleNamespace(key=key, root=tmp_path))
    monkeypatch.setattr(lineaux, "get_profile", lambda key: SimpleNamespace(
        entities_csv="custom_entities.csv"))
    with pytest.raises(FileNotFoundError, match="custom_entities.csv"):
        lineaux.calibrate_lineaux("K")


def test_tbt_and_fingerprint_use_explicit_entity_filename(monkeypatch, tmp_path):
    from geosciml4china.calibrate import tbt, tfp

    for name in ("LDZOFBB098.WL", "LDZOFBA003.WL", "LDZOFBB099.WT"):
        _write_empty_l0(tmp_path, name)
    data = tmp_path / "data"
    data.mkdir()
    (data / "ductile_pairs_K.json").write_text(json.dumps({
        "sheet": "K", "pairs": []}), encoding="utf-8")
    monkeypatch.setattr(tbt, "get_sheet", lambda key: SimpleNamespace(root=tmp_path))
    monkeypatch.setattr(tbt, "get_profile", lambda key: SimpleNamespace(
        entities_csv="custom_entities.csv", center_lat_hint=40.0))
    with pytest.raises(FileNotFoundError, match="custom_entities.csv"):
        tbt.calibrate_ductile_tbt("K")
    with pytest.raises(FileNotFoundError, match="custom_entities.csv"):
        tfp.discover_t_pairs(tmp_path, entities_csv="custom_entities.csv")


def test_l0_incremental_check_detects_new_older_optional_source(tmp_path):
    from geosciml4china.pipeline import _l0_needs_conversion

    l0 = tmp_path / "geojson/L0"
    l0.mkdir(parents=True)
    base = tmp_path / "LDZOFBA003.WL"
    base_l0 = l0 / "LDZOFBA003.WL.geojson"
    base.write_bytes(b"base")
    base_l0.write_text("base-l0", encoding="utf-8")
    os.utime(base, (100, 100))
    os.utime(base_l0, (200, 200))
    assert not _l0_needs_conversion(tmp_path)

    # The newly enabled optional source is older than existing L0.  Timestamp-only
    # logic would skip it; completeness logic must force its first conversion.
    optional = tmp_path / "LDZOFBB098.WL"
    optional.write_bytes(b"optional")
    os.utime(optional, (50, 50))
    assert _l0_needs_conversion(tmp_path)

    optional_l0 = l0 / "LDZOFBB098.WL.geojson"
    optional_l0.write_text("optional-l0", encoding="utf-8")
    os.utime(optional_l0, (300, 300))
    assert not _l0_needs_conversion(tmp_path)
    os.utime(optional, (400, 400))
    assert _l0_needs_conversion(tmp_path)


def test_prepare_orders_lineaux_before_auxchain_and_writes_slip(monkeypatch, tmp_path):
    from geosciml4china import pipeline
    from geosciml4china import preflight
    from geosciml4china.calibrate import (attitudes, auxchain, entities, fault_contact_activity,
                                          folds, fossils, gzbd, gzeeb, inferred_faults, lineaux,
                                          tbt)
    from geosciml4china.calibrate import codebook, decisions, quality, confidence, census
    from geosciml4china.render import gap_report
    from geosciml4china.semantics import materialize

    sheet = SimpleNamespace(key="K", title="test", root=tmp_path)
    monkeypatch.setattr(pipeline, "get_sheet", lambda key: sheet)
    monkeypatch.setattr(preflight, "check_scope_files", lambda key: (True, []))
    monkeypatch.setattr(preflight, "format_report", lambda key, rows: "")
    events = []

    monkeypatch.setattr(materialize, "materialize_sheet",
                        lambda root: events.append(("materialize", {})))
    monkeypatch.setattr(gzbd, "calibrate_boundaries",
                        lambda key: events.append(("gzbd", {})))
    entity_calls = []

    def fake_entities(key, **kwargs):
        entity_calls.append(kwargs)
        events.append(("entities", kwargs))

    monkeypatch.setattr(entities, "calibrate_entities", fake_entities)
    monkeypatch.setattr(lineaux, "calibrate_lineaux",
                        lambda key: events.append(("lineaux", {})))
    monkeypatch.setattr(auxchain, "calibrate_auxchain",
                        lambda key: events.append(("auxchain", {})))
    monkeypatch.setattr(tbt, "calibrate_ductile_tbt",
                        lambda key: events.append(("tbt", {})))
    for module, name, event in (
            (fault_contact_activity, "calibrate_fault_contact_activity", "activity"),
            (gzeeb, "calibrate_faults", "gzeeb"),
            (attitudes, "calibrate_attitudes", "attitudes"),
            (fossils, "calibrate_fossils", "fossils"),
            (folds, "calibrate_folds", "folds"),
            (inferred_faults, "calibrate_inferred_faults", "inferred")):
        monkeypatch.setattr(module, name,
                            lambda key, event=event: events.append((event, {})))
    monkeypatch.setattr(gap_report, "build_gap_report", lambda key: None)
    monkeypatch.setattr(codebook, "build_codebook", lambda key: {})
    monkeypatch.setattr(codebook, "summary", lambda value: "codebook")
    monkeypatch.setattr(decisions, "build_decision_store",
                        lambda key: {"decisions": [], "store_sha256": "0" * 64})
    monkeypatch.setattr(decisions, "finalize_decision_store_codebook_link",
                        lambda key: {"model": {"sha256": "0" * 64}})
    monkeypatch.setattr(quality, "build_source_quality", lambda key: {"records": []})
    monkeypatch.setattr(confidence, "build_confidence", lambda key: {})
    monkeypatch.setattr(confidence, "summary", lambda value: "confidence")
    monkeypatch.setattr(census, "build_graphic_census", lambda key: {})
    monkeypatch.setattr(census, "summary", lambda value: "census")

    assert pipeline.prepare("K", skip_convert=True) == 0
    names = [name for name, _ in events]
    first_entity = names.index("entities")
    assert names[first_entity:first_entity + 5] == [
        "entities", "lineaux", "auxchain", "tbt", "entities"]
    assert entity_calls[0] == {}
    assert entity_calls[1]["triplets_csv"] == "_fault_triplets_K.csv"
    assert entity_calls[1]["triplet_attitude_csv"] == "_fault_triplets_K.csv"
    assert entity_calls[1]["slip_csv"] == "_line_aux_slip_K.csv"


def test_lineaux_is_exposed_by_unified_cli():
    from geosciml4china.cli import _DELEGATES

    assert _DELEGATES["lineaux"] == ("geosciml4china.calibrate.lineaux", "main")
