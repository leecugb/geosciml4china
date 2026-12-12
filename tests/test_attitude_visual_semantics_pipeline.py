"""Attitude visual semantics propagate through evidence, codebook and Lite."""
from __future__ import annotations

from pymapgis import testing
from pymapgis.slib import SubgraphLib

from geosciml4china.calibrate.codebook import _project_record_product, semantic_from_decision
from geosciml4china.calibrate.decisions import DecisionRecord
from geosciml4china.calibrate.graphics import GraphicConfig, GraphicSemanticResolver
from geosciml4china.convert.lite.views import site_observation_view
from geosciml4china.convert.model import AttitudeRec


def test_attitude_resolver_exposes_visual_family_status_and_eligibility():
    resolver = GraphicSemanticResolver(
        subgraph=SubgraphLib(str(testing.slib_path() / "Subgraph.lib")),
        config=GraphicConfig(visual_semantics=True))
    wavy = resolver.attitude(1251, point_type=1)
    assert wavy.visual_family == "wavy_strike_dip"
    assert wavy.visual_status == "resolved"
    assert wavy.visual_semantic == "片麻理产状"
    assert wavy.eligibility == "eligible"
    double = resolver.attitude(1249, point_type=1)
    assert double.visual_family == "double_strike_dip"
    assert double.visual_status == "resolved"
    assert double.visual_semantic == "片理产状"
    assert double.eligibility == "eligible"
    hinge = resolver.attitude(1273, point_type=1)
    assert hinge.visual_family == "fold_hinge_arc_arrow"
    assert hinge.visual_status == "resolved"
    assert hinge.visual_semantic == "褶皱枢纽产状"
    assert hinge.eligibility == "eligible"


def test_attitude_codebook_and_lite_keep_visual_metadata():
    record = DecisionRecord(
        domain="GZBBGA", feature_id=81, native_code="202007", calibrated_code="202007",
        visual_family="wavy_strike_dip", graphic_semantic="片麻理产状",
        semantic="片麻理产状", status="resolved", source="visual_semantics",
        relation="visual_first_validated", review_required=False,
        evidence_refs=("Subgraph.lib:1251@530d919e7892",),
    ).with_hash()
    product = _project_record_product(record, {})
    assert product["visual_family"] == "wavy_strike_dip"
    assert product["graphic_semantic"] == "片麻理产状"
    assert product["semantic"] == "片麻理产状"
    attitude = AttitudeRec(
        src_id=81, gzbbga="202007", sem_type="片麻理产状", azimuth=165.0, dip=65.0,
        visual_family="wavy_strike_dip", visual_status="resolved",
        visual_semantic="片麻理产状", graphic_ref="Subgraph.lib:1251",
        graphic_fingerprint="530d919e78923bfe", graphic_eligibility="eligible")
    view = site_observation_view(attitude, "测试单元", "https://example/unit")
    assert view["sem_type"] == "片麻理产状"
    assert view["visual_family"] == "wavy_strike_dip"
    assert view["visual_status"] == "resolved"
    assert view["visual_semantic"] == "片麻理产状"
    assert view["graphic_ref"] == "Subgraph.lib:1251"
    assert view["graphic_fingerprint"] == "530d919e78923bfe"
    assert view["graphic_eligibility"] == "eligible"


def test_attitude_review_prior_remains_candidate_not_product():
    """An unregistered subgraph cannot acquire a product type from its host."""
    record = DecisionRecord(
        domain="GZBBGA", feature_id=334, native_code="", calibrated_code="",
        visual_family="complex", graphic_semantic="",
        self_support_semantic="片理产状", semantic="片理产状",
        status="review", source="code_prior", relation="prior_fallback",
        review_required=True,
        evidence_refs=("_attitude_calibration.csv#334", "Subgraph.lib:1273@a9bfb0166289"),
    ).with_hash()
    assert record.product_semantic == ""
    product = _project_record_product(record, {})
    assert product["semantic"] == ""
    assert product["product_basis"] == "unresolved"
    assert product["specific_semantic"] == ""
    assert product["segment_semantic"] == "片理产状"  # audit candidate retained
    codebook = {"codes": {}, "decision_products": {"GZBBGA": {"334": product}}}
    assert semantic_from_decision(codebook, record) == ""
