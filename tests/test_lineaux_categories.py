"""Line-layer category declarations remain scoped and fail closed."""
import pytest

from geosciml4china.calibrate.lineaux import line_aux_categories


def test_default_line_aux_categories_preserve_legacy_contract():
    assert line_aux_categories({}) == {"断层性质"}
    assert line_aux_categories(None) == {"断层性质"}


def test_sheet_category_aliases_accept_native_auxiliary_category():
    assert line_aux_categories({"categories": ["断层性质", "断层辅助"]}) == {
        "断层性质", "断层辅助"}
    assert line_aux_categories({"category_aliases": ["断层辅助"]}) == {"断层辅助"}
    assert line_aux_categories({"categories": "断层辅助"}) == {"断层辅助"}


def test_blank_line_aux_categories_fail_closed():
    with pytest.raises(ValueError, match="must not be empty"):
        line_aux_categories({"categories": []})
    with pytest.raises(ValueError, match="must not be empty"):
        line_aux_categories({"categories": ["", "  "]})


def test_invalid_line_aux_category_type_fails_closed():
    with pytest.raises(ValueError, match="string or string array"):
        line_aux_categories({"categories": 123})
