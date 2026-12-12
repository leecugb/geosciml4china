"""Fault dip annotations may be true ranges, not only point values."""
from __future__ import annotations

import json

import pytest

from geosciml4china.convert.emit.features import emit_sds
from geosciml4china.convert.lite.views import fault_measure_point_view
from geosciml4china.convert.model import FaultAuxPlane, FaultRec
from geosciml4china.render.aux_logic import pair_dip_annotations
from geosciml4china.render.fault_measure import load_measure_points
from geosciml4china.semantics.dip import parse_fault_dip_annotation


def test_native_reversed_range_is_normalized_without_losing_raw_text():
    measurement = parse_fault_dip_annotation("40～35")
    assert measurement is not None
    assert measurement.raw == "40～35"
    assert (measurement.lower, measurement.upper) == (35.0, 40.0)
    assert measurement.kind == "range" and measurement.is_range
    assert measurement.normalized == "35–40"


@pytest.mark.parametrize("text, expected", [
    ("40", (40.0, None)), ("40°", (40.0, None)),
    ("35.5–40.5", (35.5, 40.5)), ("４０～３５", (35.0, 40.0)),
    (0, (0.0, None)),
])
def test_single_and_range_spellings(text, expected):
    measurement = parse_fault_dip_annotation(text)
    assert measurement is not None
    assert (measurement.lower, measurement.upper) == expected


@pytest.mark.parametrize("text", ["", "abc", "30-", "-5", "20-95", "nan"])
def test_invalid_or_out_of_domain_values_remain_unresolved(text):
    assert parse_fault_dip_annotation(text) is None


def test_pairing_preserves_range_and_gzece_matches_interval_not_midpoint():
    rows = [
        {"aux_idx": 982, "x": 0.010, "y": 0.0, "dip": 35.0, "dip_hi": 40.0,
         "dip_raw": "40～35", "dip_kind": "range"},
        {"aux_idx": 999, "x": 0.001, "y": 0.0, "dip": 60.0,
         "dip_raw": "60", "dip_kind": "single"},
    ]
    result = pair_dip_annotations(
        rows, {605: (0.0, 0.0, 57)}, 100000.0, 100000.0,
        gzece_of_seg={57: 38.0}, max_pair_m=2000.0)
    paired = [row for row in result if row["aux_idx"] == 982][0]
    assert paired["paired_b"] == 605  # interval 35–40 contains GZECE=38
    assert (paired["dip"], paired["dip_hi"]) == (35.0, 40.0)
    assert paired["dip_raw"] == "40～35" and paired["dip_kind"] == "range"


def _range_plane():
    return FaultAuxPlane(azimuth=167.0, dip=35.0, dip_hi=40.0,
                         dip_raw="40～35", dip_kind="range", aux_idx=605,
                         mode="倾向-倾角产状点（无运动指示）")


def test_fault_plane_range_emits_quantity_range_and_lite_range_label():
    plane = _range_plane()
    fault = FaultRec(feature_id="F073.57", fault_id="F073", fault_name="F073",
                     gzeeb_eff="01", structural_type="断层泛称",
                     evidence_class="test", planes=[plane])
    element = emit_sds(fault)
    ns = {"swe": "http://www.opengis.net/swe/2.0",
          "gsmlb": "http://www.opengis.net/gsml/4.1/GeoSciML-Basic"}
    dip = element.find(".//gsmlb:GSML_PlanarOrientation/gsmlb:dip/gsmlb:GSML_QuantityRange", ns)
    assert dip is not None
    assert float(dip.find("gsmlb:lowerValue", ns).text) == 35.0
    assert float(dip.find("gsmlb:upperValue", ns).text) == 40.0
    assert [float(x) for x in dip.find("swe:value", ns).text.split()] == [35.0, 40.0]
    view = fault_measure_point_view(plane, "fault/F073.57", "F073")
    assert view["observedValue"] == "35–40"
    assert view["label"] == "167°∠35–40°"


def test_gml_overlay_retains_true_upper_bound(tmp_path):
    from lxml import etree
    from geosciml4china.render.gml_overlay import read_gml_overlays
    plane = _range_plane()
    fault = FaultRec(feature_id="F073.57", fault_id="F073", fault_name="F073",
                     gzeeb_eff="01", structural_type="断层泛称",
                     evidence_class="test", planes=[plane])
    path = tmp_path / "range.gml"
    collection = etree.Element("Collection")
    collection.append(emit_sds(fault))
    path.write_bytes(etree.tostring(collection, xml_declaration=True,
                                    encoding="UTF-8"))
    entries = read_gml_overlays(path)
    assert len(entries) == 1
    assert entries[0].dip == 35.0 and entries[0].dip_hi == 40.0


def test_pair_loader_retains_range_metadata_and_range_conflict(monkeypatch, tmp_path):
    from geosciml4china.convert import config, sources
    path = tmp_path / "pairs.csv"
    path.write_text(
        "num_idx,dip,dip_hi,dip_raw,dip_kind,idx1894\n"
        "982,35,40,40～35,range,605\n"
        "983,60,,60,single,605\n"
        "984,35,40,40～35,range,606\n", encoding="utf-8-sig")
    monkeypatch.setattr(config, "AUX_PAIRS_CSV", path)
    pairs, conflicts = sources.read_aux_pairs()
    assert conflicts[605] == [(982, 35.0, 40.0), (983, 60.0, None)]
    assert pairs[606]["dip"] == 35.0 and pairs[606]["dip_hi"] == 40.0
    assert pairs[606]["dip_raw"] == "40～35" and pairs[606]["dip_kind"] == "range"


def test_semantic_renderer_loads_range_label_instead_of_dropping_dip(tmp_path):
    feature = {
        "type": "Feature", "geometry": {"type": "Point", "coordinates": [87.5, 37.5]},
        "properties": {"observedValue": "35–40", "symbolRotation": 167,
                       "description": "倾向-倾角产状点（无运动指示）",
                       "featureOfInterest_uri": "fault/F073.57"},
    }
    (tmp_path / "fault_attitude_point_view.geojson").write_text(json.dumps({
        "type": "FeatureCollection", "features": [feature]}), encoding="utf-8")
    points = load_measure_points(tmp_path)
    assert len(points) == 1
    assert points[0]["dip"] == 35.0
    assert points[0]["dip_label"] == "35–40"
    assert points[0]["dip_kind"] == "range"
