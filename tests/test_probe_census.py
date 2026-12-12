"""Native category census exposes all candidates without changing default selection."""
import pandas as pd

from geosciml4china.probe import (
    choose_aux_category, fault_aux_category_candidates, line_aux_category_census)


def test_fault_aux_category_candidates_preserve_legacy_choice_and_expose_alternatives():
    wt = pd.DataFrame({
        "CHFCEC": ["断层辅助"] * 4 + ["其他"] * 2 + ["产状注释"],
        "symbol_no": [1281, 1281, 1894, 1894, 1851, 1851, 1894],
    })
    candidates = fault_aux_category_candidates(wt)
    assert candidates[0]["eligible"]
    assert candidates[0]["selection_rule"] == "1281_with_partner"
    assert candidates[0]["b_symbol_raw"] == 1894
    assert candidates[1]["selection_rule"] == "1894_or_1851_census"
    assert candidates[1]["b_symbol_raw"] == 1851
    assert not candidates[2]["eligible"]
    assert choose_aux_category(candidates) == ("断层辅助", 1894)


def test_fault_aux_category_candidates_use_fallback_only_when_no_partner():
    wt = pd.DataFrame({"CHFCEC": ["断层辅助"] * 2, "symbol_no": [1851, 1851]})
    candidates = fault_aux_category_candidates(wt)
    assert choose_aux_category(candidates) == ("断层辅助", 1851)
    empty = fault_aux_category_candidates(pd.DataFrame({"CHFCEC": [], "symbol_no": []}))
    assert choose_aux_category(empty) == ("", 1894)


def test_line_aux_category_census_is_read_only_and_category_agnostic():
    frame = pd.DataFrame({"CHFCCD": ["引线", "蚀变", "断层辅助", "断层辅助"]})
    census = line_aux_category_census(frame)
    assert census == {"present": True, "total": 4,
                      "categories": {"引线": 1, "蚀变": 1, "断层辅助": 2}}
    assert line_aux_category_census(None) == {
        "present": False, "total": 0, "categories": {}}
