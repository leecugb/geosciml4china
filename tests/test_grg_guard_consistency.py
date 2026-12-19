"""GRG evidence envelopes must reflect native registry guard outcomes."""
from __future__ import annotations

from pathlib import Path

import pytest

from geosciml4china.calibrate.graphics import GraphicConfig, GraphicSemanticResolver


def _slib() -> Path:
    testing = pytest.importorskip("pymapgis.testing")
    root = Path(testing.slib_path())
    if not (root / "Subgraph.lib").is_file():
        pytest.skip("SLIB fixture unavailable")
    return root


def test_valid_attitude_registry_guard_preserves_grg_match():
    root = _slib()
    resolver = GraphicSemanticResolver.from_config(GraphicConfig(slib_dir=str(root)))
    baseline = resolver.attitude(1245, point_type=1)
    assert baseline.status == "resolved"
    config = GraphicConfig(slib_dir=str(root), symbol_semantics={
        "1245": {"sha256": baseline.fingerprint, "form": baseline.form,
                 "semantic": "地层产状"},
    })
    evidence = GraphicSemanticResolver.from_config(config).attitude(1245, point_type=1)
    assert evidence.status == "resolved"
    assert evidence.grg["status"] == "matched"


def test_registry_signature_mismatch_marks_grg_envelope_guard_rejected():
    root = _slib()
    config = GraphicConfig(slib_dir=str(root), symbol_semantics={
        "1245": {"sha256": "0" * 64, "form": "strike_dip", "semantic": "地层产状"},
    })
    evidence = GraphicSemanticResolver.from_config(config).attitude(1245, point_type=1)
    assert evidence.status == "signature_mismatch"
    assert evidence.guard == ""
    assert evidence.grg["status"] == "guard_rejected"
    assert evidence.grg["match_status"] == "matched"
    assert evidence.grg["native_evidence_status"] == "signature_mismatch"
    assert evidence.grg["evidence_gate_status"] == "not_evaluated"
