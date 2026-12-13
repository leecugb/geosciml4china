"""Attitude-only GRG evidence attachment without semantic product changes."""
from __future__ import annotations

import json

import pandas as pd
import pytest

from pymapgis import testing
from pymapgis.slib import SubgraphLib

from geosciml4china.calibrate.codebook import decision_with_graphic
from geosciml4china.calibrate.graphics import (
    GraphicConfig,
    GraphicEvidence,
    GraphicSemanticResolver,
    read_graphic_evidence,
)


def _resolver():
    return GraphicSemanticResolver(
        subgraph=SubgraphLib(str(testing.slib_path() / "Subgraph.lib")),
        config=GraphicConfig(visual_semantics=True))


def _ids(evidence):
    return [x["expression_id"] for x in evidence.grg["candidates"]]


def test_real_attitude_symbols_carry_grg_evidence_without_semantic_override(monkeypatch):
    monkeypatch.delenv("G4C_ABLATE", raising=False)
    resolver = _resolver()
    schistosity = resolver.attitude(1249, point_type=1)
    assert _ids(schistosity) == ["GEO-EXPR-SCHISTOSITY-ATTITUDE"]
    assert schistosity.visual_semantic == "片理产状"
    assert schistosity.grg["descriptor_source"] == "established_attitude_classifier"
    assert schistosity.grg["evidence_gate_status"] == "not_evaluated"
    assert len(schistosity.grg["grammar_hash"]) == 64
    candidate = schistosity.grg["candidates"][0]
    assert candidate["native_refs"]["native_subgraph_ref"].startswith("1249")
    assert candidate["evidence_gate_status"] == "not_evaluated"

    wavy = resolver.attitude(1251, point_type=1)
    assert _ids(wavy) == ["GEO-EXPR-GNEISSIC-ATTITUDE"]
    assert wavy.visual_semantic == "片麻理产状"

    bedding = resolver.attitude(1245, point_type=1)
    assert set(_ids(bedding)) == {
        "GEO-EXPR-BEDDING-ATTITUDE", "GEO-EXPR-GNEISSIC-ATTITUDE"}
    assert bedding.visual_semantic == "地层产状"
    assert bedding.candidates == ()


def test_unrepresented_fold_hinge_gets_no_grg_candidate(monkeypatch):
    monkeypatch.delenv("G4C_ABLATE", raising=False)
    hinge = _resolver().attitude(1273, point_type=1)
    assert hinge.visual_semantic == "褶皱枢纽产状"
    assert hinge.grg["status"] == "not_applicable"
    assert hinge.grg["candidates"] == []


def test_grg_ablation_restores_legacy_columns_and_isolates_cache(monkeypatch):
    monkeypatch.delenv("G4C_ABLATE", raising=False)
    resolver = _resolver()
    enabled = resolver.attitude(1249, point_type=1)
    monkeypatch.setenv("G4C_ABLATE", "grg")
    ablated = resolver.attitude(1249, point_type=1)
    assert enabled.grg is not None
    assert ablated.grg is None
    assert "graphic_grg" in enabled.columns()
    assert "graphic_grg" not in ablated.columns()
    assert ablated.columns() == GraphicEvidence(
        domain=ablated.domain, status=ablated.status, semantic=ablated.semantic,
        form=ablated.form, source=ablated.source, ref=ablated.ref,
        fingerprint=ablated.fingerprint, candidates=ablated.candidates,
        detail=ablated.detail, variant=ablated.variant, guard=ablated.guard,
        lib_id=ablated.lib_id, visual_family=ablated.visual_family,
        direction=ablated.direction, visual_status=ablated.visual_status,
        visual_semantic=ablated.visual_semantic, eligibility=ablated.eligibility,
        native_width=ablated.native_width, visual_level=ablated.visual_level,
    ).columns()


def test_grg_failure_does_not_convert_native_result_to_decode_failed(monkeypatch):
    monkeypatch.delenv("G4C_ABLATE", raising=False)
    import geosciml4china.calibrate.grg_adapter as adapter

    def fail(_classified):
        raise RuntimeError("synthetic GRG failure")

    monkeypatch.setattr(adapter, "evaluate_attitude", fail)
    evidence = _resolver().attitude(1249, point_type=1)
    assert evidence.status == "resolved"
    assert evidence.visual_semantic == "片理产状"
    assert evidence.grg["status"] == "error"
    assert evidence.grg["candidates"] == []
    assert "synthetic GRG failure" in evidence.grg["error"]


def test_grg_csv_round_trip_and_legacy_absence(tmp_path):
    envelope = {
        "schema": "geosciml4china/grg-evidence/v1",
        "grammar_hash": "a" * 64,
        "status": "matched",
        "candidates": [],
    }
    evidence = GraphicEvidence(
        domain="attitude", status="resolved", semantic="片理产状",
        form="double_strike_dip", grg=envelope)
    path = tmp_path / "attitude.csv"
    pd.DataFrame([{"idx": 7, **evidence.columns()}]).to_csv(path, index=False)
    loaded = read_graphic_evidence(path)[7]
    assert loaded.grg == envelope
    assert json.loads(loaded.columns()["graphic_grg"]) == envelope

    legacy = tmp_path / "legacy.csv"
    legacy_columns = evidence.columns()
    legacy_columns.pop("graphic_grg")
    pd.DataFrame([{"idx": 8, **legacy_columns}]).to_csv(legacy, index=False)
    assert read_graphic_evidence(legacy)[8].grg is None


def test_corrupt_grg_csv_payload_fails_closed(tmp_path):
    evidence = GraphicEvidence(domain="attitude", status="resolved")
    columns = evidence.columns()
    columns["graphic_grg"] = "{not-valid-json"
    path = tmp_path / "corrupt.csv"
    pd.DataFrame([{"idx": 9, **columns}]).to_csv(path, index=False)
    with pytest.raises(ValueError, match="Invalid graphic_grg JSON"):
        read_graphic_evidence(path)


def test_grg_envelope_does_not_change_decision_fusion():
    base = GraphicEvidence(
        domain="attitude", status="resolved", semantic="片理产状",
        form="double_strike_dip", source="subgraph_geometry",
        visual_family="double_strike_dip", visual_status="resolved",
        visual_semantic="片理产状", eligibility="eligible", guard="sha256")
    enriched = GraphicEvidence(
        domain=base.domain, status=base.status, semantic=base.semantic,
        form=base.form, source=base.source, visual_family=base.visual_family,
        visual_status=base.visual_status, visual_semantic=base.visual_semantic,
        eligibility=base.eligibility, guard=base.guard,
        grg={"schema": "geosciml4china/grg-evidence/v1", "candidates": []})
    assert decision_with_graphic({}, "GZBBGA", "202007", base) == \
        decision_with_graphic({}, "GZBBGA", "202007", enriched)
