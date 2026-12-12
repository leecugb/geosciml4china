# -*- coding: utf-8 -*-
"""Synthetic attitude build regressions; no external sheet is required."""
import geopandas as gpd
import pandas as pd
import pytest
from geosciml4china.convert import build
from geosciml4china.convert.emit import features
from geosciml4china.convert.model import AttitudeRec
from shapely.geometry import Point


def test_attitude_interval_dip_roundtrip_to_gml():
    rec = AttitudeRec(src_id=1, gzbbga="X", sem_type="地层产状",
                      azimuth=30.0, dip=2.0, dip_hi=3.0,
                      foliation_term="bedding_fabric",
                      geometry=Point(0, 0).__geo_interface__)
    el = features.emit_foliation(rec)
    ns = {"swe": "http://www.opengis.net/swe/2.0",
          "gsmlb": "http://www.opengis.net/gsml/4.1/GeoSciML-Basic"}
    dip_el = el.find(".//gsmlb:dip/gsmlb:GSML_QuantityRange", ns)
    assert float(dip_el.find("gsmlb:lowerValue", ns).text) == 2.0
    assert float(dip_el.find("gsmlb:upperValue", ns).text) == 3.0
    assert [float(x) for x in dip_el.find("swe:value", ns).text.split()] == [2.0, 3.0]


def _frame(rows):
    values = []
    for i, row in enumerate(rows):
        values.append({
            "_src_id": i, "GZBBGA": "202001", "GZBBAC": 30.0,
            "GZBBAD": 40.0, "sem_type": "地层产状", "host_code": "",
            "status": "normal", "geometry": Point(i, 0), **row,
        })
    return gpd.GeoDataFrame(values, geometry="geometry", crs="EPSG:4326")


def _assemble(monkeypatch, tmp_path, frame, codebook=None):
    monkeypatch.setattr(build.config, "SHEET_ROOT", tmp_path)
    monkeypatch.setattr(build.config, "SHEET_KEY", "synthetic")
    monkeypatch.setattr(build.sources, "read_theme", lambda name: frame)
    monkeypatch.setattr(build.unit_mod, "raw_to_norm_map", lambda: {})
    monkeypatch.setattr(
        build.ids, "foliation_ids",
        lambda gdf, raw: {int(r["_src_id"]): {"ord": i + 1}
                          for i, (_, r) in enumerate(gdf.iterrows())})
    from geosciml4china.convert import codebook as cb
    monkeypatch.setattr(cb, "load", lambda: codebook)
    return build.assemble_attitudes({})


def test_nan_and_malformed_dip_direction_are_registered_not_emitted(
        monkeypatch, tmp_path):
    frame = _frame([{"GZBBAC": float("nan")}, {"GZBBAC": "bad"}])
    result = _assemble(monkeypatch, tmp_path, frame)
    assert result == []
    register = pd.read_csv(tmp_path / "_attitude_no_measurement_synthetic.csv")
    assert set(register["reason"]) == {"blank", "malformed"}
    assert register["emitted"].eq(0).all()


@pytest.mark.parametrize("bad_dip", ["abc", "30-"])
def test_malformed_dip_is_missing_not_a_build_crash(
        monkeypatch, tmp_path, bad_dip):
    result = _assemble(monkeypatch, tmp_path, _frame([{"GZBBAD": bad_dip}]))
    assert len(result) == 1 and result[0].dip is None
    register = pd.read_csv(tmp_path / "_attitude_no_measurement_synthetic.csv")
    assert register.iloc[0]["reason"] == "malformed_dip"
    assert register.iloc[0]["emitted"] == 1


def test_reversed_interval_is_not_silently_reordered(monkeypatch, tmp_path):
    result = _assemble(monkeypatch, tmp_path, _frame([{"GZBBAD": "30-2"}]))
    assert result[0].dip == 30.0 and result[0].dip_hi is None
    register = pd.read_csv(tmp_path / "_attitude_no_measurement_synthetic.csv")
    assert "倒置" in register.iloc[0]["reason"]


def test_float_code_is_normalized_before_codebook_lookup(monkeypatch, tmp_path):
    cb = {"codes": {"GZBBGA": {"202001": {
        "semantic": "地层产状", "source": "code_prior", "user_semantic": ""}}}}
    result = _assemble(monkeypatch, tmp_path, _frame([{"GZBBGA": 202001.0}]), cb)
    assert result[0].gzbbga == "202001"
    assert result[0].sem_type == "地层产状"
    assert result[0].foliation_term == "bedding_fabric"


def test_numeric_zero_azimuth_and_dip_are_valid_measurements(monkeypatch, tmp_path):
    result = _assemble(monkeypatch, tmp_path,
                       _frame([{"GZBBAC": 0, "GZBBAD": 0}]))
    assert len(result) == 1
    assert result[0].azimuth == 0.0
    assert result[0].dip == 0.0


def test_interval_upper_bound_is_enforced(monkeypatch, tmp_path):
    result = _assemble(monkeypatch, tmp_path, _frame([{"GZBBAD": "20-95"}]))
    assert result[0].dip is None and result[0].dip_hi is None
    register = pd.read_csv(tmp_path / "_attitude_no_measurement_synthetic.csv")
    assert register.iloc[0]["reason"] == "dip_out_of_range_[0,90]"


def test_lite_view_preserves_interval_dip():
    from geosciml4china.convert.lite.views import site_observation_view
    rec = AttitudeRec(src_id=1, gzbbga="X", sem_type="地层产状",
                      azimuth=30.0, dip=2.0, dip_hi=3.0,
                      foliation_term="bedding_fabric")
    view = site_observation_view(rec, None, None)
    assert view["observedValue"] == "2–3"
    assert "2–3" in view["label"]


def test_feature_adjudication_outranks_code_level_user_edit(
        monkeypatch, tmp_path):
    frame = _frame([{
        "sem_type": "片麻理产状", "host_code": "Pt1K",
        "verdict": "裁定（Pt1 时代规则）",
    }])
    cb = {"codes": {"GZBBGA": {"202001": {
        "semantic": "地层产状", "source": "code_prior",
        "user_semantic": "地层产状"}}}}
    result = _assemble(monkeypatch, tmp_path, frame, cb)
    assert result[0].sem_type == "片麻理产状"
    assert result[0].foliation_term == "gneissic_layering"


def test_unmapped_resolved_semantic_does_not_reuse_original_code_type(
        monkeypatch, tmp_path):
    cb = {"codes": {"GZBBGA": {"202001": {
        "semantic": "地层产状", "source": "code_prior",
        "user_semantic": "未登记产状语义"}}}}
    result = _assemble(monkeypatch, tmp_path, _frame([{}]), cb)
    assert result[0].sem_type == "未登记产状语义"
    assert result[0].foliation_term is None
    el = features.emit_foliation(result[0])
    ns = {"gsmlb": "http://www.opengis.net/gsml/4.1/GeoSciML-Basic"}
    node = el.find(".//gsmlb:foliationType", ns)
    assert node.get("{http://www.w3.org/1999/xlink}href") == build.config.NIL_URI
    assert "pending (P-GNEISS)" in node.get("{http://www.w3.org/1999/xlink}title")


def test_graphic_user_tension_reaches_gml_note(monkeypatch, tmp_path):
    frame = _frame([{"sem_type": "片理产状"}])
    cb = {"codes": {"GZBBGA": {"202001": {
        "semantic": "地层产状", "source": "code_prior",
        "user_semantic": "片理产状"}}}}
    pd.DataFrame([{
        "idx": 0, "GZBBGA": "202001", "graphic_domain": "attitude",
        "graphic_status": "resolved", "graphic_semantic": "地层产状",
        "graphic_source": "subgraph_geometry", "graphic_ref": "Subgraph.lib:1245",
        "graphic_fingerprint": "a" * 64,
        "graphic_detail": "图形库 Subgraph.lib:1245→地层产状 × 用户裁定 片理产状",
    }]).to_csv(tmp_path / "_attitude_calibration.csv", index=False,
               encoding="utf-8-sig")
    result = _assemble(monkeypatch, tmp_path, frame, cb)
    assert result[0].sem_type == "片理产状"
    assert "图形库证据" in result[0].note
    assert "张力" in result[0].note


def test_confirmed_spatial_error_is_not_emitted(monkeypatch, tmp_path):
    frame = _frame([{"status": "excluded"}, {}])
    result = _assemble(monkeypatch, tmp_path, frame)
    assert [r.src_id for r in result] == [1]


def test_missing_dip_data_defect_retains_point_with_unknown_value(monkeypatch, tmp_path):
    result = _assemble(monkeypatch, tmp_path, _frame([{"GZBBAD": ""}]))
    assert len(result) == 1 and result[0].dip is None
    assert result[0].azimuth == 30.0


def test_fold_hinge_emits_lineation_with_trend_plunge_and_native_rotation():
    from geosciml4china.convert.lite.views import site_observation_view
    rec = AttitudeRec(
        src_id=334, gzbbga="", sem_type="褶皱枢纽产状",
        azimuth=229.6808319091797, dip=30.0,
        structure_kind="lineation", visual_family="fold_hinge_arc_arrow",
        visual_status="resolved", visual_semantic="褶皱枢纽产状",
        graphic_ref="Subgraph.lib:1273", graphic_fingerprint="a9bfb0166289")
    el = features.emit_lineation(rec)
    ns = {"gsmlb": "http://www.opengis.net/gsml/4.1/GeoSciML-Basic",
          "gsmle": "http://www.opengis.net/gsml/4.1/GeoSciML-Extension",
          "xlink": "http://www.w3.org/1999/xlink"}
    assert el.tag == "{http://www.opengis.net/gsml/4.1/GeoSciML-Extension}Lineation"
    assert "lineation/" in rec.uri and rec.gml_id.startswith("lin.")
    type_el = el.find("gsmle:lineationType", ns)
    assert type_el.get("{http://www.w3.org/1999/xlink}href") == build.config.NIL_URI
    trend = el.find(".//gsmlb:trend/gsmlb:GSML_QuantityRange/gsmlb:lowerValue", ns)
    plunge = el.find(".//gsmlb:plunge/gsmlb:GSML_QuantityRange/gsmlb:lowerValue", ns)
    assert float(trend.text) == pytest.approx(229.6808319091797)
    assert float(plunge.text) == 30.0
    view = site_observation_view(rec, None, None)
    assert view["observedProperty"] == "linear orientation"
    assert view["structure_kind"] == "lineation"
    assert view["trend"] == pytest.approx(229.6808319091797)
    assert view["symbolRotation"] == 220
    assert view["sem_type"] == "褶皱枢纽产状"
    from geosciml4china.render.adapters import adapt_site_observations
    adapted, _ = adapt_site_observations([{
        "id": rec.uri, "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [0.0, 0.0]},
        "properties": view,
    }])
    assert adapted.iloc[0]["dip_az"] == pytest.approx(rec.azimuth)
    assert adapted.iloc[0]["sem_type"] == "褶皱枢纽产状"
