"""Native water-body boundary recognition and product-domain tests."""
import geopandas as gpd
from shapely.geometry import LineString

from geosciml4china.calibrate.gzbd import water_body_kind
from geosciml4china.calibrate.visual_semantics import (
    classify_line_sublines, integrate_visual_semantics)
from types import SimpleNamespace


def test_water_body_kind_uses_name_and_hydc_without_glacier_confusion():
    assert water_body_kind({"NAME": "哈巴河"}) == "河流"
    assert water_body_kind({"NAME": "什巴尔库勒湖"}) == "湖泊"
    assert water_body_kind({"NAME": "", "HYDC": "水体"}) == "水体"
    assert water_body_kind({"NAME": "某水库"}) == "水库"
    assert water_body_kind({"NAME": "某冰川", "GB": "73020"}) == ""


def test_single_solid_water_boundary_requires_adjacent_entity_evidence():
    subline = SimpleNamespace(
        unit_kinds={}, payload_geometry=lambda: [
            ("segment", (0.0, 0.0, 1.0, 0.0))])
    visual = classify_line_sublines([subline], domain="contact")
    assert visual.status == "ambiguous" and "水体边界" in visual.candidates
    rejected = integrate_visual_semantics(
        visual, self_support_semantic="水体边界")
    assert rejected.semantic == ""
    assert rejected.relation == "missing_required_side_entities"
    assert rejected.review_required

    decision = integrate_visual_semantics(
        visual, self_support_semantic="水体边界", side_entities_confirmed=True)
    assert decision.semantic == "水体边界"
    assert decision.source == "self_support"
    assert decision.review_required is False


def test_native_00_water_boundary_is_not_emitted_as_contact(monkeypatch, tmp_path):
    from geosciml4china.convert import build
    frame = gpd.GeoDataFrame([{
        "_src_id": 0, "GZBD": "00", "GZBD_eff": "00",
        "sem_label": "水体边界", "verdict": "标定通过", "status": "normal",
        "younger_side": None, "geometry": LineString([(0, 0), (1, 0)]),
    }], geometry="geometry", crs="EPSG:4326")
    monkeypatch.setattr(build.config, "SHEET_ROOT", tmp_path)
    monkeypatch.setattr(build.config, "SHEET_KEY", "water")
    monkeypatch.setattr(build.sources, "read_theme", lambda name: frame)
    monkeypatch.setattr(build.ids, "contact_ids", lambda gdf: {0: "00.1"})
    monkeypatch.setattr(build.mapping, "gzbd_row", lambda code: {
        "status": "pending", "term": None})
    from geosciml4china.calibrate.decisions import DecisionRecord
    record = DecisionRecord(
        domain="GZBD", feature_id=0, native_code="00", calibrated_code="00",
        visual_family="单实线", candidates=("水体边界", "整合接触"),
        self_support_semantic="水体边界", semantic="水体边界",
        status="resolved", source="self_support", relation="self_support_context",
        review_required=False).with_hash()
    from geosciml4china.convert import codebook as codebook_loader
    from geosciml4china.calibrate.codebook import _project_record_product
    codes = {"GZBD": {"00": {
        "semantic": "", "source": "MLE未决", "user_semantic": ""}}}
    product = _project_record_product(record, codes)
    monkeypatch.setattr(codebook_loader, "load", lambda: {
        "codes": codes,
        "decision_products": {"GZBD": {"0": product}},
    })
    from geosciml4china.convert import decisions as decision_loader
    monkeypatch.setattr(decision_loader, "load_store",
                        lambda *args: type("Store", (), {"get": lambda self, d, i: record,
                         "require": lambda self, d, i: record})())
    build._NONGEOLOGIC_CONTACTS.clear()
    assert build.assemble_contacts() == []
    assert build._NONGEOLOGIC_CONTACTS == [0]
