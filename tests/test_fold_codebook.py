"""GZCE folds consume the codebook semantic rather than a parallel code lookup."""
import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import LineString

from geosciml4china.convert import build, mapping


def _fold_frame(code="02"):
    return gpd.GeoDataFrame([{
        "GZCE": code, "GZCAB": "测试褶皱",
        "geometry": LineString([(0, 0), (1, 0)]),
    }], geometry="geometry", crs="EPSG:4326")


def _mapping_table():
    return {"gzce_foldprofile": {
        "_uri_base": "http://inspire.ec.europa.eu/codelist/FoldProfileTypeValue/",
        "01": {"term": "syncline", "status": "decided"},
        "02": {"term": "anticline", "status": "decided"},
    }}


def test_fold_uses_codebook_semantics_and_legal_user_edit(monkeypatch):
    from geosciml4china.convert import codebook as codebook_loader
    cb = {"codes": {"GZCE": {"02": {
        "semantic": "背斜", "source": "code_prior", "user_semantic": ""}}}}
    monkeypatch.setattr(codebook_loader, "load", lambda: cb)
    monkeypatch.setattr(build.sources, "read_theme", lambda *args, **kwargs: _fold_frame())
    monkeypatch.setattr(mapping, "load", _mapping_table)
    monkeypatch.setattr(mapping, "fold_profile",
                        lambda code: (_ for _ in ()).throw(
                            AssertionError("direct native-code fallback is forbidden")))

    first = build.assemble_folds()[0]
    assert first.semantic == "背斜"
    assert first.profile_term == "anticline"
    assert first.profile_uri.endswith("/anticline")

    cb["codes"]["GZCE"]["02"]["user_semantic"] = "向斜"
    edited = build.assemble_folds()[0]
    assert edited.semantic == "向斜"
    assert edited.profile_term == "syncline"
    assert edited.profile_uri.endswith("/syncline")


def test_unmapped_codebook_fold_semantic_is_pending_without_code_fallback(monkeypatch):
    from geosciml4china.convert import codebook as codebook_loader
    cb = {"codes": {"GZCE": {"99": {
        "semantic": "", "source": "code_prior", "user_semantic": ""}}}}
    monkeypatch.setattr(codebook_loader, "load", lambda: cb)
    monkeypatch.setattr(build.sources, "read_theme",
                        lambda *args, **kwargs: _fold_frame("99"))
    monkeypatch.setattr(mapping, "load", _mapping_table)
    monkeypatch.setattr(mapping, "fold_profile",
                        lambda code: (_ for _ in ()).throw(
                            AssertionError("unknown fold must not use native-code fallback")))
    rec = build.assemble_folds()[0]
    assert rec.semantic == ""
    assert rec.profile_term == "pending"
    assert rec.profile_uri == ""


def _two_fold_frame():
    return gpd.GeoDataFrame([
        {"CHFCAC": "000008", "GZCE": "25", "GZCAB": "穹隆",
         "geometry": LineString([(0, 0), (1, 0), (1, 1), (0, 0)])},
        {"CHFCAC": "000009", "GZCE": "25", "GZCAB": "二十九团煤矿背斜H14",
         "geometry": LineString([(0, 0), (1, 0)])},
    ], geometry="geometry", crs="EPSG:4326")


def _two_fold_codebook():
    return {
        "codes": {"GZCE": {"25": {
            "semantic": "", "source": "code_prior", "user_semantic": ""}}},
        "fold_products": {
            "000008": {"native_code": "25", "name": "穹隆", "semantic": "",
                       "geometry_closure": "closed", "geometry_role": "",
                       "source": "code_prior"},
            "000009": {"native_code": "25", "name": "二十九团煤矿背斜H14",
                       "semantic": "背斜", "geometry_closure": "open",
                       "geometry_role": "fold_axis", "source": "human_ruling"},
        },
    }


def test_feature_fold_axis_ruling_does_not_backfill_same_code(monkeypatch):
    from geosciml4china.convert import codebook as codebook_loader
    monkeypatch.setattr(codebook_loader, "load", lambda: _two_fold_codebook())
    monkeypatch.setattr(build.sources, "read_theme",
                        lambda *args, **kwargs: _two_fold_frame())
    monkeypatch.setattr(mapping, "load", _mapping_table)
    recs = build.assemble_folds()
    assert [r.profile_term for r in recs] == ["pending", "anticline"]
    assert [r.semantic for r in recs] == ["", "背斜"]
    assert recs[0].profile_uri == ""
    assert recs[1].profile_uri.endswith("/anticline")


def test_fold_product_missing_feature_fails_closed(monkeypatch):
    from geosciml4china.convert import codebook as codebook_loader
    cb = _two_fold_codebook()
    del cb["fold_products"]["000009"]
    monkeypatch.setattr(codebook_loader, "load", lambda: cb)
    monkeypatch.setattr(build.sources, "read_theme",
                        lambda *args, **kwargs: _two_fold_frame())
    with pytest.raises(ValueError, match="fold product missing CHFCAC=000009"):
        build.assemble_folds()


def test_fold_product_native_code_mismatch_fails_closed(monkeypatch):
    from geosciml4china.convert import codebook as codebook_loader
    cb = _two_fold_codebook()
    cb["fold_products"]["000009"]["native_code"] = "02"
    monkeypatch.setattr(codebook_loader, "load", lambda: cb)
    monkeypatch.setattr(build.sources, "read_theme",
                        lambda *args, **kwargs: _two_fold_frame())
    with pytest.raises(ValueError, match="native-code mismatch CHFCAC=000009"):
        build.assemble_folds()


def test_fold_product_name_mismatch_fails_closed(monkeypatch):
    from geosciml4china.convert import codebook as codebook_loader
    cb = _two_fold_codebook()
    cb["fold_products"]["000009"]["name"] = "其他褶皱"
    monkeypatch.setattr(codebook_loader, "load", lambda: cb)
    monkeypatch.setattr(build.sources, "read_theme",
                        lambda *args, **kwargs: _two_fold_frame())
    with pytest.raises(ValueError, match="name mismatch CHFCAC=000009"):
        build.assemble_folds()


def test_open_axis_ruling_cannot_bind_closed_geometry(monkeypatch):
    from geosciml4china.convert import codebook as codebook_loader
    cb = _two_fold_codebook()
    cb["fold_products"]["000009"]["geometry_closure"] = "closed"
    monkeypatch.setattr(codebook_loader, "load", lambda: cb)
    monkeypatch.setattr(build.sources, "read_theme",
                        lambda *args, **kwargs: _two_fold_frame())
    with pytest.raises(ValueError, match="geometry-closure mismatch CHFCAC=000009"):
        build.assemble_folds()


def test_fold_codebook_products_keep_feature_ruling_out_of_code_prior(tmp_path):
    from geosciml4china.calibrate.codebook import _fold_products, _load_attitude_entries
    pd.DataFrame([
        {"CHFCAC": "000008", "name": "穹隆", "GZCE": "25", "semantic": "",
         "profile": "", "geometry_closure": "closed", "geometry_role": "",
         "source": "code_prior", "verdict": "待裁定（码义未注册）"},
        {"CHFCAC": "000009", "name": "二十九团煤矿背斜H14", "GZCE": "25",
         "semantic": "背斜", "profile": "anticline", "geometry_closure": "open",
         "geometry_role": "fold_axis", "source": "human_ruling",
         "verdict": "human_ruling"},
    ]).to_csv(tmp_path / "_fold_calibration_test.csv", index=False)
    codes = _load_attitude_entries(tmp_path, "test")["GZCE"]
    products = _fold_products(tmp_path, "test")
    assert codes["25"]["semantic"] == ""
    assert codes["25"]["feature_rulings"] == 1
    assert products["000008"]["semantic"] == ""
    assert products["000009"]["semantic"] == "背斜"
    assert products["000009"]["source"] == "human_ruling"

