# -*- coding: utf-8 -*-
"""Metric span checks for explicitly adjudicated a-b/a-b-a combinations."""
from shapely.geometry import Point

from geosciml4china.calibrate.auxchain import max_pair_span_m


def test_pair_span_uses_metric_coordinates_without_degree_rounding_error():
    assert max_pair_span_m([Point(0, 0), Point(3, 4)]) == 5.0
    assert round(max_pair_span_m([Point(0, 0), Point(3, 4), Point(8, 4)])) == 9


def test_pair_span_empty_or_single_point_is_zero():
    assert max_pair_span_m([]) == 0.0
    assert max_pair_span_m([Point(1, 2)]) == 0.0
