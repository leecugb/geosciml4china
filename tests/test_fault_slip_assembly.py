# -*- coding: utf-8 -*-
"""Focused F01 regression tests for strike-slip movementSense assembly.

Binds the current component ``src`` tree explicitly before importing
``geosciml4china`` so an older editable install cannot be tested by accident.
All L1 tables and sidecar CSVs are mocked in memory; no native data is read
or written.
"""
from __future__ import annotations

from pathlib import Path
import sys

COMPONENT_SRC = (Path(__file__).resolve().parents[1] / "src").resolve()
sys.path.insert(0, str(COMPONENT_SRC))

import geopandas as gpd
import pandas as pd
import pytest
from lxml import etree
from shapely.geometry import LineString

import geosciml4china
from geosciml4china.calibrate import codebook as cal_codebook
from geosciml4china.calibrate.decisions import DecisionRecord
from geosciml4china.convert import build as c_build
from geosciml4china.convert import codebook as c_codebook
from geosciml4china.convert import config as c_config
from geosciml4china.convert import decisions as c_decisions
from geosciml4china.convert.emit.features import emit_sds

SHEET_KEY = "testkey"
VIRTUAL_ROOT = Path("/virtual/testkey_root")
SENSE_HREF = {
    "sinistral": "http://resource.geosciml.org/classifier/cgi/faultmovementsense/sinistral",
    "dextral": "http://resource.geosciml.org/classifier/cgi/faultmovementsense/dextral",
}
NS = {
    "gsmlb": "http://www.opengis.net/gsml/4.1/GeoSciML-Basic",
    "gsmle": "http://www.opengis.net/gsml/4.1/GeoSciML-Extension",
    "xlink": "http://www.w3.org/1999/xlink",
}


def _norm_path(value) -> str:
    return str(value).replace("\\", "/")


def _hook_row(sense: str, *, idx: int = 1, seg: int = 0) -> dict:
    return {
        "fault_id": "F001", "id1": str(idx), "id2": str(idx + 1),
        "sense": sense, "segs": str(seg),
        "foot_arc1_m": "100", "foot_arc2_m": "200",
    }


def _line_slip_row(sense: str, *, hook_id: str = "LH1", seg: int = 0) -> dict:
    return {"hook_id": hook_id, "fault": "F001", "seg": str(seg), "sense": sense}


def _make_record(*, semantic: str = "断层泛称", status: str = "unresolved",
                 source: str = "unresolved", relation: str = "unresolved",
                 review_required: bool = True, conflict_refs: tuple = ()) -> DecisionRecord:
    return DecisionRecord(
        domain="GZEEB", feature_id=0, native_code="01", calibrated_code="01",
        semantic=semantic, status=status, source=source, relation=relation,
        review_required=review_required, evidence_refs=("_gzeeb_calibration_testkey.csv#0",),
        conflict_refs=tuple(conflict_refs),
    ).with_hash()


def _assemble_and_emit(monkeypatch, *, point_hooks: list[dict] | None,
                       line_slips: list[dict] | None = None,
                       record: DecisionRecord | None = None):
    """Run the real assemble_faults + emit_sds against in-memory sidecars."""
    record = record or _make_record()
    codes = {"GZEEB": {"01": {"semantic": "", "source": "MLE未决", "segs": 0}}}
    cb = {
        "codes": codes,
        "decision_products": {"GZEEB": {"0": cal_codebook._project_record_product(record, codes)}},
    }
    point_df = pd.DataFrame(point_hooks or [])
    line_df = pd.DataFrame(line_slips or [])
    has_point = point_hooks is not None
    has_line = line_slips is not None

    real_exists = Path.exists

    def fake_exists(self: Path) -> bool:
        norm = _norm_path(self)
        if norm.endswith(f"_fault_hooks_{SHEET_KEY}.csv"):
            return has_point
        if norm.endswith(f"_line_aux_slip_{SHEET_KEY}.csv"):
            return has_line
        if _norm_path(VIRTUAL_ROOT) in norm:
            return False
        return real_exists(self)

    def fake_read_csv(path, *args, **kwargs):
        norm = _norm_path(path)
        if norm.endswith(f"_fault_hooks_{SHEET_KEY}.csv"):
            return point_df.copy()
        if norm.endswith(f"_line_aux_slip_{SHEET_KEY}.csv"):
            return line_df.copy()
        raise AssertionError(f"unexpected CSV read in slip test: {path}")

    flt_gdf = gpd.GeoDataFrame([{
        "_src_id": 0, "gzeeb_eff": "01", "GZEEB": "01", "GZEAB": "测试断层",
        "structural_type": record.semantic, "evidence_class": "实测", "GZECE": 30.0,
        "fault_id": "F001", "FEATUREID": "feat0", "GZEHG": "",
        "geometry": LineString([(87.0, 39.0), (87.01, 39.0)]),
    }], geometry="geometry", crs="EPSG:4326")
    empty_aux = gpd.GeoDataFrame({"geometry": []}, geometry="geometry", crs="EPSG:4326")

    class _Store:
        def require(self, domain: str, idx: int) -> DecisionRecord:
            assert (domain, idx) == ("GZEEB", 0)
            return record

    monkeypatch.setattr(c_config, "SHEET_KEY", SHEET_KEY)
    monkeypatch.setattr(c_config, "SHEET_ROOT", VIRTUAL_ROOT)
    monkeypatch.setattr(Path, "exists", fake_exists)
    monkeypatch.setattr(pd, "read_csv", fake_read_csv)
    monkeypatch.setattr(c_codebook, "load", lambda: cb)
    monkeypatch.setattr(c_decisions, "load_store", lambda *a, **kw: _Store())
    monkeypatch.setattr(
        c_build.sources, "read_theme",
        lambda name, optional=False: flt_gdf if name == "faults" else empty_aux)
    monkeypatch.setattr(c_build.sources, "read_aux_assoc", lambda: {})
    monkeypatch.setattr(c_build.sources, "read_aux_pairs", lambda: ({}, {}))
    monkeypatch.setattr(c_build.sources, "read_aux_triplets", lambda: {})
    monkeypatch.setattr(c_build.sources, "read_fault_conflict_details", lambda: {})
    monkeypatch.setattr(c_build.mapping, "sheet_mapping_exists", lambda: False)
    monkeypatch.setattr(c_build.ids, "fault_seg_ordinals", lambda gdf: {0: (0, 1)})
    monkeypatch.setattr(c_build.ids, "measure_point_ids", lambda *a, **kw: {})

    faults = c_build.assemble_faults()
    assert len(faults) == 1
    fault = faults[0]
    element = emit_sds(fault)
    slip_hrefs = [
        el.get("{http://www.w3.org/1999/xlink}href")
        for el in element.findall(".//gsmle:DisplacementValue/gsmle:movementSense", NS)
    ]
    return fault, slip_hrefs


def test_component_src_binding():
    """Guard against importing a stale editable-installed geosciml4china."""
    for module in (geosciml4china, c_build, c_codebook, c_decisions, cal_codebook):
        assert _norm_path(Path(module.__file__).resolve()).startswith(
            _norm_path(COMPONENT_SRC) + "/"), module.__file__


@pytest.mark.parametrize("sense,expected", [("左行", "sinistral"), ("右行", "dextral")])
def test_same_sense_point_hooks_remain_valid(monkeypatch, sense, expected):
    """Two same-sense point hooks on one segment yield one valid slip sense."""
    fault, hrefs = _assemble_and_emit(
        monkeypatch,
        point_hooks=[_hook_row(sense, idx=1), _hook_row(sense, idx=3)],
    )
    assert fault.slip_sense == expected
    assert hrefs == [SENSE_HREF[expected]]


@pytest.mark.parametrize("first,second", [("左行", "右行"), ("右行", "左行")])
def test_same_segment_mixed_point_hooks_emit_no_slip(monkeypatch, first, second):
    """Mixed left/right point hooks on the same segment must fail closed."""
    fault, hrefs = _assemble_and_emit(
        monkeypatch,
        point_hooks=[_hook_row(first, idx=1), _hook_row(second, idx=3)],
    )
    assert fault.slip_sense == ""
    assert hrefs == []


@pytest.mark.parametrize("point_sense,line_sense", [("左行", "右行"), ("右行", "左行")])
def test_cross_channel_conflicts_remain_empty(monkeypatch, point_sense, line_sense):
    """Point-layer vs 098 line-layer sense disagreement stays unresolved."""
    fault, hrefs = _assemble_and_emit(
        monkeypatch,
        point_hooks=[_hook_row(point_sense, idx=1)],
        line_slips=[_line_slip_row(line_sense)],
    )
    assert fault.slip_sense == ""
    assert hrefs == []


@pytest.mark.parametrize("unknown_sense", ["", "不明", "走滑"])
def test_unknown_sense_never_becomes_dextral(monkeypatch, unknown_sense):
    """Non-left/right sense tokens are explicit non-results, never dextral."""
    fault, hrefs = _assemble_and_emit(
        monkeypatch,
        point_hooks=[_hook_row(unknown_sense, idx=1)],
    )
    assert fault.slip_sense == ""
    assert hrefs == []


def test_explicit_negated_strike_slip_ruling_suppresses_emission(monkeypatch):
    """A frozen explicit_feature_negation conflict blocks slip emission."""
    record = _make_record(
        semantic="逆断层", status="review", source="human_ruling",
        relation="tension", review_required=True,
        conflict_refs=("explicit_feature_negation",),
    )
    fault, hrefs = _assemble_and_emit(
        monkeypatch,
        point_hooks=[_hook_row("右行", idx=1)],
        record=record,
    )
    assert fault.slip_sense == ""
    assert hrefs == []


@pytest.mark.parametrize(
    "semantic,expected_faulttype",
    [("逆断层", "reverse_fault"), ("复合断层（逆-右行）", "oblique_slip_fault")],
)
def test_unique_slip_with_compatible_human_reverse_or_oblique_not_suppressed(
        monkeypatch, semantic, expected_faulttype):
    """Human reverse/oblique structure without strike-slip negation keeps slip."""
    record = _make_record(
        semantic=semantic, status="resolved", source="human_ruling",
        relation="human_ruling", review_required=False, conflict_refs=(),
    )
    fault, hrefs = _assemble_and_emit(
        monkeypatch,
        point_hooks=[_hook_row("右行", idx=1), _hook_row("右行", idx=3)],
        record=record,
    )
    assert fault.structural_type == semantic
    assert fault.faulttype_term == expected_faulttype
    assert fault.slip_sense == "dextral"
    assert hrefs == [SENSE_HREF["dextral"]]
