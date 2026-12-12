"""Exact unit-pair age adjudication restores direction without global rank ordering."""
import json

import pandas as pd
import pytest

from geosciml4china.calibrate.age_adjudications import (
    SCHEMA, apply_younger_side_adjudications)

SHEET = "K44C001003"
YOUNGER = "→C↓1-2→a↑1(阿克沙克组)"
OLDER = "→C↓1→d(大哈拉军山组)"


def registry(root, *, status="adjudicated", source="human_ruling"):
    path = root / "data" / f"younger_side_adjudications_{SHEET}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "schema": SCHEMA, "sheet": SHEET,
        "adjudications": [{
            "older_code": "C1d", "younger_code": "C1-2a1",
            "status": status, "source": source,
            "evidence": "C1-2≈C1.5，位于C1之上；用户确认早期年代判定逻辑",
        }],
    }, ensure_ascii=False), encoding="utf-8")


def report():
    return pd.DataFrame([
        {"idx": 12, "gzbd": "04", "left": YOUNGER, "right": OLDER,
         "young_side": "", "rule_pair": "(线型库图形语义)"},
        {"idx": 34, "gzbd": "04", "left": OLDER, "right": YOUNGER,
         "young_side": "", "rule_pair": "(线型库图形语义)"},
    ])


def test_exact_pair_ruling_assigns_both_directions_and_evidence(tmp_path):
    registry(tmp_path)
    result, audit = apply_younger_side_adjudications(report(), tmp_path, SHEET)
    assert result["young_side"].tolist() == ["left", "right"]
    assert [row["idx"] for row in audit] == [12, 34]
    assert all(row["source"] == "human_ruling" for row in audit)
    assert result["rule_pair"].str.contains(
        "younger_side_adjudications_K44C001003.json#C1d|C1-2a1", regex=False).all()


def test_contrary_existing_direction_fails_closed(tmp_path):
    registry(tmp_path)
    frame = report()
    frame.at[0, "young_side"] = "right"
    with pytest.raises(ValueError, match="conflicts with existing direction"):
        apply_younger_side_adjudications(frame, tmp_path, SHEET)


def test_multi_unit_sides_and_pending_proposals_do_not_apply(tmp_path):
    registry(tmp_path, status="pending")
    frame = report()
    result, audit = apply_younger_side_adjudications(frame, tmp_path, SHEET)
    assert result["young_side"].tolist() == ["", ""]
    assert audit == []
    registry(tmp_path)
    frame.at[0, "left"] = YOUNGER + ";" + OLDER
    result, audit = apply_younger_side_adjudications(frame, tmp_path, SHEET)
    assert result.at[0, "young_side"] == ""
    assert result.at[1, "young_side"] == "right"
    assert len(audit) == 1


def test_absent_registry_leaves_report_unchanged(tmp_path):
    frame = report()
    result, audit = apply_younger_side_adjudications(frame.copy(), tmp_path, SHEET)
    pd.testing.assert_frame_equal(result, frame)
    assert audit == []
