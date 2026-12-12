"""Sheet-wide polygon MappedFeature identity tests."""
import pandas as pd

from geosciml4china.convert.ids import polygon_mf_ids


def test_polygon_ids_do_not_restart_for_same_unit_in_another_layer():
    frame = pd.DataFrame([
        {"QDUECC": "D2a2", "_src_file": "LDZOFBB001.WP"},
        {"QDUECC": "D2a2", "_src_file": "LDZOFBB001.WP"},
        {"QDUECC": "D2a2", "_src_file": "LDZOFBB004.WP"},
        {"QDUECC": "D1k1", "_src_file": "LDZOFBB001.WP"},
        {"QDUECC": "D1k1", "_src_file": "LDZOFBB003.WP"},
    ])
    result = polygon_mf_ids(frame, {"D2a2": "D2a2", "D1k1": "D1k1"})
    assert result == ["D2a2.1", "D2a2.2", "D2a2.3", "D1k1.1", "D1k1.2"]
    assert len(result) == len(set(result))


def test_single_layer_unit_ordinals_are_unchanged():
    frame = pd.DataFrame([
        {"QDUECC": "Q", "_src_file": "LDZOFBB001.WP"},
        {"QDUECC": "Q", "_src_file": "LDZOFBB001.WP"},
        {"QDUECC": "K", "_src_file": "LDZOFBB001.WP"},
    ])
    assert polygon_mf_ids(frame, {"Q": "Q", "K": "K"}) == ["Q.1", "Q.2", "K.1"]
