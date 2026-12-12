# -*- coding: utf-8 -*-
"""DecisionRecord store, MLE update and no-refit conversion contracts."""
from __future__ import annotations

import json
import hashlib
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
from geosciml4china.convert.decisions import load_store, require_store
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
    codes, products = {}, {}
    for record in records:
        codes.setdefault(record.domain, {})[record.native_code] = {
            "semantic": record.semantic, "source": "code_prior",
            "user_semantic": "", "user_note": ""}
    from geosciml4china.calibrate.codebook import _project_record_product
    for record in records:
        products.setdefault(record.domain, {})[str(record.feature_id)] = \
            _project_record_product(record, codes)
    (root / f"codebook_{key}.json").write_text(json.dumps({
        "codebook": "geosciml4china/codebook/v1", "sheet": key,
        "decision_store": {"path": path.name, "sha256": payload["store_sha256"]},
        "decision_products": products, "codes": codes,
    }, ensure_ascii=False), encoding="utf-8")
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


def test_missing_store_requires_explicit_legacy_opt_in(tmp_path):
    with pytest.raises(FileNotFoundError, match="DecisionStore missing"):
        require_store(tmp_path, "missing")
    assert require_store(tmp_path, "missing", allow_legacy_missing=True) is None


def test_public_convert_rejects_missing_store_before_stylegen(tmp_path):
    key = "public-missing-store"
    register_sheet(replace(get_sheet("kurgan"), key=key, root=tmp_path))
    from geosciml4china import pipeline
    with pytest.raises(FileNotFoundError, match="DecisionStore missing"):
        pipeline.convert(key)


def test_store_sheet_mismatch_is_rejected(tmp_path):
    _write_store(tmp_path, "identity", [_record()])
    path = decision_store_path(tmp_path, "identity")
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["sheet"] = "another-sheet"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="sheet mismatch"):
        load_decision_store(tmp_path, "identity")


def test_rehashed_duplicate_feature_identity_is_rejected(tmp_path):
    record = _record()
    _write_store(tmp_path, "duplicates", [record])
    path = decision_store_path(tmp_path, "duplicates")
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["decisions"].append(record.to_dict())
    from geosciml4china.calibrate.decisions import _sha
    payload["store_sha256"] = _sha(payload["decisions"])
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate DecisionRecord identity"):
        load_decision_store(tmp_path, "duplicates")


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
        {"idx": i, "GZBD原码": "01", "GZBD_eff": "01", "标定语义": "整合接触",
         "原标定语义": "整合接触", "状态": "标定通过",
         "证据": "(单实线两侧单元规则:两侧均为地层)",
         "graphic_domain": "contact", "graphic_status": "ambiguous",
         "graphic_visual_status": "ambiguous", "graphic_visual_family": "单实线",
         "graphic_candidates": "整合接触|第四系界线|水体边界"}
        for i in (0, 1)
    ]).to_csv(tmp_path / "_gzbd_semantic_interpretation.csv", index=False)
    pd.DataFrame([
        {"idx": i, "left_codes": '["C1x"]', "right_codes": '["D1a"]'}
        for i in (0, 1)
    ]).to_csv(tmp_path / "_boundary_sides.csv", index=False)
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
    from geosciml4china.calibrate.codebook import load_codebook
    monkeypatch.setattr(convert_cb, "load", lambda: load_codebook(tmp_path, key))
    def forbidden(*args, **kwargs):
        raise AssertionError("conversion refit occurred")
    monkeypatch.setattr(convert_cb, "sem_with_graphic", forbidden)
    routed = []
    original_resolver = convert_cb.semantic_from_decision

    def route_through_codebook(cb, record):
        routed.append((record.domain, record.feature_id))
        return original_resolver(cb, record)

    monkeypatch.setattr(convert_cb, "semantic_from_decision", route_through_codebook)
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
    assert ("GZBD", 0) in routed
    assert result.sem_label == "角度不整合"
    assert result.contacttype_term == "angular_unconformable_contact"
    _, expected, _, _ = mirror._expected_product_semantics(frame, pd.DataFrame(), tmp_path)
    assert expected == Counter({"角度不整合": 1})
    store = load_store(tmp_path, key)
    assert store.coverage("GZBD")["resolved"] == 1


def test_mirror_uses_native_code_only_as_empty_semantic_display_fallback(tmp_path, monkeypatch):
    from collections import Counter
    from geosciml4china.render import mirror
    from geosciml4china.convert import build
    from geosciml4china.convert import codebook as convert_cb
    key = "mirror-empty-display"
    register_sheet(replace(get_sheet("kurgan"), key=key, root=tmp_path))
    unresolved = _record(semantic="", candidates=())
    _write_store(tmp_path, key, [unresolved])
    monkeypatch.setattr(build.config, "SHEET_KEY", key)
    from geosciml4china.calibrate.codebook import load_codebook
    monkeypatch.setattr(convert_cb, "load", lambda: load_codebook(tmp_path, key))
    frame = gpd.GeoDataFrame([{
        "_src_id": 0, "GZBD": "01", "GZBD_eff": "01", "sem_label": "",
        "geometry": LineString([(0, 0), (1, 0)]),
    }], geometry="geometry", crs="EPSG:4326")
    _, expected, _, _ = mirror._expected_product_semantics(
        frame, pd.DataFrame(), tmp_path)
    assert expected == Counter({"01": 1})


def test_mirror_blank_label_filter_uses_frozen_codebook_and_valid_geometry(
        tmp_path, monkeypatch):
    from geosciml4china.render import mirror
    from geosciml4china.calibrate.codebook import load_codebook

    key = "mirror-codebook-admission"
    register_sheet(replace(get_sheet("kurgan"), key=key, root=tmp_path))
    records = []
    for idx, native, semantic in [
        (0, "11", ""), (1, "11", "侵入接触"),
        (2, "10", "断层接触（断裂界线）"), (3, "11", ""),
    ]:
        records.append(replace(
            _record(idx=idx, semantic=semantic, candidates=()),
            native_code=native, calibrated_code=native).with_hash())
    _write_store(tmp_path, key, records)
    frame = gpd.GeoDataFrame([
        {"_src_id": 0, "GZBD_eff": "11", "sem_label": float("nan"),
         "verdict": "分歧未裁定", "status": "normal",
         "geometry": LineString([(0, 0), (1, 0)])},
        {"_src_id": 1, "GZBD_eff": "11", "sem_label": "侵入接触",
         "verdict": "通过", "status": "normal",
         "geometry": LineString([(0, 1), (1, 1)])},
        {"_src_id": 2, "GZBD_eff": "10", "sem_label": "断层接触（断裂界线）",
         "verdict": "通过", "status": "normal",
         "geometry": LineString([(0, 2), (1, 2)])},
        {"_src_id": 3, "GZBD_eff": "11", "sem_label": float("nan"),
         "verdict": "分歧未裁定", "status": "normal",
         "geometry": LineString([(0, 3), (0, 3)])},
    ], geometry="geometry", crs="EPSG:4326")
    monkeypatch.setattr(
        build.mapping, "gzbd_row",
        lambda code: {"status": "skip_fault" if code == "10" else "pending"})
    admitted = mirror.filter_contact_l1(
        frame, key, tmp_path, store=load_store(tmp_path, key),
        cb=load_codebook(tmp_path, key))
    assert admitted["_src_id"].tolist() == [0, 1]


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


@pytest.mark.parametrize("domain", ["GZBD", "GZEEB", "GZBBGA"])
def test_present_store_require_missing_record_is_domain_and_id_explicit(domain, tmp_path):
    key = f"require_{domain}"
    register_sheet(replace(get_sheet("kurgan"), key=key, root=tmp_path))
    _write_store(tmp_path, key, [])
    store = load_store(tmp_path, key)
    with pytest.raises(ValueError, match=f"DecisionRecord missing {domain} idx=7"):
        store.require(domain, 7)


def test_final_codebook_link_uses_canonical_json_and_preserves_store(tmp_path):
    from geosciml4china.calibrate.codebook import codebook_path
    from geosciml4china.calibrate.decisions import finalize_decision_store_codebook_link

    key = "linked"
    register_sheet(replace(get_sheet("kurgan"), key=key, root=tmp_path))
    original = _write_store(tmp_path, key, [_record()])
    cb = {"codebook": "geosciml4china/codebook/v1", "sheet": key,
          "generated": "2026-12-01T00:00:00",
          "decision_store": {"sha256": original["store_sha256"]},
          "codes": {"GZBD": {"01": {"semantic": "整合接触"}}}}
    cb_path = codebook_path(tmp_path, key)
    cb_path.write_text(json.dumps(cb, ensure_ascii=False), encoding="utf-8")
    linked = finalize_decision_store_codebook_link(key)
    expected = hashlib.sha256(json.dumps(
        cb, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        .encode("utf-8")).hexdigest()
    assert linked["model"]["sha256"] == expected
    assert linked["model"]["hash_scope"] == "canonical_codebook_after_decision_record_mle"
    assert linked["store_sha256"] == original["store_sha256"]
    assert linked["decisions"] == original["decisions"]

    # A legal user edit creates a new current codebook without changing the
    # canonical DecisionStore link used by conversion.
    cb["codes"]["GZBD"]["01"]["user_semantic"] = "人工界线语义"
    cb_path.write_text(json.dumps(cb, ensure_ascii=False), encoding="utf-8")
    assert load_store(tmp_path, key).require("GZBD", 0).semantic == "整合接触"
    cb["decision_store"]["sha256"] = "0" * 64
    cb_path.write_text(json.dumps(cb, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="Codebook DecisionStore mismatch"):
        load_store(tmp_path, key)


def test_present_store_requires_codebook_before_conversion(tmp_path):
    key = "missing_codebook"
    register_sheet(replace(get_sheet("kurgan"), key=key, root=tmp_path))
    _write_store(tmp_path, key, [_record()])
    (tmp_path / f"codebook_{key}.json").unlink()
    with pytest.raises(FileNotFoundError, match="Codebook required when DecisionStore exists"):
        load_store(tmp_path, key)
    from geosciml4china import pipeline
    with pytest.raises(FileNotFoundError, match="Codebook required when DecisionStore exists"):
        pipeline.convert(key)
    assert not (tmp_path / "output").exists(), "stylegen/build ran before the entry gate"


def test_codebook_decision_projection_validates_gzeeb_code_fallback(tmp_path):
    from geosciml4china.calibrate.codebook import semantic_from_decision
    key = "projection_contract"
    register_sheet(replace(get_sheet("kurgan"), key=key, root=tmp_path))
    unknown = _record(domain="GZEEB", semantic="", candidates=())
    _write_store(tmp_path, key, [unknown])
    cb = json.loads((tmp_path / f"codebook_{key}.json").read_text(encoding="utf-8"))
    cb["codes"]["GZEEB"]["01"].update(
        semantic="逆断层", source="MLE精化", segs=1,
        mle_mixed=False, mle_tie=False, user_semantic="")
    # A newly introduced code fallback cannot silently reuse an old projection.
    with pytest.raises(ValueError, match="code fallback missing idx=0"):
        semantic_from_decision(cb, unknown)
    from geosciml4china.calibrate.codebook import _project_record_product
    product = cb["decision_products"]["GZEEB"]["0"]
    product.clear()
    product.update(_project_record_product(unknown, cb["codes"]))
    assert semantic_from_decision(cb, unknown) == "逆断层"
    assert unknown.semantic == "" and unknown.status == "unresolved"
    product["semantic"] = "正断层"
    with pytest.raises(ValueError, match="semantic mismatch GZEEB idx=0"):
        semantic_from_decision(cb, unknown)


def test_gzbbga_codebook_user_edit_respects_feature_human_ruling(tmp_path):
    from geosciml4china.calibrate.codebook import semantic_from_decision
    key = "projection_user_edit"
    register_sheet(replace(get_sheet("kurgan"), key=key, root=tmp_path))
    ordinary = replace(
        _record(domain="GZBBGA", semantic="面理产状", candidates=("面理产状",)),
        native_code="202007", calibrated_code="202007", source="self_support").with_hash()
    _write_store(tmp_path, key, [ordinary])
    cb = json.loads((tmp_path / f"codebook_{key}.json").read_text(encoding="utf-8"))
    cb["codes"]["GZBBGA"]["202007"]["user_semantic"] = "片理产状"
    assert semantic_from_decision(cb, ordinary) == "片理产状"
    human = replace(ordinary, source="human_ruling").with_hash()
    cb["decision_products"]["GZBBGA"]["0"].update(
        semantic=human.product_semantic, source=human.source,
        decision_hash=human.decision_hash)
    assert semantic_from_decision(cb, human) == "面理产状"


def test_codebook_contains_hash_linked_decision_products(tmp_path):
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
        {"idx": i, "GZBD原码": "01", "GZBD_eff": "01", "标定语义": "整合接触",
         "原标定语义": "整合接触", "状态": "标定通过",
         "证据": "(单实线两侧单元规则:两侧均为地层)",
         "graphic_domain": "contact", "graphic_status": "ambiguous",
         "graphic_visual_status": "ambiguous", "graphic_visual_family": "单实线",
         "graphic_candidates": "整合接触|第四系界线|水体边界"}
        for i in (0, 1)
    ]).to_csv(tmp_path / "_gzbd_semantic_interpretation.csv", index=False)
    pd.DataFrame([
        {"idx": i, "left_codes": '["C1x"]', "right_codes": '["D1a"]'}
        for i in (0, 1)
    ]).to_csv(tmp_path / "_boundary_sides.csv", index=False)
    pd.DataFrame([{"idx": 0, "GZEEB": "01", "gzeeb_eff": "01",
                   "structural_type": "断层泛称"}]).to_csv(
        tmp_path / f"_gzeeb_calibration_{key}.csv", index=False)
    pd.DataFrame([{"idx": 0, "GZBBGA": "202001", "sem_type": "地层产状",
                   "verdict": "通过"}]).to_csv(
        tmp_path / "_attitude_calibration.csv", index=False)
    build_decision_store(key)
    from geosciml4china.calibrate.codebook import build_codebook
    cb = build_codebook(key)
    assert set(cb["decision_products"]) == {"GZBD", "GZEEB", "GZBBGA"}
    assert len(cb["decision_products"]["GZBD"]) == 2
    assert cb["conversion_contract"]["codebook_required_when_decision_store_present"]
    store = load_store(tmp_path, key)
    for family, entries in cb["decision_products"].items():
        for feature_id, entry in entries.items():
            record = store.require(family, int(feature_id))
            assert entry["decision_hash"] == record.decision_hash
            assert entry["semantic"] == record.product_semantic


def test_build_missing_contact_record_never_falls_back_to_codebook(monkeypatch, tmp_path):
    from geosciml4china.convert import codebook as convert_cb
    key = "missing_build"
    register_sheet(replace(get_sheet("kurgan"), key=key, root=tmp_path))
    _write_store(tmp_path, key, [])
    monkeypatch.setattr(build.config, "SHEET_ROOT", tmp_path)
    monkeypatch.setattr(build.config, "SHEET_KEY", key)
    monkeypatch.setattr(convert_cb, "load", lambda: None)
    monkeypatch.setattr(convert_cb, "sem_with_graphic",
                        lambda *args, **kwargs: pytest.fail("forbidden semantic refit"))
    frame = gpd.GeoDataFrame([{
        "_src_id": 0, "GZBD": "01", "GZBD_eff": "01",
        "sem_label": "整合接触", "verdict": "通过", "status": "normal",
        "younger_side": "left", "geometry": LineString([(0, 0), (1, 0)]),
    }], geometry="geometry", crs="EPSG:4326")
    monkeypatch.setattr(build.sources, "read_theme", lambda name: frame)
    monkeypatch.setattr(build.ids, "contact_ids", lambda gdf: {0: "c.01.1"})
    monkeypatch.setattr(build.mapping, "sheet_mapping_exists", lambda: False)
    with pytest.raises(ValueError, match="DecisionRecord missing GZBD idx=0"):
        build.assemble_contacts()


def test_single_solid_activity_is_unresolved_and_excluded_from_mle(tmp_path):
    key = "activity_gate"
    register_sheet(replace(get_sheet("kurgan"), key=key, root=tmp_path))
    (tmp_path / f"codebook_{key}.json").write_text(json.dumps({
        "codebook": "geosciml4china/codebook/v1", "sheet": key,
        "codes": {"GZEEB": {"01": {
            "semantic": "活动断层", "source": "MLE精化", "user_semantic": ""}}},
    }, ensure_ascii=False), encoding="utf-8")
    pd.DataFrame([{
        "idx": 0, "fault_id": "F001", "GZEEB": "01", "gzeeb_eff": "01",
        "structural_type": "断层泛称", "own_structural_type": "断层泛称",
        "evidence_semantic": "", "evidence_status": "unresolved",
        "evidence_votes": "活动断层=3", "activity": "未评",
        "activity_linestyle_gate": True,
        "graphic_domain": "fault", "graphic_status": "ambiguous",
        "graphic_visual_status": "ambiguous", "graphic_visual_family": "单实线",
        "checks": "Q-地层边界重合；单实线不提供活动断层线形支持",
    }]).to_csv(tmp_path / f"_gzeeb_calibration_{key}.csv", index=False)
    payload = build_decision_store(key)
    record = records_by_domain(payload, "GZEEB")[0]
    assert record.semantic == "" and record.status == "unresolved"
    assert record.review_required
    assert "activity_linetype_required" in record.conflict_refs
    assert record.evidence_votes == (("活动断层", 3.0),)
    codes = {"GZEEB": {"01": {"semantic": "活动断层", "source": "MLE精化"}}}
    from geosciml4china.calibrate.codebook import _fit_gzeeb_from_decisions
    _fit_gzeeb_from_decisions(codes, tmp_path, key)
    assert codes["GZEEB"]["01"]["semantic"] == ""
    assert codes["GZEEB"]["01"]["source"] == "MLE未决"
    assert codes["GZEEB"]["01"]["excluded_unresolved"] == 1


def test_consumers_have_no_direct_product_semantic_side_channel(tmp_path):
    from geosciml4china.calibrate.codebook import load_codebook
    key = "no_side_channel"
    register_sheet(replace(get_sheet("kurgan"), key=key, root=tmp_path))
    _write_store(tmp_path, key, [_record()])
    store = load_store(tmp_path, key)
    with pytest.raises(ValueError, match="Codebook required"):
        store.semantic("GZBD", 0)
    cb = load_codebook(tmp_path, key)
    assert store.semantic("GZBD", 0, cb=cb) == "整合接触"
    source_root = Path(__file__).resolve().parents[1] / "src/geosciml4china"
    for relative in ("convert/build.py", "convert/decisions.py", "render/mirror.py"):
        text = (source_root / relative).read_text(encoding="utf-8")
        assert ".product_semantic" not in text, relative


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
                                 "native_code": "01",
                                 "native_semantic": "复合断层（逆-右行）",
                                 "counterevidence_semantic": "左型走滑断层（钩894/895）",
                                 "conflict_type": "fault_name_vs_strike_slip_hook",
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
    confirmed = next(r for r in payload["records"]
                     if r["relation"] == "confirmed_cartographic_contradiction")
    assert confirmed["native_code"] == "01"
    assert confirmed["native_semantic"] == "复合断层（逆-右行）"
    assert confirmed["codebook_semantic"] == "左型走滑断层（钩894/895）"
    assert confirmed["conflict_type"] == "fault_name_vs_strike_slip_hook"
    assert confirmed["decision_hash"] == resolved.decision_hash
