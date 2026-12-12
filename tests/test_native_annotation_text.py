"""WT text-pool content takes precedence over legacy annotation attributes."""
from geosciml4china.calibrate.auxchain import native_annotation_text


def test_annotation_text_pool_is_preferred_without_rewriting_chfced():
    row = {"annotation_text": "65", "CHFCED": "断层性质"}
    assert native_annotation_text(row) == "65"
    assert row["CHFCED"] == "断层性质"


def test_annotation_text_falls_back_to_legacy_chfced():
    assert native_annotation_text({"annotation_text": "", "CHFCED": "40～35"}) == "40～35"
    assert native_annotation_text({"CHFCED": "50"}) == "50"


def test_annotation_text_pool_alias_wins_on_attribute_collision():
    row = {"annotation_text_pool": "65", "annotation_text": "旧派生属性",
           "CHFCED": "断层性质"}
    assert native_annotation_text(row) == "65"
    assert row["annotation_text"] == "旧派生属性"
