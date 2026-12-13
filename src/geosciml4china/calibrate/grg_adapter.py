"""Attach GRG candidates to established attitude graphic evidence.

This is a narrow evidence adapter, not an independent native-geometry classifier.
The descriptor comes from the existing attitude classifier, so GRG output cannot
be used as independent corroboration of that classifier. It never changes product
semantics, evidence status, candidates, Codebook projections, GML, or Lite views.
"""
from __future__ import annotations

import os
from typing import Any, Mapping

from ..grg import EVIDENCE_SCHEMA, get_default_grammar


DESCRIPTOR_SOURCE = "established_attitude_classifier"
GRAMMAR_REFERENCE = "packaged:geospatial_expressions.json"


def _ablation_tokens() -> frozenset[str]:
    return frozenset(x.strip() for x in os.environ.get("G4C_ABLATE", "").split(",")
                     if x.strip())


def grg_enabled() -> bool:
    return "grg" not in _ablation_tokens()


def cache_key() -> tuple[bool, str]:
    """Keep cached evidence isolated by ablation state and grammar identity."""
    if not grg_enabled():
        return False, ""
    try:
        return True, get_default_grammar().sha256
    except Exception as exc:
        return True, f"unavailable:{type(exc).__name__}"


def _descriptor(classified) -> dict[str, Any] | None:
    """Translate only established forms; unknown forms remain not applicable."""
    forms = {
        "strike_dip": (1, "solid"),
        "double_strike_dip": (2, "solid"),
        "wavy_strike_dip": (1, "wavy"),
    }
    setting = forms.get(str(classified.form or ""))
    if setting is None:
        return None
    n_rails, rhythm = setting
    return {
        "main_rhythm": rhythm,
        "n_rails": n_rails,
        "n_tick_groups": 1,
        "tick_groups": [{"count": 1, "side": "unknown"}],
        "n_arrows": 0,
        "n_triangles": 0,
        "visual_form": classified.form,
    }


def _base_envelope(grammar, visual_form: str) -> dict[str, Any]:
    return {
        "schema": EVIDENCE_SCHEMA,
        "grammar_hash": grammar.sha256,
        "grammar_reference": GRAMMAR_REFERENCE,
        "descriptor_source": DESCRIPTOR_SOURCE,
        "evidence_gate_status": "not_evaluated",
        "visual_form": visual_form,
        "candidates": [],
    }


def evaluate_attitude(classified) -> dict[str, Any] | None:
    """Return an evidence-only GRG envelope, or None under explicit ablation."""
    if not grg_enabled():
        return None
    grammar = get_default_grammar()
    envelope = _base_envelope(grammar, str(classified.form or ""))
    descriptor = _descriptor(classified)
    if descriptor is None:
        envelope["status"] = "not_applicable"
        return envelope
    matches = grammar.evaluate(descriptor)
    envelope.update({
        "status": "matched" if matches else "no_match",
        "descriptor": descriptor,
        "candidates": [match.to_dict() for match in matches],
    })
    return envelope


def evaluate_attitude_safe(classified) -> dict[str, Any] | None:
    """Isolate GRG failures from native decode and established visual semantics."""
    if not grg_enabled():
        return None
    try:
        return evaluate_attitude(classified)
    except Exception as exc:
        return {
            "schema": EVIDENCE_SCHEMA,
            "grammar_hash": "",
            "grammar_reference": GRAMMAR_REFERENCE,
            "descriptor_source": DESCRIPTOR_SOURCE,
            "evidence_gate_status": "not_evaluated",
            "visual_form": str(classified.form or ""),
            "status": "error",
            "error": f"{type(exc).__name__}: {exc}",
            "candidates": [],
        }
