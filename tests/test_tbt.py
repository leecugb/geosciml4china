"""Independent ductile t-b-t guards and product-axis tests."""
from __future__ import annotations

from types import SimpleNamespace

from geosciml4china.calibrate import tbt
from geosciml4china.convert import model
from geosciml4china.convert.lite.views import sds_view


def valid(**changes):
    values = dict(t1_side=1, t2_side=1, b_side=-1,
                  t1_arc=1000.0, b_arc=5000.0, t2_arc=10000.0,
                  t1_sheet_arm=4500.0, t2_sheet_arm=5500.0,
                  fault_length_m=46000.0, b_direction_measure=3.0)
    values.update(changes)
    return tbt.tbt_verdict(**values)


def test_tbt_accepts_centered_opposite_side_pair_with_strong_direction():
    assert valid() is True
    assert valid(t1_side=-1, t2_side=-1, b_side=1) is True


def test_tbt_rejects_side_center_arm_and_direction_failures():
    assert valid(t2_side=-1) is False
    assert valid(b_side=1) is False
    assert valid(b_arc=11000.0) is False
    assert valid(t1_sheet_arm=199.9) is False
    assert valid(t2_sheet_arm=20000.1) is False
    assert valid(t2_sheet_arm=9000.0, fault_length_m=10000.0) is False
    assert valid(b_direction_measure=45.1) is False


def test_missing_registry_clears_stale_tbt_outputs(monkeypatch, tmp_path):
    monkeypatch.setattr(tbt, "get_sheet", lambda key: SimpleNamespace(root=tmp_path))
    monkeypatch.setattr(tbt, "get_profile", lambda key: SimpleNamespace(
        entities_csv="fault_entities.csv"))
    accepted = tmp_path / "_fault_tbt_K.csv"
    rejected = tmp_path / "_fault_tbt_rejected_K.csv"
    accepted.write_text("stale", encoding="utf-8")
    rejected.write_text("stale", encoding="utf-8")
    result = tbt.calibrate_ductile_tbt("K")
    assert result["note"] == "no_layer"
    assert not accepted.exists() and not rejected.exists()


def test_lite_deformation_style_is_independent_of_fault_type():
    record = model.FaultRec(
        feature_id="F001.1", fault_id="F001", fault_name="F1",
        gzeeb_eff="05", structural_type="逆断层", evidence_class="实测",
        deformation_style="ductile", tbt_ids="TBT01")
    props = sds_view(record)
    assert props["structural_type"] == "逆断层"
    assert props["deformationStyle"] == "ductile"
    assert props["tbt_ids"] == "TBT01"
    assert props["faultType"] == "unknown"


def test_gml_deformation_style_is_structured_and_independent():
    from geosciml4china.convert.emit.features import emit_sds

    record = model.FaultRec(
        feature_id="F001.1", fault_id="F001", fault_name="F1",
        gzeeb_eff="05", structural_type="逆断层", evidence_class="实测",
        faulttype_term="reverse_fault", deformation_style="ductile",
        tbt_ids="TBT01", attitude_note="deformationStyle=ductile（t-b-t：TBT01）")
    element = emit_sds(record)
    nodes = element.xpath("//*[local-name()='deformationStyle']")
    assert len(nodes) == 1
    assert nodes[0].get("{http://www.w3.org/1999/xlink}href").endswith(
        "/deformationstyle/ductile")
    assert nodes[0].get("{http://www.w3.org/1999/xlink}title") == "ductile deformation"
    assert "TBT01" in element.xpath("string(.//*[local-name()='description'])")
    assert element.xpath("//*[local-name()='faultType']")
    assert not element.xpath("//*[local-name()='movementSense']")


def test_gml_blank_deformation_style_emits_no_empty_axis_block():
    from geosciml4china.convert.emit.features import emit_sds

    record = model.FaultRec(
        feature_id="F002.1", fault_id="F002", fault_name="F2",
        gzeeb_eff="05", structural_type="逆断层", evidence_class="实测")
    element = emit_sds(record)
    assert not element.xpath("//*[local-name()='deformationStyle']")
    assert not element.xpath("//*[local-name()='ShearDisplacementStructureDescription']")


def test_native_b_filter_is_string_safe_and_occupancy_aware():
    import pandas as pd
    frame = pd.DataFrame([
        {"fault_id": "F1", "aux_idx": "37", "sub_no": "1894",
         "glyph_identity": "consistent", "direction_status": "unique_support"},
        {"fault_id": "F1", "aux_idx": "38", "sub_no": "1281",
         "glyph_identity": "consistent", "direction_status": "unique_support"},
        {"fault_id": "F1", "aux_idx": "39", "sub_no": "1894",
         "glyph_identity": "consistent", "direction_status": "ambiguous"},
        {"fault_id": "F2", "aux_idx": "40", "sub_no": "1894",
         "glyph_identity": "consistent", "direction_status": "unique_support"},
    ], dtype=str)
    assert tbt.eligible_b_candidates(frame, "F1", {"999"})["aux_idx"].tolist() == ["37"]
    assert tbt.eligible_b_candidates(frame, "F1", {"37"}).empty


def test_ductile_tbt_is_exposed_by_cli():
    from geosciml4china.cli import _DELEGATES
    assert _DELEGATES["ductile-tbt"] == ("geosciml4china.calibrate.tbt", "main")
