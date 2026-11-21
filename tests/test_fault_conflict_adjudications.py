"""Final human verdicts for active cartographic contradictions."""
import pandas as pd

from geosciml4china.calibrate.gzeeb import apply_fault_conflict_adjudications
from geosciml4china.convert import sources


def entry(seg=96):
    return {"fault_id": "F018", "seg": seg,
            "status": "confirmed_cartographic_contradiction",
            "issue": "已核实编图矛盾：逆编码×aux正",
            "evidence": "专家核实为真实编图矛盾"}


def test_confirmed_contradiction_deduplicates_and_preserves_evidence():
    rows = [
        {"fault_id": "F018", "segs": "96", "issue": "证据冲突",
         "evidence": "aux=正断层产状点", "status": "pending_review"},
        {"fault_id": "F018", "segs": "96", "issue": "重复",
         "evidence": "重复", "status": "pending_review"},
    ]
    result = apply_fault_conflict_adjudications(rows, [entry()])
    assert len(result) == 1
    row = result[0]
    assert row["status"] == "confirmed_cartographic_contradiction"
    assert "aux=正断层产状点" in row["evidence"]
    assert "专家核实" in row["evidence"]


def test_confirmed_contradiction_cannot_be_silently_dropped():
    result = apply_fault_conflict_adjudications([], [entry(143) | {"fault_id": "F067"}])
    assert len(result) == 1
    assert result[0]["fault_id"] == "F067" and result[0]["segs"] == "143"
    assert result[0]["status"] == "confirmed_cartographic_contradiction"


def test_product_reader_excludes_resolved_history_but_keeps_active_confirmed(tmp_path, monkeypatch):
    path = tmp_path / "conflicts.csv"
    pd.DataFrame([
        {"fault_id": "F018", "segs": "96", "status": "confirmed_cartographic_contradiction"},
        {"fault_id": "F067", "segs": "143", "status": "pending_review"},
        {"fault_id": "F048", "segs": "258", "status": "adjudicated"},
    ]).to_csv(path, index=False)
    monkeypatch.setattr(sources.config, "CONFLICTS_CSV", path)
    statuses = sources.read_fault_conflict_statuses()
    assert statuses == {
        ("F018", 96): "confirmed_cartographic_contradiction",
        ("F067", 143): "pending_review",
    }
    assert sources.read_fault_conflict_entities() == {("F018", 96), ("F067", 143)}


def test_contradiction_overlay_expected_is_derived_from_active_entries():
    from types import SimpleNamespace
    import geopandas as gpd
    import matplotlib.pyplot as plt
    from shapely.geometry import LineString
    from geosciml4china.render.gml_overlay import render_contradiction_overlay
    entries = [SimpleNamespace(contradiction=True, feature_id="A"),
               SimpleNamespace(contradiction=True, feature_id="missing"),
               SimpleNamespace(contradiction=False, feature_id="B")]
    frame = gpd.GeoDataFrame({"FEATUREID": ["A", "B"]},
                             geometry=[LineString([(0, 0), (1, 1)]),
                                       LineString([(1, 0), (2, 1)])])
    fig, ax = plt.subplots()
    result = render_contradiction_overlay(ax, entries, frame)
    plt.close(fig)
    assert result["hit"] == ["A"] and result["miss"] == ["missing"]
    assert result["expected"] == 2
