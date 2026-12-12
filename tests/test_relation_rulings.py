# -*- coding: utf-8 -*-
"""Exact A25 relation-set ruling tests."""
import json
import pytest
from geosciml4china.convert.relation_rulings import (
    SCHEMA, assess_relation_ruling, load_relation_ruling, relation_ids_sha256)


def ruling():
    return {"schema": SCHEMA, "sheet": "jwdcheck",
            "base_portrait": {"relations": 2,
                              "relation_ids_sha256": relation_ids_sha256(["rel.a", "rel.b"])},
            "entries": [{"relation_id": "rel.c", "status": "accepted"}]}


def test_accepted_addition_preserves_exact_old_set():
    result = assess_relation_ruling(["rel.a", "rel.b", "rel.c"], ruling())
    assert result["passed"] and result["base_match"]
    assert result["expected"] == 3
    assert not result["structural_bad"] and not result["portrait_diff"]


def test_same_count_with_unruled_substitution_cannot_pass():
    result = assess_relation_ruling(["rel.a", "rel.d", "rel.c"], ruling())
    assert not result["passed"] and not result["base_match"]
    assert result["portrait_diff"] and not result["structural_bad"]


def test_missing_accepted_or_present_rejected_is_structural():
    missing = assess_relation_ruling(["rel.a", "rel.b"], ruling())
    assert missing["structural_bad"] and missing["missing_accepted"] == ["rel.c"]
    rejected = ruling(); rejected["entries"][0]["status"] = "rejected"
    present = assess_relation_ruling(["rel.a", "rel.b", "rel.c"], rejected)
    assert present["structural_bad"] and present["present_rejected"] == ["rel.c"]


def test_loader_binds_sheet_and_rejects_duplicates(tmp_path):
    doc = ruling(); (tmp_path / "data").mkdir()
    path = tmp_path / "data/a25_relation_adjudications_jwdcheck.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    assert load_relation_ruling(tmp_path, "jwdcheck")["sheet"] == "jwdcheck"
    doc["entries"].append(doc["entries"][0])
    path.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(ValueError, match="Duplicate"):
        load_relation_ruling(tmp_path, "jwdcheck")
    doc["entries"] = [{"relation_id": "rel.c", "status": "maybe"}]
    path.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(ValueError, match="Unsupported"):
        load_relation_ruling(tmp_path, "jwdcheck")
