"""Generalized MapGIS composite-stage order with native visual cross-checks."""
import json

import pandas as pd
import pytest

from geosciml4china.calibrate.age_adjudications import (
    SCHEMA, apply_composite_age_order, apply_younger_side_adjudications,
    apply_station_unconformity_guards, apply_younger_side_evidence,
    station_qualified_strict_directions)
from geosciml4china.temporal import (
    IntervalOrder, age_span_from_code, compare_interval_sets, composite_stage_age_order)

SHEET = "K44C001003"
A = "→C↓1→d"
B = "→C↓1-2→a↑1"
C = "→C↓2→y"


def test_same_system_composite_stage_order_is_generic_and_directional():
    assert composite_stage_age_order([A], [B]).side == "right"
    assert composite_stage_age_order([B], [A]).side == "left"
    assert composite_stage_age_order([B], [C]).side == "right"
    assert composite_stage_age_order([C], [B]).side == "left"
    assert composite_stage_age_order(["P1d"], ["P1-2x"]).side == "right"
    assert composite_stage_age_order(["K1-2a"], ["K2b"]).side == "right"


def test_composite_order_does_not_relax_strict_intervals_or_unrelated_codes():
    assert compare_interval_sets(
        [age_span_from_code(B)], [age_span_from_code(C)]
    ) == IntervalOrder.OVERLAP_OR_CONTAINMENT
    assert composite_stage_age_order(["C"], ["C2"]).side == ""
    assert composite_stage_age_order(["C1-2a"], ["P1d"]).side == ""
    assert composite_stage_age_order(["C2-1a"], ["C1d"]).side == ""
    assert composite_stage_age_order(["γC1-2a"], ["C1d"]).side == ""
    assert composite_stage_age_order(["C1-2a"], ["C1-2b"]).side == ""
    assert composite_stage_age_order(["C1-2a"], ["unknown"]).side == ""


def test_composite_order_requires_one_unique_cross_side_direction():
    assert composite_stage_age_order(["C1d", "C3b"], ["C1-2a"]).side == ""
    assert composite_stage_age_order(["C1d", "C2d"], ["C1-2a"]).side == ""
    assert composite_stage_age_order(["C1d"], ["C1-2a", "C2y"]).side == "right"


def frame():
    return pd.DataFrame([
        {"idx": 12, "gzbd": "04", "left": f"{B}(阿克沙克组)",
         "right": f"{A}(大哈拉军山组)", "young_side": "", "rule_pair": "(线型库图形语义)"},
        {"idx": 1174, "gzbd": "04", "left": f"{B}(阿克沙克组)",
         "right": f"{C}(伊什基里克组)", "young_side": "", "rule_pair": "(线型库图形语义)"},
    ])


def test_native_side_and_general_order_mutually_support_direction():
    result, audit = apply_composite_age_order(
        frame(), native_younger_sides={12: "left", 1174: "right"},
        native_evidence_refs={12: "LINESTY.lib:17|0@abc", 1174: "LINESTY.lib:17|0@abc"})
    assert result["young_side"].tolist() == ["left", "right"]
    assert [row["status"] for row in audit] == ["resolved", "resolved"]
    assert all(row["source"] == "visual_semantics+stratigraphic_age_order" for row in audit)
    assert "原生年轻侧" in result.at[1, "rule_pair"]


def test_contrary_native_side_is_flagged_and_corrected_by_age_order(tmp_path):
    result, audit = apply_composite_age_order(
        frame(), native_younger_sides={12: "left", 1174: "left"},
        native_evidence_refs={12: "LINESTY.lib:17|0@abc", 1174: "LINESTY.lib:17|0@abc"})
    assert result["young_side"].tolist() == ["left", "right"]
    assert audit[1]["status"] == "corrected_native_direction"
    assert audit[1]["native_visual_relation"] == "corrected_conflict"
    assert "native_younger_side=left != self_support=right" in audit[1]["conflict"]
    assert "原生方向纠错" in result.at[1, "rule_pair"]
    path = tmp_path / "data" / f"younger_side_adjudications_{SHEET}.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({
        "schema": SCHEMA, "sheet": SHEET,
        "adjudications": [{"older_code": "C1-2a1", "younger_code": "C2y",
                           "status": "adjudicated", "source": "human_ruling"}],
    }), encoding="utf-8")
    result, legacy = apply_younger_side_adjudications(result, tmp_path, SHEET)
    assert result.at[1, "young_side"] == "right"
    assert len(legacy) == 1


def kurgan_frame(young_side=""):
    return pd.DataFrame([{
        "idx": 29, "gzbd": "04", "left": "→ChA.(阿克苏岩群)",
        "right": "→J↓1→sh(莎里塔什组)", "young_side": young_side,
        "rule_pair": "(间断通则)" if young_side else "(线型库图形语义)",
    }])


def test_native_only_direction_is_used_with_explicit_provenance():
    result, audit = apply_younger_side_evidence(
        kurgan_frame(), native_younger_sides={29: "left"},
        native_evidence_refs={29: "LINESTY.lib:17|0@kurgan"})
    assert result.at[0, "young_side"] == "left"
    assert audit[0]["status"] == "native_only"
    assert audit[0]["source"] == "visual_semantics"


def test_strict_age_direction_corrects_kurgan_native_side_error():
    result, audit = apply_younger_side_evidence(
        kurgan_frame("right"), native_younger_sides={29: "left"},
        native_evidence_refs={29: "LINESTY.lib:17|0@kurgan"})
    assert result.at[0, "young_side"] == "right"
    assert audit[0]["status"] == "corrected_native_direction"
    assert audit[0]["source"] == "existing_age_evidence+native_direction_correction"
    assert "原生方向纠错:native=left→product=right" in result.at[0, "rule_pair"]


def test_rule_without_native_channel_is_explicitly_not_visual_evidence():
    result, audit = apply_composite_age_order(frame())
    assert result["young_side"].tolist() == ["left", "right"]
    assert all(row["source"] == "stratigraphic_age_order" for row in audit)
    assert all(not row["native_younger_side"] for row in audit)


def test_native_side_requires_traceable_reference():
    with pytest.raises(ValueError, match="requires a reference"):
        apply_composite_age_order(frame(), native_younger_sides={12: "left"})


def station_row(idx, station, side, codes, reason=""):
    return {"idx": idx, "station": station, "side": side,
            "codes": json.dumps(codes, ensure_ascii=False), "reason": reason}


def test_station_singleton_consensus_recovers_strict_direction_without_voting(tmp_path):
    rows = []
    for station in (2, 7):
        rows.append(station_row(29, station, "left", ["→ChA."]))
    for station in (1, 3, 4, 5, 6):
        rows.append(station_row(29, station, "right", ["→J↓1→sh"]))
    for station in (2, 7):
        rows.append(station_row(29, station, "right", ["→ChA.", "→J↓1→sh"]))
    rows.append(station_row(29, 1, "left", [], "no_unit_on_first_ray_interval"))
    path = tmp_path / "_boundary_probe_stations.csv"
    pd.DataFrame(rows).to_csv(path, index=False)
    evidence = station_qualified_strict_directions(
        path, unit_names={"ChA.": "阿克苏岩群", "J1sh": "莎里塔什组"},
        unit_layers={"ChA.": "变质", "J1sh": "沉积"})
    assert evidence[29]["young_side"] == "right"
    assert evidence[29]["source"] == "station_qualified_strict_age"
    assert evidence[29]["station_counts"]["right"] == {"singleton": 5, "ambiguous_excluded": 2}
    result, audit = apply_younger_side_evidence(
        kurgan_frame(), native_younger_sides={29: "left"},
        native_evidence_refs={29: "LINESTY.lib:17|0@kurgan"},
        station_age_evidence=evidence)
    assert result.at[0, "young_side"] == "right"
    assert audit[0]["status"] == "corrected_native_direction"
    assert audit[0]["source"] == "station_qualified_strict_age+native_direction_correction"
    assert "_boundary_probe_stations.csv#idx=29" in audit[0]["self_support_evidence_ref"]


def test_station_singleton_disagreement_or_no_strict_separation_fails_closed(tmp_path):
    rows = [station_row(1, 1, "left", ["ChA."]),
            station_row(1, 1, "right", ["J1sh"]),
            station_row(1, 2, "right", ["ChA."]),
            station_row(2, 1, "left", ["C"]),
            station_row(2, 1, "right", ["C2"])]
    path = tmp_path / "_boundary_probe_stations.csv"
    pd.DataFrame(rows).to_csv(path, index=False)
    assert station_qualified_strict_directions(path) == {}


def test_station_significant_gap_rejects_single_solid_conformable_product(tmp_path):
    from geosciml4china.calibrate.gzbd import _significant_age_gap_units

    rows = []
    for station in (2, 4, 6):
        rows.append(station_row(324, station, "left", ["→J↓1→sh"]))
        rows.append(station_row(324, station, "right", ["→ChA.", "→J↓1→sh"]))
    for station in (1, 3, 5, 7):
        rows.append(station_row(324, station, "right", ["→ChA."]))
    path = tmp_path / "_boundary_probe_stations.csv"
    pd.DataFrame(rows).to_csv(path, index=False)
    evidence = station_qualified_strict_directions(
        path, unit_names={"ChA.": "阿克苏岩群", "J1sh": "莎里塔什组"},
        unit_layers={"ChA.": "变质", "J1sh": "沉积"})
    assert evidence[324]["young_side"] == "left"
    frame = pd.DataFrame([{
        "idx": 324, "gzbd": "01", "left": "→J↓1→sh(莎里塔什组)",
        "right": "→ChA.(阿克苏岩群);→J↓1→sh(莎里塔什组)",
        "young_side": "", "verdict": "标定通过", "rule_contact": "整合接触",
        "rule_conf": "generic", "expected": "01", "rule_younger": "",
        "rule_pair": "(单实线两侧单元规则)",
    }])
    result, audit = apply_station_unconformity_guards(
        frame, evidence, _significant_age_gap_units)
    row = result.iloc[0]
    assert row["verdict"] == "分歧"
    assert row["rule_contact"] == "不整合接触"
    assert row["expected"] == "04/24"
    assert "单实线不得细化角度/平行" in row["rule_pair"]
    assert audit[0]["previous_contact"] == "整合接触"
    assert audit[0]["guard_contact"] == "不整合接触"
