"""Deterministic evidence entailment for temporal direction and side symbols."""
from __future__ import annotations

import geopandas as gpd
import matplotlib
matplotlib.use("Agg", force=True)
from matplotlib import pyplot as plt
from shapely.geometry import LineString, box

from geosciml4china.temporal import (
    IntervalOrder, age_span_from_code, compare_interval_sets, strict_younger_side)
from geosciml4china.render.pdf_writer import (
    _unit_age_rank, _younger_side, render_fault_layer, render_line_layer)


def _context(left_code: str, right_code: str):
    frame = gpd.GeoDataFrame([
        {"QDUECC": left_code, "geometry": box(-1, 0.2, 11, 5)},
        {"QDUECC": right_code, "geometry": box(-1, -5, 11, -0.2)},
    ], geometry="geometry", crs="EPSG:4326")
    frame["_age"] = frame["QDUECC"].map(_unit_age_rank)
    return frame


def test_parent_child_and_cross_era_intervals_have_no_direction():
    assert age_span_from_code("→γC") == (600.0, 603.0)
    assert age_span_from_code("→C↓2→qj↑2") == (602.0, 602.0)
    assert compare_interval_sets(
        [age_span_from_code("γC")], [age_span_from_code("C2")]) == \
        IntervalOrder.OVERLAP_OR_CONTAINMENT
    assert compare_interval_sets(
        [age_span_from_code("γC-P")], [age_span_from_code("C2")]) == \
        IntervalOrder.OVERLAP_OR_CONTAINMENT
    assert strict_younger_side(
        [{"code": "γC", "name": "石炭纪花岗岩"}],
        [{"code": "C2qj2", "name": "祁家沟组第二段"}]) == ""


def test_strictly_disjoint_intervals_keep_their_direction():
    assert compare_interval_sets(
        [age_span_from_code("N1")], [age_span_from_code("C2")]) == \
        IntervalOrder.LEFT_YOUNGER
    assert compare_interval_sets(
        [age_span_from_code("C2")], [age_span_from_code("C1")]) == \
        IntervalOrder.LEFT_YOUNGER
    assert compare_interval_sets([None], [age_span_from_code("C1")]) == \
        IntervalOrder.UNKNOWN


def test_render_probes_never_default_to_left_or_compare_medians():
    coords = [(0.0, 0.0), (10.0, 0.0)]
    assert _younger_side(coords, _context("C", "C2"), probe_dist=1.0) == ""
    assert _younger_side(coords, _context("C2", "C2"), probe_dist=1.0) == ""
    assert _younger_side(coords, _context("N1", "C2"), probe_dist=1.0) == "left"
    assert _younger_side([(0.0, 0.0)], _context("N1", "C2"), probe_dist=1.0) == ""


def test_unconformity_without_direction_has_no_secondary_symbol():
    mapping = {"line_layers": {"LDZOFBA002.WL": {
        "role": "boundary", "type_field": "sem_label",
        "line_styles": {"角度不整合": {
            "rgb": [40, 40, 40], "width": 0.3, "style": "solid"}},
    }}}
    frame = gpd.GeoDataFrame([{
        "sem_label": "角度不整合", "contactType": "angular_unconformable_contact",
        "younger_side": None, "contact_id": "c.1", "status": "normal",
        "geometry": LineString([(0.0, 0.0), (10.0, 0.0)]),
    }], geometry="geometry", crs="EPSG:4326")
    fig, ax = plt.subplots()
    evidence = {}
    try:
        render_line_layer(ax, frame, mapping, "LDZOFBA002.WL",
                          context_polygons=_context("C", "C2"),
                          render_evidence=evidence)
        assert len(ax.lines) == 1  # Main solid line only.
        record = evidence["unconformities"][0]
        assert record["younger_side"] == ""
        assert record["secondary_artists"] == 0
        assert record["render_status"] == "unresolved_direction"
    finally:
        plt.close(fig)


def test_a28_rejects_resolved_prior_suggestion_products():
    from types import SimpleNamespace
    from geosciml4china.convert.verify import resolved_suggestion_issues

    store = SimpleNamespace(payload={"decisions": [
        {"domain": "GZBD", "feature_id": 1, "status": "resolved",
         "semantic": "不整合接触（先验建议→04/24）"},
        {"domain": "GZBD", "feature_id": 2, "status": "unresolved",
         "semantic": "", "self_support_semantic": "角度不整合（先验建议→04）"},
        {"domain": "GZBD", "feature_id": 3, "status": "resolved",
         "semantic": "侵入接触"},
    ]})
    assert resolved_suggestion_issues(store) == ["GZBD:1"]
    assert resolved_suggestion_issues(None) == []

def test_fault_side_decoration_requires_explicit_side_not_age_or_default():
    styles = {"semantic_types": {"逆断层": {
        "line": {"rgb": [40, 40, 40], "width": 0.4, "style": "solid"},
        "decoration": {"type": "reverse_fault_teeth"},
    }}}
    frame = gpd.GeoDataFrame([{
        "GZEEB": "", "structural_type": "逆断层", "fault_id": "F1",
        "geometry": LineString([(0.0, 0.0), (10.0, 0.0)]),
    }], geometry="geometry", crs="EPSG:4326")
    fig, ax = plt.subplots()
    evidence = {}
    try:
        render_fault_layer(ax, frame, styles, context_polygons=_context("N1", "C2"),
                           draw_dip_labels=False, render_evidence=evidence)
        assert len(ax.lines) == 1
        assert evidence["fault_decorations"][0]["render_status"] == \
            "suppressed_unresolved_side"
    finally:
        plt.close(fig)


def test_gzbd_review_candidate_has_empty_product_projection():
    from geosciml4china.calibrate.decisions import DecisionRecord
    from geosciml4china.convert.verify import review_product_issues

    record = DecisionRecord(
        domain="GZBD", feature_id=9, native_code="11", calibrated_code="11",
        semantic="侵入接触", status="review", source="code_prior",
        relation="prior_candidate_selection", review_required=True)
    assert record.product_semantic == ""
    cb = {"decision_products": {"GZBD": {
        "9": {"status": "review", "semantic": "侵入接触"},
        "10": {"status": "review", "semantic": ""},
        "11": {"status": "resolved", "semantic": "侵入接触"},
    }}}
    assert review_product_issues(cb) == ["GZBD:9"]
    assert review_product_issues(None) == []
    from dataclasses import replace
    from geosciml4china.convert.verify import explicit_contact_pending
    assert explicit_contact_pending(record)
    assert not explicit_contact_pending(replace(record, status="resolved"))
    assert not explicit_contact_pending(None)
