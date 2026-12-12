# -*- coding: utf-8 -*-
"""GZBBGA 先验拟合单元测试（2026-10-07 用户裁定：GZBBGA 纳入先验拟合标定）。

CI 契约：合成 DataFrame 测纯函数 _fit_candidate/_fit_code_semantics——
注册表优先、宿主签名投票、主导阈值、样本下限、族级张力比较。
"""
import pandas as pd
import pytest

from geosciml4china.calibrate.attitudes import (_fit_candidate,
                                                _fit_code_semantics,
                                                _pending_attitude_proposal,
                                                _FAMILY_OF)


def _df(codes_hosts):
    rows = [dict(GZBBGA=c, host_layer=hl, host_era=he, host_code=hc)
            for c, hl, he, hc in codes_hosts]
    return pd.DataFrame(rows)


def test_registry_priority():
    df = _df([("202001", "sediment", "Mz-Cz", "N1k")] * 20
             + [("202007", "intrusive", "Mz-Cz", "ηγT2")] * 10)
    sem = _fit_code_semantics(df)
    assert sem["202001"] == ("地层产状", "registry")
    assert sem["202007"] == ("面理产状", "registry")


def test_fitted_undocumented_intrusive_majority():
    # 未注册码 999999：侵入岩宿主主导 → 拟合面理产状
    df = _df([("999999", "intrusive", "Mz-Cz", "ηγT2")] * 12
             + [("999999", "sediment", "Mz-Cz", "N1k")] * 3)
    sem = _fit_code_semantics(df)
    assert sem["999999"] == ("面理产状", "fitted")


def test_fitted_pt1_metamorphic_gneissic():
    df = _df([("888888", "metamorphic", "Pc", "Pt1K.")] * 9
             + [("888888", "sediment", "Pz", "D2t")] * 1)
    assert _fit_code_semantics(df)["888888"] == ("片麻理产状", "fitted")


def test_pt2_metamorphic_stays_schistosity():
    # 长城系（Pt2）变质宿主 → 片理产状（非 Pt1，不得误拟合为片麻理；
    # 2026-10-07 修复：ChSt./ChA. 案）
    df = _df([("888888", "metamorphic", "Pc", "ChSt.")] * 9
             + [("888888", "metamorphic", "Pc", "ChA.")] * 3)
    assert _fit_code_semantics(df)["888888"] == ("片理产状", "fitted")


def test_below_min_segments_pending():
    df = _df([("777777", "intrusive", "Mz-Cz", "ηγT2")] * 3)  # < FIT_MIN_SEGS
    assert _fit_code_semantics(df)["777777"] == ("777777", "pending")


def test_no_dominance_pending():
    # 无主导：侵入 6 / 沉积 6 → 50% < 60%
    df = _df([("666666", "intrusive", "Mz-Cz", "ηγT2")] * 6
             + [("666666", "sediment", "Mz-Cz", "N1k")] * 6)
    assert _fit_code_semantics(df)["666666"] == ("666666", "pending")


def test_family_comparison_bedding_subtypes_consistent():
    # 202004 倒转层理（层理族）在沉积宿主拟合出地层产状（层理族）——族级
    # 比较应视为一致（不报张力）
    df = _df([("202004", "sediment", "Mz-Cz", "N1k")] * 10)
    fitted = _fit_candidate(df)
    assert fitted == "地层产状"
    assert _FAMILY_OF[fitted] == _FAMILY_OF["倒转层理"] == "层理"


def test_pending_attitude_proposal_is_not_explicit_adjudication():
    pending = {
        "verdict": "标定（拟合提案待裁定）", "graphic_status": "unresolved",
        "semantic_source": "host_fit",
    }
    assert _pending_attitude_proposal(pending)
    assert not _pending_attitude_proposal({**pending, "graphic_status": "resolved"})
    assert not _pending_attitude_proposal({
        "verdict": "裁定（Pt1 时代规则）", "graphic_status": "unresolved",
        "semantic_source": "host_rule",
    })


def test_unresolved_attitude_prior_confidence_is_unassessed():
    from geosciml4china.calibrate.attitudes import _pending_attitude_confidence
    row = {
        "verdict": "标定（拟合提案待裁定）", "graphic_status": "unresolved",
        "semantic_source": "host_fit", "graphic_ref": "Subgraph.lib:1273",
    }
    confidence = _pending_attitude_confidence(row)
    assert confidence is not None
    assert confidence.band == "unassessed"
    assert not confidence.adjudicated
    assert confidence.counterexample_open
    assert _pending_attitude_confidence({**row, "graphic_status": "resolved"}) is None


def test_tension_detected_cross_family():
    # 注册码义（片理）× 侵入宿主拟合（面理）——族级张力应可检出
    df = _df([("202005", "intrusive", "Mz-Cz", "ηγT2")] * 10)
    fitted = _fit_candidate(df)
    assert fitted == "面理产状"
    assert _FAMILY_OF[fitted] != _FAMILY_OF["片理产状"]


def test_swap_mode_leading_missing_dip_does_not_read_previous_point(
        tmp_path, monkeypatch):
    import geopandas as gpd
    from shapely.geometry import Point
    from geosciml4china.calibrate.attitudes import calibrate_attitudes
    from geosciml4china.calibrate.graphics import GraphicSemanticResolver
    from geosciml4china.sheets import Sheet, register_sheet

    register_sheet(Sheet(key="swap-leading", code="SWAP-TEST",
                         title="swap leading missing dip", root=tmp_path))
    l0 = tmp_path / "geojson" / "L0"
    l0.mkdir(parents=True)
    gdf = gpd.GeoDataFrame([{
        "GZBBGA": "202001", "GZBBAB": 30.0, "GZBBAC": 120.0,
        "GZBBAD": "", "symbol_no": 0, "point_type": 0,
        "geometry": Point(0, 0),
    }], geometry="geometry", crs="EPSG:4326")
    gdf.to_file(l0 / "LDZOFBA016.WT.geojson", driver="GeoJSON")
    monkeypatch.setenv("G4C_ABLATE", "style")
    monkeypatch.setattr("geosciml4china.semantics.profile.read_profile",
                        lambda root: {"attitude_ba_swap": True})
    result = calibrate_attitudes("swap-leading", graphics=GraphicSemanticResolver())
    assert result["rows"] == 1
    out = pd.read_csv(tmp_path / "_attitude_calibration.csv")
    assert bool(out.iloc[0]["dq_issue"])
    assert out.iloc[0]["sem_type"] == "地层产状"


def test_swap_mode_numeric_zero_strike_is_not_missing(tmp_path, monkeypatch):
    import geopandas as gpd
    from shapely.geometry import Point
    from geosciml4china.calibrate.attitudes import calibrate_attitudes
    from geosciml4china.calibrate.graphics import GraphicSemanticResolver
    from geosciml4china.sheets import Sheet, register_sheet

    register_sheet(Sheet(key="swap-zero", code="SWAP-ZERO",
                         title="swap numeric zero strike", root=tmp_path))
    l0 = tmp_path / "geojson" / "L0"
    l0.mkdir(parents=True)
    gdf = gpd.GeoDataFrame([{
        "GZBBGA": "202001", "GZBBAB": 45.0, "GZBBAC": 90.0,
        "GZBBAD": 0.0, "symbol_no": 0, "point_type": 0,
        "geometry": Point(0, 0),
    }], geometry="geometry", crs="EPSG:4326")
    gdf.to_file(l0 / "LDZOFBA016.WT.geojson", driver="GeoJSON")
    monkeypatch.setenv("G4C_ABLATE", "style")
    monkeypatch.setattr("geosciml4china.semantics.profile.read_profile",
                        lambda root: {"attitude_ba_swap": True})
    result = calibrate_attitudes("swap-zero", graphics=GraphicSemanticResolver())
    out = pd.read_csv(tmp_path / "_attitude_calibration.csv")
    assert result["rows"] == 1
    assert not bool(out.iloc[0]["dq_issue"])


def test_interval_dip_is_valid_at_calibration(tmp_path, monkeypatch):
    import geopandas as gpd
    from shapely.geometry import Point
    from geosciml4china.calibrate.attitudes import calibrate_attitudes
    from geosciml4china.calibrate.graphics import GraphicSemanticResolver
    from geosciml4china.sheets import Sheet, register_sheet

    register_sheet(Sheet(key="interval-cal", code="INTERVAL-TEST",
                         title="interval calibration", root=tmp_path))
    l0 = tmp_path / "geojson" / "L0"
    l0.mkdir(parents=True)
    gdf = gpd.GeoDataFrame([{
        "GZBBGA": "202001", "GZBBAB": 30.0, "GZBBAC": 120.0,
        "GZBBAD": "2-3", "symbol_no": 0, "point_type": 0,
        "geometry": Point(0, 0),
    }], geometry="geometry", crs="EPSG:4326")
    gdf.to_file(l0 / "LDZOFBA016.WT.geojson", driver="GeoJSON")
    monkeypatch.setenv("G4C_ABLATE", "style")
    monkeypatch.setattr("geosciml4china.semantics.profile.read_profile",
                        lambda root: {"attitude_ba_swap": False})
    result = calibrate_attitudes("interval-cal", graphics=GraphicSemanticResolver())
    assert result["rows"] == 1
    out = pd.read_csv(tmp_path / "_attitude_calibration.csv")
    assert not bool(out.iloc[0]["dq_issue"])
