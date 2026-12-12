"""Fold rendering must fail closed for pending semantics and closed geometry."""
import geopandas as gpd
import matplotlib
import pytest
from shapely.geometry import LineString

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from geosciml4china.render.adapters import adapt_folds
from geosciml4china.render.pdf_writer import render_fold_layer


OPEN = [(74.0, 42.0), (74.01, 42.0), (74.02, 42.001)]
CLOSED = [(74.0, 42.0), (74.01, 42.0), (74.01, 42.01),
          (74.0, 42.01), (74.0, 42.0)]


def _frame(*, profile=None, code=None, closed=False, name="测试褶皱"):
    row = {"name": name, "geometry": LineString(CLOSED if closed else OPEN)}
    if profile is not None:
        row["fold_class"] = profile
        row["feature_id"] = "fold/test.1"
    if code is not None:
        row["GZCE"] = code
    return gpd.GeoDataFrame([row], geometry="geometry", crs="EPSG:4326")


def _draw(gdf):
    fig, ax = plt.subplots()
    evidence = {}
    render_fold_layer(ax, gdf, render_evidence=evidence)
    result = (len(ax.patches), len(ax.lines), evidence["folds"])
    plt.close(fig)
    return result


@pytest.mark.parametrize(("profile", "patches", "lines", "mode"), [
    ("anticline", 1, 6, "anticline_open_axis"),
    ("syncline", 6, 6, "syncline_open_axis"),
    ("", 0, 1, "neutral_pending"),
])
def test_semantic_fold_profile_is_explicitly_tristate(profile, patches, lines, mode):
    got_patches, got_lines, records = _draw(_frame(profile=profile))
    assert (got_patches, got_lines) == (patches, lines)
    assert records[0]["render_mode"] == mode
    assert records[0]["profile"] == ("pending" if not profile else profile)
    if not profile:
        assert records[0]["directional_arrow_lines"] == 0


@pytest.mark.parametrize("profile", ["anticline", "syncline", ""])
def test_closed_fold_never_enters_open_axis_symbol_branch(profile):
    patches, lines, records = _draw(_frame(profile=profile, closed=True, name="穹隆"))
    assert (patches, lines) == (0, 1)
    assert records[0]["render_mode"] == "neutral_closed"
    assert records[0]["geometry_closure"] == "closed"
    assert records[0]["directional_arrow_lines"] == 0
    assert records[0]["lens_patches"] == 0


def test_legacy_unknown_code_does_not_fall_through_to_anticline():
    patches, lines, records = _draw(_frame(code="25"))
    assert (patches, lines) == (0, 1)
    assert records[0]["profile"] == "pending"
    assert records[0]["render_mode"] == "neutral_pending"


def test_legacy_decided_open_axis_is_unchanged():
    patches, lines, records = _draw(_frame(code="02"))
    assert (patches, lines) == (1, 6)
    assert records[0]["render_mode"] == "anticline_open_axis"


def test_lite_pending_dome_keeps_identity_and_neutral_closed_geometry():
    feature = {
        "type": "Feature",
        "properties": {
            "identifier": {"value": "https://example.org/fold/8"},
            "label": "穹隆",
            "profile": "pending",
        },
        "geometry": {"type": "LineString", "coordinates": CLOSED},
    }
    gdf, report = adapt_folds([feature])
    assert report["count"] == 1
    assert gdf.iloc[0]["fold_class"] == ""
    assert gdf.iloc[0]["feature_id"] == "https://example.org/fold/8"

    fig, ax = plt.subplots()
    evidence = {}
    render_fold_layer(ax, gdf, render_evidence=evidence)
    assert len(ax.patches) == 0
    assert len(ax.lines) == 1
    line = ax.lines[0]
    assert list(line.get_xdata()) == [p[0] for p in CLOSED]
    assert list(line.get_ydata()) == [p[1] for p in CLOSED]
    rec = evidence["folds"][0]
    assert rec["feature_id"] == "https://example.org/fold/8"
    assert rec["name"] == "穹隆"
    assert rec["profile"] == "pending"
    assert rec["render_mode"] == "neutral_closed"
    assert rec["directional_arrow_lines"] == 0
    plt.close(fig)
