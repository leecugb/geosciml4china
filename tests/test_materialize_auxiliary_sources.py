"""Legacy auxiliary-profile paths fall back to current auxchain products."""
from pathlib import Path

from geosciml4china.semantics.materialize import _resolve_profile_artifact


def test_auxiliary_artifact_alias_and_code_fallback(tmp_path):
    profile = {"sheet": "kurgan", "assoc_csv": "fault_aux_point_association.csv"}
    alias_root = tmp_path / "alias"
    (alias_root / "data").mkdir(parents=True)
    (alias_root / "data" / "fault_aux_kurgan.csv").write_text("aux_idx\n", encoding="utf-8")
    resolved, audit = _resolve_profile_artifact(
        alias_root, profile, "assoc_csv", "fault_aux_point_association.csv", "fault_aux_{}.csv")
    assert resolved == alias_root / "data" / "fault_aux_kurgan.csv"
    assert audit["fallback_used"] is True
    assert audit["resolved"] == "data/fault_aux_kurgan.csv"

    code_root = tmp_path / "code"
    (code_root / "data").mkdir(parents=True)
    (code_root / "data" / "fault_aux_J43C001002.csv").write_text("aux_idx\n", encoding="utf-8")
    resolved, audit = _resolve_profile_artifact(
        code_root, profile, "assoc_csv", "fault_aux_point_association.csv", "fault_aux_{}.csv")
    assert resolved == code_root / "data" / "fault_aux_J43C001002.csv"
    assert audit["candidates"] == [
        "fault_aux_point_association.csv", "fault_aux_kurgan.csv", "fault_aux_J43C001002.csv"]


def test_declared_auxiliary_artifact_wins_and_missing_is_audited(tmp_path):
    profile = {"sheet": "kurgan", "assoc_csv": "legacy_assoc.csv"}
    (tmp_path / "legacy_assoc.csv").write_text("aux_idx\n", encoding="utf-8")
    (tmp_path / "fault_aux_kurgan.csv").write_text("aux_idx\n", encoding="utf-8")
    resolved, audit = _resolve_profile_artifact(
        tmp_path, profile, "assoc_csv", "fault_aux_point_association.csv", "fault_aux_{}.csv")
    assert resolved == tmp_path / "legacy_assoc.csv"
    assert audit["fallback_used"] is False

    missing_root = tmp_path / "missing"
    missing_root.mkdir()
    resolved, audit = _resolve_profile_artifact(
        missing_root, profile, "assoc_csv", "fault_aux_point_association.csv", "fault_aux_{}.csv")
    assert resolved is None
    assert audit["missing"] is True
    assert audit["resolved"] == ""
