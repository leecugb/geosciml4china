"""Sheet-scoped native auxiliary-category and dip-annotation contracts."""
from types import SimpleNamespace

import pandas as pd

from geosciml4china.calibrate.auxchain import configured_dip_annotation_pool
from geosciml4china.render.aux_logic import pair_dip_annotations


def _native_rows():
    return pd.DataFrame([
        {"_src_id": 1050, "CHFCEC": "花纹", "CHFCED": "",
         "symbol_no": 1894, "color": 6, "layer": 4},
        {"_src_id": 1049, "CHFCEC": "说明注释", "CHFCED": "50",
         "symbol_no": 0, "color": 6, "layer": 4},
        {"_src_id": 2000, "CHFCEC": "说明注释", "CHFCED": "60",
         "symbol_no": 0, "color": 1, "layer": 2},
        {"_src_id": 2001, "CHFCEC": "产状注释", "CHFCED": "70",
         "symbol_no": 0, "color": 6, "layer": 4},
        {"_src_id": 2002, "CHFCEC": "说明注释", "CHFCED": "80",
         "symbol_no": 1281, "color": 6, "layer": 4},
    ])


def _profile(enabled=True):
    return SimpleNamespace(
        aux_dip_annotation_categories=(["说明注释"] if enabled else []),
        aux_dip_annotation_style_match=True,
        aux_dip_annotation_max_pair_m=500.0,
    )


def test_generic_annotation_category_is_not_read_without_sheet_configuration():
    wt = _native_rows()
    aux = wt[wt["_src_id"] == 1050]
    selected = configured_dip_annotation_pool(wt, aux, _profile(enabled=False))
    assert selected.empty


def test_configured_annotation_requires_category_zero_symbol_and_matching_style():
    wt = _native_rows()
    aux = wt[wt["_src_id"] == 1050]
    selected = configured_dip_annotation_pool(wt, aux, _profile())
    assert selected["_src_id"].tolist() == [1049]
    assert selected.iloc[0]["CHFCED"] == "50"


def test_native_50_annotation_pairs_with_b_without_rewriting_gzece_5():
    # About 100 m east of b: within the I44 500 m configured limit.
    rows = [{"aux_idx": 1049, "x": 0.001, "y": 0.0, "dip": 50.0,
             "dip_raw": "50", "dip_kind": "single"}]
    native_gzece = {30: 5.0}
    result = pair_dip_annotations(
        rows, {1050: (0.0, 0.0, 30)}, 100000.0, 100000.0,
        gzece_of_seg=native_gzece, max_pair_m=500.0)
    assert len(result) == 1
    assert result[0]["paired_b"] == 1050
    assert result[0]["dip"] == 50.0
    assert result[0]["anomaly"] is False
    assert native_gzece == {30: 5.0}
