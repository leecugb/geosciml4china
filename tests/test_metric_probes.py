"""Metric side-probe geometry and adaptive-scale tests."""
import pytest

from geosciml4china.calibrate.gzbd import (
    adaptive_probe_offsets_m, metric_probe_point)


def test_probe_offset_is_independent_of_tangent_storage_length():
    short = metric_probe_point((0.0, 0.0), (0.001, 0.0), 1, 10.0, 100000.0, 100000.0)
    long = metric_probe_point((0.0, 0.0), (100.0, 0.0), 1, 10.0, 100000.0, 100000.0)
    assert short == pytest.approx((0.0, 0.0001))
    assert long == pytest.approx(short)


def test_probe_offset_uses_metric_left_and_right_unit_normals():
    left = metric_probe_point((0.0, 0.0), (0.0, 2.0), 1, 10.0, 100000.0, 100000.0)
    right = metric_probe_point((0.0, 0.0), (0.0, 2.0), -1, 10.0, 100000.0, 100000.0)
    assert left == pytest.approx((-0.0001, 0.0))
    assert right == pytest.approx((0.0001, 0.0))
    assert metric_probe_point((0, 0), (0, 0), 1, 10, 100000, 100000) is None


def test_short_segments_gain_near_probe_without_changing_long_segment_ranges():
    short = adaptive_probe_offsets_m(57.0969)
    assert short[0] == pytest.approx(5.70969)
    assert short[1:] == (40.0, 100.0, 250.0)
    assert adaptive_probe_offsets_m(2000.0) == (40.0, 100.0, 250.0)
    assert adaptive_probe_offsets_m(0.0) == (40.0, 100.0, 250.0)
