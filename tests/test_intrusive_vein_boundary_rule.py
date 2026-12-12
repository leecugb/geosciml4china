# -*- coding: utf-8 -*-
"""Attribute-gated exact intrusive-vein boundary evidence."""
from geosciml4china.calibrate.gzbd import (
    intrusive_vein_boundary_rule,
    is_intrusive_vein_name,
)


def evidence(**changes):
    value = {
        "coverage": 1.0,
        "shared_length_m": 281.926,
        "names": ("酸性岩脉",),
        "refs": ("LDZOFBB003.WP:10/CHFCAC=000011",),
    }
    value.update(changes)
    return value


def test_acid_vein_exact_boundary_self_supports_intrusive_contact():
    result = intrusive_vein_boundary_rule(evidence(), side_semantic="整合接触")
    assert result is not None
    assert result["verdict"] == "标定通过"
    assert result["rule_contact"] == "侵入接触"
    assert result["rule_conf"] == "verified"
    assert result["young_side"] == ""
    assert "QDUECD=酸性岩脉" in result["rule_pair"]
    assert "CHFCAC=000011" in result["rule_pair"]
    assert "覆盖100.0%" in result["rule_pair"]


def test_qduecd_must_explicitly_identify_a_vein():
    assert is_intrusive_vein_name("酸性岩脉")
    assert is_intrusive_vein_name("基性脉岩")
    assert not is_intrusive_vein_name("二长花岗岩")
    assert intrusive_vein_boundary_rule(evidence(names=("二长花岗岩",))) is None


def test_low_coverage_and_point_contact_do_not_qualify():
    assert intrusive_vein_boundary_rule(evidence(coverage=0.899999)) is None
    assert intrusive_vein_boundary_rule(evidence(coverage=0.0, shared_length_m=0.0)) is None
    assert intrusive_vein_boundary_rule(evidence(shared_length_m=0.0)) is None


def test_angular_unconformity_has_priority_over_vein_shortcut():
    assert intrusive_vein_boundary_rule(
        evidence(), side_semantic="角度不整合") is None


def test_missing_or_invalid_evidence_fails_closed():
    assert intrusive_vein_boundary_rule(None) is None
    assert intrusive_vein_boundary_rule({}) is None
    assert intrusive_vein_boundary_rule(evidence(coverage="invalid")) is None
    assert intrusive_vein_boundary_rule(evidence(names=())) is None


def test_quaternary_counterevidence_blocks_exact_vein_intrusion():
    # K46/000319 general lesson: an older Neogene vein cannot intrude younger
    # Quaternary cover merely because its native boundary is exactly shared.
    assert intrusive_vein_boundary_rule(evidence(), side_semantic="第四系界线") is None


def test_near_boundary_requires_independent_strict_intrusive_context():
    near = evidence(match_kind="tight_near_boundary", shared_length_m=0.0,
                    near_length_m=281.926, near_tolerance_m=0.1)
    assert intrusive_vein_boundary_rule(near, side_semantic="侵入接触") is not None
    assert intrusive_vein_boundary_rule(near, side_semantic="") is None
    assert intrusive_vein_boundary_rule(near, side_semantic="整合接触") is None
    assert intrusive_vein_boundary_rule(near, side_semantic="第四系界线") is None


def test_ambiguous_near_host_fails_closed():
    near = evidence(match_kind="tight_near_boundary", shared_length_m=0.0,
                    near_length_m=281.926, ambiguous=True)
    assert intrusive_vein_boundary_rule(near, side_semantic="侵入接触") is None
