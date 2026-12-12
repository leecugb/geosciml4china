# -*- coding: utf-8 -*-
"""Mandatory effective-linestyle compatibility for fault entity grouping."""
import pandas as pd
import pytest

from geosciml4china.calibrate.entities import (
    line_style_compatible, line_style_of, require_line_style_fields)


def test_linestyle_requires_same_main_and_aux_codes():
    base = {"linetype": 1, "aux_linetype": 0, "aux_flag": 0, "width": 0.3}
    assert line_style_compatible(base, dict(base))
    assert not line_style_compatible(base, dict(base, linetype=2))
    assert not line_style_compatible(base, dict(base, aux_linetype=1))


def test_aux_flag_zeroes_phantom_aux_before_grouping_comparison():
    solid = {"linetype": 1, "aux_linetype": 0, "aux_flag": 0}
    flagged = {"linetype": 1, "aux_linetype": 99, "aux_flag": 1}
    assert line_style_of(flagged) == (1, 0)
    assert line_style_compatible(solid, flagged)


def test_width_is_not_part_of_linestyle_grouping_constraint():
    a = {"linetype": 1, "aux_linetype": 0, "aux_flag": 0, "width": 0.3}
    b = {"linetype": 1, "aux_linetype": 0, "aux_flag": 0, "width": 0.8}
    # 线宽属于独立级别轴，不能借线形约束混淆断层级别。
    assert line_style_compatible(a, b)


def test_missing_style_fields_default_to_zero_without_creating_difference():
    assert line_style_of({}) == (0, 0)
    assert line_style_compatible({}, {"linetype": 0, "aux_linetype": 0})


def test_native_grouping_fails_closed_when_style_channels_are_stripped_or_null():
    with pytest.raises(RuntimeError, match="lacks native line-style fields"):
        require_line_style_fields(pd.DataFrame({"GZEEB": ["01", "02"]}))
    frame = pd.DataFrame({"linetype": [1, 2], "aux_linetype": [0, None],
                          "aux_flag": [0, 0]})
    with pytest.raises(RuntimeError, match="null native line-style values"):
        require_line_style_fields(frame)


def test_native_grouping_accepts_complete_style_channels_even_when_styles_differ():
    frame = pd.DataFrame({"linetype": [1, 2], "aux_linetype": [0, 0],
                          "aux_flag": [0, 0]})
    require_line_style_fields(frame)
    assert not line_style_compatible(frame.iloc[0], frame.iloc[1])
