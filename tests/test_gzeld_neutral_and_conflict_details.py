"""GZELD=109 neutrality and evidence-specific conflict banner inputs."""
from __future__ import annotations

import pandas as pd
import pytest

from geosciml4china.calibrate.gzeeb import gzeld_semantic_for_review, _kin_consistent
from geosciml4china.convert import sources


def test_109_statistical_pressure_proposal_is_not_counterevidence():
    derived = {"109": "压性"}
    assert gzeld_semantic_for_review("109", {}, {}, {}, derived) == ""
    assert _kin_consistent("左型走滑断层",
                           gzeld_semantic_for_review("109", {}, {}, {}, derived)) is None
    assert _kin_consistent("右型走滑断层",
                           gzeld_semantic_for_review("109", {}, {}, {}, derived)) is None


def test_explicit_109_adjudication_is_allowed_but_derived_is_not():
    assert gzeld_semantic_for_review(
        "109", {"109": "一般"}, {}, {}, {"109": "压性"}) == "一般"
    assert gzeld_semantic_for_review(
        "109", {}, {"109": "人工明确"}, {}, {"109": "压性"}) == "人工明确"
    assert gzeld_semantic_for_review(
        "101", {}, {}, {}, {"101": "压性"}) == "压性"
    assert gzeld_semantic_for_review(
        "102", {}, {}, {"102": "张性"}, {"102": "压性"}) == "张性"


def test_conflict_details_feed_evidence_specific_banners(monkeypatch, tmp_path):
    from geosciml4china.convert import config

    path = tmp_path / "conflicts.csv"
    pd.DataFrame([
        {"fault_id": "F085", "segs": "123", "issue": "运动学待裁",
         "evidence": "自有独立证据待核", "status": "pending_review"},
        {"fault_id": "F085", "segs": "123", "issue": "旧条目",
         "evidence": "不得覆盖前者", "status": "adjudicated"},
        {"fault_id": "F018", "segs": "96", "issue": "已确认矛盾",
         "evidence": "专家确认的原生反证", "status": "confirmed_cartographic_contradiction"},
        {"fault_id": "", "segs": "[43,64]", "issue": "码级提案",
         "evidence": "不是段级独立反证", "status": "pending_review"},
    ]).to_csv(path, index=False, encoding="utf-8-sig")
    monkeypatch.setattr(config, "CONFLICTS_CSV", path)

    details = sources.read_fault_conflict_details()
    assert details[("F085", 123)] == {
        "status": "pending_review", "issue": "运动学待裁", "evidence": "自有独立证据待核"}
    assert details[("F018", 96)]["evidence"] == "专家确认的原生反证"
    assert ("", 43) not in details
    assert sources.read_fault_conflict_statuses() == {
        ("F085", 123): "pending_review",
        ("F018", 96): "confirmed_cartographic_contradiction"}


def test_missing_conflict_file_is_empty_but_present_bad_schema_fails(monkeypatch, tmp_path):
    from geosciml4china.convert import config
    path = tmp_path / "conflicts.csv"
    monkeypatch.setattr(config, "CONFLICTS_CSV", path)
    assert sources.read_fault_conflict_details() == {}
    path.write_text("fault_id,segs\nF001,12\n", encoding="utf-8")
    with pytest.raises(ValueError, match="缺少列"):
        sources.read_fault_conflict_details()


def test_invalid_active_segment_fails_with_row_number(monkeypatch, tmp_path):
    from geosciml4china.convert import config
    path = tmp_path / "conflicts.csv"
    pd.DataFrame([{
        "fault_id": "F001", "segs": "not-a-segment", "issue": "x",
        "evidence": "y", "status": "pending_review",
    }]).to_csv(path, index=False)
    monkeypatch.setattr(config, "CONFLICTS_CSV", path)
    with pytest.raises(ValueError, match="第 2 行"):
        sources.read_fault_conflict_details()


def test_invalid_conflict_file_encoding_is_not_silent(monkeypatch, tmp_path):
    from geosciml4china.convert import config
    path = tmp_path / "conflicts.csv"
    path.write_bytes(b"\xff\xfe\x00\x00")
    monkeypatch.setattr(config, "CONFLICTS_CSV", path)
    with pytest.raises(ValueError, match="无法读取断层冲突表"):
        sources.read_fault_conflict_details()

