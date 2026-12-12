# -*- coding: utf-8 -*-
"""A28 product-semantic consistency gate tests."""
import json

from geosciml4china.convert.emit.features import emit_contact
from geosciml4china.convert.lite.views import contact_view
from geosciml4china.convert.model import ContactRec
from geosciml4china.convert.verify import contact_semantic_issues
from lxml import etree


def _write_view(tmp_path, rec, mutate=None):
    view = contact_view(rec)
    if mutate:
        mutate(view)
    feature = {"type": "Feature", "properties": view, "geometry": rec.geometry}
    (tmp_path / "contact_view.geojson").write_text(json.dumps({
        "type": "FeatureCollection", "features": [feature],
    }, ensure_ascii=False), encoding="utf-8")


def _doc(rec):
    root = etree.Element("root")
    root.append(emit_contact(rec))
    return root


def _rec(semantic="角度不整合", contact_type="angular_unconformable_contact"):
    return ContactRec(
        src_id=0, code="04", sem_label=semantic, verdict="标定通过",
        younger_side="left", decided=True, contacttype_term=contact_type,
        calibration_sem_label="整合接触",
        geometry={"type": "LineString", "coordinates": [[0, 0], [1, 0]]},
        ord=1,
    )


def test_product_semantic_gate_accepts_resolved_label_and_provenance(tmp_path):
    rec = _rec()
    _write_view(tmp_path, rec)
    issues = contact_semantic_issues(_doc(rec), tmp_path)
    assert issues == {"name_symbolizer": [], "structural_type": [], "gml_lite": []}


def test_product_semantic_gate_accepts_unresolved_native_code_display_fallback(tmp_path):
    rec = _rec(semantic="")
    rec.decided = False
    rec.contacttype_term = None
    rec.pending_ref = "unresolved_decision_record"
    _write_view(tmp_path, rec)
    issues = contact_semantic_issues(_doc(rec), tmp_path)
    assert issues == {"name_symbolizer": [], "structural_type": [], "gml_lite": []}
    view = contact_view(rec)
    assert view["name"] == rec.code
    assert view["contactType"] == "unknown"


def test_product_semantic_gate_rejects_stale_structural_label(tmp_path):
    rec = _rec(semantic="整合接触")
    rec.calibration_sem_label = "段级旧标签"  # 标记本次解析确实改变了语义
    _write_view(tmp_path, rec)
    issues = contact_semantic_issues(_doc(rec), tmp_path)
    assert len(issues["structural_type"]) == 1
    assert issues["structural_type"][0][1] == "整合接触"
    assert issues["gml_lite"] == []  # 旧 GML/Lite 彼此一致，但产品类型仍矛盾


def test_product_semantic_gate_allows_adjudicated_description_variant(tmp_path):
    rec = _rec(semantic="冰雪区界线（先验建议→81）",
               contact_type="disconformable_contact")
    rec.calibration_sem_label = rec.sem_label  # 无本次解析覆盖，属裁定-描述差异
    _write_view(tmp_path, rec)
    issues = contact_semantic_issues(_doc(rec), tmp_path)
    assert issues == {"name_symbolizer": [], "structural_type": [], "gml_lite": []}


def test_product_semantic_gate_ignores_broad_labels_but_checks_symbolizer(tmp_path):
    rec = _rec(semantic="第四系界线", contact_type="depositional_contact")
    _write_view(tmp_path, rec, lambda view: view.update(genericSymbolizer="旧标签"))
    issues = contact_semantic_issues(_doc(rec), tmp_path)
    assert issues["structural_type"] == []
    assert issues["gml_lite"] == []
    assert len(issues["name_symbolizer"]) == 1
