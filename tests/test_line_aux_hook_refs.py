"""098 hook evidence must remain traceable in DecisionRecords."""
import pandas as pd
import pytest

from geosciml4china.calibrate.decisions import line_aux_hook_evidence_refs


def test_line_aux_hook_refs_bind_segment_and_native_hook(tmp_path):
    path = tmp_path / "_line_aux_slip_K44C001003.csv"
    pd.DataFrame([
        {"hook_id": "118", "fault": "F039", "seg": "43", "sense": "右行"},
        {"hook_id": "116", "fault": "F036", "seg": "64", "sense": "左行"},
    ]).to_csv(path, index=False)
    refs = line_aux_hook_evidence_refs(tmp_path, "K44C001003")
    assert refs[43] == [
        "_line_aux_slip_K44C001003.csv#118（右行；LDZOFBB098.WL#118）"]
    assert refs[64] == [
        "_line_aux_slip_K44C001003.csv#116（左行；LDZOFBB098.WL#116）"]


def test_missing_line_aux_table_is_legal(tmp_path):
    assert line_aux_hook_evidence_refs(tmp_path, "K44C001003") == {}


def test_line_aux_missing_columns_fail_closed(tmp_path):
    path = tmp_path / "_line_aux_slip_K44C001003.csv"
    pd.DataFrame([{"fault": "F039", "sense": "右行"}]).to_csv(path, index=False)
    with pytest.raises(ValueError, match="missing line-aux hook columns"):
        line_aux_hook_evidence_refs(tmp_path, "K44C001003")


def test_line_aux_invalid_segment_and_blank_hook_fail_closed(tmp_path):
    path = tmp_path / "_line_aux_slip_K44C001003.csv"
    pd.DataFrame([{"hook_id": "118", "seg": "bad", "sense": "右行"}]).to_csv(path, index=False)
    with pytest.raises(ValueError, match="invalid line-aux hook segment"):
        line_aux_hook_evidence_refs(tmp_path, "K44C001003")
    pd.DataFrame([{"hook_id": "", "seg": "43", "sense": "右行"}]).to_csv(path, index=False)
    with pytest.raises(ValueError, match="blank line-aux hook_id"):
        line_aux_hook_evidence_refs(tmp_path, "K44C001003")
