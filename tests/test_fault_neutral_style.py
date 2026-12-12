"""Neutral strike-slip terminology must not invent movement direction."""
from geosciml4china.convert.mapping import faulttype_by_semantics
from geosciml4china.render.stylegen_fault import SEMANTIC_TO_VOCAB, VOCAB_DEFAULT


def test_neutral_strike_slip_uses_neutral_key_without_directional_decoration():
    assert faulttype_by_semantics("走滑断层") == "strike_slip_fault"
    key = SEMANTIC_TO_VOCAB["走滑断层"]
    assert key == "strike_slip_fault"
    style = VOCAB_DEFAULT[key]
    assert style["name"] == "走滑断层"
    assert "decoration" not in style
    assert "sense" not in style


def test_explicit_strike_slip_directions_remain_unchanged():
    assert SEMANTIC_TO_VOCAB["左型走滑断层"] == "sinistral_strike_slip_fault"
    assert SEMANTIC_TO_VOCAB["右型走滑断层"] == "dextral_strike_slip_fault"
    assert faulttype_by_semantics("左型走滑断层") == "sinistral_strike_slip_fault"
    assert faulttype_by_semantics("右型走滑断层") == "dextral_strike_slip_fault"
