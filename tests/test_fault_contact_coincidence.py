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
