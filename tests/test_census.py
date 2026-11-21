# -*- coding: utf-8 -*-
"""Mechanical graphic census and low-frequency coverage tests."""
import pandas as pd
from geosciml4china.calibrate.census import build_graphic_census, summary
from geosciml4china.sheets import Sheet, register_sheet


def test_census_counts_low_frequency_evidence_without_inference(tmp_path):
    register_sheet(Sheet(key="census-test", code="T", title="T", root=tmp_path))
    rows = []
    for code, status, semantic in [
        ("209999", "resolved", "面理产状"),
        ("209999", "ambiguous", ""),
        ("209998", "decode_failed", ""),
    ] + [("200001", "resolved", "地层产状")] * 6:
        rows.append({
            "idx": len(rows), "GZBBGA": code,
            "graphic_status": status, "graphic_semantic": semantic,
            "graphic_ref": "Subgraph.lib:1", "graphic_lib_id": "lib-a",
            "graphic_variant": "native",
        })
    pd.DataFrame(rows).to_csv(tmp_path / "_attitude_calibration.csv", index=False)
    pd.DataFrame([{"idx": 0, "GZBD原码": "01"}]).to_csv(
        tmp_path / "_gzbd_semantic_interpretation.csv", index=False)
    doc = build_graphic_census("census-test", low_frequency=5)
    attitude = doc["domains"]["attitude"]
    assert attitude["total"] == 9
    assert attitude["decisive"] == 7
    low = attitude["low_frequency"]
    assert low["code_count"] == 2
    assert low["features"] == 3
    assert low["decisive"] == 1
    assert low["ambiguous"] == 1
    assert low["decisive_coverage"] == 1 / 3
    assert [row["code"] for row in low["codes"]] == ["209998", "209999"]
    contact = doc["domains"]["contact"]
    assert contact["status_counts"] == {"not_evaluated": 1}
    assert contact["low_frequency"]["decisive_coverage"] == 0
    assert "pre-integration" in contact["warning"]
    assert not doc["domains"]["fault"]["available"]
    assert (tmp_path / "output/geosciml/graphic_census.json").exists()
    assert "33.3%" in summary(doc)
