# -*- coding: utf-8 -*-
"""DecisionRecord store, MLE update and no-refit conversion contracts."""
from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import LineString

from geosciml4china.calibrate.decisions import (
    DecisionRecord, build_decision_store, decision_store_path, load_decision_store,
    records_by_domain)
from geosciml4china.convert import build
from geosciml4china.convert.decisions import load_store
from geosciml4china.sheets import get_sheet, register_sheet


def _record(domain="GZBD", idx=0, semantic="整合接触", candidates=("整合接触",)):
    return DecisionRecord(
        domain=domain, feature_id=idx, native_code="01", calibrated_code="01",
        visual_family="单实线", candidates=candidates,
        graphic_semantic="", self_support_semantic=semantic,
        semantic=semantic, status="resolved" if semantic else "unresolved",
        source="self_support", relation="self_support_context",
        review_required=not bool(semantic),
        evidence_refs=("synthetic.csv#0",)).with_hash()


def _write_store(root: Path, key: str, records):
    payload = {
        "schema": "geosciml4china/decision-store/v1", "sheet": key,
        "generated": "2026-11-21T00:00:00",
        "model": {"codebook": f"codebook_{key}.json", "sha256": "model"},
        "decisions": [r.to_dict() for r in records],
    }
    from geosciml4china.calibrate.decisions import _sha
    payload["store_sha256"] = _sha(payload["decisions"])
    path = decision_store_path(root, key)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return payload


def test_record_hash_is_immutable_and_verified(tmp_path):
    record = _record()
    assert record.decision_hash
    _write_store(tmp_path, "hash", [record])
    loaded = load_decision_store(tmp_path, "hash")
    assert records_by_domain(loaded, "GZBD")[0].semantic == "整合接触"
    payload = json.loads(decision_store_path(tmp_path, "hash").read_text(encoding="utf-8"))
    payload["decisions"][0]["semantic"] = "角度不整合"
    decision_store_path(tmp_path, "hash").write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="hash mismatch"):
        load_decision_store(tmp_path, "hash")


def test_fault_evidence_strength_and_own_segment_fields_are_frozen(tmp_path):
    record = replace(
        _record(domain="GZEEB", semantic="逆断层"),
        own_segment_semantic="推覆体边界",
        evidence_votes=(("逆断层", 1.0), ("推测断层", 2.0)),
        aux_verdict="逆断层产状点", aux_vote_weight=1.0,
        aux_strength="weak", aux_group_count=1,
        weak_aux_evidence=("aux1732:unsupported", "b1733:成员方向unsupported降信"),
        name_semantic="", name_semantic_relation="").with_hash()
    _write_store(tmp_path, "frozenaux", [record])
    loaded = records_by_domain(load_decision_store(tmp_path, "frozenaux"), "GZEEB")[0]
    assert loaded.own_segment_semantic == "推覆体边界"
    assert loaded.evidence_votes == (("逆断层", 1.0), ("推测断层", 2.0))
    assert loaded.aux_strength == "weak" and loaded.aux_vote_weight == 1.0
    assert loaded.aux_group_count == 1
    assert "aux1732:unsupported" in loaded.weak_aux_evidence
    payload = json.loads(decision_store_path(tmp_path, "frozenaux").read_text(encoding="utf-8"))
    payload["decisions"][0]["aux_vote_weight"] = 2.0
    decision_store_path(tmp_path, "frozenaux").write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="hash mismatch"):
        load_decision_store(tmp_path, "frozenaux")


def test_decision_store_build_and_mle_distribution(tmp_path):
    key = "storebuild"
    register_sheet(replace(get_sheet("kurgan"), key=key, root=tmp_path))
    cb_path = tmp_path / f"codebook_{key}.json"
    cb_path.write_text(json.dumps({
        "codebook": "geosciml4china/codebook/v1", "sheet": key,
        "codes": {"GZBD": {"01": {"semantic": "整合接触", "source": "code_prior"}},
                  "GZEEB": {"01": {"semantic": "断层泛称", "source": "code_prior"}},
                  "GZBBGA": {"202001": {"semantic": "地层产状", "source": "code_prior"}}},
    }, ensure_ascii=False), encoding="utf-8")
    pd.DataFrame([
        {"idx": 0, "GZBD原码": "01", "GZBD_eff": "01", "标定语义": "整合接触", "状态": "通过"},
        {"idx": 1, "GZBD原码": "01", "GZBD_eff": "01", "标定语义": "整合接触", "状态": "通过"},
    ]).to_csv(tmp_path / "_gzbd_semantic_interpretation.csv", index=False)
    pd.DataFrame([{"idx": 0, "GZEEB": "01", "gzeeb_eff": "01",
                   "structural_type": "断层泛称"}]).to_csv(
        tmp_path / f"_gzeeb_calibration_{key}.csv", index=False)
    pd.DataFrame([{"idx": 0, "GZBBGA": "202001", "sem_type": "地层产状",
                   "verdict": "通过"}]).to_csv(
        tmp_path / "_attitude_calibration.csv", index=False)
    payload = build_decision_store(key)
    assert payload["schema"] == "geosciml4china/decision-store/v2"
    assert len(payload["decisions"]) == 4
    assert load_decision_store(tmp_path, key)["store_sha256"] == payload["store_sha256"]
    codes = {}
    from geosciml4china.calibrate.codebook import _fit_gzbd_from_decisions
    _fit_gzbd_from_decisions(codes, tmp_path, key)
    assert codes["GZBD"]["01"]["semantic"] == "整合接触"
    assert codes["GZBD"]["01"]["segs"] == 2
    assert "整合接触×2" in codes["GZBD"]["01"]["label_distribution"]


def test_contact_and_c6_consume_store_without_refitting(monkeypatch, tmp_path):
    from collections import Counter
    from geosciml4china.convert import codebook as convert_cb
    from geosciml4china.render import mirror
    key = "norefit"
    register_sheet(replace(get_sheet("kurgan"), key=key, root=tmp_path))
    _write_store(tmp_path, key, [_record(semantic="角度不整合",
                                        candidates=("角度不整合", "平行不整合"))])
    monkeypatch.setattr(build.config, "SHEET_ROOT", tmp_path)
    monkeypatch.setattr(build.config, "SHEET_KEY", key)
    monkeypatch.setattr(convert_cb, "load", lambda: {"codes": {"GZBD": {"01": {
        "semantic": "整合接触", "source": "code_prior", "user_semantic": ""}}}})
    def forbidden(*args, **kwargs):
        raise AssertionError("conversion refit occurred")
    monkeypatch.setattr(convert_cb, "sem_with_graphic", forbidden)
    frame = gpd.GeoDataFrame([{
        "_src_id": 0, "GZBD": "01", "GZBD_eff": "01",
        "sem_label": "整合接触", "verdict": "通过", "status": "normal",
        "younger_side": "left", "geometry": LineString([(0, 0), (1, 0)]),
    }], geometry="geometry", crs="EPSG:4326")
    monkeypatch.setattr(build.sources, "read_theme", lambda name: frame)
    monkeypatch.setattr(build.ids, "contact_ids", lambda gdf: {0: "c.01.1"})
    monkeypatch.setattr(build.mapping, "sheet_mapping_exists", lambda: False)
    monkeypatch.setattr(build.mapping, "gzbd_row", lambda code: {
        "status": "decided", "term": "conformable_contact",
        "obs": "outcrop_observation"})
    result = build.assemble_contacts()[0]
    assert result.sem_label == "角度不整合"
    assert result.contacttype_term == "angular_unconformable_contact"
    _, expected, _, _ = mirror._expected_product_semantics(frame, pd.DataFrame(), tmp_path)
    assert expected == Counter({"角度不整合": 1})
    store = load_store(tmp_path, key)
    assert store.coverage("GZBD")["resolved"] == 1


def test_mle_updates_codebook_without_overriding_segment_visual_decision(tmp_path):
    from geosciml4china.calibrate.codebook import _fit_gzbd_from_decisions
    key = "segment_first"
    register_sheet(replace(get_sheet("kurgan"), key=key, root=tmp_path))
    visual_angle = replace(
        _record(idx=0, semantic="角度不整合"), source="visual_semantics").with_hash()
    second_angle = replace(
        _record(idx=1, semantic="角度不整合"), source="visual_semantics").with_hash()
    segment_exception = replace(
        _record(idx=2, semantic="整合接触"), source="visual_semantics").with_hash()
    _write_store(tmp_path, key, [visual_angle, second_angle, segment_exception])
    before = load_decision_store(tmp_path, key)
    codes = {"GZBD": {"01": {"semantic": "整合接触", "source": "code_prior"}}}
    _fit_gzbd_from_decisions(codes, tmp_path, key)
    assert codes["GZBD"]["01"]["semantic"] == "角度不整合"
    after = load_decision_store(tmp_path, key)
    assert records_by_domain(after, "GZBD")[2].semantic == "整合接触"
    assert records_by_domain(after, "GZBD")[2].decision_hash == segment_exception.decision_hash
    assert before["store_sha256"] == after["store_sha256"]


def test_inferred_contact_semantics_has_existing_cgi_mapping():
    from geosciml4china.convert.mapping import contacttype_by_semantics
    assert contacttype_by_semantics("推测界线") == "contact"


def test_missing_store_record_is_explicit_error(tmp_path):
    from geosciml4china.render import mirror
    from geosciml4china.convert import config
    register_sheet(replace(get_sheet("kurgan"), key="missing", root=tmp_path))
    config.init_sheet("missing")
    _write_store(tmp_path, "missing", [])
    frame = pd.DataFrame([{"_src_id": 0, "GZBD_eff": "01", "sem_label": "整合接触"}])
    with pytest.raises(ValueError, match="DecisionRecord missing"):
        mirror._expected_product_semantics(frame, pd.DataFrame(), tmp_path)


def test_source_quality_separates_candidate_unresolved_and_confirmed(tmp_path):
    from geosciml4china.calibrate.quality import build_source_quality
    key = "quality"
    register_sheet(replace(get_sheet("kurgan"), key=key, root=tmp_path))
    candidate = replace(_record(), relation="tension", review_required=True).with_hash()
    unresolved = replace(_record(idx=1, semantic="", candidates=("角度不整合",))).with_hash()
    resolved = replace(_record(domain="GZEEB", idx=2, semantic="逆断层")).with_hash()
    _write_store(tmp_path, key, [candidate, unresolved, resolved])
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / f"fault_conflict_adjudications_{key}.json").write_text(
        json.dumps({"entries": [{"fault_id": "F001", "seg": 2,
                                 "status": "confirmed_cartographic_contradiction",
                                 "evidence": "independent ruling"}]}), encoding="utf-8")
    (tmp_path / "data" / f"topology_defect_adjudications_{key}.json").write_text(
        json.dumps({"entries": [{"idx": 0,
                                 "status": "confirmed_cartographic_topology_error",
                                 "expected_left": "οφD1", "expected_right": "Qp2l",
                                 "evidence": "near-shared ruling"}]}), encoding="utf-8")
    payload = build_source_quality(key)
    assert payload["domains"]["GZBD"]["candidate"] == 1
    assert payload["domains"]["GZBD"]["unresolved"] == 1
    assert payload["domains"]["GZBD"]["confirmed"] == 1
    assert payload["domains"]["GZEEB"]["confirmed"] == 1
    statuses = {r["status"] for r in payload["records"]}
    assert statuses == {"candidate", "unresolved", "confirmed"}
