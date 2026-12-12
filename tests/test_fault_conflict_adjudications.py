"""Final human verdicts for active cartographic contradictions."""
import pandas as pd
import pytest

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


def test_confirmed_contradiction_rebinds_entity_id_after_l5_regroup():
    rows = [
        {"fault_id": "F072", "segs": "30", "issue": "证据冲突",
         "evidence": "正断层=2；逆断层=2", "status": "pending_review"},
        {"fault_id": "F030", "segs": "41", "issue": "另一段",
         "evidence": "保留", "status": "pending_review"},
    ]
    ruling = entry(30) | {"fault_id": "F073"}
    result = apply_fault_conflict_adjudications(
        rows, [ruling], seg_to_fault={30: "F072", 41: "F030"})
    assert len(result) == 2
    rebound = next(row for row in result if row["segs"] == "30")
    assert rebound["fault_id"] == "F072"
    assert rebound["status"] == "confirmed_cartographic_contradiction"
    assert not any(row["fault_id"] == "F073" for row in result)
    other = next(row for row in result if row["segs"] == "41")
    assert other["fault_id"] == "F030" and other["status"] == "pending_review"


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


def test_a23_accepts_mixed_pending_and_confirmed_but_checks_ruling_count():
    from geosciml4china.convert.verify import _a23_confirmed_matches
    statuses = {
        ("F076", 108): "confirmed_cartographic_contradiction",
        ("F005", 23): "pending_review",
        ("F037", 4): "pending_review",
    }
    assert _a23_confirmed_matches(statuses, 1)
    assert not _a23_confirmed_matches(statuses, 0)
    assert not _a23_confirmed_matches(statuses, 2)
    all_confirmed = {key: "confirmed_cartographic_contradiction" for key in statuses}
    assert _a23_confirmed_matches(all_confirmed, len(statuses))


def test_human_resolution_closes_pending_but_preserves_prior_counterevidence():
    rows = [{"fault_id": "F024", "segs": "142",
             "issue": "码级左行×实体继承右行", "evidence": "原生右行098#167",
             "status": "pending_review"}]
    ruling = {"fault_id": "F024", "seg": 142, "CHFCAC": "000144",
              "status": "adjudicated", "issue": "专家接受右行证据",
              "evidence": "专家A核实右行证据可信", "adjudicator": "专家A",
              "baseline_decision_hash": "abc123"}
    result = apply_fault_conflict_adjudications(rows, [ruling])
    assert len(result) == 1
    row = result[0]
    assert row["status"] == "adjudicated"
    assert row["prior_issue"] == "码级左行×实体继承右行"
    assert "原生右行098#167" in row["evidence"]
    assert "专家A核实右行证据可信" in row["evidence"]
    assert row["baseline_decision_hash"] == "abc123"


def test_human_resolution_with_stale_segment_fails_closed():
    ruling = {"fault_id": "F024", "seg": 142, "status": "adjudicated",
              "evidence": "右行证据可信"}
    with pytest.raises(ValueError, match="no active row"):
        apply_fault_conflict_adjudications([], [ruling])


def test_human_resolution_can_archive_explicitly_bound_inactive_conflict():
    ruling = {"fault_id": "F024", "seg": 142, "CHFCAC": "000144",
              "status": "adjudicated", "issue": "专家接受右行",
              "evidence": "本轮右行裁定", "prior_issue": "码级左行×继承右行",
              "prior_evidence": "冻结098#167右行反证",
              "baseline_decision_hash": "abc123",
              "adjudication_ref": "verdict.json#142"}
    result = apply_fault_conflict_adjudications([], [ruling])
    assert len(result) == 1
    row = result[0]
    assert row["status"] == "adjudicated"
    assert row["prior_issue"] == "码级左行×继承右行"
    assert "冻结098#167右行反证" in row["evidence"]
    assert "本轮右行裁定" in row["evidence"]
    assert row["baseline_decision_hash"] == "abc123"


def test_human_resolution_does_not_close_unrelated_pending_rows():
    rows = [{"fault_id": "F024", "segs": "142", "issue": "目标",
             "evidence": "右行", "status": "pending_review"},
            {"fault_id": "F125", "segs": "229", "issue": "其他段",
             "evidence": "另一右行", "status": "pending_review"}]
    ruling = {"fault_id": "F024", "seg": 142, "status": "adjudicated",
              "evidence": "专家接受右行"}
    result = apply_fault_conflict_adjudications(rows, [ruling])
    assert next(r for r in result if r["segs"] == "142")["status"] == "adjudicated"
    assert next(r for r in result if r["segs"] == "229")["status"] == "pending_review"
