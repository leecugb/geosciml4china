"""Rejected activity candidates are gate outcomes, not independent conflicts."""
from geosciml4china.calibrate.codebook import _inheritance_conflict
from geosciml4china.calibrate.decisions import DecisionRecord
from geosciml4china.calibrate.gzeeb import should_register_inheritance_conflict


def test_rejected_activity_does_not_register_new_inheritance_conflict():
    row = {"structural_type": "活动断层", "graphic_visual_status": "ambiguous",
           "graphic_semantic": "", "graphic_guard": ""}
    assert not should_register_inheritance_conflict(row, "推测断层")
    assert not should_register_inheritance_conflict(row, "走滑断层")


def test_supported_activity_or_other_conflicts_remain():
    supported = {"structural_type": "活动断层", "graphic_semantic": "活动断层",
                 "graphic_status": "resolved", "graphic_guard": "visual_form"}
    assert should_register_inheritance_conflict(supported, "推测断层")
    ordinary = {"structural_type": "逆断层", "graphic_visual_status": "ambiguous"}
    assert should_register_inheritance_conflict(ordinary, "正断层")
    assert not should_register_inheritance_conflict(ordinary, "逆断层")
    assert not should_register_inheritance_conflict(
        {"structural_type": "断层泛称"}, "逆断层")


def _record(conflict_refs):
    return DecisionRecord(
        domain="GZEEB", feature_id=59, native_code="11", calibrated_code="11",
        own_segment_semantic="活动断层", self_support_semantic="活动断层",
        semantic="", status="unresolved", source="unresolved", relation="tension",
        review_required=True, conflict_refs=tuple(conflict_refs),
        evidence_refs=("native-098#59",)).with_hash()


def test_rejected_activity_does_not_create_codebook_inheritance_conflict():
    record = _record(["activity_linetype_required"])
    assert _inheritance_conflict(record, "走滑断层", "GZEEB") == (False, "")
    # An inherited activity product still cannot bypass its own line-style gate.
    conflict, _ = _inheritance_conflict(record, "活动断层", "GZEEB")
    assert conflict


def test_other_open_conflicts_survive_activity_gate_filter():
    record = _record(["activity_linetype_required", "fault_name_priority_contradiction"])
    conflict, reason = _inheritance_conflict(record, "走滑断层", "GZEEB")
    assert conflict and "开放conflict_refs" in reason
