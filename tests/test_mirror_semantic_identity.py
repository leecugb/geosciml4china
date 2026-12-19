"""C6 must compare product semantics by stable feature identity, not counts."""
from __future__ import annotations

from geosciml4china.render.mirror import semantic_identity_mismatches


def test_swapped_fault_semantics_are_caught_per_feature():
    expected = {"F001.1": "逆断层", "F002.1": "正断层"}
    actual = {"F001.1": "正断层", "F002.1": "逆断层"}
    issues = semantic_identity_mismatches(actual, expected)
    assert [item["id"] for item in issues] == ["F001.1", "F002.1"]
    assert all(item["kind"] == "mismatch" for item in issues)


def test_missing_and_extra_contact_ids_are_explicit():
    expected = {"04.1": "整合接触", "04.2": "角度不整合"}
    actual = {"04.2": "角度不整合", "04.3": "侵入接触"}
    issues = semantic_identity_mismatches(actual, expected)
    assert {(item["id"], item["kind"]) for item in issues} == {
        ("04.1", "missing_actual"), ("04.3", "extra_actual")}
