# -*- coding: utf-8 -*-
"""Calibration-sidecar integrity and product-side graphic authority tests."""
import geopandas as gpd
import pandas as pd
import pytest
from geosciml4china.convert import build
from shapely.geometry import LineString, Point


def _line_frame(key_col="GZBBGA"):
    return gpd.GeoDataFrame([
        {"_src_id": 0, key_col: "202001", "geometry": Point(0, 0)},
        {"_src_id": 1, key_col: "202001", "geometry": Point(1, 0)},
    ], geometry="geometry", crs="EPSG:4326")


def _csv(path, rows, graphic=True, domain="contact"):
    values = []
    for row in rows:
        value = dict(row)
        if graphic:
            value.setdefault("graphic_status", "resolved")
            value.setdefault("graphic_semantic", "面理产状")
            value.setdefault("graphic_ref", "Subgraph.lib:1255")
            value.setdefault("graphic_fingerprint", "a" * 64)
            value.setdefault("graphic_domain", domain)
            value.setdefault("graphic_source", "linestyle_library_registry")
            value.setdefault("graphic_guard", "sha256")
        values.append(value)
    pd.DataFrame(values).to_csv(path, index=False, encoding="utf-8-sig")


def test_sidecar_key_mismatch_fails_loudly(tmp_path):
    path = tmp_path / "evidence.csv"
    _csv(path, [{"idx": 0, "GZBBGA": "202005"}])
    with pytest.raises(RuntimeError, match="连接完整性闸"):
        build._graphic_sidecar(path, _line_frame(), "GZBBGA")


def test_preintegration_sidecar_is_an_explicit_degradation(tmp_path, capsys):
    path = tmp_path / "evidence.csv"
    pd.DataFrame([{"idx": 0, "GZBBGA": "202001"}]).to_csv(path, index=False)
    assert build._graphic_sidecar(path, _line_frame(), "GZBBGA") == {}
    assert "pre-integration" in capsys.readouterr().out


def test_sidecar_asymmetric_coverage_is_explicit_intersection(tmp_path, capsys):
    path = tmp_path / "evidence.csv"
    _csv(path, [{"idx": 0, "GZBBGA": "202001"},
                {"idx": 99, "GZBBGA": "202001"}])
    evidence = build._graphic_sidecar(path, _line_frame(), "GZBBGA")
    assert set(evidence) == {0}
    assert "覆盖不对称" in capsys.readouterr().out


def _configure_build(monkeypatch, tmp_path, codebook):
    monkeypatch.setattr(build.config, "SHEET_ROOT", tmp_path)
    monkeypatch.setattr(build.config, "SHEET_KEY", "sidecar")
    monkeypatch.setattr(build.config, "CALIBRATION_CSV", None)
    from geosciml4china.convert import codebook as cb
    monkeypatch.setattr(cb, "load", lambda: codebook)


def _bind_decision_record(monkeypatch, record_getter, codebook=None):
    """Inject a store only together with its hash-linked codebook projection."""
    import copy
    from geosciml4china.convert import codebook as cb
    from geosciml4china.calibrate.codebook import _project_record_product
    from geosciml4china.convert import decisions as decision_loader

    def load_codebook():
        record = record_getter()
        value = copy.deepcopy(codebook or {"codes": {}})
        value.setdefault("decision_products", {}).setdefault(
            record.domain, {})[str(record.feature_id)] = \
            _project_record_product(record, value.get("codes"))
        return value

    class Store:
        def get(self, domain, idx):
            record = record_getter()
            return record if record.domain == domain and record.feature_id == idx else None

        def require(self, domain, idx):
            record = self.get(domain, idx)
            if record is None:
                raise ValueError(f"DecisionRecord missing {domain} idx={idx}")
            return record

    monkeypatch.setattr(cb, "load", load_codebook)
    monkeypatch.setattr(decision_loader, "load_store", lambda *args: Store())


@pytest.mark.parametrize("sheet_mapping", [False, True])
def test_contact_graphic_evidence_reaches_contacttype(
        monkeypatch, tmp_path, sheet_mapping):
    frame = gpd.GeoDataFrame([{
        "_src_id": 0, "GZBD": "01", "GZBD_eff": "01",
        "sem_label": "整合接触", "verdict": "通过", "status": "normal",
        "younger_side": None, "geometry": LineString([(0, 0), (1, 0)]),
    }], geometry="geometry", crs="EPSG:4326")
    cb = {"codes": {"GZBD": {"01": {
        "semantic": "整合接触", "source": "code_prior", "user_semantic": ""}}}}
    _configure_build(monkeypatch, tmp_path, cb)
    _csv(tmp_path / "_gzbd_semantic_interpretation.csv", [
        {"idx": 0, "GZBD原码": "01", "graphic_semantic": "角度不整合"}
    ])
    monkeypatch.setattr(build.sources, "read_theme", lambda name: frame)
    monkeypatch.setattr(build.ids, "contact_ids", lambda gdf: {0: "c.01.1"})
    monkeypatch.setattr(build.mapping, "sheet_mapping_exists", lambda: sheet_mapping)
    monkeypatch.setattr(build.mapping, "gzbd_row", lambda code: {
        "status": "decided", "term": "conformable_contact",
        "obs": "outcrop_observation"})
    result = build.assemble_contacts()
    assert len(result) == 1
    assert result[0].contacttype_term == "angular_unconformable_contact"
    assert result[0].sem_label == "角度不整合"
    assert result[0].calibration_sem_label == "整合接触"
    from geosciml4china.convert.lite.views import contact_view
    view = contact_view(result[0])
    assert view["name"] == view["genericSymbolizer"] == "角度不整合"
    assert view["contactType"] == "angular unconformable contact"
    assert "标定原标签：整合接触" in view["description"]
    assert "图形库证据" in result[0].note


@pytest.mark.parametrize("sheet_mapping", [False, True])
def test_contact_prior_human_is_validation_not_visual_override(
        monkeypatch, tmp_path, sheet_mapping):
    frame = gpd.GeoDataFrame([{
        "_src_id": 0, "GZBD": "01", "GZBD_eff": "04",
        "sem_label": "角度不整合", "verdict": "用户裁定改码", "status": "normal",
        "younger_side": "left", "geometry": LineString([(0, 0), (1, 0)]),
    }], geometry="geometry", crs="EPSG:4326")
    cb = {"codes": {"GZBD": {"04": {
        "semantic": "角度不整合", "source": "code_prior", "user_semantic": ""}}}}
    _configure_build(monkeypatch, tmp_path, cb)
    _csv(tmp_path / "_gzbd_semantic_interpretation.csv", [
        {"idx": 0, "GZBD原码": "01", "graphic_semantic": "侵入接触",
         "graphic_visual_family": "单实线"}
    ])
    monkeypatch.setattr(build.sources, "read_theme", lambda name: frame)
    monkeypatch.setattr(build.ids, "contact_ids", lambda gdf: {0: "c.04.1"})
    monkeypatch.setattr(build.mapping, "sheet_mapping_exists", lambda: sheet_mapping)
    monkeypatch.setattr(build.mapping, "gzbd_row", lambda code: {
        "status": "decided", "term": "angular_unconformable_contact",
        "obs": "outcrop_observation"})
    result = build.assemble_contacts()[0]
    assert result.sem_label == "侵入接触"
    assert result.contacttype_term == "igneous_intrusive_contact"
    assert result.calibration_sem_label == "角度不整合"
    assert "图形库证据" in result.note  # 早先人工与视觉张力保留，不覆盖图形


@pytest.mark.parametrize("sheet_mapping", [False, True])
def test_prior_human_code_label_is_self_support_for_visual_semantics(
        monkeypatch, tmp_path, sheet_mapping):
    """图形主判；早先04→01记录仅作自支持，不改视觉角度不整合。"""
    frame = gpd.GeoDataFrame([{
        "_src_id": 0, "GZBD": "04", "GZBD_eff": "01",
        "sem_label": "实测地质界线", "verdict": "用户裁定改码", "status": "normal",
        "younger_side": "left", "geometry": LineString([(0, 0), (1, 0)]),
    }], geometry="geometry", crs="EPSG:4326")
    cb = {"codes": {"GZBD": {"01": {
        "semantic": "整合接触", "source": "code_prior", "user_semantic": ""}}}}
    _configure_build(monkeypatch, tmp_path, cb)
    _csv(tmp_path / "_gzbd_semantic_interpretation.csv", [
        {"idx": 0, "GZBD原码": "04", "graphic_semantic": "角度不整合",
         "graphic_visual_family": "实线+侧点串"}
    ])
    monkeypatch.setattr(build.sources, "read_theme", lambda name: frame)
    monkeypatch.setattr(build.ids, "contact_ids", lambda gdf: {0: "c.01.1"})
    monkeypatch.setattr(build.mapping, "sheet_mapping_exists", lambda: sheet_mapping)
    monkeypatch.setattr(build.mapping, "gzbd_row", lambda code: {
        "status": "decided", "term": "conformable_contact",
        "obs": "outcrop_observation"})
    result = build.assemble_contacts()[0]
    assert result.sem_label == "角度不整合"
    assert result.contacttype_term == "angular_unconformable_contact"
    assert result.calibration_sem_label == "实测地质界线"


def test_contact_unmapped_graphic_semantic_does_not_keep_stale_type(
        monkeypatch, tmp_path):
    frame = gpd.GeoDataFrame([{
        "_src_id": 0, "GZBD": "01", "GZBD_eff": "01",
        "sem_label": "整合接触", "verdict": "通过", "status": "normal",
        "younger_side": None, "geometry": LineString([(0, 0), (1, 0)]),
    }], geometry="geometry", crs="EPSG:4326")
    cb = {"codes": {"GZBD": {"01": {
        "semantic": "整合接触", "source": "code_prior", "user_semantic": ""}}}}
    _configure_build(monkeypatch, tmp_path, cb)
    _csv(tmp_path / "_gzbd_semantic_interpretation.csv", [
        {"idx": 0, "GZBD原码": "01", "graphic_semantic": "未登记语义"}
    ])
    monkeypatch.setattr(build.sources, "read_theme", lambda name: frame)
    monkeypatch.setattr(build.ids, "contact_ids", lambda gdf: {0: "c.01.1"})
    monkeypatch.setattr(build.mapping, "sheet_mapping_exists", lambda: False)
    monkeypatch.setattr(build.mapping, "gzbd_row", lambda code: {
        "status": "decided", "term": "conformable_contact",
        "obs": "outcrop_observation"})
    monkeypatch.setattr(build.mapping, "contacttype_by_semantics", lambda sem: None)
    result = build.assemble_contacts()[0]
    assert result.sem_label == "未登记语义"
    assert not result.decided
    assert result.contacttype_term is None
    assert result.pending_ref == "unmapped_semantic"
    from geosciml4china.convert.lite.views import contact_view
    view = contact_view(result)
    assert view["genericSymbolizer"] == "未登记语义"
    assert view["contactType"] == "unknown"


def test_decision_record_preserves_unchanged_decided_descriptive_variant(
        monkeypatch, tmp_path):
    """冰雪覆盖段描述不清空原生码已决定的接触类型。"""
    semantic = "冰雪区界线（先验建议→81）"
    frame = gpd.GeoDataFrame([{
        "_src_id": 0, "GZBD": "01", "GZBD_eff": "01",
        "sem_label": semantic, "verdict": "分歧未裁定", "status": "normal",
        "younger_side": None, "geometry": LineString([(0, 0), (1, 0)]),
    }], geometry="geometry", crs="EPSG:4326")
    _configure_build(monkeypatch, tmp_path, None)
    monkeypatch.setattr(build.sources, "read_theme", lambda name: frame)
    monkeypatch.setattr(build.ids, "contact_ids", lambda gdf: {0: "01.1"})
    monkeypatch.setattr(build.mapping, "sheet_mapping_exists", lambda: False)
    monkeypatch.setattr(build.mapping, "gzbd_row", lambda code: {
        "status": "decided", "term": "conformable_contact",
        "obs": "outcrop_observation"})
    from geosciml4china.calibrate.decisions import DecisionRecord
    record = DecisionRecord(domain="GZBD", feature_id=0, native_code="01",
                            calibrated_code="01", semantic=semantic,
                            status="resolved").with_hash()
    _bind_decision_record(monkeypatch, lambda: record)
    result = build.assemble_contacts()[0]
    assert result.sem_label == semantic
    assert result.decided
    assert result.contacttype_term == "conformable_contact"


def test_ice_description_uses_frozen_codebook_without_visual_counterevidence(
        monkeypatch, tmp_path):
    semantic = "冰雪区界线（先验建议→81）"
    frame = gpd.GeoDataFrame([{
        "_src_id": 0, "GZBD": "01", "GZBD_eff": "01",
        "sem_label": semantic, "verdict": "分歧未裁定", "status": "normal",
        "younger_side": None, "geometry": LineString([(0, 0), (1, 0)]),
    }], geometry="geometry", crs="EPSG:4326")
    cb = {"codes": {"GZBD": {"01": {
        "semantic": "整合接触", "source": "MLE精化", "user_semantic": ""}}}}
    _configure_build(monkeypatch, tmp_path, cb)
    monkeypatch.setattr(build.sources, "read_theme", lambda name: frame)
    monkeypatch.setattr(build.ids, "contact_ids", lambda gdf: {0: "01.1"})
    monkeypatch.setattr(build.mapping, "sheet_mapping_exists", lambda: False)
    monkeypatch.setattr(build.mapping, "gzbd_row", lambda code: {
        "status": "pending", "term": None})
    from geosciml4china.calibrate.decisions import DecisionRecord
    record = DecisionRecord(domain="GZBD", feature_id=0, native_code="01",
                            calibrated_code="01", semantic=semantic,
                            status="resolved", source="self_support",
                            relation="self_support_context",
                            review_required=False).with_hash()
    _bind_decision_record(monkeypatch, lambda: record, cb)
    result = build.assemble_contacts()[0]
    assert result.sem_label == semantic
    assert result.contacttype_term == "conformable_contact"
    assert "无段级视觉反证" in result.note
    from dataclasses import replace
    record = replace(record, candidates=("冰雪区界线", "整合接触")).with_hash()
    # 候选与码级多数类均不得把冰雪段伪造成 Contact；段级决策保留但不发射。
    assert build.assemble_contacts() == []


def test_blank_l1_label_cannot_veto_frozen_unresolved_codebook_projection(
        monkeypatch, tmp_path):
    frame = gpd.GeoDataFrame([{
        "_src_id": 99, "GZBD": "11", "GZBD_eff": "11",
        "sem_label": float("nan"), "verdict": "分歧未裁定", "status": "normal",
        "younger_side": None, "geometry": LineString([(0, 0), (1, 0)]),
    }], geometry="geometry", crs="EPSG:4326")
    cb = {"codes": {"GZBD": {"11": {
        "semantic": "侵入接触", "source": "MLE精化", "user_semantic": ""}}}}
    _configure_build(monkeypatch, tmp_path, cb)
    monkeypatch.setattr(build.sources, "read_theme", lambda name: frame)
    monkeypatch.setattr(build.ids, "contact_ids", lambda gdf: {99: "11.1"})
    monkeypatch.setattr(build.mapping, "sheet_mapping_exists", lambda: False)
    monkeypatch.setattr(build.mapping, "gzbd_row", lambda code: {
        "status": "decided", "term": "igneous_intrusive_contact",
        "obs": "outcrop_observation"})
    from geosciml4china.calibrate.decisions import DecisionRecord
    record = DecisionRecord(
        domain="GZBD", feature_id=99, native_code="11", calibrated_code="11",
        semantic="", status="unresolved", source="unresolved",
        relation="unresolved", review_required=True,
        evidence_refs=("synthetic#99",)).with_hash()
    _bind_decision_record(monkeypatch, lambda: record, cb)
    result = build.assemble_contacts()
    assert len(result) == 1
    assert not result[0].decided
    assert result[0].sem_label == ""
    assert result[0].contacttype_term is None
    from geosciml4china.convert.lite.views import contact_view
    view = contact_view(result[0])
    assert view["contactType"] == "unknown"
    assert view["name"] == view["genericSymbolizer"] == "11"


def test_native_fault_code_unresolved_segment_is_not_dropped(monkeypatch, tmp_path):
    frame = gpd.GeoDataFrame([{
        "_src_id": 453, "GZBD": "10", "GZBD_eff": "10",
        "sem_label": "断层接触存疑（重合不足）", "verdict": "分歧未裁定",
        "status": "normal", "younger_side": None,
        "geometry": LineString([(0, 0), (1, 0)]),
    }], geometry="geometry", crs="EPSG:4326")
    _configure_build(monkeypatch, tmp_path, None)
    monkeypatch.setattr(build.sources, "read_theme", lambda name: frame)
    monkeypatch.setattr(build.ids, "contact_ids", lambda gdf: {453: "10.1"})
    monkeypatch.setattr(build.mapping, "sheet_mapping_exists", lambda: False)
    monkeypatch.setattr(build.mapping, "gzbd_row", lambda code: {
        "status": "skip_fault", "term": None})
    from geosciml4china.calibrate.decisions import DecisionRecord
    record = DecisionRecord(
        domain="GZBD", feature_id=453, native_code="10", calibrated_code="10",
        visual_family="单实线", candidates=("整合接触", "侵入接触"),
        semantic="", status="unresolved", source="unresolved",
        relation="ambiguous_candidates", review_required=True).with_hash()
    _bind_decision_record(monkeypatch, lambda: record)
    result = build.assemble_contacts()
    assert len(result) == 1
    assert not result[0].decided
    assert result[0].contacttype_term is None
    assert result[0].sem_label == "未解析（候选证据不足）"
    from dataclasses import replace
    record = replace(record, semantic="断层接触（断裂界线）", status="resolved").with_hash()
    assert build.assemble_contacts() == []


def test_native_fault_code_preserves_earned_intrusive_contact(monkeypatch, tmp_path):
    frame = gpd.GeoDataFrame([{
        "_src_id": 12, "GZBD": "10", "GZBD_eff": "10",
        "sem_label": "断层接触存疑（重合不足）", "verdict": "分歧未裁定",
        "status": "normal", "younger_side": None,
        "geometry": LineString([(0, 0), (1, 0)]),
    }], geometry="geometry", crs="EPSG:4326")
    _configure_build(monkeypatch, tmp_path, None)
    monkeypatch.setattr(build.sources, "read_theme", lambda name: frame)
    monkeypatch.setattr(build.ids, "contact_ids", lambda gdf: {12: "10.1"})
    monkeypatch.setattr(build.mapping, "sheet_mapping_exists", lambda: False)
    monkeypatch.setattr(build.mapping, "gzbd_row", lambda code: {
        "status": "skip_fault", "term": None})
    from geosciml4china.calibrate.decisions import DecisionRecord
    record = DecisionRecord(
        domain="GZBD", feature_id=12, native_code="10", calibrated_code="10",
        visual_family="单实线", candidates=("整合接触", "侵入接触"),
        semantic="侵入接触", status="resolved", source="human_ruling",
        relation="human_ruling", review_required=False).with_hash()
    _bind_decision_record(monkeypatch, lambda: record)
    result = build.assemble_contacts()
    assert len(result) == 1
    assert result[0].decided and result[0].sem_label == "侵入接触"
    assert result[0].contacttype_term == "igneous_intrusive_contact"


def test_nongeologic_native_code_does_not_erase_earned_dashed_semantic(
        monkeypatch, tmp_path):
    frame = gpd.GeoDataFrame([{
        "_src_id": 803, "GZBD": "14", "GZBD_eff": "14",
        "sem_label": "nan", "verdict": "未覆盖", "status": "normal",
        "younger_side": None, "geometry": LineString([(0, 0), (1, 0)]),
    }], geometry="geometry", crs="EPSG:4326")
    _configure_build(monkeypatch, tmp_path, None)
    monkeypatch.setattr(build.sources, "read_theme", lambda name: frame)
    monkeypatch.setattr(build.ids, "contact_ids", lambda gdf: {803: "14.1"})
    monkeypatch.setattr(build.mapping, "sheet_mapping_exists", lambda: False)
    monkeypatch.setattr(build.mapping, "gzbd_row", lambda code: {
        "status": "skip_nongeologic", "term": None})
    from geosciml4china.calibrate.decisions import DecisionRecord
    record = DecisionRecord(
        domain="GZBD", feature_id=803, native_code="14", calibrated_code="14",
        visual_family="纯虚线", candidates=("推测界线",), semantic="推测界线",
        status="resolved", source="visual_semantics", relation="validated").with_hash()
    _bind_decision_record(monkeypatch, lambda: record)
    result = build.assemble_contacts()
    assert len(result) == 1
    assert result[0].sem_label == "推测界线"
    assert result[0].contacttype_term == "contact"
    from dataclasses import replace
    record = replace(record, semantic="冰雪区界线", status="resolved").with_hash()
    assert build.assemble_contacts() == []


def test_decision_record_changed_unmapped_semantic_still_becomes_pending(
        monkeypatch, tmp_path):
    frame = gpd.GeoDataFrame([{
        "_src_id": 0, "GZBD": "01", "GZBD_eff": "01",
        "sem_label": "整合接触", "verdict": "通过", "status": "normal",
        "younger_side": None, "geometry": LineString([(0, 0), (1, 0)]),
    }], geometry="geometry", crs="EPSG:4326")
    _configure_build(monkeypatch, tmp_path, None)
    monkeypatch.setattr(build.sources, "read_theme", lambda name: frame)
    monkeypatch.setattr(build.ids, "contact_ids", lambda gdf: {0: "01.1"})
    monkeypatch.setattr(build.mapping, "sheet_mapping_exists", lambda: False)
    monkeypatch.setattr(build.mapping, "gzbd_row", lambda code: {
        "status": "decided", "term": "conformable_contact",
        "obs": "outcrop_observation"})
    from geosciml4china.calibrate.decisions import DecisionRecord
    record = DecisionRecord(domain="GZBD", feature_id=0, native_code="01",
                            calibrated_code="01", semantic="未登记的新语义",
                            status="resolved").with_hash()
    _bind_decision_record(monkeypatch, lambda: record)
    result = build.assemble_contacts()[0]
    assert not result.decided
    assert result.contacttype_term is None
    assert result.pending_ref == "unresolved_decision_record"


@pytest.mark.parametrize("sheet_mapping", [False, True])
def test_fault_graphic_evidence_drives_faulttype_and_structure(
        monkeypatch, tmp_path, sheet_mapping):
    frame = gpd.GeoDataFrame([{
        "_src_id": 0, "GZEEB": "01", "gzeeb_eff": "01",
        "structural_type": "断层泛称", "evidence_class": "实测",
        "activity": "未评", "GZECE": 0.0, "fault_id": "F1",
        "FEATUREID": "native-1", "geometry": LineString([(0, 0), (1, 0)]),
    }], geometry="geometry", crs="EPSG:4326")
    cb = {"codes": {"GZEEB": {"01": {
        "semantic": "断层泛称", "source": "code_prior", "user_semantic": ""}}}}
    _configure_build(monkeypatch, tmp_path, cb)
    _csv(tmp_path / "_gzeeb_calibration_sidecar.csv", [
        {"idx": 0, "GZEEB": "01", "graphic_semantic": "逆断层",
         "graphic_ref": "LINESTY.lib:38|2"}
    ], domain="fault")
    monkeypatch.setattr(
        build.sources, "read_theme",
        lambda name, optional=False: frame if name == "faults" else gpd.GeoDataFrame())
    monkeypatch.setattr(build.sources, "read_aux_assoc", lambda: {})
    monkeypatch.setattr(build.sources, "read_aux_pairs", lambda: ({}, {}))
    monkeypatch.setattr(build.sources, "read_aux_triplets", lambda: {})
    monkeypatch.setattr(build.sources, "read_fault_conflict_entities", lambda: set())
    monkeypatch.setattr(build.ids, "fault_seg_ordinals", lambda gdf: {0: ("F1", 1)})
    monkeypatch.setattr(build.ids, "measure_point_ids", lambda *args: {})
    monkeypatch.setattr(build.mapping, "sheet_mapping_exists", lambda: sheet_mapping)
    monkeypatch.setattr(build.mapping, "gzeeb_row", lambda code: {
        "status": "decided", "term": "fault", "obs": "outcrop_observation"})
    result = build.assemble_faults()
    assert len(result) == 1
    assert result[0].faulttype_term == "reverse_fault"
    assert result[0].structural_type == "逆断层"
    assert "图形库证据" in result[0].attitude_note


def test_mirror_c6_fault_visual_leads_while_registry_remains_validation(
        monkeypatch, tmp_path):
    from collections import Counter
    from geosciml4china.render import mirror

    contacts = pd.DataFrame([{
        "_src_id": 0, "GZBD": "01", "GZBD_eff": "01",
        "sem_label": "整合接触",
    }])
    faults = pd.DataFrame([{
        "_src_id": 0, "gzeeb_eff": "01", "structural_type": "断层泛称",
    }])
    cb = {"codes": {
        "GZBD": {"01": {"semantic": "整合接触", "source": "code_prior",
                        "user_semantic": ""}},
        "GZEEB": {"01": {"semantic": "断层泛称", "source": "registry",
                         "user_semantic": ""}},
    }}
    _configure_build(monkeypatch, tmp_path, cb)
    monkeypatch.setattr(build.mapping, "sheet_mapping_exists", lambda: True)
    _csv(tmp_path / "_gzbd_semantic_interpretation.csv", [
        {"idx": 0, "GZBD": "01", "graphic_semantic": "角度不整合"}
    ])
    _csv(tmp_path / "_gzeeb_calibration_sidecar.csv", [
        {"idx": 0, "GZEEB": "01", "graphic_semantic": "逆断层"}
    ], domain="fault")
    dist_s, dist_c, n_s, n_c = mirror._expected_product_semantics(
        contacts, faults, tmp_path)
    assert dist_c == Counter({"角度不整合": 1})
    assert dist_s == Counter({"逆断层": 1})
    assert (n_s, n_c) == (1, 1)  # 两类图形—注册表核验注记均保留


def test_mirror_c6_shares_feature_human_contact_semantics(
        monkeypatch, tmp_path):
    from collections import Counter
    from geosciml4china.render import mirror
    contacts = pd.DataFrame([{
        "_src_id": 0, "GZBD": "04", "GZBD_eff": "01",
        "sem_label": "实测地质界线", "verdict": "用户裁定改码",
    }])
    cb = {"codes": {"GZBD": {"01": {
        "semantic": "整合接触", "source": "code_prior", "user_semantic": ""}}}}
    _configure_build(monkeypatch, tmp_path, cb)
    monkeypatch.setattr(build.mapping, "sheet_mapping_exists", lambda: True)
    _csv(tmp_path / "_gzbd_semantic_interpretation.csv", [
        {"idx": 0, "GZBD原码": "04", "graphic_semantic": "角度不整合"}
    ])
    _, dist_c, _, n_c = mirror._expected_product_semantics(
        contacts, pd.DataFrame(), tmp_path)
    assert dist_c == Counter({"角度不整合": 1})
    assert n_c == 1


def test_unresolved_visual_candidates_have_consistent_pending_label(
        monkeypatch, tmp_path):
    from collections import Counter
    from geosciml4china.render import mirror
    frame = gpd.GeoDataFrame([{
        "_src_id": 0, "GZBD": "01", "GZBD_eff": "01",
        "sem_label": "实测地质界线", "verdict": "通过", "status": "normal",
        "younger_side": "left", "geometry": LineString([(0, 0), (1, 0)]),
    }], geometry="geometry", crs="EPSG:4326")
    cb = {"codes": {"GZBD": {"01": {
        "semantic": "整合接触", "source": "code_prior", "user_semantic": ""}}}}
    _configure_build(monkeypatch, tmp_path, cb)
    _csv(tmp_path / "_gzbd_semantic_interpretation.csv", [
        {"idx": 0, "GZBD原码": "01", "graphic_status": "ambiguous",
         "graphic_semantic": "", "graphic_visual_status": "ambiguous",
         "graphic_visual_family": "短线-点组合线",
         "graphic_candidates": "角度不整合"}
    ])
    monkeypatch.setattr(build.sources, "read_theme", lambda name: frame)
    monkeypatch.setattr(build.ids, "contact_ids", lambda gdf: {0: "c.01.1"})
    monkeypatch.setattr(build.mapping, "sheet_mapping_exists", lambda: False)
    monkeypatch.setattr(build.mapping, "gzbd_row", lambda code: {
        "status": "decided", "term": "conformable_contact",
        "obs": "outcrop_observation"})
    result = build.assemble_contacts()[0]
    assert result.sem_label == "未解析（候选证据不足）"
    assert not result.decided and result.contacttype_term is None
    from geosciml4china.convert.lite.views import contact_view
    view = contact_view(result)
    assert view["name"] == view["genericSymbolizer"] == "未解析（候选证据不足）"
    assert view["contactType"] == "unknown"
    _, expected, _, _ = mirror._expected_product_semantics(
        frame, pd.DataFrame(), tmp_path)
    assert expected == Counter({"未解析（候选证据不足）": 1})


def test_fault_contact_boundary_is_not_duplicated_as_contact(
        monkeypatch, tmp_path):
    frame = gpd.GeoDataFrame([{
        "_src_id": 0, "GZBD": "04", "GZBD_eff": "10",
        "sem_label": "断层接触（断裂界线）", "verdict": "标定通过",
        "status": "normal", "younger_side": None,
        "geometry": LineString([(0, 0), (1, 0)]),
    }], geometry="geometry", crs="EPSG:4326")
    _configure_build(monkeypatch, tmp_path, None)
    monkeypatch.setattr(build.sources, "read_theme", lambda name: frame)
    monkeypatch.setattr(build.mapping, "gzbd_row", lambda code: {
        "status": "skip_fault", "term": None})
    assert build.assemble_contacts() == []
