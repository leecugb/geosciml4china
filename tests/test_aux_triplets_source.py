"""Auxchain triplet source selection must follow one current production epoch."""
import os
from pathlib import Path

import pandas as pd

from geosciml4china.convert import sources


def _write(path: Path, form: str):
    a = "1797/1798" if form == "a-b-a" else "1797"
    pd.DataFrame([{
        "fault_id": "F096", "src": "chain_extracted", "a1281": a,
        "a1894": "1765", "sides_1281": "1.0", "side_1894": "-1.0",
        "span_m": "523", "verdict": "逆断层产状点", "form": form,
        "gzeeb_check": "互证",
    }]).to_csv(path, index=False, encoding="utf-8-sig")


def _configure(monkeypatch, tmp_path):
    legacy = tmp_path / "_fault_triplets_detail.csv"
    current = tmp_path / "_fault_triplets_test.csv"
    _write(legacy, "a-b-a")
    _write(current, "a-b")
    monkeypatch.setattr(sources.config, "AUX_TRIPLETS_CSV", legacy)
    monkeypatch.setattr(sources.config, "SHEET_ROOT", tmp_path)
    monkeypatch.setattr(sources.config, "SHEET_KEY", "test")
    return legacy, current


def test_newest_auxchain_form_is_used_instead_of_legacy_detail(
        monkeypatch, tmp_path):
    legacy, current = _configure(monkeypatch, tmp_path)
    os.utime(legacy, (100, 100))
    os.utime(current, (200, 200))
    result = sources.read_aux_triplets()
    assert result[1765]["form"] == "a-b"
    assert result[1765]["a1281"] == "1797"


def test_newer_legacy_detail_is_not_displaced_by_stale_auxchain(
        monkeypatch, tmp_path):
    legacy, current = _configure(monkeypatch, tmp_path)
    os.utime(legacy, (300, 300))
    os.utime(current, (200, 200))
    result = sources.read_aux_triplets()
    assert result[1765]["form"] == "a-b-a"
    assert result[1765]["a1281"] == "1797/1798"


def test_missing_optional_aux_paths_return_empty_results(monkeypatch):
    monkeypatch.setattr(sources.config, "AUX_PAIRS_CSV", None)
    monkeypatch.setattr(sources.config, "AUX_TRIPLETS_CSV", None)
    monkeypatch.setattr(sources.config, "SHEET_KEY", "new-sheet")
    assert sources.read_aux_pairs() == ({}, {})
    assert sources.read_aux_triplets() == {}


def test_current_triplets_are_discovered_without_legacy_path(monkeypatch, tmp_path):
    current = tmp_path / "_fault_triplets_test.csv"
    _write(current, "a-b")
    monkeypatch.setattr(sources.config, "AUX_TRIPLETS_CSV", None)
    monkeypatch.setattr(sources.config, "SHEET_ROOT", tmp_path)
    monkeypatch.setattr(sources.config, "SHEET_KEY", "test")
    result = sources.read_aux_triplets()
    assert result[1765]["form"] == "a-b"
    assert result[1765]["fault_id"] == "F096"
