"""Fail-closed Subgraph shape gate for strike-slip-hook semantics."""
import pytest

from geosciml4china.calibrate.glyphcls import hook_shape_gate


def test_two_open_hook_components_are_admitted_with_library():
    assert hook_shape_gate(["hook_component", "hook_glyph"], library_available=True) == \
        (True, "hook_glyph_confirmed")


def test_closed_triangle_1397_is_not_a_hook():
    assert hook_shape_gate(["closed_marker", "closed_marker"], library_available=True) == \
        (False, "non_hook_glyph")
    assert hook_shape_gate(["hook_component", "closed_marker"], library_available=True)[0] is False


def test_complex_and_other_point_symbols_never_bypass_shape_gate():
    for value in ("complex", "strike_dip", "double_tick", "single_stroke", "empty"):
        assert hook_shape_gate([value, value], library_available=True)[0] is False


def test_missing_library_fails_closed_even_for_hook_classes():
    assert hook_shape_gate(["hook_component", "hook_glyph"], library_available=False) == \
        (False, "subgraph_library_unavailable")


def test_missing_or_failed_decode_fails_closed():
    assert hook_shape_gate(["hook_component", ""], library_available=True) == \
        (False, "glyph_decode_unavailable")
    assert hook_shape_gate(["decode_failed", "hook_glyph"], library_available=True)[0] is False


def test_actual_library_distinguishes_triangle_from_open_hook_components():
    try:
        from pymapgis.slib import SubgraphLib
        from pymapgis.testing import slib_path
        from geosciml4china.calibrate.glyphcls import load_glyph_classes
        lib = SubgraphLib(str(slib_path("Subgraph.lib")))
    except (ImportError, FileNotFoundError):
        pytest.skip("bundled Subgraph.lib unavailable")
    classes = load_glyph_classes(lib, ["1397", "238", "239"])
    assert classes == {"1397": "closed_marker", "238": "hook_component", "239": "hook_component"}
    assert hook_shape_gate([classes["1397"], classes["1397"]], library_available=True)[0] is False
    assert hook_shape_gate([classes["238"], classes["239"]], library_available=True)[0] is True
