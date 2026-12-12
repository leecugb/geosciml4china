"""Fault-contact ruling consumes only strict overlap evidence."""
from geosciml4china.calibrate.fault_overlap import FaultOverlapEvidence
from geosciml4china.calibrate.gzbd import fault_contact_coincidence_rule


def exact_evidence():
    return FaultOverlapEvidence(
        "exact_shared", boundary_length_m=5.0, candidate_coverage=1.0,
        exact_shared_length_m=5.0, exact_coverage=1.0,
        tight_coverage=1.0, max_distance_m=0.0)


def test_fault_contact_rule_requires_strict_spatial_evidence():
    rule = fault_contact_coincidence_rule(exact_evidence())
    assert rule["verdict"] == "标定通过"
    assert rule["rule_contact"] == "断层接触（断裂界线）"
    assert rule["expected"] == "10"
    assert "精确共享5.000m" in rule["rule_pair"]
    assert "线型/编码语义未解析" in rule["rule_pair"]


def test_candidate_coverage_or_float_alone_cannot_trigger_fault_contact():
    proximity = FaultOverlapEvidence(
        "proximity_only", boundary_length_m=5.0, candidate_coverage=1.0)
    assert fault_contact_coincidence_rule(proximity) is None
    assert fault_contact_coincidence_rule(None) is None
    assert fault_contact_coincidence_rule(1.0) is None


def test_persisted_fault_overlap_columns_are_revalidated_and_referenced():
    from geosciml4china.calibrate.fault_overlap import (
        fault_overlap_columns_confirmed, fault_overlap_evidence_refs)
    exact = {
        "fault_overlap_status": "exact_shared", "fault_boundary_length_m": 5.0,
        "fault_exact_shared_length_m": 5.0, "fault_exact_coverage": 1.0,
        "fault_matched_refs": "FBA003:7|FBA003:9",
    }
    assert fault_overlap_columns_confirmed(exact)
    assert fault_overlap_evidence_refs(exact) == (
        "fault_overlap:exact_shared", "FBA003:7", "FBA003:9")

    proximity = dict(exact, fault_overlap_status="proximity_only",
                     fault_candidate_coverage=1.0)
    assert not fault_overlap_columns_confirmed(proximity)
    assert fault_overlap_evidence_refs(proximity) == ()

    tight = {
        "fault_overlap_status": "tight_coincident", "fault_boundary_length_m": 5.0,
        "fault_tight_coverage": 0.95, "fault_outside_2m_length_m": 0.0,
        "fault_matched_refs": "7",
    }
    assert fault_overlap_columns_confirmed(tight)
    assert fault_overlap_evidence_refs(tight) == (
        "fault_overlap:tight_coincident", "FBA003:7")
    assert not fault_overlap_columns_confirmed(
        dict(tight, fault_outside_2m_length_m=0.01))
