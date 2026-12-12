"""Orientation conventions for graphic-resolved attitude measurements.

A fold-hinge attitude is a linear measurement, not a planar foliation.  Its
native glyph has an east-pointing initial axis and MapGIS rotates it
counterclockwise.  These helpers keep calibration, L1 materialization, GML/Lite
and rendering on the same convention without consulting a symbol number.
"""
from __future__ import annotations

import math

FOLD_HINGE_FORM = "fold_hinge_arc_arrow"
FOLD_HINGE_SEMANTIC = "褶皱枢纽产状"
LINEAR_ATTITUDE_FORMS = frozenset({FOLD_HINGE_FORM})
_INITIAL_AZIMUTH = {FOLD_HINGE_FORM: 90.0}  # east, compass azimuth


def is_linear_attitude_form(form) -> bool:
    return str(form or "") in LINEAR_ATTITUDE_FORMS


def structure_kind_for_form(form) -> str:
    return "lineation" if is_linear_attitude_form(form) else "foliation"


def trend_from_ccw_angle(form, angle):
    """Return compass trend from an east-initial, counterclockwise native angle."""
    if not is_linear_attitude_form(form):
        return None
    value = float(angle)
    if not math.isfinite(value):
        raise ValueError("non-finite native attitude angle")
    return (_INITIAL_AZIMUTH[str(form)] - value) % 360.0


def ccw_angle_from_trend(form, trend):
    """Inverse of :func:`trend_from_ccw_angle` for native-style symbol rotation."""
    if not is_linear_attitude_form(form):
        return None
    value = float(trend)
    if not math.isfinite(value):
        raise ValueError("non-finite linear-attitude trend")
    return (_INITIAL_AZIMUTH[str(form)] - value) % 360.0
