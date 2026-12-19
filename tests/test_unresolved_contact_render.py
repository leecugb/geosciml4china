"""Unresolved Contact geometry remains visible without acquiring semantic styling."""
from __future__ import annotations

import geopandas as gpd
from matplotlib import pyplot as plt
from shapely.geometry import LineString

from geosciml4china.render.pdf_writer import render_line_layer

MAPPING = {
    "line_layers": {
        "LDZOFBA002.WL": {
            "role": "boundary", "type_field": "sem_label",
            "line_styles": {
                "整合接触": {"rgb": [40, 40, 40], "width": 0.3, "style": "solid"},
            },
        }
    }
}


def _frame(contact_type, label):
    return gpd.GeoDataFrame([{
        "sem_label": label, "contactType": contact_type, "status": "normal",
        "younger_side": None, "contact_id": "02.1",
        "geometry": LineString([(0, 0), (1, 1)]),
    }], geometry="geometry", crs="EPSG:4326")


def test_unresolved_contact_uses_neutral_solid_line_and_records_evidence():
    fig, ax = plt.subplots()
    evidence = {}
    try:
        render_line_layer(
            ax, _frame("unknown", "02"), MAPPING, "LDZOFBA002.WL",
            render_evidence=evidence,
        )
        assert len(ax.lines) == 1
        assert ax.lines[0].get_linestyle() == "-"
        record = evidence["unresolved_contacts"][0]
        assert record["render_mode"] == "neutral_unresolved"
        assert record["semantic"] == ""
        assert record["display_label"] == "02"
        assert record["rgb"] == [110, 110, 110]
    finally:
        plt.close(fig)


def test_missing_style_for_decided_contact_is_not_mislabelled_as_unresolved():
    fig, ax = plt.subplots()
    evidence = {}
    try:
        render_line_layer(
            ax, _frame("angular_unconformable_contact", "角度不整合"),
            MAPPING, "LDZOFBA002.WL", render_evidence=evidence,
        )
        assert len(ax.lines) == 0
        assert "unresolved_contacts" not in evidence
        record = evidence["missing_semantic_styles"][0]
        assert record["render_mode"] == "missing_style_not_drawn"
        assert record["semantic"] == "角度不整合"
        assert record["contactType"] == "angular_unconformable_contact"
    finally:
        plt.close(fig)
