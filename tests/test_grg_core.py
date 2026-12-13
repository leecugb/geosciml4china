"""GRG core loading, matching, provenance and ranking contracts."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json

import pytest

from geosciml4china.grg import (
    Grammar,
    GrammarValidationError,
    composite_score,
    get_default_grammar,
)


def _fault_descriptor(relation="same_side"):
    return {
        "main_rhythm": "solid",
        "n_tick_groups": 2,
        "tick_groups": [{"count": 2, "side": "above"}, {"count": 2, "side": "above"}],
        "n_arrows": 1,
        "arrow_tick_relation": relation,
    }


def test_default_grammar_is_packaged_and_hash_is_canonical():
    grammar = get_default_grammar()
    assert len(grammar) == 27
    assert sum(x.native_refs.get("native_fillgrph_ref") is not None
               for x in grammar.expressions) == 6
    canonical = json.dumps(
        grammar.payload, ensure_ascii=False, sort_keys=True,
        separators=(",", ":")).encode("utf-8")
    assert grammar.sha256 == hashlib.sha256(canonical).hexdigest()
    assert sum(x.ruling_ref == "semantic_geometric_fit_pending_page_confirmation"
               for x in grammar.expressions) == 9


def test_fault_side_relations_produce_distinct_candidates():
    grammar = get_default_grammar()
    normal = grammar.evaluate(_fault_descriptor("same_side"))
    reverse = grammar.evaluate(_fault_descriptor("opposite_side"))
    assert [x.expression_id for x in normal] == ["GEO-EXPR-NORMAL-FAULT"]
    assert [x.expression_id for x in reverse] == ["GEO-EXPR-REVERSE-FAULT"]
    assert normal[0].status == "candidate"
    assert normal[0].evidence_gate_status == "not_evaluated"
    assert normal[0].native_refs["native_linestyle_ref"]
    assert normal[0].evidence_ref.startswith(
        f"grg://sha256/{grammar.sha256}/expressions/GEO-EXPR-NORMAL-FAULT")
    assert all(x.passed for x in normal[0].constraint_results)


def test_missing_descriptor_fields_fail_closed_without_legacy_fallback():
    grammar = get_default_grammar()
    assert grammar.evaluate({}) == ()
    assert grammar.evaluate({"main_rhythm": "solid"}) == ()


def test_ambiguity_is_returned_not_collapsed():
    grammar = get_default_grammar()
    descriptor = {
        "main_rhythm": "solid", "n_rails": 1, "n_tick_groups": 1,
        "tick_groups": [{"count": 1, "side": "above"}],
        "n_arrows": 0, "n_triangles": 0,
    }
    matches = grammar.evaluate(descriptor)
    ids = {x.expression_id for x in matches}
    assert "GEO-EXPR-BEDDING-ATTITUDE" in ids
    assert "GEO-EXPR-GNEISSIC-ATTITUDE" in ids
    assert len(matches) > 1


def test_declarative_expression_addition_requires_no_evaluator_change():
    base = deepcopy(get_default_grammar().payload)
    base["expressions"].append({
        "id": "GEO-EXPR-TEST-WAVY-EMPTY",
        "semantic": "test-only candidate",
        "pattern": "rail(wavy)",
        "constraints": {"main_rhythm": "wavy", "n_rails": 99},
        "native_subgraph_ref": "test-native-ref",
        "ruling_ref": "test-ruling",
        "evidence_gate": "not evaluated by matcher",
        "tag": "test",
    })
    grammar = Grammar.from_mapping(base, source="test")
    matches = grammar.evaluate({"main_rhythm": "wavy", "n_rails": 99})
    match = next(x for x in matches if x.expression_id == "GEO-EXPR-TEST-WAVY-EMPTY")
    assert match.native_refs["native_subgraph_ref"] == "test-native-ref"
    assert match.ruling_ref == "test-ruling"


def test_pattern_native_reference_and_partial_primitive_overlap_remain_visible():
    grammar = get_default_grammar()
    descriptor = {
        "primitive_types": ["line"],
        "arrangement": "staggered",
        "dominant_period_px": 6.0,
        "n_motifs": 20,
        "region_size": [100, 100],
    }
    matches = grammar.evaluate(descriptor)
    assert matches
    assert all(x.status == "candidate" for x in matches)
    pattern = next(x for x in matches if x.native_refs.get("native_fillgrph_ref"))
    assert pattern.native_refs["native_fillgrph_ref"]


@pytest.mark.parametrize("payload", [
    {"schema": "geosciml4china/geospatial-expression-grammar/v1", "expressions": [
        {"id": "DUP", "semantic": "a", "constraints": {}},
        {"id": "DUP", "semantic": "b", "constraints": {}},
    ]},
    {"schema": "geosciml4china/geospatial-expression-grammar/v1", "expressions": [
        {"id": "MISSING", "semantic": "a"},
    ]},
    {"schema": "wrong", "expressions": []},
    {"schema": "geosciml4china/geospatial-expression-grammar/v1", "expressions": [
        {"id": "EMPTY", "semantic": "match-all", "constraints": {}},
    ]},
    {"schema": "geosciml4china/geospatial-expression-grammar/v1", "expressions": [
        "not-an-object",
    ]},
])
def test_invalid_grammar_fails_closed(payload):
    with pytest.raises(GrammarValidationError):
        Grammar.from_mapping(payload, source="test")


def test_ranking_formula_preserves_soft_semantic_adjustments():
    query = {"arrow_tick_relation": "same_side"}
    mismatch = {"arrow_tick_relation": "opposite_side"}
    unknown = {"arrow_tick_relation": "none"}
    assert composite_score(2.0, 10.0, query, query) == pytest.approx(2.6)
    assert composite_score(2.0, 10.0, query, mismatch) == pytest.approx(14.6)
    assert composite_score(2.0, 10.0, query, unknown) == pytest.approx(2.6)
    strike = {"strike_slip_sense": "sinistral"}
    assert composite_score(2.0, 10.0, strike, strike) == pytest.approx(0.6)
